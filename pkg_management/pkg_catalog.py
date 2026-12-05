import os, json, glob, subprocess, re, tarfile, urllib.request, urllib.parse


def get_installed_pkgs():
    installed = {}
    try:
        out = subprocess.check_output(
            ["synopkg", "list"], stderr=subprocess.DEVNULL
        ).decode("utf-8", errors="ignore")
        for line in out.splitlines():
            left = line.split(":")[0].strip()
            if not left:
                continue
            pkg_id, ver = left.split("-", 1) if "-" in left else (left, "Installed")
            installed[pkg_id.lower()] = {"id": pkg_id, "version": ver}
    except Exception:
        pass
    if os.path.exists("/var/packages"):
        for name in os.listdir("/var/packages"):
            if os.path.isfile(os.path.join("/var/packages", name, "INFO")):
                installed.setdefault(name.lower(), {"id": name, "version": "Installed"})
    return installed


def parse_dep_string(raw, available_catalog=None, installed_pkgs=None):
    if not raw:
        return []
    deps = []
    # In Synology INFO, space/comma separates AND groups; ':' separates OR alternatives (e.g. Node.js_v22:Node.js_v20)
    groups = (
        re.split(r"[,\s]+", raw)
        if isinstance(raw, str)
        else (raw if isinstance(raw, list) else list(raw.keys()))
    )
    for group in groups:
        if isinstance(group, dict):
            group = group.get("package") or group.get("name") or group.get("id") or ""
        alternatives = [
            re.split(r"[><=()]", alt)[0].strip()
            for alt in str(group).split(":")
            if alt.strip()
        ]
        if not alternatives:
            continue

        chosen = alternatives[0]
        if installed_pkgs and available_catalog:
            # 1. Pick if any alternative is already installed
            inst_match = next(
                (a for a in alternatives if a.lower() in installed_pkgs), None
            )
            if inst_match:
                chosen = inst_match
            else:
                # 2. Otherwise pick the first alternative that actually exists in this NAS catalog
                cat_match = next(
                    (
                        a
                        for a in alternatives
                        if a.lower() in available_catalog
                        and available_catalog[a.lower()].get("link")
                    ),
                    None,
                )
                if cat_match:
                    chosen = cat_match

        if chosen and chosen not in deps:
            deps.append(chosen)
    return deps


def extract_deps_from_spk(spk_path, catalog=None, installed=None):
    deps = []
    content = ""
    try:
        with tarfile.open(spk_path, "r:*") as tar:
            info_member = next(
                (m for m in tar.getmembers() if m.name in ("INFO", "./INFO")), None
            )
            if info_member:
                content = (
                    tar.extractfile(info_member).read().decode("utf-8", errors="ignore")
                )
    except Exception:
        try:
            content = subprocess.check_output(
                ["tar", "-xf", spk_path, "INFO", "-O"], stderr=subprocess.DEVNULL
            ).decode("utf-8", errors="ignore")
        except Exception:
            pass
    for line in content.splitlines():
        if line.startswith(("install_dep_packages=", "deppkgs=", "dep_packages=")):
            val = line.split("=", 1)[1].strip().strip('"').strip("'")
            for d in parse_dep_string(val, catalog, installed):
                if d not in deps:
                    deps.append(d)
    return deps


