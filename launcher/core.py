import json
import os
import threading
import time
import uuid

import app_log
from app_log import swallowed as log_swallowed

from .constants import DEFAULT_SETTINGS, LauncherFolder

_JSON_LOCK = threading.RLock()


class TaskCancelled(Exception):
    pass


class CoreMixin:
    def _log_event(self, level, msg):
        app_log.event(level, msg)

    def _configure_logging(self):
        app_log.configure(self._logs_dir, debug=bool(self.get_settings().get("debug_logging")))

    def _initialize_first_launch(self, initial_settings=None):
        try:
            self._ensure_dirs()
            if not os.path.exists(self._settings_path):
                self._write_json(self._settings_path, initial_settings if initial_settings is not None else self.get_settings())
            if not os.path.exists(self._servers_path):
                self._write_json(self._servers_path, [])
            if not os.path.exists(self._recent_servers_path):
                self._write_json(self._recent_servers_path, [])
            self._log_event("INFO", f"Launcher initialized at {self._app_dir}")
        except Exception as e:
            self._log_event("ERROR", f"First launch initialization error: {e}")

    def _notify_rpc(self):
        if hasattr(self, "_rpc") and self._rpc:
            try:
                self._rpc.notify_change()
            except Exception:
                log_swallowed("Discord RPC notify failed", expected=False)

    def shutdown(self):
        if getattr(self, "_shared", None):
            try:
                self._shared.shutdown()
            except Exception:
                log_swallowed("Shared server shutdown failed", expected=False)
        if getattr(self, "_server_mgr", None):
            try:
                self._server_mgr.stop_all_hosted_servers()
            except Exception:
                log_swallowed("Hosted server shutdown failed", expected=False)
        if hasattr(self, "_rpc") and self._rpc:
            try:
                self._rpc.shutdown()
            except Exception:
                log_swallowed("Discord RPC shutdown failed", expected=False)

    def _ensure_dirs(self):
        for sub in ["", "instances", "servers", "bin", "backups", "cache", os.path.join("cache", "webview"), "logs", "versions", "libraries", "assets", "runtime"]:
            os.makedirs(os.path.join(self._app_dir, sub) if sub else self._app_dir, exist_ok=True)

    @property
    def _settings_path(self):
        return os.path.join(LauncherFolder, "config.json")

    @property
    def _instances_dir(self):
        return os.path.join(self._app_dir, "instances")

    @property
    def _temp_dir(self):
        return os.path.join(self._app_dir, "cache")

    @property
    def _logs_dir(self):
        return os.path.join(self._app_dir, "logs")

    @property
    def _bin_dir(self):
        return os.path.join(self._app_dir, "bin")

    def get_webview_cache_dir(self):
        p = os.path.join(self._app_dir, "cache", "webview")
        os.makedirs(p, exist_ok=True)
        return p

    @property
    def _backups_dir(self):
        return os.path.join(self._app_dir, "backups")

    @property
    def _backups_index_path(self):
        return os.path.join(self._backups_dir, "backups_index.json")

    @property
    def _servers_path(self):
        return os.path.join(self._app_dir, "servers.json")

    @property
    def _recent_servers_path(self):
        return os.path.join(self._app_dir, "recent_servers.json")

    def set_window(self, window):
        self._window = window

    def _safe_name(self, name):
        clean = "".join(c for c in str(name) if c not in '<>:"/\\|?*').strip().rstrip(". ")
        return clean

    def _instance_path(self, name):
        clean = self._safe_name(name)
        if not clean:
            raise ValueError("Invalid instance name")
        full = os.path.abspath(os.path.join(self._instances_dir, clean))
        base = os.path.abspath(self._instances_dir)
        if not full.startswith(base + os.sep):
            raise ValueError("Invalid instance path")
        return full

    def _safe_subpath(self, instance_dir, rel_path=""):
        rel = str(rel_path or "").lstrip("/\\")
        full = os.path.abspath(os.path.join(instance_dir, rel))
        base = os.path.abspath(instance_dir)
        if full != base and not full.startswith(base + os.sep):
            raise ValueError("Path outside instance")
        return full

    def _read_json(self, path, default=None):
        if not os.path.exists(path):
            return default if default is not None else {}
        for _ in range(10):
            try:
                with _JSON_LOCK, open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except PermissionError:
                time.sleep(0.05)
            except Exception:
                break
        return default if default is not None else {}

    def _write_json(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp_path = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
                f.flush()
                os.fsync(f.fileno())
            for attempt in range(10):
                try:
                    with _JSON_LOCK:
                        os.replace(tmp_path, path)
                    break
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(0.05)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def _create_task(self, name, cancellable=False):
        tid = uuid.uuid4().hex[:8]
        with self._lock:
            self._tasks[tid] = {
                "id": tid,
                "name": name,
                "status": "Starting...",
                "progress": 0,
                "max": 100,
                "speed": "",
                "done": False,
                "error": None,
                "finished_at": None,
                "cancellable": cancellable,
                "cancelled": False,
                "missing": [],
            }
        return tid

    def _update_task(self, tid, **kwargs):
        with self._lock:
            if tid in self._tasks:
                if self._tasks[tid]["cancelled"] and not self._tasks[tid]["done"]:
                    raise TaskCancelled("Cancelled")
                self._tasks[tid].update(kwargs)

    def cancel_task(self, tid):
        with self._lock:
            t = self._tasks.get(tid)
            if not t or t["done"] or not t["cancellable"]:
                return {"ok": False, "error": "This task can't be cancelled"}
            t.update(cancelled=True, cancellable=False, status="Cancelling...", speed="")
        return {"ok": True}

    def _finish_task(self, tid, error=None):
        tname = tid
        with self._lock:
            if tid in self._tasks:
                tname = self._tasks[tid].get("name") or tid
                if error and self._tasks[tid]["cancelled"]:
                    error = "Cancelled"
                self._tasks[tid]["done"] = True
                self._tasks[tid]["error"] = error
                self._tasks[tid]["finished_at"] = time.time()
                if not error:
                    self._tasks[tid]["status"] = "Completed"
                    self._tasks[tid]["progress"] = self._tasks[tid]["max"] or 100
        if error == "Cancelled":
            self._log_event("INFO", f"Task '{tname}' cancelled by the user")
        elif error:
            self._log_event("ERROR", f"Task '{tname}' failed: {error}")

    def _make_mll_callback(self, tid):
        def set_status(status):
            self._update_task(tid, status=str(status))

        def set_progress(prog):
            self._update_task(tid, progress=int(prog))

        def set_max(m):
            self._update_task(tid, max=max(1, int(m)))

        return {
            "setStatus": set_status,
            "setProgress": set_progress,
            "setMax": set_max,
        }

    def get_tasks(self):
        now = time.time()
        out = []
        to_del = []
        with self._lock:
            for tid, t in self._tasks.items():
                if t["done"] and t["finished_at"] and (now - t["finished_at"]) > 4:
                    to_del.append(tid)
                else:
                    out.append(dict(t))
            for tid in to_del:
                del self._tasks[tid]
        return out

    def get_live_status(self):
        return {
            "tasks": self.get_tasks(),
            "running": self.get_running_instances(),
            "running_details": self.get_running_instances_info(),
            "hosted_running": self._server_mgr.get_running_hosted_servers(),
            "hosted_running_details": self._server_mgr.get_running_hosted_servers_info(),
            "playit_running": self._server_mgr.is_playit_running(),
            "crashes": self.get_pending_crashes(),
            "pack_notices": self.pack_pop_notices(),
        }

    def dismiss_finished_tasks(self):
        with self._lock:
            to_del = [tid for tid, t in self._tasks.items() if t.get("done")]
            for tid in to_del:
                del self._tasks[tid]
        return {"ok": True}

    def _effective_max_downloads(self, default_unlimited=16):
        try:
            val = int(self.get_settings().get("max_downloads") or 0)
        except Exception:
            val = 0
        if val <= 0:
            return default_unlimited
        return max(1, val)

    def get_settings(self):
        removed = {"discord_client_id", "discord_large_image", "pre_launch", "wrapper", "post_exit"}
        data = dict(DEFAULT_SETTINGS)
        if os.path.exists(self._settings_path):
            saved = self._read_json(self._settings_path, {})
        else:
            legacy_p = os.path.join(LauncherFolder, "launcher_settings.json")
            saved = self._read_json(legacy_p, {}) if os.path.exists(legacy_p) else {}
        for k, v in saved.items():
            if k in removed:
                continue
            if k == "java_paths" and isinstance(v, dict):
                merged_java = dict(DEFAULT_SETTINGS["java_paths"])
                merged_java.update(v)
                data["java_paths"] = merged_java
            else:
                data[k] = v
        if "max_downloads" not in saved or data.get("max_downloads") is None:
            data["max_downloads"] = 0
        if "auto_memory" not in saved:
            data["auto_memory"] = True
        if data.get("auto_memory"):
            data["memory_mb"] = self._compute_recommended_ram_mb()
        return data

    def save_settings(self, patch):
        removed = {"discord_client_id", "discord_large_image", "pre_launch", "wrapper", "post_exit"}
        with _JSON_LOCK:
            current = self.get_settings()
            if isinstance(patch, dict):
                for k, v in patch.items():
                    if k in removed:
                        continue
                    if k == "java_paths" and isinstance(v, dict):
                        merged = dict(current.get("java_paths", {}))
                        merged.update(v)
                        current["java_paths"] = merged
                    else:
                        current[k] = v
            for rk in removed:
                current.pop(rk, None)
            self._write_json(self._settings_path, current)
        if current.get("app_dir") and os.path.isdir(current["app_dir"]):
            self._app_dir = current["app_dir"]
            self._ensure_dirs()
        self._configure_logging()
        self._notify_rpc()
        return current

    def set_discord_menu(self, label):
        self._rpc.set_menu(label)
        return {"ok": True}

    def get_discord_rpc_status(self):
        return self._rpc.get_status()

    def reconnect_discord_rpc(self):
        self._rpc.force_reconnect()
        return self._rpc.get_status()
