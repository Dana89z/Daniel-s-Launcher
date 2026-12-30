import hashlib
import json
import os
import subprocess
import sys
import zlib

from PIL import Image, ImageDraw #type: ignore

from release_signing import DEFAULT_KEY_PATH, load_or_create_private_key, public_key_hex, sign_manifest, verify_manifest
from updater import ALLOWED_DOWNLOAD_PREFIX, CURRENT_VERSION, RELEASE_ASSET_NAME, UPDATE_PUBLIC_KEY_HEX

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(ROOT_DIR, "ui")
DIST_DIR = os.path.join(ROOT_DIR, "dist")
ICO_PATH = os.path.join(ROOT_DIR, "app.ico")
UI_BUNDLE_PATH = os.path.join(ROOT_DIR, "ui_bundle.py")


def generate_app_ico(out_path):
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([12, 12, 244, 244], radius=54, fill=(18, 22, 29, 255), outline=(27, 217, 106, 235), width=6)

    cx, cy = 128, 128
    top = (cx, 44)
    ur = (200, 86)
    lr = (200, 170)
    bot = (cx, 212)
    ll = (56, 170)
    ul = (56, 86)
    center = (cx, cy)

    draw.polygon([top, ur, center, ul], fill=(45, 235, 130, 255))
    draw.polygon([ul, center, bot, ll], fill=(22, 175, 86, 255))
    draw.polygon([ur, lr, bot, center], fill=(14, 130, 64, 255))

    edge = (190, 255, 220, 255)
    for p1, p2 in [(top, ur), (ur, lr), (lr, bot), (bot, ll), (ll, ul), (ul, top), (top, center), (ur, center), (ul, center), (center, bot)]:
        draw.line([p1, p2], fill=edge, width=5)

    draw.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(255, 255, 255, 255))

    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    img.save(out_path, format="ICO", sizes=sizes)


def generate_ui_bundle(ui_dir, out_py):
    assets = [
        ("index.html", "text/html; charset=utf-8"),
        ("styles.css", "text/css; charset=utf-8"),
        ("server_ui.js", "application/javascript; charset=utf-8"),
        ("shared_ui.js", "application/javascript; charset=utf-8"),
        ("app.js", "application/javascript; charset=utf-8"),
    ]
    key = os.urandom(32)
    klen = len(key)
    entries_lines = []
    for fname, ctype in assets:
        fp = os.path.join(ui_dir, fname)
        with open(fp, "rb") as f:
            raw = f.read()
        comp = zlib.compress(raw, level=9)
        xored = bytes(b ^ key[i % klen] for i, b in enumerate(comp))
        entries_lines.append(f"    {fname!r}: ({ctype!r}, {xored!r}),")

    src = "\n".join([
        "import zlib",
        "",
        f"_KEY = {key!r}",
        "_ASSETS = {",
        *entries_lines,
        "}",
        "",
        "def get_asset(name):",
        "    key_name = str(name or 'index.html').lstrip('/')",
        "    if not key_name:",
        "        key_name = 'index.html'",
        "    entry = _ASSETS.get(key_name)",
        "    if not entry:",
        "        return None",
        "    ctype, payload = entry",
        "    k = _KEY",
        "    kl = len(k)",
        "    dec = bytes(b ^ k[i % kl] for i, b in enumerate(payload))",
        "    return zlib.decompress(dec), ctype",
        "",
    ])
    with open(out_py, "w", encoding="utf-8") as f:
        f.write(src)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def load_release_key():
    key_path = os.environ.get("DL_SIGNING_KEY") or DEFAULT_KEY_PATH
    key = load_or_create_private_key(key_path, create=False)
    if public_key_hex(key) != UPDATE_PUBLIC_KEY_HEX:
        raise RuntimeError("Signing key does not match UPDATE_PUBLIC_KEY_HEX in updater.py")
    return key


