import hashlib
import os
import subprocess
import sys
import time

import psutil
import requests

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
    stable = release_channel(ver_str) == "stable"
    pre_num = 0
    if not stable:
        tag = str(ver_str).split("-", 1)[1]
        digits = "".join(ch if ch.isdigit() else " " for ch in tag).split()
        pre_num = int(digits[-1]) if digits else 0
    return tuple(core) + (1 if stable else 0, pre_num)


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


def check_and_apply_update(manifest_url=UPDATE_MANIFEST_URL, force_compiled=None):
    compiled = is_compiled_binary() if force_compiled is None else bool(force_compiled)
    real_exe = get_real_executable_path()
    exe_dir = os.path.dirname(real_exe)

    try:
        if compiled and os.path.isdir(exe_dir):
            cleanup_old_executable(exe_dir)
    except Exception:
        pass

    try:
        sep = "&" if "?" in manifest_url else "?"
        bust_url = f"{manifest_url}{sep}t={int(time.time() * 1000)}"
        headers = {
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
            "User-Agent": USER_AGENT,
        }
        resp = requests.get(bust_url, headers=headers, timeout=5)
        if resp.status_code != 200:
            return False
        payload = resp.json()
        if not isinstance(payload, dict):
            return False
        if not verify_manifest(payload, UPDATE_PUBLIC_KEY_HEX):
            return False
        remote_ver = str(payload.get("version") or "").strip()
        download_url = str(payload.get("url") or "").strip()
        expected_sha = str(payload.get("sha256") or "").strip().lower()
        try:
            expected_size = int(payload.get("size") or 0)
        except (TypeError, ValueError):
            return False
        if not remote_ver or not download_url or len(expected_sha) != 64:
            return False
        if not download_url.startswith(ALLOWED_DOWNLOAD_PREFIX):
            return False
        if not (MIN_BINARY_SIZE_BYTES < expected_size <= MAX_BINARY_SIZE_BYTES):
            return False
        if not is_newer_version(remote_ver, CURRENT_VERSION):
            return False
        if not compiled:
            return False

        new_exe = os.path.join(exe_dir, "Launcher_new.exe")
        old_exe = os.path.join(exe_dir, "Launcher.old")

        if os.path.exists(new_exe):
            try:
                os.remove(new_exe)
            except OSError:
                pass

        dl = requests.get(download_url, headers=headers, stream=True, timeout=(10, 120), allow_redirects=True)
        if dl.status_code != 200:
            return False

        written = 0
        digest = hashlib.sha256()
        with open(new_exe, "wb") as f:
            for chunk in dl.iter_content(chunk_size=65536):
                if chunk:
                    written += len(chunk)
                    if written > expected_size:
                        break
                    digest.update(chunk)
                    f.write(chunk)

        with open(new_exe, "rb") as f:
            magic = f.read(2)
        if written != expected_size or digest.hexdigest() != expected_sha or magic != b"MZ":
            try:
                os.remove(new_exe)
            except OSError:
                pass
            return False

        if os.path.exists(old_exe):
            try:
                os.remove(old_exe)
            except OSError:
                pass

        os.replace(real_exe, old_exe)
        try:
            os.replace(new_exe, real_exe)
        except Exception:
            try:
                if os.path.exists(old_exe) and not os.path.exists(real_exe):
                    os.replace(old_exe, real_exe)
            except Exception:
                pass
            return False

        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("NUITKA_ONEFILE")}
        subprocess.Popen([real_exe], cwd=exe_dir, env=clean_env, close_fds=True)
        sys.exit(0)
    except SystemExit:
        raise
    except Exception:
        return False
