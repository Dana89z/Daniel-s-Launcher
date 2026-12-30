from collections import deque
import hashlib
import os
import re
import shlex
import subprocess
import threading
import time
import uuid

import minecraft_launcher_lib as mll #type: ignore

from app_log import swallowed as log_swallowed
from updater import CURRENT_VERSION

from .constants import RUNTIME_MAP


class LaunchMixin:
    def _offline_uuid(self, username):
        raw = bytearray(hashlib.md5(f"OfflinePlayer:{username or 'Player'}".encode("utf-8")).digest())
        raw[6] = (raw[6] & 0x0F) | 0x30
        raw[8] = (raw[8] & 0x3F) | 0x80
        return uuid.UUID(bytes=bytes(raw)).hex

    def _update_options_fullscreen(self, instance_dir, fullscreen_val):
        opts_path = os.path.join(instance_dir, "options.txt")
        lines = []
        if os.path.exists(opts_path):
            try:
                with open(opts_path, "r", encoding="utf-8", errors="surrogateescape") as f:
                    lines = f.read().split("\n")
            except OSError:
                log_swallowed(f"Could not read {opts_path}", expected=False)
                return
            if lines and not lines[-1]:
                lines.pop()
        val_str = "true" if fullscreen_val else "false"
        replaced = False
        new_lines = []
        for line in lines:
            if line.startswith("fullscreen:"):
                new_lines.append(f"fullscreen:{val_str}")
                replaced = True
            else:
                new_lines.append(line)
        if not replaced:
            new_lines.append(f"fullscreen:{val_str}")
        with open(opts_path, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write("\n".join(new_lines) + "\n")

    def _substitute_vars(self, cmd, inst_name, inst_dir):
        return (
            cmd.replace("$INST_NAME", inst_name)
            .replace("$INST_ID", inst_name)
            .replace("$INST_DIR", inst_dir)
            .replace("$INST_MC_DIR", inst_dir)
        )

    def launch_instance(self, name, username=None, server_address=None, server_name=None):
        if name in self.get_running_instances():
            return {"ok": False, "error": "Already running"}
        inst_dir = self._instance_path(name)
        cfg_path = os.path.join(inst_dir, "config.json")
        datos = self._read_json(cfg_path, {})
        version_id = datos.get("version_id", "")
        if not version_id:
            return {"ok": False, "error": "Missing version_id in config.json"}

        global_cfg = self.get_settings()
        user_name = (username or global_cfg.get("username") or "Player").strip()
        mc_ver, _ = self._infer_loader_and_mc(version_id, datos)
        overrides = datos.get("overrides", {})

        if overrides.get("java"):
            memory_mb = int(datos.get("memory_mb") or global_cfg.get("memory_mb") or 4096)
            java_args_str = datos.get("java_args", "")
            env_vars_str = datos.get("env_vars", "")
            java_path = datos.get("java_path", "")
        else:
            memory_mb = int(global_cfg.get("memory_mb") or 4096)
            java_args_str = global_cfg.get("java_args", "")
            env_vars_str = global_cfg.get("env_vars", "")
            java_path = ""

        if not java_path or not os.path.isfile(java_path):
            mj = self._match_java_major(mc_ver)
            jp = global_cfg.get("java_paths", {})
            cand = jp.get(mj, "")
            if cand and os.path.isfile(cand):
                java_path = cand
            else:
                try:
                    rt_exe = mll.runtime.get_executable_path(RUNTIME_MAP[mj], self._app_dir)
                    if rt_exe and os.path.isfile(rt_exe):
                        java_path = rt_exe
                except Exception:
                    java_path = ""

        if overrides.get("window"):
            fullscreen = bool(datos.get("fullscreen", False))
            win_w = int(datos.get("window_width") or 854)
            win_h = int(datos.get("window_height") or 480)
        else:
            fullscreen = bool(global_cfg.get("fullscreen", False))
            win_w = int(global_cfg.get("window_width") or 854)
            win_h = int(global_cfg.get("window_height") or 480)

        jvm_args = [f"-Xmx{memory_mb}M"] + self._log4shell_args(mc_ver)
        if java_args_str.strip():
            try:
                jvm_args.extend(shlex.split(java_args_str))
            except Exception:
                jvm_args.extend(java_args_str.split())

        options = {
            "username": user_name,
            "uuid": self._offline_uuid(user_name),
            "token": "0",
            "gameDirectory": inst_dir,
            "jvmArguments": jvm_args,
            "launcherName": "Daniel's Launcher",
            "launcherVersion": CURRENT_VERSION,
        }

        srv_addr = str(server_address or "").strip()
        if srv_addr:
            major, minor, _ = self._parse_mc_tuple(mc_ver)
            if major > 1 or (major == 1 and minor >= 20):
                options["quickPlayMultiplayer"] = srv_addr
            else:
                if ":" in srv_addr:
                    h, p = srv_addr.rsplit(":", 1)
                    if p.isdigit():
                        options["server"] = h
                        options["port"] = p
                    else:
                        options["server"] = srv_addr
                else:
                    options["server"] = srv_addr
            found_name, found_icon = self._lookup_server_meta(inst_dir, srv_addr)
            self._record_recent_server(name, srv_addr, str(server_name or found_name or ""), found_icon)

        if java_path and os.path.isfile(java_path):
            options["executablePath"] = java_path

        if fullscreen or overrides.get("window"):
            self._update_options_fullscreen(inst_dir, fullscreen)

        if not fullscreen and win_w > 0 and win_h > 0:
            options["customResolution"] = True
            options["resolutionWidth"] = str(win_w)
            options["resolutionHeight"] = str(win_h)

        env = os.environ.copy()
        if env_vars_str.strip():
            for line in env_vars_str.splitlines():
                for part in line.split():
                    if "=" in part:
                        k, v = part.split("=", 1)
                        env[k.strip()] = v.strip()

        with self._lock:
            if name in self._launching or name in self._running_procs:
                return {"ok": False, "error": "Already starting"}
            self._launching.add(name)
            self._logs[name] = deque(maxlen=600)
            self._manually_stopped.discard(name)

        def append_log(msg):
            with self._lock:
                if name in self._logs:
                    self._logs[name].append(msg)

        def runner():
            start_ts = time.time()
            try:
                if not options.get("executablePath") or not os.path.isfile(str(options.get("executablePath"))):
                    append_log(f"[Launcher] Resolving Java runtime for Minecraft {mc_ver}...")
                    resolved_java = self._ensure_java_for_mc(mc_ver, prefer_console=False)
                    if resolved_java and os.path.isfile(resolved_java):
                        options["executablePath"] = resolved_java

                launch_cmd = mll.command.get_minecraft_command(version=version_id, minecraft_directory=self._app_dir, options=options)
                launch_cmd = [
                    "0" if arg in ("${clientid}", "${auth_xuid}") else arg
                    for arg in launch_cmd
                ]

                append_log(f"[Launcher] Starting {name} ({version_id}) as {user_name}...")
                start_ts = time.time()
                proc = subprocess.Popen(
                    launch_cmd,
                    cwd=inst_dir,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                with self._lock:
                    self._running_procs[name] = proc
                    self._running_started[name] = start_ts
                    self._launching.discard(name)
                self._notify_rpc()

                detected_crash_path = ""
                saw_crash_marker = False
                if proc.stdout:
                    for line in proc.stdout:
                        clean_line = line.rstrip("\r\n")
                        append_log(clean_line)
                        m_cr = re.search(r"Crash report saved to:\s*(?:#@!@#\s*)?(.+)$", clean_line)
                        if m_cr:
                            detected_crash_path = m_cr.group(1).strip().strip('"')
                            saw_crash_marker = True
                        m_jvm = re.search(r"An error report file with more information is saved as:\s*(.+)$", clean_line)
                        if m_jvm:
                            if not detected_crash_path:
                                detected_crash_path = m_jvm.group(1).strip().strip('"')
                            saw_crash_marker = True
                        if "A fatal error has been detected by the Java Runtime Environment" in clean_line:
                            saw_crash_marker = True
                        m_conn = re.search(r"Connecting to ([^,\s/]+)(?:/[^\s,]+)?,\s*(\d+)", clean_line)
                        if m_conn:
                            try:
                                host, port = m_conn.group(1), m_conn.group(2)
                                addr = host if port == "25565" else f"{host}:{port}"
                                f_name, f_icon = self._lookup_server_meta(inst_dir, addr)
                                self._record_recent_server(name, addr, f_name, f_icon)
                            except Exception:
                                log_swallowed("Could not record server from game log", expected=True)

                proc.wait()
                elapsed = int(time.time() - start_ts)
                with self._lock:
                    self._running_procs.pop(name, None)
                    self._running_started.pop(name, None)
                    was_manual = name in self._manually_stopped
                    self._manually_stopped.discard(name)
                self._notify_rpc()

                latest = self._read_json(cfg_path, {})
                if latest:
                    latest["play_time_sec"] = int(latest.get("play_time_sec", 0)) + elapsed
                    latest["last_played"] = int(time.time())
                    self._write_json(cfg_path, latest)
                append_log(f"[Launcher] Process exited with code {proc.returncode}")
                self._pack_after_exit(name)

                new_crash_file = self._find_recent_crash_file(os.path.join(inst_dir, "crash-reports"), start_ts)
                if not detected_crash_path and new_crash_file:
                    detected_crash_path = new_crash_file
                if not was_manual and (proc.returncode != 0 or saw_crash_marker or bool(new_crash_file)):
                    self._record_crash(name, version_id, inst_dir, start_ts, proc.returncode, detected_path=detected_crash_path)
                try:
                    self._auto_backup_worlds(name, start_ts)
                except Exception:
                    log_swallowed(f"Automatic world backup failed for {name}", expected=False)
            except Exception as e:
                with self._lock:
                    self._launching.discard(name)
                    self._running_procs.pop(name, None)
                    self._running_started.pop(name, None)
                    was_manual = name in self._manually_stopped
                    self._manually_stopped.discard(name)
                    if name in self._logs:
                        self._logs[name].append(f"[Error] {e}")
                self._notify_rpc()
                if not was_manual:
                    self._record_crash(name, version_id, inst_dir, start_ts, -1, error_msg=str(e))

        threading.Thread(target=runner, daemon=True).start()
        return {"ok": True}

    def stop_instance(self, name):
        with self._lock:
            proc = self._running_procs.get(name)
            if proc and proc.poll() is None:
                self._manually_stopped.add(name)
        if proc and proc.poll() is None:
            proc.terminate()
            return {"ok": True}
        return {"ok": False, "error": "Not running"}

    def get_running_instances(self):
        alive = []
        dead = []
        with self._lock:
            for name, proc in self._running_procs.items():
                if proc.poll() is None:
                    alive.append(name)
                else:
                    dead.append(name)
            for name in dead:
                self._running_procs.pop(name, None)
                self._running_started.pop(name, None)
        return alive

    def get_running_instances_info(self):
        snapshot = []
        dead = []
        now = time.time()
        with self._lock:
            for name, proc in self._running_procs.items():
                if proc.poll() is None:
                    started_at = float(self._running_started.get(name) or now)
                    self._running_started.setdefault(name, started_at)
                    snapshot.append((name, started_at))
                else:
                    dead.append(name)
            for name in dead:
                self._running_procs.pop(name, None)
                self._running_started.pop(name, None)

        out = []
        for name, started_at in snapshot:
            mc_v = ""
            ldr = "vanilla"
            try:
                cfg = self._read_json(os.path.join(self._instance_path(name), "config.json"), {})
                mc_v, ldr = self._infer_loader_and_mc(cfg.get("version_id", ""), cfg)
            except Exception:
                log_swallowed(f"Could not read config for running instance {name}", expected=True)
            out.append({
                "name": name,
                "mc_version": mc_v,
                "loader": ldr,
                "started_at": int(started_at),
                "elapsed_sec": max(0, int(now - started_at)),
            })
        return out

    def get_instance_logs(self, name):
        with self._lock:
            buf = list(self._logs.get(name, []))
        if buf:
            return {"lines": buf, "live": name in self.get_running_instances()}
        inst_dir = self._instance_path(name)
        log_file = os.path.join(inst_dir, "logs", "latest.log")
        if os.path.isfile(log_file):
            try:
                with open(log_file, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.read().splitlines()[-500:]
                return {"lines": lines, "live": False}
            except Exception:
                log_swallowed(f"Could not read log file {log_file}", expected=False)
        return {"lines": [], "live": False}
