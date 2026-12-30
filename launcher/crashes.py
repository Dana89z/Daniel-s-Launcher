import os
import time
import uuid

from app_log import swallowed as log_swallowed


class CrashesMixin:
    def _find_recent_crash_file(self, crash_dir, start_ts):
        if not os.path.isdir(crash_dir):
            return ""
        newest_path = ""
        newest_mtime = -1.0
        try:
            for fn in os.listdir(crash_dir):
                low = fn.lower()
                if not (low.endswith(".txt") or low.endswith(".log")):
                    continue
                fp = os.path.join(crash_dir, fn)
                if not os.path.isfile(fp):
                    continue
                mt = os.path.getmtime(fp)
                if mt >= start_ts - 2 and mt > newest_mtime:
                    newest_mtime = mt
                    newest_path = fp
        except Exception:
            log_swallowed(f"Could not scan crash dir {crash_dir}", expected=True)
        return newest_path

    def _extract_crash_summary(self, text):
        if not text:
            return ""
        desc = ""
        exc = ""
        err_kw = (
            "exception",
            "error",
            "caused by:",
            "incompatible mods found",
            "missing or unsupported mandatory dependencies",
            "outofmemoryerror",
            "unsupportedclassversionerror",
            "fatal",
        )
        noise = ("/warn]", "/info]", "/debug]", "/trace]")
        fallback = ""
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if not desc and line.startswith("Description:"):
                desc = line[len("Description:"):].strip()
                continue
            low = line.lower()
            if not exc and any(k in low for k in err_kw):
                if not line.startswith("at ") and "crash report" not in low:
                    if any(n in low for n in noise):
                        fallback = fallback or line
                    else:
                        exc = line
            if desc and exc:
                break
        exc = exc or fallback
        if desc and exc:
            combined = f"{desc} — {exc}"
        else:
            combined = exc or desc
        if len(combined) > 220:
            return combined[:217] + "..."
        return combined

    def _collect_crash_report(self, inst_dir, name, start_ts, detected_path="", signed_rc=-1):
        max_bytes = 250 * 1024
        if detected_path and os.path.isfile(detected_path):
            try:
                with open(detected_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read(max_bytes)
                rtype = "jvm-crash" if os.path.basename(detected_path).lower().startswith("hs_err_pid") else "crash-report"
                return rtype, detected_path, content
            except Exception:
                log_swallowed(f"Could not read crash file {detected_path}", expected=False)

        crash_fp = self._find_recent_crash_file(os.path.join(inst_dir, "crash-reports"), start_ts)
        if crash_fp:
            try:
                with open(crash_fp, "r", encoding="utf-8", errors="replace") as f:
                    return "crash-report", crash_fp, f.read(max_bytes)
            except Exception:
                log_swallowed(f"Could not read crash report {crash_fp}", expected=False)

        newest_hs = ""
        newest_hs_mt = -1.0
        try:
            if os.path.isdir(inst_dir):
                for fn in os.listdir(inst_dir):
                    if fn.lower().startswith("hs_err_pid") and fn.lower().endswith(".log"):
                        fp = os.path.join(inst_dir, fn)
                        if os.path.isfile(fp):
                            mt = os.path.getmtime(fp)
                            if mt >= start_ts - 2 and mt > newest_hs_mt:
                                newest_hs_mt = mt
                                newest_hs = fp
        except Exception:
            log_swallowed(f"Could not scan {inst_dir} for hs_err logs", expected=True)
        if newest_hs:
            try:
                with open(newest_hs, "r", encoding="utf-8", errors="replace") as f:
                    return "jvm-crash", newest_hs, f.read(max_bytes)
            except Exception:
                log_swallowed(f"Could not read JVM crash log {newest_hs}", expected=False)

        with self._lock:
            buf_lines = list(self._logs.get(name, []))[-250:]
        latest_log = os.path.join(inst_dir, "logs", "latest.log")
        has_latest = os.path.isfile(latest_log)
        if not buf_lines and has_latest:
            try:
                with open(latest_log, "r", encoding="utf-8", errors="replace") as f:
                    buf_lines = f.read().splitlines()[-250:]
            except Exception:
                buf_lines = []
        return "log", (latest_log if has_latest else ""), "\n".join(buf_lines)

    def _record_crash(self, name, version_id, inst_dir, start_ts, exit_code, detected_path="", error_msg=""):
        signed_rc = exit_code - 0x100000000 if isinstance(exit_code, int) and exit_code > 0x7FFFFFFF else exit_code
        report_type, report_path, content = self._collect_crash_report(
            inst_dir, name, start_ts, detected_path=detected_path, signed_rc=signed_rc
        )
        if error_msg and not content:
            content = error_msg
        summary = self._extract_crash_summary(content) or error_msg or f"The game closed unexpectedly (code {signed_rc})"
        cid = uuid.uuid4().hex[:10]
        rec = {
            "id": cid,
            "instance": name,
            "version_id": version_id,
            "exit_code": signed_rc,
            "timestamp": int(time.time()),
            "summary": summary,
            "report_type": report_type,
            "report_path": report_path,
            "report_filename": os.path.basename(report_path) if report_path else "latest.log",
            "has_file": bool(report_path and os.path.isfile(report_path)),
            "content": content,
        }
        light = {k: v for k, v in rec.items() if k not in ("content", "report_path")}
        with self._lock:
            self._crash_history[cid] = rec
            if len(self._crash_history) > 20:
                oldest_key = next(iter(self._crash_history))
                if oldest_key != cid:
                    del self._crash_history[oldest_key]
            self._pending_crashes.append(light)
            if len(self._pending_crashes) > 10:
                self._pending_crashes = self._pending_crashes[-10:]
        self._log_event("ERROR", f"Instance '{name}' crashed (exit={signed_rc}): {summary}")
        return cid

    def get_pending_crashes(self):
        with self._lock:
            return list(self._pending_crashes)

    def get_crash_report(self, crash_id):
        with self._lock:
            rec = self._crash_history.get(str(crash_id or ""))
            return dict(rec) if rec else None

    def dismiss_crash(self, crash_id):
        target_id = str(crash_id or "")
        with self._lock:
            self._pending_crashes = [c for c in self._pending_crashes if c.get("id") != target_id]
        return {"ok": True}

    def open_crash_report_file(self, crash_id):
        with self._lock:
            rec = self._crash_history.get(str(crash_id or ""))
        if not rec:
            return {"ok": False, "error": "Crash report not found"}
        rp = rec.get("report_path") or ""
        if rp and os.path.isfile(rp):
            os.startfile(rp)
            return {"ok": True}
        rel = "crash-reports" if rec.get("report_type") == "crash-report" else "logs"
        return self.open_instance_folder(rec.get("instance", ""), rel)
