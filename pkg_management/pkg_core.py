import os, json, subprocess, time, threading
from datetime import datetime
import pkg_downloader as dl
import pkg_catalog as cat

LOG_FILE = "/var/log/pkg_manager.log"

CORE_PROTECTED = {
    "filestation",
    "storagemanager",
    "universalviewer",
    "usbcopier",
    "oauthservice",
    "synodriveshare",
    "hybridshare",
    "secure-signin",
    "python3.9",
    "python3",
    "perl",
    "nodejs_v18",
    "nodejs_v20",
    "php7.4",
    "php8.0",
    "php8.2",
    "mariadb10",
}

get_installed_pkgs = cat.get_installed_pkgs
load_catalog = cat.load_catalog


def write_log(lines):
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception as e:
        print(f"[WARN] Log write failed: {e}")


def extract_human_error(raw_out):
    """Extract clean error code & description from synopkg JSON output."""
    if not raw_out:
        return "Unknown error (empty output)"
    try:
        idx = raw_out.find("{")
        if idx != -1:
            data = json.loads(raw_out[idx:])
            err = data.get("error", {})
            results = data.get("results", [])
            if results and isinstance(results, list):
                res_err = results[0].get("error", {})
                if res_err.get("code"):
                    err = res_err
            code = err.get("code", "")
            desc = err.get("description") or data.get("description") or ""
            unstart = err.get("unStartPkgList", "")
            msg = f"[Code {code}] {desc}".strip() if code else desc
            if unstart:
                msg += f" (Unstarted/Missing: {unstart})"
            if msg:
                return msg
    except Exception:
        pass
    return raw_out.splitlines()[-1]


def print_action_guide(pkg_id, stage, human_err, next_steps):
    """Print an immediate, clear diagnosis and actionable next step to the console."""
    print("\n  " + "!" * 86)
    print(f"  [ACTION REQUIRED] Failed at stage: {stage} -> '{pkg_id}'")
    print(f"  [REASON]          {human_err}")
    print(f"  [NEXT STEP]       {next_steps}")
    print(f"  [DEBUG LOG]       Full raw trace saved in {LOG_FILE}")
    print("  " + "!" * 86 + "\n")


def run_cmd_with_spinner(cmd, label):
    stop_event = threading.Event()
    start_ts = time.time()

    def spinner():
        frames = ["|", "/", "-", "\\"]
        idx = 0
        while not stop_event.is_set():
            print(
                f"\r  [{frames[idx % 4]}] {label}... ({int(time.time() - start_ts)}s)   ",
                end="",
                flush=True,
            )
            idx += 1
            time.sleep(0.5)

    t = threading.Thread(target=spinner, daemon=True)
    t.start()
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="ignore",
    )
    stop_event.set()
    t.join()
    elapsed = int(time.time() - start_ts)
    print(
        f"\r  [*] {label} finished in {elapsed}s (exit code: {proc.returncode})."
        + " " * 20
    )
    raw_out = proc.stdout.strip()
    write_log(
        [
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] CMD: {' '.join(cmd)} (rc={proc.returncode})",
            f"OUTPUT:\n{raw_out}\n" + "-" * 60,
        ]
    )
    return proc.returncode, raw_out


