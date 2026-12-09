#!/usr/bin/env python3
import os, json, argparse
from datetime import datetime
import pkg_core as core


def main():
    parser = argparse.ArgumentParser(
        description="Synology DSM Package Manager (Decoupled Download & Install)",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "keyword",
        nargs="?",
        default="",
        help="Filter by category/ID/name (comma-separated)",
    )
    parser.add_argument(
        "-y",
        "--install-all",
        action="store_true",
        help="Auto-execute without interactive prompt",
    )
    parser.add_argument(
        "-d",
        "--download-only",
        action="store_true",
        help="Download .spk files & dependencies to ./spk_cache",
    )
    parser.add_argument(
        "-u", "--uninstall", action="store_true", help="Switch to UNINSTALL mode"
    )
    parser.add_argument(
        "--stop",
        action="store_true",
        help="Switch to STOP service mode for installed packages",
    )
    parser.add_argument(
        "--start",
        action="store_true",
        help="Switch to START service mode for installed packages",
    )
    parser.add_argument(
        "-e",
        "--exclude",
        default="",
        help="Exclude packages matching ID or name (comma-separated)",
    )
    parser.add_argument(
        "--snapshot",
        nargs="?",
        const="AUTO",
        default="",
        help="Export installed packages to JSON snapshot",
    )
    parser.add_argument(
        "--restore",
        default="",
        help="Restore NAS packages to match the given snapshot JSON",
    )
    parser.add_argument(
        "--clean-cache",
        action="store_true",
        help="Show cache usage & remove uninstalled files >= --min-mb",
    )
    parser.add_argument(
        "--min-mb",
        type=float,
        default=50.0,
        help="Size threshold in MB for --clean-cache (default: 50)",
    )

    args = parser.parse_args()

    installed = core.get_installed_pkgs()
    local_mode = args.uninstall or args.stop or args.start

    if args.clean_cache:
        import pkg_downloader as dl

        total_bytes, candidates = dl.clean_cache(installed, min_mb=args.min_mb)
        print(f"Cache dir   : {os.path.abspath(dl.CACHE_DIR)}")
        print(f"Total usage : {dl.format_size(total_bytes)}")
        print(f"Threshold   : >= {args.min_mb:g} MB (uninstalled only)")

        if not candidates:
            print("[OK] Nothing to clean.")
            return

        reclaim = sum(c["size"] for c in candidates)
        print(f"\n{'SIZE':>10} | {'TYPE':<5} | {'PACKAGE ID':<26} | {'FILE'}")
        print("-" * 95)
        for c in candidates:
            ftype = "PART" if c["is_part"] else "SPK"
            print(
                f"{dl.format_size(c['size']):>10} | {ftype:<5} | {c['pkg_id']:<26} | {c['name']}"
            )
        print("-" * 95)
        print(f"Reclaimable : {dl.format_size(reclaim)} ({len(candidates)} file(s))")

        if not args.install_all and input(
            "\nDelete these files? [y/N]: "
        ).strip().lower() not in ("y", "yes"):
            print("Cancelled.")
            return

        removed, failed = [], []
        for c in candidates:
            try:
                os.remove(c["path"])
                removed.append(c["name"])
            except Exception as e:
                failed.append(f"{c['name']} ({e})")

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        report = [
            "=" * 90,
            f"CACHE CLEAN REPORT ({ts}) | Reclaimed: {dl.format_size(reclaim)}",
            f"  Removed: {len(removed)} | Failed: {len(failed)}",
        ]
        if removed:
            report.append(f"  [DEL]  {', '.join(removed)}")
        if failed:
            report.append(f"  [FAIL] {', '.join(failed)}")
        report.extend(["=" * 90, ""])
        print("\n" + "\n".join(report))
        core.write_log(report)
        return

    if args.snapshot:
        snap_path = (
            f"./pkg_snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            if args.snapshot == "AUTO"
            else args.snapshot
        )
        data = {
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total_packages": len(installed),
            "packages": sorted(list(installed.values()), key=lambda x: x["id"].lower()),
        }
        with open(snap_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(
            f"[SUCCESS] Snapshot saved to {os.path.abspath(snap_path)} ({data['total_packages']} packages)"
        )
        core.write_log(
            [
                f"[{data['created_at']}] SNAPSHOT EXPORT -> {os.path.abspath(snap_path)}\n"
            ]
        )
        return

    print("Loading DSM Package Center catalog & local state...")
    catalog = core.load_catalog()
    filter_terms = [t.strip().lower() for t in args.keyword.split(",") if t.strip()]
    exclude_terms = [t.strip().lower() for t in args.exclude.split(",") if t.strip()]

    if args.restore:
        with open(args.restore, "r", encoding="utf-8") as f:
            snap = json.load(f)
        target_map = {
            p["id"].lower(): p["id"] for p in snap.get("packages", []) if p.get("id")
        }
        to_remove = [
            v["id"]
            for k, v in installed.items()
            if k not in target_map and not any(ex in k for ex in exclude_terms)
        ]
        to_install = [
            v
            for k, v in target_map.items()
            if k not in installed and not any(ex in k for ex in exclude_terms)
        ]

        print(
            f"\nSnapshot ({snap.get('created_at')}): {len(target_map)} pkgs | Current NAS: {len(installed)} pkgs"
        )
        print(
            f"  [-] Extra to REMOVE ({len(to_remove)}): {', '.join(to_remove) or 'None'}"
        )
        print(
            f"  [+] Missing to ADD  ({len(to_install)}): {', '.join(to_install) or 'None'}"
        )
        if not to_remove and not to_install:
            print("[OK] Already matches snapshot.")
            return
        if not args.install_all and input(
            "\nProceed with restore? [y/N]: "
        ).strip().lower() not in ("y", "yes"):
            print("Cancelled.")
            return

        rem_ok, rem_skip, rem_fail, inst_ok, inst_fail = [], [], [], [], []
        for idx, p in enumerate(to_remove, 1):
            print(f"\n[Remove {idx}/{len(to_remove)}] {p}")
            st, rsn = core.uninstall_pkg(p, catalog, installed, force_protected=False)
            (rem_ok if st == "OK" else (rem_skip if st == "SKIP" else rem_fail)).append(
                p if st == "OK" else f"{p} ({rsn})"
            )
        for idx, p in enumerate(to_install, 1):
            print(f"\n[Restore {idx}/{len(to_install)}] {p}")
            ok, rsn = core.install_with_deps(p, catalog, installed)
            (inst_ok if ok else inst_fail).append(p if ok else f"{p} ({rsn})")

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        report = [
            "=" * 90,
            f"SNAPSHOT RESTORE REPORT ({ts}) <- {args.restore}",
            f"  Removed: {len(rem_ok)} OK, {len(rem_skip)} Skipped, {len(rem_fail)} Failed",
            f"  Added  : {len(inst_ok)} OK, {len(inst_fail)} Failed",
            "=" * 90,
            "",
        ]
        print("\n" + "\n".join(report))
        core.write_log(report)
        return

    display = []
    source_pool = installed if local_mode else catalog
    for low_id, item in source_pool.items():
        if not local_mode and not args.download_only and low_id in installed:
            continue
        cat = catalog.get(low_id, item)
        exact_id = cat.get("id", item["id"])
        dname = cat.get("dname", exact_id)
        tags = cat.get("tags", "-")
        src = cat.get("source", "Local" if local_mode else "DSM")
        ver = item.get("version", "N/A")
        searchable = f"{exact_id} {dname} {tags} {cat.get('desc', '')}".lower()

        if filter_terms and not any(t in searchable for t in filter_terms):
            continue
        if exclude_terms and any(
            ex in f"{exact_id} {dname}".lower() for ex in exclude_terms
        ):
            continue
        display.append(
            {
                "source": src[:20],
                "id": exact_id,
                "version": ver,
                "tags": tags,
                "dname": dname,
            }
        )

    display.sort(key=lambda x: (x["source"], x["id"].lower()))
    print(
        f"\n{'SOURCE':<20} | {'PACKAGE ID':<26} | {'VERSION':<15} | {'CATEGORY / TAGS':<25} | {'DISPLAY NAME'}"
    )
    print("-" * 115)
    for p in display:
        print(
            f"{p['source']:<20} | {p['id']:<26} | {p['version']:<15} | {p['tags']:<25} | {p['dname']}"
        )
    print("-" * 115)
    print(f"Total matched: {len(display)}")
    if not display:
        return

    def run_batch(targets, is_all=False):
        ok_list, skip_list, fail_list, auto_deps = [], [], [], []
        total = len(targets)
        for idx, t in enumerate(targets, 1):
            print(f"\n[{idx}/{total}] Processing '{t}'...")
            if args.stop or args.start:
                act = "stop" if args.stop else "start"
                st, rsn = core.control_pkg(
                    t, act, catalog, installed, force_protected=(not is_all)
                )
                if st == "OK":
                    ok_list.append(t)
                elif st == "SKIP":
                    skip_list.append(f"{t} ({rsn})")
                else:
                    fail_list.append(f"{t} ({rsn})")
            elif args.uninstall:
                st, rsn = core.uninstall_pkg(
                    t, catalog, installed, force_protected=(not is_all)
                )
                if st == "OK":
                    ok_list.append(t)
                elif st == "SKIP":
                    skip_list.append(f"{t} ({rsn})")
                else:
                    fail_list.append(f"{t} ({rsn})")
            else:
                if not args.download_only and t.lower() in installed:
                    skip_list.append(f"{t} (Already installed)")
                    continue
                deps_t = []
                ok, rsn = core.install_with_deps(
                    t,
                    catalog,
                    installed,
                    download_only=args.download_only,
                    deps_tracker=deps_t,
                )
                auto_deps.extend(deps_t)
                if ok:
                    ok_list.append(t)
                else:
                    fail_list.append(f"{t} ({rsn})")

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        mode_str = (
            "STOP"
            if args.stop
            else (
                "START"
                if args.start
                else (
                    "UNINSTALL"
                    if args.uninstall
                    else ("DOWNLOAD-ONLY" if args.download_only else "INSTALL")
                )
            )
        )
        report = [
            "=" * 90,
            f"{mode_str} SUMMARY REPORT ({ts})",
            f"  Requested: {total} | Succeeded: {len(ok_list)} | Skipped: {len(skip_list)} | Failed: {len(fail_list)}",
        ]
        if auto_deps:
            report.append(f"  Auto-Deps: {', '.join(dict.fromkeys(auto_deps))}")
        if ok_list:
            report.append(f"  [OK]   {', '.join(ok_list)}")
        if skip_list:
            report.append(f"  [SKIP] {', '.join(skip_list)}")
        if fail_list:
            report.append(f"  [FAIL] {', '.join(fail_list)}")
        report.extend(["=" * 90, ""])
        print("\n" + "\n".join(report))
        core.write_log(report)

    if args.install_all or args.download_only:
        run_batch([p["id"] for p in display], is_all=True)
        return

    while True:
        ans = input("\nEnter 'all', PACKAGE ID(s), or 'q' to quit > ").strip()
        if not ans or ans.lower() in ("q", "quit", "exit"):
            break
        if ans.lower() == "all":
            run_batch([p["id"] for p in display], is_all=True)
            break
        run_batch(
            [x.strip() for x in ans.replace(",", " ").split() if x.strip()],
            is_all=False,
        )


if __name__ == "__main__":
    main()
