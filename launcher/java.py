import os
import re
import shutil
import threading

import minecraft_launcher_lib as mll #type: ignore

from app_log import swallowed as log_swallowed

from .constants import RUNTIME_MAP


class JavaMixin:
    def _match_java_major(self, mc_ver):
        mv = str(mc_ver or "").strip()
        if mv:
            vjson_path = os.path.join(self._app_dir, "versions", mv, f"{mv}.json")
            if os.path.isfile(vjson_path):
                vdata = self._read_json(vjson_path, {})
                jver = vdata.get("javaVersion") or {}
                if isinstance(jver, dict) and jver.get("majorVersion"):
                    maj_v = int(jver["majorVersion"])
                    if maj_v <= 8:
                        return "8"
                    if maj_v <= 17:
                        return "17"
                    if maj_v <= 21:
                        return "21"
                    return "25"
        low = mv.lower()
        if low.startswith(("b1.", "a1.", "c0.", "rd-", "inf-")) or "classic" in low:
            return "8"
        m_snap = re.match(r"^(\d{2})w(\d{2})[a-z]", low)
        if m_snap:
            yy = int(m_snap.group(1))
            if yy >= 26:
                return "25"
            if yy >= 24:
                return "21"
            if yy >= 21:
                return "17"
            return "8"
        parts = []
        for p in mv.split("."):
            digits = "".join(c for c in p if c.isdigit())
            if digits:
                parts.append(int(digits))
            else:
                break
        if not parts:
            return "21"
        major = parts[0]
        minor = parts[1] if len(parts) > 1 else 0
        patch = parts[2] if len(parts) > 2 else 0
        if major >= 26:
            return "25"
        if major == 1:
            if minor <= 16:
                return "8"
            if minor < 20 or (minor == 20 and patch <= 4):
                return "17"
            return "21"
        return "21"

    def detect_javas(self, force=False):
        if not force and "java_info" in self._cache:
            return self._cache["java_info"]

        detected = []
        seen = set()
        try:
            for info in mll.java_utils.find_system_java_versions_information():
                p = info.get("path", "")
                if p and p not in seen:
                    seen.add(p)
                    ver = str(info.get("version", ""))
                    major = ver.split(".")[0]
                    if major == "1" and "." in ver:
                        major = ver.split(".")[1]
                    detected.append({"path": p, "version": ver, "major": major, "name": info.get("name", "Java")})
        except Exception:
            log_swallowed("System Java detection failed", expected=True)

        for major_key, rt_name in RUNTIME_MAP.items():
            try:
                exe = mll.runtime.get_executable_path(rt_name, self._app_dir)
                if exe and os.path.isfile(exe) and exe not in seen:
                    seen.add(exe)
                    detected.append({"path": exe, "version": f"{major_key} (Runtime)", "major": major_key, "name": rt_name})
            except Exception:
                log_swallowed(f"Runtime lookup failed for {rt_name}", expected=True)

        settings = self.get_settings()
        orig_paths = dict(settings.get("java_paths", {}))
        java_paths = dict(orig_paths)
        for item in detected:
            mj = item["major"]
            if mj in java_paths and (not java_paths[mj] or not os.path.isfile(java_paths[mj])):
                java_paths[mj] = item["path"]
        if java_paths != orig_paths:
            self.save_settings({"java_paths": java_paths})

        valid_map = {k: bool(v and os.path.isfile(v)) for k, v in java_paths.items()}
        res = {"detected": detected, "java_paths": java_paths, "valid": valid_map}
        self._cache["java_info"] = res
        return res

    def install_java_runtime(self, major_ver):
        major_str = str(major_ver)
        rt_name = RUNTIME_MAP.get(major_str)
        if not rt_name:
            return {"ok": False, "error": "Unsupported Java version"}
        tid = self._create_task(f"Java {major_str}")

        def worker():
            try:
                mll.runtime.install_jvm_runtime(rt_name, self._app_dir, callback=self._make_mll_callback(tid))
                exe = mll.runtime.get_executable_path(rt_name, self._app_dir)
                if exe:
                    settings = self.get_settings()
                    jp = dict(settings.get("java_paths", {}))
                    jp[major_str] = exe
                    self.save_settings({"java_paths": jp})
                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def _to_console_java(self, exe_path):
        if not exe_path:
            return ""
        if os.path.basename(exe_path).lower() == "javaw.exe":
            console_exe = os.path.join(os.path.dirname(exe_path), "java.exe")
            if os.path.isfile(console_exe):
                return console_exe
        return exe_path

    def _ensure_java_for_mc(self, mc_ver, tid=None, prefer_console=True):
        mj = self._match_java_major(mc_ver)
        rt_name = RUNTIME_MAP.get(mj, "java-runtime-delta")
        settings = self.get_settings()
        jp = dict(settings.get("java_paths") or {})
        saved = str(jp.get(mj) or "").strip()
        if saved and os.path.isfile(saved):
            return self._to_console_java(saved) if prefer_console else saved

        try:
            exe = mll.runtime.get_executable_path(rt_name, self._app_dir)
            if exe and os.path.isfile(exe):
                return self._to_console_java(exe) if prefer_console else exe
        except Exception:
            log_swallowed(f"Runtime lookup failed for {rt_name}", expected=True)

        try:
            for info in mll.java_utils.find_system_java_versions_information():
                p = str(info.get("path") or "").strip()
                ver = str(info.get("version") or "")
                found_mj = ver.split(".")[0]
                if found_mj == "1" and "." in ver:
                    found_mj = ver.split(".")[1]
                if found_mj == mj and p and os.path.isfile(p):
                    return self._to_console_java(p) if prefer_console else p
        except Exception:
            log_swallowed("System Java detection failed", expected=True)

        self._ensure_dirs()
        if tid:
            self._update_task(tid, status=f"Downloading Java {mj} runtime...")
        self._log_event("INFO", f"Installing portable Java {mj} runtime ({rt_name}) into {self._app_dir}")
        cb = self._make_mll_callback(tid) if tid else {}
        chosen_rt = rt_name
        try:
            mll.runtime.install_jvm_runtime(chosen_rt, self._app_dir, callback=cb)
        except Exception as e:
            if chosen_rt == "java-runtime-epsilon":
                chosen_rt = "java-runtime-delta"
                self._log_event("WARN", f"Runtime {rt_name} unavailable ({e}); falling back to {chosen_rt}")
                mll.runtime.install_jvm_runtime(chosen_rt, self._app_dir, callback=cb)
            else:
                raise

        exe = mll.runtime.get_executable_path(chosen_rt, self._app_dir)
        if exe and os.path.isfile(exe):
            jp[mj] = exe
            self.save_settings({"java_paths": jp})
            self._cache.pop("java_info", None)
            return self._to_console_java(exe) if prefer_console else exe

        sys_java = shutil.which("java")
        if sys_java and os.path.isfile(sys_java):
            return sys_java
        raise FileNotFoundError(f"Java {mj} runtime could not be installed")