def write_signed_manifest(exe_path, key):
    manifest = {
        "version": CURRENT_VERSION,
        "url": f"{ALLOWED_DOWNLOAD_PREFIX}v{CURRENT_VERSION}/{RELEASE_ASSET_NAME}",
        "sha256": sha256_file(exe_path),
        "size": os.path.getsize(exe_path),
    }
    signed = sign_manifest(manifest, key)
    if not verify_manifest(signed, UPDATE_PUBLIC_KEY_HEX):
        raise RuntimeError("Manifest signature self-check failed")
    out_path = os.path.join(DIST_DIR, "version.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(signed, f, indent=4)
    return out_path, signed


def windows_file_version():
    parts = [p for p in CURRENT_VERSION.split("-", 1)[0].split(".") if p.isdigit()]
    parts = (parts + ["0", "0", "0", "0"])[:4]
    return ".".join(parts)


def build():
    key = load_release_key()
    os.makedirs(DIST_DIR, exist_ok=True)
    generate_app_ico(ICO_PATH)
    generate_ui_bundle(UI_DIR, UI_BUNDLE_PATH)

    include_modules = [
        "updater",
        "release_signing",
        "app_log",
        "backend",
        "server_manager",
        "nbt_servers",
        "discord_rpc",
        "ui_bundle",
        "clr",
        "webview.platforms.edgechromium",
        "webview.platforms.winforms",
        "webview.platforms.win32",
    ]
    include_packages = [
        "launcher",
        "clr_loader",
        "pythonnet",
        "bottle",
        "proxy_tools",
        "cffi",
        "pycparser",
        "psutil",
        "PIL",
        "pystray",
        "requests",
        "urllib3",
        "certifi",
        "charset_normalizer",
        "idna",
        "gdown",
        "bs4",
        "soupsieve",
        "tqdm",
        "filelock",
        "socks",
        "minecraft_launcher_lib",
        "cryptography",
    ]
    include_pkg_data = [
        "clr_loader",
        "pythonnet",
        "minecraft_launcher_lib",
    ]

    cmd = [
        sys.executable,
        "-m",
        "nuitka",
        "--onefile",
        "--windows-console-mode=disable",
        "--assume-yes-for-downloads",
        "--remove-output",
        "--lto=auto",
        "--python-flag=no_asserts",
        "--python-flag=no_docstrings",
        "--nofollow-import-to=cffi.setuptools_ext",
        "--nofollow-import-to=setuptools",
        f"--output-dir={DIST_DIR}",
        "--output-filename=DanielsLauncher.exe",
        f"--windows-icon-from-ico={ICO_PATH}",
        f"--include-data-files={ICO_PATH}=app.ico",
        "--company-name=DanielsLauncher",
        "--product-name=Daniels Launcher",
        f"--file-version={windows_file_version()}",
        f"--product-version={windows_file_version()}",
        "--file-description=Daniels Launcher",
    ]
    for m in include_modules:
        cmd.append(f"--include-module={m}")
    for p in include_packages:
        cmd.append(f"--include-package={p}")
    for d in include_pkg_data:
        cmd.append(f"--include-package-data={d}")
    cmd.append(os.path.join(ROOT_DIR, "app.py"))

    try:
        res = subprocess.run(cmd, cwd=ROOT_DIR)
        if res.returncode != 0:
            raise RuntimeError(f"Nuitka failed with exit code {res.returncode}")
    finally:
        if os.path.exists(UI_BUNDLE_PATH):
            try:
                os.remove(UI_BUNDLE_PATH)
            except Exception:
                pass

    exe_path = os.path.join(DIST_DIR, "DanielsLauncher.exe")
    if not os.path.isfile(exe_path):
        raise FileNotFoundError(f"Expected output binary missing: {exe_path}")
    size_mb = os.path.getsize(exe_path) / (1024 * 1024)
    manifest_path, signed = write_signed_manifest(exe_path, key)
    sys.stdout.write(f"BUILD SUCCESS: {exe_path} ({size_mb:.2f} MB) SHA256={signed['sha256']}\n")
    sys.stdout.write(f"Signed manifest: {manifest_path}\n")
    sys.stdout.write(f"Upload both files to the GitHub release tagged v{CURRENT_VERSION}\n")


if __name__ == "__main__":
    build()