def install_with_deps(
    target_id, catalog, installed, download_only=False, visited=None, deps_tracker=None
):
    visited = visited if visited is not None else set()
    deps_tracker = deps_tracker if deps_tracker is not None else []
    low = target_id.lower()
    if (not download_only and low in installed) or low in visited:
        return True, ""
    visited.add(low)

    info = catalog.get(low, {"id": target_id, "deps": [], "link": "", "md5": ""})
    exact_id = info["id"]

    spk_path, dl_err = dl.download_spk(info, cache_dir=dl.CACHE_DIR)
    if not spk_path:
        print_action_guide(
            exact_id,
            "Download .spk",
            dl_err,
            "Check NAS internet connection or DNS settings, then re-run.",
        )
        return False, f"Download failed: {dl_err}"

    spk_deps = spk_deps = cat.extract_deps_from_spk(spk_path, catalog, installed)
    all_deps = list(dict.fromkeys(info.get("deps", []) + spk_deps))

    for dep in [d for d in all_deps if download_only or d.lower() not in installed]:
        print(f"  [DEPS] '{exact_id}' requires '{dep}'")
        ok, err = install_with_deps(
            dep, catalog, installed, download_only, visited, deps_tracker
        )
        if not ok:
            return False, f"Dependency '{dep}' failed -> {err}"
        deps_tracker.append(dep)

    if download_only:
        return True, ""

    code, out = run_cmd_with_spinner(
        ["synopkg", "install", spk_path], f"Installing '{exact_id}' from local .spk"
    )
    if code == 0:
        rc_start, out_start = run_cmd_with_spinner(
            ["synopkg", "start", exact_id], f"Starting service '{exact_id}'"
        )
        installed[low] = {"id": exact_id, "version": info.get("version", "Installed")}
        if rc_start != 0:
            human_err = extract_human_error(out_start)
            print_action_guide(
                exact_id,
                "Start Service",
                human_err,
                f"'{exact_id}' IS INSTALLED, but needs manual initial setup in DSM Web UI (Main Menu -> {info.get('dname', exact_id)}) before it can start.",
            )
        return True, ""

    # Handle Error 268 (Missing or unstarted prerequisite packages)
    error_deps = cat.parse_deps_from_error_json(out, catalog)
    new_deps = [d for d in error_deps if d.lower() != low and d.lower() not in visited]
    if new_deps:
        print(
            f"  [AUTO-RECOVER] '{exact_id}' requires active prerequisite(s): {', '.join(new_deps)}"
        )
        for dep in new_deps:
            dep_dname = catalog.get(dep.lower(), {}).get("dname", dep)
            st_proc = subprocess.run(
                ["synopkg", "status", dep],
                stdout=subprocess.PIPE,
                text=True,
                errors="ignore",
            )
            is_installed = '"status":"non_installed"' not in st_proc.stdout.replace(
                " ", ""
            )

            if not is_installed:
                installed.pop(dep.lower(), None)
                ok, err = install_with_deps(
                    dep, catalog, installed, download_only, visited, deps_tracker
                )
                if not ok:
                    return False, f"Prerequisite '{dep}' failed -> {err}"
                deps_tracker.append(dep)

            rc_dep, out_dep = run_cmd_with_spinner(
                ["synopkg", "start", dep], f"Starting prerequisite '{dep}'"
            )
            if rc_dep != 0:
                human_err = extract_human_error(out_dep)
                guide = (
                    f"1. Open DSM Web UI -> Main Menu -> '{dep_dname}' and complete its initial setup wizard (e.g. enable service/SMTP/DB).\n"
                    f"                    2. Once '{dep_dname}' is running, re-run this script to install '{exact_id}' (cached .spk will be reused)."
                )
                print_action_guide(
                    dep, f"Start Prerequisite for '{exact_id}'", human_err, guide
                )
                return (
                    False,
                    f"Prerequisite '{dep}' installed but cannot start automatically ({human_err})",
                )

        code, out = run_cmd_with_spinner(
            ["synopkg", "install", spk_path], f"Retrying '{exact_id}' from cached .spk"
        )
        if code == 0:
            run_cmd_with_spinner(
                ["synopkg", "start", exact_id], f"Starting service '{exact_id}'"
            )
            installed[low] = {
                "id": exact_id,
                "version": info.get("version", "Installed"),
            }
            return True, ""

    human_err = extract_human_error(out)
    print_action_guide(
        exact_id,
        "Install .spk",
        human_err,
        f"Inspect detailed error output in {LOG_FILE} to resolve system/port conflicts.",
    )
    return False, human_err


def uninstall_pkg(target_id, catalog, installed, force_protected=False):
    low = target_id.lower()
    info = installed.get(low) or catalog.get(low)
    exact_id = info["id"] if info else target_id
    if low not in installed:
        return "SKIP", "Not installed"
    if low in CORE_PROTECTED and not force_protected:
        return "SKIP", "Protected core/runtime package"

    run_cmd_with_spinner(["synopkg", "stop", exact_id], f"Stopping '{exact_id}'")
    code, out = run_cmd_with_spinner(
        ["synopkg", "uninstall", exact_id], f"Uninstalling '{exact_id}'"
    )
    if code == 0:
        installed.pop(low, None)
        return "OK", ""
    human_err = extract_human_error(out)
    print_action_guide(
        exact_id,
        "Uninstall Package",
        human_err,
        "Ensure no other installed packages still depend on this package before uninstalling.",
    )
    return "FAIL", human_err


def control_pkg(target_id, action, catalog, installed, force_protected=False):
    """Start or stop an installed package service ('start' or 'stop')."""
    low = target_id.lower()
    info = installed.get(low) or catalog.get(low)
    exact_id = info["id"] if info else target_id
    if low not in installed:
        return "SKIP", "Not installed"
    if action == "stop" and low in CORE_PROTECTED and not force_protected:
        return "SKIP", "Protected core/runtime package"

    label = f"{'Starting' if action == 'start' else 'Stopping'} '{exact_id}'"
    code, out = run_cmd_with_spinner(["synopkg", action, exact_id], label)
    if code == 0:
        return "OK", ""
    human_err = extract_human_error(out)
    guide = f"Check DSM Web UI -> Main Menu -> '{info.get('dname', exact_id)}' or inspect {LOG_FILE}."
    print_action_guide(exact_id, f"{action.capitalize()} Service", human_err, guide)
    return "FAIL", human_err
