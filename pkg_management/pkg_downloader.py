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


def download_spk(pkg_info, cache_dir=CACHE_DIR):
    """Download .spk with HTTP Range resume, live % progress bar, and MD5 check."""
    os.makedirs(cache_dir, exist_ok=True)
    pkg_id = pkg_info["id"]
    ver = pkg_info.get("version", "latest").replace("/", "_")
    url = pkg_info.get("link", "")
    expected_md5 = pkg_info.get("md5", "")

    if not url:
        return None, "No download URL found in catalog metadata"

    filename = f"{pkg_id}-{ver}.spk"
    final_path = os.path.join(cache_dir, filename)
    part_path = final_path + ".part"

    # 1. Check if valid complete file already exists in cache
    if os.path.exists(final_path):
        if verify_md5(final_path, expected_md5):
            print(f"  [CACHE HIT] Using verified local file: {final_path}")
            return final_path, ""
        else:
            print(f"  [WARN] Cached file MD5 mismatch, re-downloading '{filename}'...")
            os.remove(final_path)

    # 2. Check partial file for HTTP Range resume
    existing_size = os.path.getsize(part_path) if os.path.exists(part_path) else 0
    headers = {"User-Agent": "Synology-PackageCenter"}
    if existing_size > 0:
        headers["Range"] = f"bytes={existing_size}-"

    req = urllib.request.Request(url, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as e:
        if e.code == 416 and existing_size > 0:
            # Range not satisfiable -> file likely complete
            os.rename(part_path, final_path)
            if verify_md5(final_path, expected_md5):
                return final_path, ""
            os.remove(final_path)
            return download_spk(pkg_info, cache_dir)
        return None, f"HTTP Error {e.code}: {e.reason}"
    except Exception as e:
        return None, f"Network error: {e}"

    status_code = resp.getcode()
    if status_code == 200 and existing_size > 0:
        # Server does not support resume, restart from 0
        existing_size = 0

    content_len = resp.headers.get("Content-Length")
    total_size = (int(content_len) + existing_size) if content_len else 0
    mode = "ab" if (status_code == 206 and existing_size > 0) else "wb"

    if mode == "ab":
        print(f"  [RESUME] Resuming '{filename}' from {format_size(existing_size)}...")
    else:
        print(
            f"  [DOWNLOAD] Downloading '{filename}' ({format_size(total_size) if total_size else 'Unknown size'})..."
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
                        bar_len = 25
                        filled = int(bar_len * pct / 100)
                        bar = "#" * filled + "-" * (bar_len - filled)
                        msg = f"\r    [{bar}] {pct:5.1f}% | {format_size(downloaded)}/{format_size(total_size)} | {format_size(speed)}/s   "
                    else:
                        msg = f"\r    [Downloading...] {format_size(downloaded)} | {format_size(speed)}/s   "
                    print(msg, end="", flush=True)
                    last_print = now
        print()
    except Exception as e:
        print()
        return None, f"Download interrupted (saved .part for resume): {e}"

    # 3. Verify integrity & finalize
    if expected_md5:
        print(f"  [VERIFY] Checking MD5 integrity...")
        if not verify_md5(part_path, expected_md5):
            os.remove(part_path)
            return None, "MD5 checksum verification failed (corrupted download)"

    os.rename(part_path, final_path)
    return final_path, ""
