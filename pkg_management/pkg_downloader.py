import os, hashlib, time, urllib.request, urllib.error

CACHE_DIR = "./spk_cache"


def verify_md5(filepath, expected_md5):
    if not expected_md5:
        return True
    h = hashlib.md5()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected_md5.strip().lower()


def format_size(num_bytes):
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f}{unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f}TB"


def download_spk(pkg_info, cache_dir=CACHE_DIR, max_retries=3):
    """Download .spk with HTTP Range resume, live % progress, MD5 check, and auto-retry."""
    os.makedirs(cache_dir, exist_ok=True)
    pkg_id = pkg_info["id"]
    ver = pkg_info.get("version", "latest").replace("/", "_")
    url = pkg_info.get("link", "")
    expected_md5 = pkg_info.get("md5", "")

    if not url:
        return (
            None,
            "No download URL found in catalog metadata (not available for this NAS model/DSM)",
        )

    filename = f"{pkg_id}-{ver}.spk"
    final_path = os.path.join(cache_dir, filename)
    part_path = final_path + ".part"

    if os.path.exists(final_path):
        if verify_md5(final_path, expected_md5):
            print(f"  [CACHE HIT] Using verified local file: {final_path}")
            return final_path, ""
        print(f"  [WARN] Cached file MD5 mismatch, removing '{filename}'...")
        os.remove(final_path)

    last_err = ""
    for attempt in range(1, max_retries + 1):
        if attempt > 1:
            wait_sec = attempt * 3
            print(
                f"  [RETRY {attempt}/{max_retries}] Retrying '{filename}' in {wait_sec}s..."
            )
            time.sleep(wait_sec)

        existing_size = os.path.getsize(part_path) if os.path.exists(part_path) else 0
        headers = {"User-Agent": "Synology-PackageCenter"}
        if existing_size > 0:
            headers["Range"] = f"bytes={existing_size}-"

        try:
            resp = urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=30
            )
        except urllib.error.HTTPError as e:
            if e.code == 416 and existing_size > 0:
                os.rename(part_path, final_path)
                if verify_md5(final_path, expected_md5):
                    return final_path, ""
                os.remove(final_path)
                last_err = "MD5 mismatch after HTTP 416"
                continue
            last_err = f"HTTP Error {e.code}: {e.reason}"
            continue
        except Exception as e:
            last_err = f"Network error: {e}"
            continue

        status_code = resp.getcode()
        if status_code == 200 and existing_size > 0:
            existing_size = 0

        content_len = resp.headers.get("Content-Length")
        total_size = (int(content_len) + existing_size) if content_len else 0
        mode = "ab" if (status_code == 206 and existing_size > 0) else "wb"

        prefix = (
            f"[RESUME {attempt}/{max_retries}]"
            if mode == "ab"
            else f"[DOWNLOAD {attempt}/{max_retries}]"
        )
        print(
            f"  {prefix} '{filename}' ({format_size(total_size) if total_size else 'Unknown size'})..."
        )

        downloaded = existing_size
        start_ts = time.time()
        last_print = 0

        try:
            with resp, open(part_path, mode) as f:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    now = time.time()
                    if now - last_print >= 0.25 or (
                        total_size and downloaded >= total_size
                    ):
                        elapsed = max(now - start_ts, 0.01)
                        speed = (downloaded - existing_size) / elapsed
                        if total_size > 0:
                            pct = min(downloaded / total_size * 100, 100.0)
                            filled = int(25 * pct / 100)
                            bar = "#" * filled + "-" * (25 - filled)
                            msg = f"\r    [{bar}] {pct:5.1f}% | {format_size(downloaded)}/{format_size(total_size)} | {format_size(speed)}/s   "
                        else:
                            msg = f"\r    [Downloading...] {format_size(downloaded)} | {format_size(speed)}/s   "
                        print(msg, end="", flush=True)
                        last_print = now
            print()
        except Exception as e:
            print()
            last_err = f"Download interrupted (kept .part for resume): {e}"
            continue

        if expected_md5:
            print(f"  [VERIFY] Checking MD5 integrity...")
            if not verify_md5(part_path, expected_md5):
                os.remove(part_path)
                last_err = "MD5 checksum verification failed (corrupted download)"
                print(f"  [WARN] {last_err}")
                continue

        os.rename(part_path, final_path)
        return final_path, ""

    return None, f"Failed after {max_retries} attempts -> {last_err}"


def _parse_pkg_id_from_cache_name(filename):
    base = filename[:-5] if filename.endswith(".part") else filename
    if base.endswith(".spk"):
        base = base[:-4]
    return base.split("-", 1)[0].strip()


def clean_cache(installed_pkgs, min_mb=50.0, cache_dir=CACHE_DIR):
    """Inspect cache usage and find uninstalled files >= min_mb."""
    if not os.path.exists(cache_dir):
        return 0, []

    total_bytes = 0
    candidates = []
    min_bytes = int(min_mb * 1024 * 1024)

    for name in sorted(os.listdir(cache_dir)):
        path = os.path.join(cache_dir, name)
        if not os.path.isfile(path):
            continue
        if not name.endswith((".spk", ".spk.part")):
            continue

        size = os.path.getsize(path)
        total_bytes += size
        pkg_id = _parse_pkg_id_from_cache_name(name)
        is_installed = pkg_id.lower() in installed_pkgs

        if (not is_installed) and size >= min_bytes:
            candidates.append(
                {
                    "name": name,
                    "path": path,
                    "size": size,
                    "pkg_id": pkg_id,
                    "is_part": name.endswith(".part"),
                }
            )

    candidates.sort(key=lambda x: x["size"], reverse=True)
    return total_bytes, candidates
