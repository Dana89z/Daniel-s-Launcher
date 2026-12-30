import hashlib
import os
import subprocess
import sys
import time

import psutil
import requests

from app_log import log
from release_signing import verify_manifest

CURRENT_VERSION = "1.1.0-beta.1"
RELEASE_REPO = "Dana89z/Daniel-s-Launcher"
RELEASE_ASSET_NAME = "DanielsLauncher.exe"
USER_AGENT = f"DanielsLauncher/{CURRENT_VERSION} (+https://github.com/{RELEASE_REPO})"
UPDATE_MANIFEST_URL = f"https://github.com/{RELEASE_REPO}/releases/latest/download/version.json"
UPDATE_PUBLIC_KEY_HEX = "d45cd64133268adaa3dffcfccb1726e9fa0c64e0434ca23e78e6620fe81121a0"
ALLOWED_DOWNLOAD_PREFIX = f"https://github.com/{RELEASE_REPO}/releases/download/"
MIN_BINARY_SIZE_BYTES = 1024 * 1024
MAX_BINARY_SIZE_BYTES = 512 * 1024 * 1024
SKIP_UPDATE_ARG = "--skip-update"
NO_CACHE_HEADERS = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
    "User-Agent": USER_AGENT,
}


def is_compiled_binary():
    return bool(getattr(sys, "frozen", False) or "__compiled__" in globals())


def get_real_executable_path():
    parent_pid = os.environ.get("NUITKA_ONEFILE_PARENT", "").strip()
    if parent_pid.isdigit():
        try:
            p_exe = psutil.Process(int(parent_pid)).exe()
            if p_exe and os.path.isfile(p_exe):
                return os.path.abspath(p_exe)
        except Exception:
            pass
    if sys.argv and sys.argv[0]:
        cand = os.path.abspath(sys.argv[0])
        if cand.lower().endswith(".exe") and os.path.isfile(cand):
            return cand
    return os.path.abspath(sys.executable)


def parse_semver_tuple(ver_str):
    clean = str(ver_str or "").strip().lstrip("vV")
    if not clean:
        return (0,)
    core = clean.split("-", 1)[0].split("+", 1)[0]
    nums = []
    for part in core.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def release_channel(ver_str=CURRENT_VERSION):
    clean = str(ver_str or "").strip().lstrip("vV").split("+", 1)[0]
    if "-" not in clean:
        return "stable"
    tag = clean.split("-", 1)[1].lower()
    for name in ("alpha", "beta", "rc"):
        if tag.startswith(name):
            return name
    return "beta"


def version_sort_key(ver_str):
    core = (list(parse_semver_tuple(ver_str)) + [0, 0, 0, 0])[:4]
    channel = release_channel(ver_str)
    pre_num = 0
    if channel != "stable":
        tag = str(ver_str).split("-", 1)[1]
        digits = "".join(ch if ch.isdigit() else " " for ch in tag).split()
        pre_num = int(digits[-1]) if digits else 0
    return tuple(core) + (("alpha", "beta", "rc", "stable").index(channel), pre_num)


def is_newer_version(remote_ver, current_ver=CURRENT_VERSION):
    return version_sort_key(remote_ver) > version_sort_key(current_ver)


def cleanup_old_executable(exe_dir):
    old_path = os.path.join(exe_dir, "Launcher.old")
    if not os.path.exists(old_path):
        return
    for _ in range(6):
        try:
            os.remove(old_path)
            return
        except OSError:
            time.sleep(0.15)


def find_update(manifest_url=UPDATE_MANIFEST_URL):
    try:
        sep = "&" if "?" in manifest_url else "?"
        resp = requests.get(f"{manifest_url}{sep}t={int(time.time() * 1000)}", headers=NO_CACHE_HEADERS, timeout=5)
        if resp.status_code != 200:
            log.warning("Update check failed: HTTP %s", resp.status_code)
            return None
        payload = resp.json()
        if not isinstance(payload, dict) or not verify_manifest(payload, UPDATE_PUBLIC_KEY_HEX):
            log.error("Update check failed: the release manifest is not signed correctly")
            return None
        update = {
            "version": str(payload.get("version") or "").strip(),
            "url": str(payload.get("url") or "").strip(),
            "sha256": str(payload.get("sha256") or "").strip().lower(),
            "size": int(payload.get("size") or 0),
        }
        if not is_newer_version(update["version"], CURRENT_VERSION):
            return None
        if (
            len(update["sha256"]) != 64
            or not update["url"].startswith(ALLOWED_DOWNLOAD_PREFIX)
            or not (MIN_BINARY_SIZE_BYTES < update["size"] <= MAX_BINARY_SIZE_BYTES)
        ):
            log.error("Update check failed: the release manifest has invalid data")
            return None
        return update
    except Exception as e:
        log.warning("Update check failed: %r", e)
        return None


def install_update(update, real_exe, on_progress=None):
    exe_dir = os.path.dirname(real_exe)
    new_exe = os.path.join(exe_dir, "Launcher_new.exe")
    old_exe = os.path.join(exe_dir, "Launcher.old")
    try:
        dl = requests.get(update["url"], headers=NO_CACHE_HEADERS, stream=True, timeout=(10, 120), allow_redirects=True)
        if dl.status_code != 200:
            raise ValueError(f"HTTP {dl.status_code}")

        written = 0
        digest = hashlib.sha256()
        with open(new_exe, "wb") as f:
            for chunk in dl.iter_content(chunk_size=65536):
                if chunk:
                    written += len(chunk)
                    if written > update["size"]:
                        break
                    digest.update(chunk)
                    f.write(chunk)
                    if on_progress:
                        on_progress(int(written * 100 / update["size"]))

        with open(new_exe, "rb") as f:
            magic = f.read(2)
        if written != update["size"] or digest.hexdigest() != update["sha256"] or magic != b"MZ":
            raise ValueError("the downloaded file is incomplete or was altered")

        os.replace(real_exe, old_exe)
        try:
            os.replace(new_exe, real_exe)
        except Exception:
            os.replace(old_exe, real_exe)
            raise
        log.info("Updated from %s to %s", CURRENT_VERSION, update["version"])
        return True
    except Exception:
        log.exception("Update to %s failed", update["version"])
        try:
            os.remove(new_exe)
        except OSError:
            pass
        return False


def relaunch(real_exe, args):
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("NUITKA_ONEFILE")}
    subprocess.Popen([real_exe, *args], cwd=os.path.dirname(real_exe), env=clean_env, close_fds=True)
    sys.exit(0)


def check_and_apply_update(run_with_screen):
    if not is_compiled_binary():
        return
    real_exe = get_real_executable_path()
    cleanup_old_executable(os.path.dirname(real_exe))
    args = [a for a in sys.argv[1:] if a != SKIP_UPDATE_ARG]
    if SKIP_UPDATE_ARG in sys.argv:
        return
    update = find_update()
    if not update:
        return
    if "--tray" in args:
        if install_update(update, real_exe):
            relaunch(real_exe, args)
        return
    ok = run_with_screen(update["version"], lambda cb: install_update(update, real_exe, cb))
    relaunch(real_exe, args if ok else [*args, SKIP_UPDATE_ARG])