def load_catalog():
    catalog = {}

    def ingest(data, default_src="Synology Official"):
        pkgs = (
            data.get("packages", [])
            if isinstance(data, dict)
            else (data if isinstance(data, list) else [])
        )
        if isinstance(data, dict) and "data" in data and isinstance(data["data"], dict):
            pkgs = data["data"].get("packages", pkgs)
        if not isinstance(pkgs, list):
            return

        for p in pkgs:
            if not isinstance(p, dict):
                continue
            pid = str(p.get("package") or p.get("name") or p.get("id") or "").strip()
            if not pid:
                continue
            low = pid.lower()
            deps = []
            for k in [
                "deppkgs",
                "install_dep_packages",
                "dep_packages",
                "dependencies",
                "preinst_dep_packages",
            ]:
                for d in parse_dep_string(p.get(k)):
                    if d not in deps:
                        deps.append(d)

            # Normalize 'syno' / 'synology' -> 'Synology Official'
            raw_src = str(p.get("source") or p.get("distributor") or "").strip()
            if raw_src.lower() in ("syno", "synology", "synology inc."):
                src = "Synology Official"
            elif not raw_src or raw_src.lower() in ("others", "3rd-party"):
                src = default_src
            else:
                src = raw_src

            cats = (
                [p.get("category")]
                if isinstance(p.get("category"), str)
                else (p.get("category") or p.get("categories") or [])
            )
            tags = (
                [p.get("tags")]
                if isinstance(p.get("tags"), str)
                else (p.get("tags") or [])
            )
            tags_str = (
                ", ".join(dict.fromkeys([str(x) for x in (cats + tags) if x])) or "-"
            )
            link = str(p.get("link") or p.get("url") or p.get("download_url") or "")
            md5 = str(p.get("md5") or p.get("checksum") or "")

            if low not in catalog:
                catalog[low] = {
                    "source": src[:20],
                    "id": pid,
                    "version": str(p.get("version") or "N/A"),
                    "tags": tags_str,
                    "dname": str(p.get("dname") or p.get("title") or pid),
                    "desc": str(p.get("desc", "")),
                    "deps": deps,
                    "link": link,
                    "md5": md5,
                }
            else:
                # Always upgrade generic '3rd-Party' / 'others' to the exact community feed name
                if catalog[low]["source"] in ("3rd-Party", "others") and src not in (
                    "3rd-Party",
                    "others",
                    "Synology Official",
                ):
                    catalog[low]["source"] = src[:20]
                if catalog[low]["tags"] == "-" and tags_str != "-":
                    catalog[low]["tags"] = tags_str
                if link and not catalog[low]["link"]:
                    catalog[low]["link"] = link
                if md5 and not catalog[low]["md5"]:
                    catalog[low]["md5"] = md5
                for d in deps:
                    if d not in catalog[low]["deps"]:
                        catalog[low]["deps"].append(d)

    # 1. Fetch Official Synology packages
    try:
        out_off = subprocess.check_output(
            [
                "synowebapi",
                "--exec",
                "api=SYNO.Core.Package.Server",
                "method=list",
                "version=2",
            ],
            stderr=subprocess.DEVNULL,
        ).decode("utf-8", errors="ignore")
        ingest(json.loads(out_off), default_src="Synology Official")
    except Exception:
        pass

    # 2. Fetch 3rd-Party packages via DSM API
    try:
        out_3rd = subprocess.check_output(
            [
                "synowebapi",
                "--exec",
                "api=SYNO.Core.Package.Server",
                "method=list",
                "version=2",
                "blloadothers=true",
            ],
            stderr=subprocess.DEVNULL,
        ).decode("utf-8", errors="ignore")
        ingest(json.loads(out_3rd), default_src="3rd-Party")
    except Exception:
        pass

    # 3. Map exact feed names from /usr/syno/etc/packages/feeds & DSM local cache files
    feed_domain_map = {}
    feeds_file = "/usr/syno/etc/packages/feeds"
    if os.path.exists(feeds_file):
        try:
            with open(feeds_file, "r", encoding="utf-8") as f:
                for item in json.load(f):
                    fname = item.get("name", "").strip()
                    furl = item.get("feed", "").strip()
                    if fname and furl:
                        domain = urllib.parse.urlparse(furl).netloc.lower()
                        if domain:
                            feed_domain_map[domain] = fname
        except Exception:
            pass

    # Match each package's download URL domain to the exact feed name (instant & 100% accurate!)
    for low, info in catalog.items():
        if info["source"] in ("3rd-Party", "others") and info["link"]:
            link_domain = urllib.parse.urlparse(info["link"]).netloc.lower()
            for f_dom, f_name in feed_domain_map.items():
                if f_dom in link_domain or link_domain in f_dom:
                    info["source"] = f_name[:20]
                    break

    # Also inspect local DSM cache files (e.g., /var/cache/pkglist/others_<FeedName>.json)
    for jf in glob.glob("/var/cache/pkglist/*") + glob.glob("/tmp/pkglist/*"):
        if os.path.isfile(jf):
            base = os.path.basename(jf)
            inferred_src = "3rd-Party"
            if base.startswith("others_"):
                inferred_src = base[7:].rsplit(".", 1)[0]
            try:
                with open(jf, "r", encoding="utf-8", errors="ignore") as f:
                    ingest(json.load(f), default_src=inferred_src)
            except Exception:
                pass

    return catalog


def parse_deps_from_error_json(raw_out, catalog):
    dname_map = {}
    for low_id, info in catalog.items():
        dname_norm = re.sub(r"[^a-z0-9]", "", info.get("dname", "").lower())
        id_norm = re.sub(r"[^a-z0-9]", "", low_id)
        if dname_norm:
            dname_map[dname_norm] = info["id"]
        if id_norm:
            dname_map[id_norm] = info["id"]

    def resolve(raw_str):
        res_ids = []
        for part in re.split(r"[,;\n:]+", str(raw_str)):
            norm = re.sub(r"[^a-z0-9]", "", part.strip().lower())
            if not norm:
                continue
            if norm in dname_map:
                res_ids.append(dname_map[norm])
            else:
                for k_norm, exact_id in dname_map.items():
                    if norm in k_norm or k_norm in norm:
                        res_ids.append(exact_id)
                        break
        return res_ids

    missing = []
    try:
        idx = raw_out.find("{")
        if idx == -1:
            return []
        data = json.loads(raw_out[idx:])
        results = (
            data.get("results", [data])
            if isinstance(data.get("results"), list)
            else [data]
        )
        for r in results:
            err = r.get("error", {})
            missing.extend(
                resolve(err.get("unStartPkgList") or r.get("unStartPkgList") or "")
            )
            pkgs = err.get("packages")
            if isinstance(pkgs, dict):
                for k, v in pkgs.items():
                    missing.extend(resolve(k))
                    if isinstance(v, str):
                        missing.extend(resolve(v))
            elif isinstance(pkgs, list):
                for item in pkgs:
                    missing.extend(resolve(str(item)))
    except Exception:
        pass
    return list(dict.fromkeys(missing))
