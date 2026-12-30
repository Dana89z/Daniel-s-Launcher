import ctypes
from ctypes import wintypes
import json
import os
import struct
import threading
import time
import uuid

from app_log import swallowed as log_swallowed

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
]
kernel32.CreateFileW.restype = ctypes.c_void_p

kernel32.WriteFile.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p,
]
kernel32.WriteFile.restype = wintypes.BOOL

kernel32.ReadFile.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p,
]
kernel32.ReadFile.restype = wintypes.BOOL

kernel32.PeekNamedPipe.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.PeekNamedPipe.restype = wintypes.BOOL

kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = wintypes.BOOL


def _resolve_builtin_client_id():
    return os.environ.get("DISCORD_CLIENT_ID", "").strip()


def _clamp_field(text, fallback="Daniel's Launcher"):
    s = str(text or "").strip()
    if not s:
        s = fallback
    if len(s) < 2:
        s = s + " "
    if len(s) > 128:
        s = s[:125] + "..."
    return s


class DiscordRPCManager:
    def __init__(self, api):
        self.api = api
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self._handle = None
        self._connected = False
        self._connected_client_id = ""
        self._current_menu = "Home"
        self._launcher_start_ts = int(time.time())
        self._last_error = ""
        self._last_payload = None
        self._thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._thread.start()

    def set_menu(self, label):
        clean = str(label or "Home").strip() or "Home"
        with self._lock:
            changed = clean != self._current_menu
            self._current_menu = clean
        if changed:
            self._wake.set()

    def notify_change(self):
        self._wake.set()

    def force_reconnect(self):
        self._close_pipe()
        with self._lock:
            self._last_payload = None
            self._last_error = ""
        self._wake.set()

    def shutdown(self):
        self._stop = True
        self._wake.set()
        with self._lock:
            h = self._handle
            cid = self._connected_client_id
            connected = self._connected
        if h and connected:
            try:
                self._send_clear_activity(h, cid)
            except Exception:
                log_swallowed("Discord RPC clear activity on shutdown failed", expected=True)
        self._close_pipe()

    def _open_pipe(self):
        for i in range(10):
            pipe_path = rf"\\.\pipe\discord-ipc-{i}"
            h = kernel32.CreateFileW(
                pipe_path,
                GENERIC_READ | GENERIC_WRITE,
                0,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if h and h != INVALID_HANDLE_VALUE:
                return h
        return None

    def _close_pipe(self):
        with self._lock:
            h = self._handle
            self._handle = None
            self._connected = False
            self._connected_client_id = ""
            self._last_payload = None
        if h:
            try:
                kernel32.CloseHandle(h)
            except Exception:
                pass

    def _write_frame(self, handle, opcode, payload_dict):
        body = json.dumps(payload_dict, separators=(",", ":")).encode("utf-8")
        frame = struct.pack("<II", int(opcode), len(body)) + body
        total = len(frame)
        offset = 0
        while offset < total:
            chunk = frame[offset:]
            written = wintypes.DWORD(0)
            ok = kernel32.WriteFile(handle, chunk, len(chunk), ctypes.byref(written), None)
            if not ok or written.value == 0:
                err = ctypes.get_last_error()
                raise OSError(f"Pipe write failed (WinError {err})")
            offset += written.value

    def _read_exact(self, handle, size, deadline):
        buf = bytearray()
        while len(buf) < size:
            if time.time() > deadline:
                raise TimeoutError("Discord IPC read timeout")
            avail = wintypes.DWORD(0)
            ok = kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(avail), None)
            if not ok:
                err = ctypes.get_last_error()
                raise OSError(f"Pipe peek failed (WinError {err})")
            if avail.value <= 0:
                time.sleep(0.05)
                continue
            need = min(size - len(buf), avail.value)
            chunk = ctypes.create_string_buffer(need)
            read_n = wintypes.DWORD(0)
            ok = kernel32.ReadFile(handle, chunk, need, ctypes.byref(read_n), None)
            if not ok or read_n.value == 0:
                err = ctypes.get_last_error()
                raise OSError(f"Pipe read failed (WinError {err})")
            buf.extend(chunk.raw[:read_n.value])
        return bytes(buf)

    def _read_frame(self, handle, timeout_sec=2.0):
        deadline = time.time() + timeout_sec
        header = self._read_exact(handle, 8, deadline)
        op, length = struct.unpack("<II", header)
        if length > 4 * 1024 * 1024:
            raise ValueError("Discord IPC frame too large")
        body = self._read_exact(handle, length, deadline) if length > 0 else b"{}"
        return op, json.loads(body.decode("utf-8", errors="replace"))

    def _send_clear_activity(self, handle, _client_id=""):
        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {"pid": os.getpid(), "activity": None},
            "nonce": uuid.uuid4().hex,
        }
        self._write_frame(handle, 1, payload)

    def build_activity(self, settings=None, running_mc=None, running_srv=None):
        cfg = settings if settings is not None else self.api.get_settings()
        show_menu = bool(cfg.get("discord_show_menu", True))
        show_inst = bool(cfg.get("discord_show_instance", True))
        show_srv = bool(cfg.get("discord_show_server", True))
        show_elapsed = bool(cfg.get("discord_show_elapsed", True))
        custom_menu = str(cfg.get("discord_custom_menu_text") or "").strip()
        large_img = "logo"

        if running_mc is None:
            try:
                running_mc = self.api.get_running_instances_info()
            except Exception:
                running_mc = []
        if running_srv is None:
            try:
                running_srv = self.api._server_mgr.get_running_hosted_servers_info()
            except Exception:
                running_srv = []

        mc = running_mc[0] if (show_inst and running_mc) else None
        srv = running_srv[0] if (show_srv and running_srv) else None

        with self._lock:
            menu_name = self._current_menu
            launcher_ts = self._launcher_start_ts

        if mc and srv:
            mc_ver = f"{mc.get('loader', 'vanilla')} {mc.get('mc_version', '')}".strip()
            details = f"Playing {mc.get('name', 'Minecraft')} ({mc_ver})"
            state = f"Hosting {srv.get('name', 'Server')} · Daniel's Launcher"
            start_ts = int(min(mc.get("started_at") or launcher_ts, srv.get("started_at") or launcher_ts))
        elif mc:
            mc_ver = f"{mc.get('loader', 'vanilla')} {mc.get('mc_version', '')}".strip()
            details = f"Playing {mc.get('name', 'Minecraft')}"
            state = f"{mc_ver} · Daniel's Launcher"
            start_ts = int(mc.get("started_at") or launcher_ts)
        elif srv:
            srv_ver = f"{srv.get('loader', 'vanilla')} {srv.get('mc_version', '')}".strip()
            details = f"Hosting {srv.get('name', 'Server')}"
            state = f"Server ({srv_ver}) · Daniel's Launcher"
            start_ts = int(srv.get("started_at") or launcher_ts)
        else:
            if custom_menu:
                details = custom_menu
                state = "Daniel's Launcher"
            elif show_menu:
                details = f"({menu_name}) Daniel's Launcher"
                state = "In Launcher Menu"
            else:
                details = "Daniel's Launcher"
                state = "Idle"
            start_ts = int(launcher_ts)

        return {
            "details": _clamp_field(details, "Daniel's Launcher"),
            "state": _clamp_field(state, "Daniel's Launcher"),
            "start_ts": start_ts,
            "show_elapsed": show_elapsed,
            "large_image": large_img,
            "large_text": "Daniel's Launcher",
        }

    def _to_ipc_activity(self, act):
        out = {
            "details": act["details"],
            "state": act["state"],
        }
        if act.get("show_elapsed") and act.get("start_ts"):
            out["timestamps"] = {"start": int(act["start_ts"])}
        if act.get("large_image"):
            out["assets"] = {
                "large_image": act["large_image"],
                "large_text": act.get("large_text") or "Daniel's Launcher",
            }
        return out

    def get_status(self):
        cfg = self.api.get_settings()
        enabled = bool(cfg.get("discord_rpc", True))
        effective_id = _resolve_builtin_client_id()
        preview = self.build_activity(cfg)
        with self._lock:
            connected = self._connected
            last_error = self._last_error
            menu = self._current_menu
        if not enabled:
            status_text = "Disabled"
        elif connected:
            status_text = "Connected to Discord"
        elif not effective_id:
            status_text = "RPC unavailable"
        else:
            status_text = last_error or "Waiting for Discord..."
        return {
            "enabled": enabled,
            "connected": connected,
            "using_builtin_id": True,
            "status_text": status_text,
            "last_error": last_error,
            "menu": menu,
            "preview": preview,
        }

    def _worker_loop(self):
        while not self._stop:
            self._wake.wait(5.0)
            self._wake.clear()
            if self._stop:
                break
            try:
                cfg = self.api.get_settings()
                enabled = bool(cfg.get("discord_rpc", True))
                client_id = _resolve_builtin_client_id()

                if not enabled:
                    if self._connected and self._handle:
                        try:
                            self._send_clear_activity(self._handle, self._connected_client_id)
                        except Exception:
                            log_swallowed("Discord RPC clear activity failed", expected=True)
                    self._close_pipe()
                    with self._lock:
                        self._last_error = ""
                    continue

                if not client_id or not client_id.isdigit():
                    if self._connected:
                        self._close_pipe()
                    with self._lock:
                        self._last_error = "Enter a valid Discord Application Client ID"
                    continue

                if self._connected and self._connected_client_id != client_id:
                    self._close_pipe()

                if not self._connected:
                    h = self._open_pipe()
                    if not h:
                        with self._lock:
                            self._last_error = "Discord desktop app not detected"
                        continue
                    try:
                        self._write_frame(h, 0, {"v": 1, "client_id": client_id})
                        op, resp = self._read_frame(h, timeout_sec=2.0)
                        if op == 2 or resp.get("evt") == "ERROR":
                            msg = (resp.get("data") or {}).get("message") or "Handshake rejected by Discord"
                            raise OSError(msg)
                        with self._lock:
                            self._handle = h
                            self._connected = True
                            self._connected_client_id = client_id
                            self._last_error = ""
                            self._last_payload = None
                    except Exception as e:
                        try:
                            kernel32.CloseHandle(h)
                        except Exception:
                            pass
                        with self._lock:
                            self._handle = None
                            self._connected = False
                            self._last_error = str(e)
                        continue

                act = self.build_activity(cfg)
                ipc_act = self._to_ipc_activity(act)
                encoded_key = json.dumps(ipc_act, sort_keys=True)
                with self._lock:
                    unchanged = (encoded_key == self._last_payload)
                    h = self._handle
                if not unchanged and h:
                    try:
                        cmd = {
                            "cmd": "SET_ACTIVITY",
                            "args": {"pid": os.getpid(), "activity": ipc_act},
                            "nonce": uuid.uuid4().hex,
                        }
                        self._write_frame(h, 1, cmd)
                        try:
                            self._read_frame(h, timeout_sec=1.5)
                        except TimeoutError:
                            pass
                        with self._lock:
                            self._last_payload = encoded_key
                            self._last_error = ""
                    except Exception as e:
                        self._close_pipe()
                        with self._lock:
                            self._last_error = str(e)
            except Exception as e:
                with self._lock:
                    self._last_error = str(e)
