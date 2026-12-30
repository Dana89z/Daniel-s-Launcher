import base64
import glob
import hashlib
from io import BytesIO
import json
import os
import platform
import shutil
import subprocess
import time
import zipfile

from PIL import Image #type: ignore
import psutil
import requests

import app_log
from app_log import swallowed as log_swallowed
from updater import CURRENT_VERSION, get_real_executable_path, is_compiled_binary, release_channel

from .constants import _SRV_AUTH_HASHES, _SRV_AUTH_SALT
from .shared_servers import _port_free

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "DanielsLauncher"


class SystemMixin:
    def _compute_recommended_ram_mb(self, total_bytes=None):
        tb = total_bytes if total_bytes is not None else psutil.virtual_memory().total
        total_mb = int(tb / (1024 * 1024))
        total_gb = total_mb / 1024.0
        if total_gb <= 4.5:
            return 2048
        if total_gb <= 8.5:
            return 4096
        raw = int(round((total_mb * 0.375) / 512.0)) * 512
        return max(4096, min(12288, raw))

    def is_server_creation_allowed(self):
        if self._srv_allowed is not None:
            return self._srv_allowed
        candidates = set()
        uname = (os.environ.get("USERNAME") or "").strip().lower()
        dom = (os.environ.get("USERDOMAIN") or "").strip().lower()
        comp = (os.environ.get("COMPUTERNAME") or platform.node() or "").strip().lower()
        if dom and uname:
            candidates.add(f"{dom}\\{uname}")
        if comp and uname:
            candidates.add(f"{comp}\\{uname}")
        allowed = any(
            hashlib.sha256((_SRV_AUTH_SALT + c).encode("utf-8")).hexdigest() in _SRV_AUTH_HASHES
            for c in candidates
        )
        if not allowed:
            try:
                res = subprocess.run(
                    ["whoami"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    creationflags=self._create_no_window,
                )
                if res.returncode == 0 and res.stdout:
                    w_out = res.stdout.strip().lower()
                    if w_out:
                        allowed = hashlib.sha256((_SRV_AUTH_SALT + w_out).encode("utf-8")).hexdigest() in _SRV_AUTH_HASHES
            except Exception:
                log_swallowed("whoami lookup failed", expected=True)
        self._srv_allowed = allowed
        return allowed

    def get_quick_system_info(self):
        total_ram = psutil.virtual_memory().total
        ram_mb = int(total_ram / (1024 * 1024))
        return {
            "ram_total_mb": ram_mb,
            "ram_total_gb": round(total_ram / (1024 ** 3), 1),
            "recommended_ram_mb": self._compute_recommended_ram_mb(total_ram),
            "os_name": f"Windows {platform.version()}",
            "launcher_version": CURRENT_VERSION,
            "release_channel": release_channel(CURRENT_VERSION),
            "app_dir": self._app_dir,
            "storage": self._cache.get("storage_info"),
            "can_create_server": self.is_server_creation_allowed(),
        }

    def get_storage_info(self, force=False):
        now = time.time()
        cached = self._cache.get("storage_info")
        cached_ts = self._cache.get("storage_info_ts", 0)
        if not force and cached is not None and (now - cached_ts) < 60:
            return cached
        inst_bytes = self._dir_size(self._instances_dir)
        shared_bytes = (
            self._dir_size(os.path.join(self._app_dir, "versions"))
            + self._dir_size(os.path.join(self._app_dir, "libraries"))
            + self._dir_size(os.path.join(self._app_dir, "assets"))
            + self._dir_size(os.path.join(self._app_dir, "runtime"))
        )
        temp_bytes = self._dir_size(self._temp_dir)
        data = {
            "instances_bytes": inst_bytes,
            "shared_bytes": shared_bytes,
            "temp_bytes": temp_bytes,
            "total_bytes": inst_bytes + shared_bytes + temp_bytes,
        }
        self._cache["storage_info"] = data
        self._cache["storage_info_ts"] = now
        return data

    def run_diagnostics(self):
        checks = []

        def add(level, title, detail):
            checks.append({"level": level, "title": title, "detail": detail})

        vm = psutil.virtual_memory()
        free_gb, total_gb = vm.available / 1073741824, vm.total / 1073741824
        add("ok" if free_gb >= 4 else "warn" if free_gb >= 2 else "bad", "Memory",
            f"{free_gb:.1f} GB free of {total_gb:.1f} GB." + ("" if free_gb >= 4 else " Close Chrome, Discord or other heavy programs before playing."))
        disk = shutil.disk_usage(self._app_dir)
        dfree = disk.free / 1073741824
        add("ok" if dfree >= 10 else "warn" if dfree >= 3 else "bad", "Disk space",
            f"{dfree:.1f} GB free on the launcher's drive." + ("" if dfree >= 10 else " Free some space: modpacks and worlds need room."))
        javas = glob.glob(os.path.join(self._app_dir, "runtime", "**", "bin", "java.exe"), recursive=True)
        add("ok" if javas else "warn", "Java",
            f"{len(javas)} Java runtime(s) installed." if javas else "No Java installed yet. It downloads automatically the first time you play.")
        for label, url in (("Internet (Modrinth)", "https://api.modrinth.com/v2"), ("Internet (Discord)", "https://discord.com/api/v10/gateway")):
            try:
                r = requests.get(url, timeout=6)
                add("ok" if r.status_code < 500 else "warn", label, "Reachable." if r.status_code < 500 else f"Answered with error {r.status_code}.")
            except Exception as e:
                add("bad", label, f"Not reachable: {type(e).__name__}. Check your connection or antivirus.")
        if _port_free(25565):
            add("ok", "Port 25565", "Free: you can host a server.")
        else:
            who = "another program"
            try:
                for c in psutil.net_connections(kind="tcp"):
                    if c.laddr and c.laddr.port == 25565 and c.status == psutil.CONN_LISTEN and c.pid:
                        who = psutil.Process(c.pid).name()
                        break
            except Exception:
                log_swallowed("Could not identify the program using port 25565", expected=True)
            add("warn", "Port 25565", f"In use by {who}. Only one server can use it at a time.")
        try:
            stage = self._server_mgr.get_playit_status(False).get("stage")
            add("ok" if stage in ("ready", "stopped") else "warn", "playit",
                "Set up: friends can join from anywhere." if stage in ("ready", "stopped") else "Not set up: friends can only join from your home network.")
        except Exception:
            log_swallowed("Diagnostics could not read playit status", expected=True)
        return checks

    def get_autostart(self):
        import winreg

        enabled = False
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                enabled = bool(winreg.QueryValueEx(k, RUN_NAME)[0])
        except OSError:
            enabled = False
        return {"supported": is_compiled_binary(), "enabled": enabled}

    def set_autostart(self, enabled):
        import winreg

        if not is_compiled_binary():
            return {"ok": False, "error": "Only works in the launcher .exe"}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{get_real_executable_path()}" --tray')
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return {"ok": True, **self.get_autostart()}

    def get_system_info(self):
        info = self.get_quick_system_info()
        info["storage"] = self.get_storage_info()
        return info

    def read_image_b64(self, path):
        if not path or not os.path.isfile(path):
            return None
        try:
            img = Image.open(path).convert("RGBA")
            img.thumbnail((128, 128), Image.Resampling.LANCZOS)
            buf = BytesIO()
            img.save(buf, format="PNG")
            return f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
        except Exception:
            log_swallowed(f"Could not read image {path}", expected=True)
            return None

    def clear_cache(self):
        if os.path.exists(self._temp_dir):
            for item in os.listdir(self._temp_dir):
                p = os.path.join(self._temp_dir, item)
                if item == "shared_session.json" or (item.startswith(".") and os.path.isdir(p)):
                    continue
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    try:
                        os.remove(p)
                    except Exception:
                        log_swallowed(f"clear_cache could not remove {p}", expected=True)
        self._cache.clear()
        return {"ok": True}

    def export_debug_info(self):
        os.makedirs(self._backups_dir, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        zip_path = os.path.join(self._backups_dir, f"debug_info_{ts}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            if os.path.exists(self._settings_path):
                z.write(self._settings_path, "config.json")
            sys_info = self.get_system_info()
            insts = self.list_instances()
            z.writestr("summary.json", json.dumps({"system": sys_info, "instances": insts}, indent=2))
            launcher_log = app_log.current_log_path()
            if launcher_log:
                for suffix in ("", ".1"):
                    lp = launcher_log + suffix
                    if os.path.isfile(lp):
                        z.write(lp, f"logs/launcher.log{suffix}")
            for inst in insts:
                log_file = os.path.join(self._instances_dir, inst["name"], "logs", "latest.log")
                if os.path.isfile(log_file):
                    z.write(log_file, f"logs/{inst['name']}_latest.log")
        os.startfile(self._backups_dir)
        return {"ok": True, "path": zip_path}
