import base64
import concurrent.futures
import ctypes
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import stat
import subprocess
import threading
import time
import uuid
import zipfile
import zlib
from collections import deque

import psutil
import requests
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import app_log
from app_log import swallowed as log_swallowed
from server_manager import read_server_properties, write_server_properties
from updater import USER_AGENT

CODE_PREFIX = "DLSRV-"
CODE_RE = re.compile(r"DLSRV-([A-Za-z0-9_-]{20,})")
WEBHOOK_RE = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/(\d+)/([A-Za-z0-9_-]+)/?$")
STATE_RE = re.compile(r"\|\|dl1:([A-Za-z0-9_=-]+)\|\|")
PART_SIZE = 7 * 1024 * 1024 + 512 * 1024
HEARTBEAT_SECS = 60
STALE_SECS = 240
PENDING_STALE_SECS = 24 * 3600
SNAPSHOT_SECS = 30 * 60
STATE_CACHE_SECS = 8
MAGIC = b"DLS1"

SKIP_TOP = {
    "libraries", "versions", "logs", "crash-reports", "cache", ".fabric", ".quilt", "debug", "local",
    "mods", "server_meta.json", "eula.txt", "usercache.json", "usernamecache.json", "ops.json",
    "session.lock", "run.bat", "run.sh", "user_jvm_args.txt", "server.properties", ".mixin.out",
    "help.txt", "installer.log",
}
SKIP_EXT = (".jar", ".log", ".log.gz", ".tmp", ".part")
FORCED_PROPS = {
    "online-mode": "false",
    "enable-query": "false",
    "management-server-enabled": "false",
    "broadcast-rcon-to-ops": "false",
    "server-ip": "",
}


class SharedError(Exception):
    pass


def _b64e(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text):
    text = str(text or "")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _encrypt(key, data, aad):
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, data, aad)


def _decrypt(key, blob, aad):
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 28:
        raise SharedError("Damaged server data")
    nonce = blob[len(MAGIC):len(MAGIC) + 12]
    try:
        return AESGCM(key).decrypt(nonce, blob[len(MAGIC) + 12:], aad)
    except InvalidTag:
        raise SharedError("Server data could not be decrypted (wrong code or damaged data)")


def _hide_path(path):
    if os.name != "nt":
        return
    try:
        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x2 | 0x4)
    except Exception:
        log_swallowed("Could not hide shared server folder", expected=True)


def _force_rmtree(path):
    def onerror(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass

    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x80)
        except Exception:
            log_swallowed("Could not reset folder attributes", expected=True)
    for _ in range(6):
        shutil.rmtree(path, onerror=onerror)
        if not os.path.exists(path):
            return True
        time.sleep(1.5)
    return not os.path.exists(path)


def _free_local_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


START_ERRORS = [
    ("FAILED TO BIND TO PORT", "The port is already in use: another Minecraft server is probably open. Close it and try again."),
    ("Address already in use", "The port is already in use: another Minecraft server is probably open. Close it and try again."),
    ("reserve enough space", "Not enough free RAM. Lower the RAM for this server and try again."),
    ("OutOfMemoryError", "Not enough free RAM. Lower the RAM for this server and try again."),
    ("UnsupportedClassVersionError", "Wrong Java version for this server. Restart the launcher and try again."),
    ("session.lock", "The world is locked by another program. Restart your PC and try again."),
    ("for invalid dist DEDICATED_SERVER", "A mod that only works in the game (not on servers) is in the server. The owner must remove it from the server's mods."),
    ("net/minecraft/client/", "A mod that only works in the game (not on servers) is in the server. The owner must remove it from the server's mods."),
    ("Environment type CLIENT is required", "A mod that only works in the game (not on servers) is in the server. The owner must remove it from the server's mods."),
]
START_NOISE = re.compile(r"Perflib|performance object|counter names|RecipeManager|AttachmentHolder|Data response|"
                         r"Parsing error loading|Couldn't parse|advancement|Unknown registry key|LootTable|Failed to load properties|"
                         r"mixin/\]: Error loading class", re.I)


def start_failure_reason(lines, code, has_mods):
    text = "\n".join(lines)
    missing = sorted(set(re.findall(r"Mod ID: '([^']+)'", text)) | set(re.findall(r"requires (?:any version of |version [^ ]+ (?:or later )?of )?'?([a-z0-9_-]+)'?,? which is missing", text)))
    if missing and re.search(r"mandatory dependencies|which is missing|Incompatible mods", text):
        return "Mods missing on the server: " + ", ".join(missing[:8]) + ". The owner must add them to the server and publish again."
    for needle, msg in START_ERRORS:
        if needle in text:
            return msg
    strong = [l for l in lines if re.search(r"Caused by:|Exception in server tick loop|Encountered an unexpected exception|FATAL|Mod loading has failed|crash", l, re.I) and not START_NOISE.search(l)]
    bad = strong or [l for l in lines if re.search(r"ERROR|Exception|Error:|Failed", l) and not START_NOISE.search(l)]
    detail = (bad[-1] if bad else (lines[-1] if lines else "")).strip()[:300]
    msg = f"The server stopped while starting (code {code})."
    if has_mods:
        msg += " A mod may be broken: ask the owner."
    return msg + (f" Last message: {detail}" if detail else "")


def rcon_command(port, password, command, timeout=10):
    def pack(req_id, kind, body):
        data = req_id.to_bytes(4, "little", signed=True) + kind.to_bytes(4, "little", signed=True) + body.encode("utf-8") + b"\x00\x00"
        return len(data).to_bytes(4, "little", signed=True) + data

    def read(sock):
        raw = b""
        while len(raw) < 4:
            chunk = sock.recv(4 - len(raw))
            if not chunk:
                raise ConnectionError("RCON closed")
            raw += chunk
        size = int.from_bytes(raw, "little", signed=True)
        data = b""
        while len(data) < size:
            chunk = sock.recv(size - len(data))
            if not chunk:
                raise ConnectionError("RCON closed")
            data += chunk
        return int.from_bytes(data[:4], "little", signed=True), data[8:-2].decode("utf-8", "replace")

    with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout) as sock:
        sock.sendall(pack(1, 3, password))
        rid, _ = read(sock)
        if rid == -1:
            raise PermissionError("RCON login refused")
        sock.sendall(pack(2, 2, command))
        try:
            return read(sock)[1]
        except (ConnectionError, socket.timeout):
            return ""


def _port_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("0.0.0.0", int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def encode_code(rec):
    payload = {"v": 1, "i": rec["id"], "n": rec["name"], "w": rec["hook"], "m": rec["msg"], "k": rec["key"], "p": rec["pub"]}
    return CODE_PREFIX + _b64e(zlib.compress(json.dumps(payload, separators=(",", ":")).encode("utf-8"), 9))


def decode_code(text):
    m = CODE_RE.search(str(text or "").replace("\n", "").replace(" ", ""))
    if not m:
        raise SharedError("That is not a shared server code (they start with DLSRV-)")
    try:
        data = json.loads(zlib.decompress(_b64d(m.group(1))).decode("utf-8"))
    except Exception:
        raise SharedError("The code is incomplete or damaged. Copy it again.")
    if data.get("v") != 1 or not all(data.get(k) for k in ("i", "n", "w", "m", "k", "p")):
        raise SharedError("This code is from a newer launcher version")
    if not WEBHOOK_RE.match(data["w"]):
        raise SharedError("The code is damaged")
    return {"id": data["i"], "name": data["n"], "hook": data["w"], "msg": str(data["m"]), "key": data["k"], "pub": data["p"]}


class DiscordHook:
    def __init__(self, url):
        url = str(url or "").strip().split("?")[0].rstrip("/")
        if not WEBHOOK_RE.match(url):
            raise SharedError("That is not a Discord webhook URL")
        self.base = url
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    def _req(self, method, suffix="", **kw):
        kw.setdefault("timeout", 60)
        last = None
        for attempt in range(8):
            try:
                r = self.session.request(method, self.base + suffix, **kw)
            except requests.RequestException as e:
                last = e
                time.sleep(min(10, 1.5 * (attempt + 1)))
                continue
            if r.status_code == 429:
                try:
                    wait = float((r.json() or {}).get("retry_after") or 1.0)
                except ValueError:
                    wait = 2.0
                time.sleep(min(30.0, wait + 0.25))
                continue
            if r.status_code >= 500:
                last = SharedError(f"Discord error {r.status_code}")
                time.sleep(min(10, 2 * (attempt + 1)))
                continue
            return r
        raise SharedError(f"Could not reach Discord: {last}")

    def info(self):
        r = self._req("GET")
        if r.status_code in (401, 404):
            raise SharedError("This Discord webhook does not exist anymore")
        if r.status_code != 200:
            raise SharedError(f"Discord answered {r.status_code}")
        return r.json()

    def send(self, content, file=None):
        payload = {"content": content, "allowed_mentions": {"parse": []}}
        if file:
            name, data = file
            payload["attachments"] = [{"id": 0, "filename": name}]
            r = self._req("POST", "?wait=true", data={"payload_json": json.dumps(payload)},
                          files={"files[0]": (name, data, "application/octet-stream")}, timeout=300)
        else:
            r = self._req("POST", "?wait=true", json=payload)
        if r.status_code == 413:
            raise SharedError("Discord refused the file because it is too large")
        if r.status_code not in (200, 201):
            raise SharedError(f"Discord refused the message ({r.status_code})")
        return r.json()

    def edit(self, msg_id, content):
        r = self._req("PATCH", f"/messages/{msg_id}", json={"content": content, "allowed_mentions": {"parse": []}})
        if r.status_code == 404:
            raise SharedError("The server status message was deleted from Discord")
        if r.status_code != 200:
            raise SharedError(f"Discord refused the update ({r.status_code})")
        return r.json()

    def get(self, msg_id):
        r = self._req("GET", f"/messages/{msg_id}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise SharedError(f"Discord answered {r.status_code}")
        return r.json()

    def delete(self, msg_id):
        try:
            r = self._req("DELETE", f"/messages/{msg_id}")
            return r.status_code in (200, 204, 404)
        except SharedError:
            log_swallowed(f"Could not delete Discord message {msg_id}", expected=False)
            return False

    def attachment(self, msg_id):
        msg = self.get(msg_id)
        if not msg or not msg.get("attachments"):
            raise SharedError("Part of the server data is missing from Discord")
        url = msg["attachments"][0].get("url")
        last = None
        for attempt in range(4):
            try:
                r = self.session.get(url, timeout=180)
                if r.status_code == 200:
                    return r.content
                last = f"HTTP {r.status_code}"
            except requests.RequestException as e:
                last = str(e)
            time.sleep(2 * (attempt + 1))
        raise SharedError(f"Could not download server data ({last})")


def upload_blob(hook, key, src_path, label, progress=None):
    blob_id = secrets.token_hex(6)
    size = os.path.getsize(src_path)
    count = max(1, (size + PART_SIZE - 1) // PART_SIZE)
    parts = []
    plain = hashlib.sha256()
    try:
        with open(src_path, "rb") as f:
            for i in range(count):
                chunk = f.read(PART_SIZE)
                plain.update(chunk)
                ct = _encrypt(key, chunk, f"{blob_id}:{i}".encode())
                msg = hook.send(f"-# 🔒 {label} · {i + 1}/{count}", (f"{blob_id}-{i:03d}.bin", ct))
                parts.append({"m": msg["id"], "h": hashlib.sha256(ct).hexdigest()})
                if progress:
                    progress(i + 1, count)
        index = {"b": blob_id, "l": label, "s": size, "h": plain.hexdigest(), "p": parts, "t": int(time.time())}
        ct = _encrypt(key, json.dumps(index).encode("utf-8"), b"dl-index")
        msg = hook.send(f"-# 🗂️ {label}", (f"{blob_id}-index.bin", ct))
        return msg["id"]
    except Exception:
        for p in parts:
            hook.delete(p["m"])
        raise


def read_index(hook, key, idx_id):
    return json.loads(_decrypt(key, hook.attachment(idx_id), b"dl-index").decode("utf-8"))


def download_blob(hook, key, idx_id, dest_path, progress=None):
    idx = read_index(hook, key, idx_id)
    parts = idx.get("p") or []
    size = int(idx.get("s") or 0)
    blob_id = idx.get("b", "")
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    with open(dest_path, "wb") as f:
        f.truncate(size)
    lock = threading.Lock()
    done = [0]

    def fetch(i):
        p = parts[i]
        ct = hook.attachment(p["m"])
        if hashlib.sha256(ct).hexdigest() != p["h"]:
            raise SharedError("Part of the server data is damaged")
        pt = _decrypt(key, ct, f"{blob_id}:{i}".encode())
        with lock:
            with open(dest_path, "r+b") as f:
                f.seek(i * PART_SIZE)
                f.write(pt)
            done[0] += 1
            if progress:
                progress(done[0], len(parts))

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for fut in [ex.submit(fetch, i) for i in range(len(parts))]:
            fut.result()
    if _sha256_file(dest_path) != idx.get("h"):
        raise SharedError("The downloaded server data does not match")
    return idx


def delete_blob(hook, key, idx_id):
    if not idx_id:
        return
    try:
        idx = read_index(hook, key, idx_id)
        for p in idx.get("p") or []:
            hook.delete(p["m"])
    except Exception:
        log_swallowed(f"Could not read blob index {idx_id} for deletion", expected=False)
    hook.delete(idx_id)


def parse_state(content):
    m = STATE_RE.search(content or "")
    if not m:
        return {}
    try:
        return json.loads(zlib.decompress(_b64d(m.group(1))).decode("utf-8"))
    except Exception:
        log_swallowed("Could not parse shared server state", expected=False)
        return {}


def lock_active(st, now=None):
    lk = (st or {}).get("lk")
    if not lk:
        return False
    now = now or time.time()
    limit = PENDING_STALE_SECS if lk.get("st") == "pending" else STALE_SECS
    return now - float(lk.get("h") or 0) < limit


def _fmt_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def render_state(name, st):
    now = int(time.time())
    lk = st.get("lk") if lock_active(st) else None
    lines = []
    if lk and lk.get("st") == "online":
        players = lk.get("pl") or []
        lines.append(f"## 🟢 {name}")
        lines.append(f"**IP:** `{lk.get('a') or '?'}`")
        who = f"Lo aloja **{lk.get('n') or '?'}** desde <t:{int(lk.get('s') or now)}:R>"
        if players:
            who += f" · {len(players)} jugando: " + ", ".join(players[:12])
        else:
            who += " · nadie jugando"
        lines.append(who)
    elif lk and lk.get("st") == "starting":
        lines.append(f"## 🟡 {name}")
        lines.append(f"**{lk.get('n') or '?'}** lo está encendiendo...")
    elif lk and lk.get("st") == "saving":
        lines.append(f"## 💾 {name}")
        lines.append(f"**{lk.get('n') or '?'}** lo está apagando y guardando el mundo...")
    elif lk and lk.get("st") == "pending":
        lines.append(f"## ⚠️ {name}")
        lines.append(f"**{lk.get('n') or '?'}** lo cerró sin terminar de guardar el mundo. Se subirá cuando vuelva a abrir el launcher.")
    else:
        lines.append(f"## 🔴 {name}")
        lines.append("Apagado. Cualquiera con el launcher puede encenderlo desde **Shared servers**.")
    if st.get("ws"):
        lines.append(f"-# Mundo: {_fmt_size(st.get('ws'))} · actualizado <t:{int(st.get('wt') or now)}:R>")
    packed = _b64e(zlib.compress(json.dumps(st, separators=(",", ":")).encode("utf-8"), 9))
    lines.append(f"-# Daniel's Launcher · no borres este mensaje ||dl1:{packed}||")
    return "\n".join(lines)


class SharedServers:
    def __init__(self, api):
        self.api = api
        self._lock = threading.RLock()
        self._session = None
        self._state_cache = {}
        self._busy = {}
        self._state_lock = threading.RLock()
        self._world_lock = threading.Lock()
        self._line_hook = None

    @property
    def _host_dir(self):
        return os.path.join(self.api._app_dir, "shared_host")

    @property
    def _joined_path(self):
        return os.path.join(self.api._app_dir, "shared_servers.json")

    @property
    def _session_path(self):
        return os.path.join(self.api._app_dir, "cache", "shared_session.json")

    def _pc_id(self):
        cfg = self.api.get_settings()
        pid = cfg.get("shared_pc_id")
        if not pid:
            pid = uuid.uuid4().hex
            self.api.save_settings({"shared_pc_id": pid})
        return pid

    def _display_name(self):
        return (self.api.get_settings().get("username") or "Player").strip()[:24] or "Player"

    def _joined(self):
        data = self.api._read_json(self._joined_path, [])
        return [r for r in data if isinstance(r, dict) and r.get("id")] if isinstance(data, list) else []

    def _save_joined(self, records):
        self.api._write_json(self._joined_path, records)

    def _record(self, server_id):
        for r in self._joined():
            if r.get("id") == server_id:
                return r
        raise SharedError("Shared server not found")

    def _update_record(self, server_id, **kw):
        recs = self._joined()
        for r in recs:
            if r.get("id") == server_id:
                r.update(kw)
        self._save_joined(recs)

    def _host_record(self, server_id):
        p = os.path.join(self._host_dir, f"{server_id}.json")
        rec = self.api._read_json(p, None)
        return rec if isinstance(rec, dict) and rec.get("priv") else None

    def _host_records(self):
        out = []
        if os.path.isdir(self._host_dir):
            for fn in os.listdir(self._host_dir):
                if fn.endswith(".json"):
                    rec = self.api._read_json(os.path.join(self._host_dir, fn), None)
                    if isinstance(rec, dict) and rec.get("priv"):
                        out.append(rec)
        return out

    def _hook(self, rec):
        return DiscordHook(rec["hook"])

    def _key(self, rec):
        return _b64d(rec["key"])

    def _read_state(self, rec, force=False):
        now = time.time()
        with self._lock:
            hit = self._state_cache.get(rec["id"])
        if hit and not force and now - hit[0] < STATE_CACHE_SECS:
            return hit[1]
        msg = self._hook(rec).get(rec["msg"])
        if msg is None:
            raise SharedError("The status message of this server was deleted from Discord")
        st = parse_state(msg.get("content", ""))
        if not st:
            raise SharedError("The status message of this server is damaged")
        with self._lock:
            self._state_cache[rec["id"]] = (now, st)
        return st

    def _write_state(self, rec, st):
        self._hook(rec).edit(rec["msg"], render_state(rec["name"], st))
        with self._lock:
            self._state_cache[rec["id"]] = (time.time(), st)

    def _mutate_state(self, rec, fn):
        with self._state_lock:
            st = self._read_state(rec, force=True)
            new = fn(st)
            if new is None:
                return st
            self._write_state(rec, new)
            return new

    def _release_lock(self, rec):
        def fn(st):
            if (st.get("lk") or {}).get("p") != self._pc_id():
                return None
            st.pop("lk", None)
            return st
        return self._mutate_state(rec, fn)

    def _set_lock(self, rec, status, only_if_session_status=None):
        def fn(st):
            with self._lock:
                s = self._session
                if only_if_session_status and (not s or s.get("status") != only_if_session_status):
                    return None
                players = list((s or {}).get("players") or [])
                addr = (s or {}).get("address", "")
                since = (s or {}).get("started")
            st["lk"] = self._lock_payload(status, addr, players if status == "online" else [], since)
            return st
        return self._mutate_state(rec, fn)

    def _task(self, name, fn, busy_key=None, cancellable=False):
        tid = self.api._create_task(name, cancellable=cancellable)
        if busy_key:
            with self._lock:
                if self._busy.get(busy_key):
                    self.api._finish_task(tid, error="Already working on this server")
                    return {"ok": False, "error": "Already working on this server"}
                self._busy[busy_key] = tid

        def worker():
            try:
                fn(tid)
                self.api._finish_task(tid)
            except SharedError as e:
                self.api._finish_task(tid, error=str(e))
            except Exception as e:
                app_log.log.warning("Shared server task failed: %s", name, exc_info=True)
                self.api._finish_task(tid, error=str(e))
            finally:
                if busy_key:
                    with self._lock:
                        self._busy.pop(busy_key, None)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def _progress(self, tid, lo, hi, label):
        def cb(done, total):
            pct = lo + int((hi - lo) * done / max(1, total))
            self.api._update_task(tid, status=f"{label} ({done}/{total})", progress=pct)
        return cb

    def _tmp_file(self, suffix):
        d = os.path.join(self.api._app_dir, "cache")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, f".dl-{secrets.token_hex(6)}{suffix}")

    def _server_dir(self, local_server):
        return self.api._server_mgr._server_path(local_server)

    def _world_dirs(self, sdir, level):
        out = []
        for suffix in ("", "_nether", "_the_end"):
            p = os.path.join(sdir, level + suffix)
            if os.path.isdir(p):
                out.append(level + suffix)
        return out

    def _zip_world(self, sdir, level, out_path):
        dirs = self._world_dirs(sdir, level)
        if not dirs:
            return 0
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for d in dirs:
                base = os.path.join(sdir, d)
                for root, _dirs, files in os.walk(base):
                    for fn in files:
                        if fn == "session.lock":
                            continue
                        full = os.path.join(root, fn)
                        try:
                            z.write(full, os.path.relpath(full, sdir).replace("\\", "/"))
                        except OSError:
                            log_swallowed(f"Could not pack world file {fn}", expected=False)
        return os.path.getsize(out_path)

    def _safe_extract(self, zip_path, dest):
        root = os.path.abspath(dest)
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                target = os.path.abspath(os.path.join(root, info.filename))
                if not (target == root or target.startswith(root + os.sep)):
                    raise SharedError("The server data contains an unsafe path")
            z.extractall(root)

    def _build_package(self, sdir, meta, rec, pv, cv, out_path, tid):
        props = read_server_properties(os.path.join(sdir, "server.properties"))
        level = self.api._safe_name(props.get("level-name", "world")) or "world"
        world_dirs = set(self._world_dirs(sdir, level))
        self.api._update_task(tid, status="Checking server mods on Modrinth...", progress=8)
        mods_dir = os.path.join(sdir, "mods")
        jars = []
        if os.path.isdir(mods_dir):
            for fn in sorted(os.listdir(mods_dir)):
                full = os.path.join(mods_dir, fn)
                if os.path.isfile(full) and fn.lower().endswith(".jar"):
                    jars.append(("mods", fn, full))
        matched, unmatched = [], [{"filename": fn, "full": full} for _f, fn, full in jars]
        if jars:
            try:
                matched, unmatched = self.api._match_files_on_modrinth(jars)
            except requests.RequestException:
                log_swallowed("Modrinth unreachable while packing shared server", expected=False)
        mods = []
        for m in matched:
            vf = m["file"]
            hs = vf.get("hashes") or {}
            mods.append({"f": m["filename"], "u": vf["url"], "s1": hs.get("sha1", ""), "s5": hs.get("sha512", ""), "z": int(vf.get("size") or 0)})

        self.api._update_task(tid, status="Packing server settings...", progress=15)
        files_zip = out_path + ".files"
        with zipfile.ZipFile(files_zip, "w", zipfile.ZIP_DEFLATED) as z:
            for u in unmatched:
                z.write(u["full"], "mods/" + u["filename"])
            for entry in sorted(os.listdir(sdir)):
                if entry in SKIP_TOP or entry in world_dirs or entry.lower().endswith(SKIP_EXT):
                    continue
                if entry.startswith("world") and os.path.isdir(os.path.join(sdir, entry, "region")):
                    continue
                full = os.path.join(sdir, entry)
                if os.path.isfile(full):
                    z.write(full, entry)
                    continue
                for root, _dirs, files in os.walk(full):
                    for fn in files:
                        if fn.lower().endswith((".log", ".tmp", ".lock")):
                            continue
                        fp = os.path.join(root, fn)
                        z.write(fp, os.path.relpath(fp, sdir).replace("\\", "/"))
        try:
            clean_props = {k: v for k, v in props.items() if k not in ("server-port", "server-ip", "rcon.password")}
            manifest = {
                "fmt": 1,
                "id": rec["id"],
                "name": rec["name"],
                "pv": pv,
                "cv": cv,
                "mc": meta.get("mc_version", ""),
                "loader": meta.get("loader", "vanilla"),
                "lv": meta.get("loader_version", ""),
                "props": clean_props,
                "level": level,
                "mods": mods,
                "ram": int(meta.get("memory_mb") or 4096),
                "jvm": str(meta.get("jvm_args") or ""),
                "files_sha256": _sha256_file(files_zip),
                "created": int(time.time()),
            }
            mbytes = json.dumps(manifest, sort_keys=True).encode("utf-8")
            priv = Ed25519PrivateKey.from_private_bytes(_b64d(rec["priv"]))
            sig = priv.sign(mbytes)
            with zipfile.ZipFile(out_path, "w", zipfile.ZIP_STORED) as z:
                z.writestr("manifest.json", mbytes)
                z.writestr("manifest.sig", sig)
                z.write(files_zip, "files.zip")
        finally:
            try:
                os.remove(files_zip)
            except OSError:
                log_swallowed("Could not remove temp package file", expected=True)
        return manifest

    def _open_package(self, rec, pkg_path, extract_to=None):
        pub = Ed25519PublicKey.from_public_bytes(_b64d(rec["pub"]))
        with zipfile.ZipFile(pkg_path) as z:
            mbytes = z.read("manifest.json")
            sig = z.read("manifest.sig")
            try:
                pub.verify(sig, mbytes)
            except InvalidSignature:
                raise SharedError("This server package was NOT made by the server owner. Refusing to use it.")
            manifest = json.loads(mbytes.decode("utf-8"))
            if manifest.get("id") != rec["id"]:
                raise SharedError("This package belongs to a different server")
            if extract_to:
                files_zip = extract_to + ".files.zip"
                with z.open("files.zip") as src, open(files_zip, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                try:
                    if _sha256_file(files_zip) != manifest.get("files_sha256"):
                        raise SharedError("The server package was modified. Refusing to use it.")
                    self._safe_extract(files_zip, extract_to)
                finally:
                    try:
                        os.remove(files_zip)
                    except OSError:
                        log_swallowed("Could not remove temp files.zip", expected=True)
        return manifest

    def _upload_file_blob(self, rec, path, label, tid, lo, hi):
        return upload_blob(self._hook(rec), self._key(rec), path, label, self._progress(tid, lo, hi, f"Uploading {label}"))

    def host_records_for(self, local_server):
        out = []
        for rec in self._host_records():
            if rec.get("local_server") == local_server:
                out.append({"id": rec["id"], "name": rec["name"], "code": encode_code(rec), "pv": rec.get("pv", 1), "created": rec.get("created", 0)})
        return out

    def host_share(self, local_server, webhook_url, include_world=True):
        sdir = self._server_dir(local_server)
        meta = self.api._read_json(os.path.join(sdir, "server_meta.json"), None)
        if not meta:
            return {"ok": False, "error": "Server not found"}
        if local_server in self.api._server_mgr.get_running_hosted_servers():
            return {"ok": False, "error": "Stop the server before sharing it"}
        try:
            hook = DiscordHook(webhook_url)
        except SharedError as e:
            return {"ok": False, "error": str(e)}

        def job(tid):
            self.api._update_task(tid, status="Checking the Discord webhook...", progress=3)
            hook.info()
            priv = Ed25519PrivateKey.generate()
            rec = {
                "id": uuid.uuid4().hex[:16],
                "name": meta.get("name") or local_server,
                "local_server": local_server,
                "hook": hook.base,
                "msg": "",
                "key": _b64e(AESGCM.generate_key(bit_length=256)),
                "priv": _b64e(priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())),
                "pub": _b64e(priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)),
                "pv": 1,
                "created": int(time.time()),
            }
            st = {"v": 1, "ram": int(meta.get("memory_mb") or 4096)}
            msg = hook.send(render_state(rec["name"], st))
            rec["msg"] = msg["id"]
            uploaded = []
            try:
                st.update(self._publish_parts(rec, sdir, meta, st, tid, include_world=include_world, pv=1))
                uploaded = [st.get("pk"), st.get("cl"), st.get("w")]
                self._write_state(rec, st)
            except Exception:
                for idx in uploaded:
                    delete_blob(hook, self._key(rec), idx)
                hook.delete(rec["msg"])
                raise
            os.makedirs(self._host_dir, exist_ok=True)
            self.api._write_json(os.path.join(self._host_dir, f"{rec['id']}.json"), rec)
            self._join_record(rec)
            self.api._update_task(tid, status="Shared! Send the code to your friends.", progress=100, result_path=encode_code(rec))

        return self._task(f"Share server: {local_server}", job, busy_key=f"local:{local_server}")

    def _publish_parts(self, rec, sdir, meta, st, tid, include_world, pv):
        out = {}
        pkg = self._tmp_file(".pkg")
        cl_path = self._tmp_file(".mrpack")
        world = self._tmp_file(".zip")
        try:
            cv = 0
            linked = meta.get("linked_instance") or ""
            if linked:
                try:
                    inst_dir, cfg, mc_v, ldr, lv = self.api._instance_pack_info(linked)
                    self.api._update_task(tid, status=f"Packing the player modpack from {linked}...", progress=30)
                    self.api._build_mrpack(inst_dir, cfg, mc_v, ldr, lv,
                                           ["mods", "config", "defaultconfigs", "shaderpacks", "resourcepacks"],
                                           False, False, False, cl_path, rec["name"], f"{pv}")
                    cv = pv
                except Exception:
                    log_swallowed(f"Could not build player pack from {linked}", expected=False)
                    cv = 0
            manifest = self._build_package(sdir, meta, rec, pv, cv or int(st.get("cv") or 0), pkg, tid)
            out["pk"] = self._upload_file_blob(rec, pkg, "server package", tid, 40, 55)
            out["pv"] = pv
            out["ram"] = manifest["ram"]
            out["mc"] = manifest["mc"]
            out["ld"] = manifest["loader"]
            if cv:
                out["cl"] = self._upload_file_blob(rec, cl_path, "player modpack", tid, 55, 70)
                out["cv"] = cv
            if include_world:
                self.api._update_task(tid, status="Packing the world...", progress=72)
                size = self._zip_world(sdir, manifest["level"], world)
                if size:
                    out["w"] = self._upload_file_blob(rec, world, "world", tid, 75, 98)
                    out["ws"] = size
                    out["wt"] = int(time.time())
                    out["wv"] = int(st.get("wv") or 0) + 1
        finally:
            for p in (pkg, cl_path, cl_path + ".part", world):
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except OSError:
                    log_swallowed("Could not remove temp publish file", expected=True)
        return out

    def host_publish(self, server_id, include_world=False):
        rec = self._host_record(server_id)
        if not rec:
            return {"ok": False, "error": "Only the owner can publish changes to this server"}
        try:
            sdir = self._server_dir(rec["local_server"])
        except Exception as e:
            return {"ok": False, "error": str(e)}
        meta = self.api._read_json(os.path.join(sdir, "server_meta.json"), None)
        if not meta:
            return {"ok": False, "error": f"Your local server '{rec['local_server']}' no longer exists"}

        def job(tid):
            self.api._update_task(tid, status="Reading the current state...", progress=3)
            st = self._read_state(rec, force=True)
            if lock_active(st):
                raise SharedError(f"{st['lk'].get('n') or 'Someone'} is hosting it right now. Publish when it is offline.")
            pv = int(st.get("pv") or rec.get("pv") or 1) + 1
            old = {k: st.get(k) for k in ("pk", "cl", "w")}
            new_parts = self._publish_parts(rec, sdir, meta, st, tid, include_world=include_world, pv=pv)
            fresh = self._read_state(rec, force=True)
            if lock_active(fresh):
                for k in ("pk", "cl", "w"):
                    if new_parts.get(k):
                        delete_blob(self._hook(rec), self._key(rec), new_parts[k])
                raise SharedError("Someone started hosting while publishing. Nothing was changed.")
            fresh.update(new_parts)
            self._write_state(rec, fresh)
            for k in ("pk", "cl", "w"):
                if new_parts.get(k) and old.get(k) and old[k] != new_parts[k]:
                    delete_blob(self._hook(rec), self._key(rec), old[k])
            rec["pv"] = pv
            self.api._write_json(os.path.join(self._host_dir, f"{rec['id']}.json"), rec)
            self.api._update_task(tid, status=f"Published version {pv}", progress=100)

        return self._task(f"Publish server: {rec['name']}", job, busy_key=f"sid:{server_id}")

    def host_pull_world(self, server_id):
        rec = self._host_record(server_id)
        if not rec:
            return {"ok": False, "error": "Only the owner can do this"}
        sdir = self._server_dir(rec["local_server"])
        if rec["local_server"] in self.api._server_mgr.get_running_hosted_servers():
            return {"ok": False, "error": "Stop your local server first"}

        def job(tid):
            st = self._read_state(rec, force=True)
            if not st.get("w"):
                raise SharedError("There is no saved world yet")
            tmp = self._tmp_file(".zip")
            try:
                download_blob(self._hook(rec), self._key(rec), st["w"], tmp, self._progress(tid, 5, 80, "Downloading world"))
                props = read_server_properties(os.path.join(sdir, "server.properties"))
                level = self.api._safe_name(props.get("level-name", "world")) or "world"
                stamp = time.strftime("%Y%m%d-%H%M%S")
                for d in self._world_dirs(sdir, level):
                    os.replace(os.path.join(sdir, d), os.path.join(sdir, f"{d}.before-download-{stamp}"))
                self.api._update_task(tid, status="Extracting world...", progress=85)
                stage = os.path.join(sdir, f".pull-{stamp}")
                self._safe_extract(tmp, stage)
                for entry in os.listdir(stage):
                    os.replace(os.path.join(stage, entry), os.path.join(sdir, entry))
                _force_rmtree(stage)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    log_swallowed("Could not remove temp world zip", expected=True)

        return self._task(f"Download shared world: {rec['name']}", job, busy_key=f"sid:{server_id}")

    def host_unshare(self, server_id):
        rec = self._host_record(server_id)
        if not rec:
            return {"ok": False, "error": "Only the owner can do this"}

        def job(tid):
            st = {}
            try:
                st = self._read_state(rec, force=True)
            except SharedError:
                log_swallowed("State unreadable while unsharing", expected=False)
            if lock_active(st):
                raise SharedError("Someone is hosting it right now. Try again when it is offline.")
            hook, key = self._hook(rec), self._key(rec)
            for k in ("pk", "cl", "w"):
                if st.get(k):
                    self.api._update_task(tid, status=f"Deleting {k}...", progress=40)
                    delete_blob(hook, key, st[k])
            hook.delete(rec["msg"])
            try:
                os.remove(os.path.join(self._host_dir, f"{rec['id']}.json"))
            except OSError:
                log_swallowed("Could not delete host record", expected=False)
            self._save_joined([r for r in self._joined() if r.get("id") != server_id])

        return self._task(f"Stop sharing: {rec['name']}", job, busy_key=f"sid:{server_id}")

    def _join_record(self, rec):
        recs = [r for r in self._joined() if r.get("id") != rec["id"]]
        keep = next((r for r in self._joined() if r.get("id") == rec["id"]), {})
        recs.append({
            "id": rec["id"], "name": rec["name"], "hook": rec["hook"], "msg": rec["msg"], "key": rec["key"], "pub": rec["pub"],
            "memory_mb": int(keep.get("memory_mb") or 0), "client_instance": keep.get("client_instance", ""),
            "client_ver": int(keep.get("client_ver") or 0), "pv_seen": int(keep.get("pv_seen") or 0),
            "joined_at": int(keep.get("joined_at") or time.time()),
        })
        self._save_joined(recs)

    def join(self, code):
        try:
            rec = decode_code(code)
            self._read_state(rec, force=True)
        except SharedError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:
            return {"ok": False, "error": f"Could not reach Discord: {e}"}
        self._join_record(rec)
        return {"ok": True, "id": rec["id"], "name": rec["name"]}

    def remove(self, server_id):
        with self._lock:
            if self._session and self._session.get("id") == server_id:
                return {"ok": False, "error": "Stop hosting it first"}
        self._save_joined([r for r in self._joined() if r.get("id") != server_id])
        return {"ok": True}

    def set_memory(self, server_id, memory_mb):
        mb = max(1024, min(int(memory_mb or 0), int(psutil.virtual_memory().total / 1048576) - 1024))
        self._update_record(server_id, memory_mb=mb)
        return {"ok": True, "memory_mb": mb}

    def list(self):
        recs = self._joined()
        owned = {r["id"] for r in self._host_records()}
        results = {}

        def fetch(r):
            try:
                results[r["id"]] = (self._read_state(r), "")
            except Exception as e:
                results[r["id"]] = ({}, str(e))

        threads = [threading.Thread(target=fetch, args=(r,), daemon=True) for r in recs]
        for t in threads:
            t.start()
        for t in threads:
            t.join(20)
        with self._lock:
            sess = dict(self._session) if self._session else None
        pc = self._pc_id()
        total_mb = int(psutil.virtual_memory().total / 1048576)
        out = []
        for r in recs:
            st, err = results.get(r["id"], ({}, "Timed out"))
            lk = st.get("lk") if lock_active(st) else None
            mine = bool(lk and lk.get("p") == pc)
            hosting = bool(sess and sess.get("id") == r["id"])
            status = "offline"
            if hosting:
                status = sess.get("status", "starting")
            elif lk:
                status = lk.get("st") or "online"
            rec_ram = int(st.get("ram") or 4096)
            mem = int(r.get("memory_mb") or 0) or min(rec_ram, max(1024, total_mb - 4096))
            inst = r.get("client_instance") or ""
            inst_ok = bool(inst) and os.path.isdir(self.api._instance_path(inst))
            out.append({
                "id": r["id"],
                "name": r["name"],
                "owner": r["id"] in owned,
                "error": err,
                "status": status,
                "host_name": (lk or {}).get("n", ""),
                "hosting_here": hosting,
                "locked_by_me_elsewhere": mine and not hosting,
                "address": (sess or {}).get("address") if hosting else (lk or {}).get("a", ""),
                "players": sorted((sess or {}).get("players") or []) if hosting else (lk or {}).get("pl", []),
                "since": (lk or {}).get("s", 0),
                "world_size": int(st.get("ws") or 0),
                "world_time": int(st.get("wt") or 0),
                "has_world": bool(st.get("w")),
                "has_client": bool(st.get("cl")),
                "client_ver": int(st.get("cv") or 0),
                "client_instance": inst if inst_ok else "",
                "client_outdated": bool(st.get("cl")) and (not inst_ok or int(r.get("client_ver") or 0) != int(st.get("cv") or 0)),
                "mc": st.get("mc", ""),
                "loader": st.get("ld", ""),
                "recommended_ram": rec_ram,
                "memory_mb": mem,
                "max_ram": max(1024, total_mb - 1024),
                "total_ram": total_mb,
                "session_error": (sess or {}).get("error", "") if hosting else "",
            })
        return {"ok": True, "servers": out, "session": self._session_public()}

    def _session_public(self):
        with self._lock:
            s = self._session
            if not s:
                return None
            return {"id": s["id"], "name": s["name"], "status": s.get("status"), "address": s.get("address", ""),
                    "players": sorted(s.get("players") or []), "started": s.get("started", 0), "error": s.get("error", "")}

    def is_busy(self):
        with self._lock:
            return bool(self._session)

    def _set_session(self, **kw):
        with self._lock:
            if self._session is not None:
                self._session.update(kw)

    def _save_session_file(self):
        with self._lock:
            s = self._session
            data = {"id": s["id"], "dir": s["dir"], "level": s.get("level", "world"), "started": s.get("started", 0),
                    "rcon_port": s.get("rcon_port", 0), "rcon_pass": s.get("rcon_pass", ""), "pid": s.get("pid", 0)} if s else None
        if data:
            self.api._write_json(self._session_path, data)
        else:
            try:
                os.remove(self._session_path)
            except OSError:
                pass

    def _lan_address(self, port):
        ip = ""
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                probe.connect(("8.8.8.8", 80))
                ip = probe.getsockname()[0]
            finally:
                probe.close()
        except OSError:
            ip = ""
        if not ip or ip.startswith("127."):
            try:
                ip = socket.gethostbyname(socket.gethostname())
            except OSError:
                ip = "127.0.0.1"
        return f"{ip}:{port}"

    def _lock_payload(self, status, address="", players=None, since=None):
        return {"n": self._display_name(), "p": self._pc_id(), "a": address, "st": status,
                "s": int(since or time.time()), "h": int(time.time()), "pl": sorted(players or [])[:20]}

    def _cached_core(self, manifest, tid):
        sm = self.api._server_mgr
        key = self.api._safe_name(f"{manifest['loader']}-{manifest['mc']}-{manifest.get('lv') or 'latest'}") or "core"
        core = os.path.join(self.api._app_dir, "cache", "srvcore", key)
        if os.path.isfile(os.path.join(core, ".ok")):
            return core
        if os.path.isdir(core):
            _force_rmtree(core)
        os.makedirs(core, exist_ok=True)
        java_exe = sm._resolve_server_java(manifest["mc"], "", tid)
        sm._install_server_core(core, manifest["loader"], manifest["mc"], manifest.get("lv") or "", java_exe, tid)
        with open(os.path.join(core, ".ok"), "w", encoding="utf-8") as f:
            f.write(str(int(time.time())))
        return core

    def _fetch_mod(self, mod, dest_dir):
        cache = os.path.join(self.api._app_dir, "cache", "jars")
        os.makedirs(cache, exist_ok=True)
        sha1 = mod.get("s1") or ""
        cached = os.path.join(cache, f"{sha1}.jar") if re.fullmatch(r"[0-9a-f]{40}", sha1) else ""
        hashes = {"sha1": sha1, "sha512": mod.get("s5") or ""}
        if cached and os.path.isfile(cached) and self.api._file_matches_hashes(cached, hashes):
            shutil.copy2(cached, os.path.join(dest_dir, mod["f"]))
            return
        target = cached or os.path.join(dest_dir, mod["f"])
        self.api._download_url_with_retries(mod["u"], target, expected_hashes=hashes)
        if cached:
            shutil.copy2(cached, os.path.join(dest_dir, mod["f"]))

    def host_start(self, server_id):
        try:
            rec = self._record(server_id)
        except SharedError as e:
            return {"ok": False, "error": str(e)}
        with self._lock:
            if self._session:
                return {"ok": False, "error": f"You are already hosting {self._session['name']}"}
        try:
            st0 = self._read_state(rec, force=True)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        lk0 = st0.get("lk") if lock_active(st0) else None
        if lk0 and lk0.get("p") != self._pc_id():
            return {"ok": False, "error": f"{lk0.get('n') or 'Someone'} is already hosting it" + (f" at {lk0.get('a')}" if lk0.get("a") else "")}
        playit = self.api._server_mgr.get_playit_status(True)
        has_playit = playit.get("stage") in ("ready", "stopped")
        if has_playit:
            port = int(playit.get("local_port") or 25565)
            address = playit.get("address", "")
        else:
            port = 25565
            address = self._lan_address(port)
        if not _port_free(port):
            return {"ok": False, "error": f"Port {port} is already in use. Close any other Minecraft server first."}
        sess_dir = os.path.join(self.api._app_dir, "cache", "." + secrets.token_hex(8))
        with self._lock:
            self._session = {"id": server_id, "name": rec["name"], "dir": sess_dir, "status": "starting",
                             "players": set(), "started": 0, "address": address, "error": "",
                             "proc": None, "stop_requested": False, "level": "world"}

        def job(tid):
            hook, key = self._hook(rec), self._key(rec)
            acquired = False
            starting_hb = threading.Event()

            def starting_heartbeat():
                while not starting_hb.wait(HEARTBEAT_SECS):
                    try:
                        self._set_lock(rec, "starting", only_if_session_status="starting")
                    except Exception:
                        log_swallowed("Shared server starting heartbeat failed", expected=True)
            try:
                self.api._update_task(tid, status="Checking that nobody else is hosting...", progress=2)
                st = self._read_state(rec, force=True)
                if lock_active(st) and (st.get("lk") or {}).get("p") != self._pc_id():
                    lk = st["lk"]
                    raise SharedError(f"{lk.get('n') or 'Someone'} is already hosting it" + (f" at {lk.get('a')}" if lk.get("a") else ""))
                if lock_active(st) and (st.get("lk") or {}).get("st") == "pending":
                    raise SharedError("Your previous session has not finished saving. Restart the launcher to finish it.")
                if not st.get("pk"):
                    raise SharedError("The owner has not published this server yet")
                st["lk"] = self._lock_payload("starting")
                with self._state_lock:
                    self._write_state(rec, st)
                acquired = True
                time.sleep(3)
                again = self._read_state(rec, force=True)
                if (again.get("lk") or {}).get("p") != self._pc_id():
                    acquired = False
                    raise SharedError("Someone else pressed Host at the same time. Try again in a minute.")
                threading.Thread(target=starting_heartbeat, daemon=True).start()

                os.makedirs(sess_dir, exist_ok=True)
                _hide_path(sess_dir)
                self._save_session_file()

                pkg = os.path.join(sess_dir, ".pkg")
                download_blob(hook, key, st["pk"], pkg, self._progress(tid, 4, 12, "Downloading server package"))
                manifest = self._open_package(rec, pkg)
                if int(manifest.get("pv") or 0) < int(rec.get("pv_seen") or 0):
                    raise SharedError("This server package is older than one you already used. Refusing it.")
                self._update_record(server_id, pv_seen=int(manifest.get("pv") or 0))

                self.api._update_task(tid, status="Preparing the server files...", progress=14)
                core = self._cached_core(manifest, tid)
                shutil.copytree(core, sess_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".ok"))
                self._open_package(rec, pkg, extract_to=sess_dir)
                os.remove(pkg)

                mods = manifest.get("mods") or []
                mods_dir = os.path.join(sess_dir, "mods")
                os.makedirs(mods_dir, exist_ok=True)
                for i, mod in enumerate(mods):
                    self.api._update_task(tid, status=f"Downloading mods ({i + 1}/{len(mods)})...", progress=30 + int(30 * (i + 1) / max(1, len(mods))))
                    self._fetch_mod(mod, mods_dir)

                level = manifest.get("level") or "world"
                self._set_session(level=level)
                self._save_session_file()
                if st.get("w"):
                    wzip = os.path.join(sess_dir, ".world.zip")
                    download_blob(hook, key, st["w"], wzip, self._progress(tid, 62, 85, "Downloading world"))
                    self.api._update_task(tid, status="Extracting world...", progress=86)
                    self._safe_extract(wzip, sess_dir)
                    os.remove(wzip)

                props = dict(manifest.get("props") or {})
                props.update(FORCED_PROPS)
                rcon_port, rcon_pass = _free_local_port(), secrets.token_urlsafe(24)
                props.update({"server-port": str(port), "level-name": level, "enable-rcon": "true",
                              "rcon.port": str(rcon_port), "rcon.password": rcon_pass})
                self._set_session(rcon_port=rcon_port, rcon_pass=rcon_pass)
                write_server_properties(os.path.join(sess_dir, "server.properties"), props)
                with open(os.path.join(sess_dir, "eula.txt"), "w", encoding="utf-8") as f:
                    f.write("eula=true\n")
                with open(os.path.join(sess_dir, "ops.json"), "w", encoding="utf-8") as f:
                    f.write("[]")

                if has_playit and not self.api._server_mgr.is_playit_running():
                    self.api._update_task(tid, status="Starting playit...", progress=88)
                    self.api._server_mgr.start_playit()

                mem = int(rec.get("memory_mb") or 0) or min(int(manifest.get("ram") or 4096), max(1024, int(psutil.virtual_memory().total / 1048576) - 4096))
                meta = {"memory_mb": mem, "jvm_args": manifest.get("jvm") or ""}
                sm = self.api._server_mgr
                java_exe = sm._resolve_server_java(manifest["mc"], "", tid)
                cmd = sm._build_server_launch_cmd(sess_dir, meta, java_exe)
                self.api._update_task(tid, status="Starting the server...", progress=90)
                proc = subprocess.Popen(cmd, cwd=sess_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8", errors="replace", creationflags=self.api._create_no_window)
                self._set_session(proc=proc, started=int(time.time()), pid=proc.pid)
                self._save_session_file()
                tail = deque(maxlen=300)
                watcher = threading.Thread(target=self._watch, args=(rec, proc, tail), daemon=True)
                watcher.start()

                deadline = time.time() + 900
                while time.time() < deadline:
                    with self._lock:
                        status = (self._session or {}).get("status")
                    if status != "starting" or proc.poll() is not None:
                        break
                    time.sleep(1)
                with self._lock:
                    status = (self._session or {}).get("status")
                if status != "online":
                    if proc.poll() is None:
                        raise SharedError("The server took more than 15 minutes to start. Try again, or give it more RAM.")
                    watcher.join(5)
                    raise SharedError(start_failure_reason(list(tail), proc.returncode, bool(mods)))
                self.api._update_task(tid, status=f"Online at {(self._session or {}).get('address', '')}", progress=100)
            except Exception:
                with self._lock:
                    proc = (self._session or {}).get("proc")
                if proc and proc.poll() is None:
                    try:
                        proc.kill()
                    except Exception:
                        log_swallowed("Could not kill failed shared server", expected=True)
                    try:
                        proc.wait(30)
                    except Exception:
                        log_swallowed("Shared server did not exit", expected=True)
                if acquired:
                    try:
                        self._release_lock(rec)
                    except Exception:
                        log_swallowed("Could not release shared lock after failed start", expected=False)
                _force_rmtree(sess_dir)
                with self._lock:
                    self._session = None
                self._save_session_file()
                raise
            finally:
                starting_hb.set()

        return self._task(f"Host: {rec['name']}", job, busy_key=f"sid:{server_id}")

    def _watch(self, rec, proc, tail):
        join_re = re.compile(r"\]: ([A-Za-z0-9_]{1,16})(?:\[[^\]]*\])? joined the game")
        left_re = re.compile(r"\]: ([A-Za-z0-9_]{1,16}) left the game")
        done_re = re.compile(r"\]: Done \(")
        stop_hb = threading.Event()

        def heartbeat():
            last_snap = time.time()
            while not stop_hb.wait(HEARTBEAT_SECS):
                with self._lock:
                    s = self._session
                    if not s or s.get("status") != "online":
                        continue
                try:
                    self._set_lock(rec, "online", only_if_session_status="online")
                except Exception:
                    log_swallowed("Shared server heartbeat failed", expected=False)
                if time.time() - last_snap >= SNAPSHOT_SECS:
                    last_snap = time.time()
                    try:
                        self._snapshot(rec, proc)
                    except Exception:
                        log_swallowed("Shared server snapshot failed", expected=False)

        hb = threading.Thread(target=heartbeat, daemon=True)
        hb.start()
        try:
            for line in proc.stdout:
                line = line.rstrip("\r\n")
                tail.append(line)
                if self._line_hook:
                    self._line_hook(line)
                if "Saved the game" in line or "Saved the world" in line:
                    self._set_session(saved_at=time.time())
                m = join_re.search(line)
                if m:
                    with self._lock:
                        if self._session:
                            self._session["players"].add(m.group(1))
                    self._push_state_soon(rec)
                    continue
                m = left_re.search(line)
                if m:
                    with self._lock:
                        if self._session:
                            self._session["players"].discard(m.group(1))
                    self._push_state_soon(rec)
                    continue
                if done_re.search(line):
                    with self._lock:
                        was = (self._session or {}).get("status")
                    if was == "starting":
                        addr = self.api._server_mgr.get_playit_status(True).get("address", "")
                        self._set_session(status="online", address=addr or (self._session or {}).get("address", ""), started=int(time.time()))
                        self._push_state_soon(rec, delay=0)
            proc.wait()
        finally:
            stop_hb.set()
        with self._lock:
            s = self._session
            requested = bool(s and s.get("stop_requested"))
            was_online = bool(s and s.get("status") in ("online", "saving"))
        if not requested and proc.returncode not in (0, None):
            app_log.log.warning("Shared server exited with code %s. Last lines:\n%s", proc.returncode, "\n".join(list(tail)[-15:]))
        if was_online and not requested:
            self._finish_session(rec, crashed=True)

    def _push_state_soon(self, rec, delay=1.5):
        def push():
            time.sleep(delay)
            try:
                self._set_lock(rec, "online", only_if_session_status="online")
            except Exception:
                log_swallowed("Could not update shared server status", expected=False)

        threading.Thread(target=push, daemon=True).start()

    def _send(self, proc, cmd):
        try:
            proc.stdin.write(cmd + "\n")
            proc.stdin.flush()
            return True
        except Exception:
            return False

    def _snapshot(self, rec, proc):
        if not self._world_lock.acquire(blocking=False):
            return
        try:
            self._snapshot_locked(rec, proc)
        finally:
            self._world_lock.release()

    def _snapshot_locked(self, rec, proc):
        with self._lock:
            s = self._session
            if not s or s.get("status") != "online" or s.get("stop_requested"):
                return
            sdir, level = s["dir"], s.get("level", "world")
        self._set_session(saved_at=0)
        self._send(proc, "save-off")
        self._send(proc, "save-all flush")
        for _ in range(60):
            if (self._session or {}).get("saved_at"):
                break
            time.sleep(1)
        tmp = os.path.join(sdir, ".snap.zip")
        try:
            size = self._zip_world(sdir, level, tmp)
        finally:
            self._send(proc, "save-on")
        if size and not (self._session or {}).get("stop_requested"):
            self._replace_world(rec, tmp, size, keep_lock=True)
        try:
            os.remove(tmp)
        except OSError:
            log_swallowed("Could not remove snapshot zip", expected=True)

    def _replace_world(self, rec, zip_path, size, keep_lock):
        hook, key = self._hook(rec), self._key(rec)
        new_idx = upload_blob(hook, key, zip_path, "world")
        old = {}

        def fn(st):
            old["w"] = st.get("w")
            st["w"], st["ws"], st["wt"], st["wv"] = new_idx, size, int(time.time()), int(st.get("wv") or 0) + 1
            if not keep_lock and (st.get("lk") or {}).get("p") == self._pc_id():
                st.pop("lk", None)
            return st

        try:
            self._mutate_state(rec, fn)
        except Exception:
            delete_blob(hook, key, new_idx)
            raise
        if old.get("w") and old["w"] != new_idx:
            delete_blob(hook, key, old["w"])

    def host_stop(self, server_id):
        with self._lock:
            s = self._session
            if not s or s.get("id") != server_id:
                return {"ok": False, "error": "You are not hosting this server"}
            if s.get("status") == "starting":
                return {"ok": False, "error": "Wait until it finishes starting"}
            if s.get("stop_requested"):
                return {"ok": True, "already": True}
            s["stop_requested"] = True
        rec = self._record(server_id)

        def job(tid):
            self._finish_session(rec, tid=tid)

        return self._task(f"Stop and save: {rec['name']}", job, busy_key=f"stop:{server_id}")

    def _finish_session(self, rec, tid=None, crashed=False):
        def upd(status, pct):
            if tid:
                self.api._update_task(tid, status=status, progress=pct)

        with self._lock:
            s = self._session
            if not s or s.get("finishing"):
                return
            s["finishing"] = True
            s["stop_requested"] = True
            proc, sdir, level = s.get("proc"), s["dir"], s.get("level", "world")
        self._set_session(status="saving")
        try:
            self._set_lock(rec, "saving")
        except Exception:
            log_swallowed("Could not mark shared server as saving", expected=False)
        if proc and proc.poll() is None:
            upd("Stopping the server (saving the world)...", 10)
            self._send(proc, "stop")
            try:
                proc.wait(240)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(30)
        self._world_lock.acquire()
        try:
            for attempt in range(3):
                try:
                    upd("Packing the world...", 30)
                    tmp = os.path.join(sdir, ".final.zip")
                    size = self._zip_world(sdir, level, tmp)
                    if size:
                        upd("Uploading the world to Discord...", 50)
                        self._replace_world(rec, tmp, size, keep_lock=False)
                    else:
                        self._release_lock(rec)
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    log_swallowed("World upload failed, retrying", expected=False)
                    time.sleep(10)
        except Exception as e:
            try:
                self._set_lock(rec, "pending")
            except Exception:
                log_swallowed("Could not mark shared world as pending", expected=False)
            self._set_session(status="pending", error=str(e), finishing=False)
            app_log.log.warning("Shared world upload failed; kept hidden for retry", exc_info=True)
            self._world_lock.release()
            raise SharedError("Could not upload the world to Discord. It stays saved; it will be uploaded when you press Retry or restart the launcher.")
        self._world_lock.release()
        upd("Removing server files from this PC...", 95)
        _force_rmtree(sdir)
        with self._lock:
            self._session = None
        self._save_session_file()

    def retry_upload(self, server_id):
        with self._lock:
            s = self._session
            if not s or s.get("id") != server_id or s.get("status") != "pending":
                return {"ok": False, "error": "Nothing to retry"}
        rec = self._record(server_id)
        return self._task(f"Upload world: {rec['name']}", lambda tid: self._finish_session(rec, tid=tid), busy_key=f"stop:{server_id}")

    def recover(self):
        data = self.api._read_json(self._session_path, None)
        if not isinstance(data, dict) or not data.get("dir"):
            return
        sdir = data["dir"]
        base = os.path.abspath(os.path.join(self.api._app_dir, "cache"))
        if not os.path.abspath(sdir).startswith(base + os.sep):
            self._save_session_file()
            return
        try:
            rec = self._record(data.get("id"))
        except SharedError:
            _force_rmtree(sdir)
            try:
                os.remove(self._session_path)
            except OSError:
                pass
            return
        live = []
        for p in psutil.process_iter(["pid", "cwd"]):
            try:
                if p.info.get("cwd") and os.path.abspath(p.info["cwd"]) == os.path.abspath(sdir):
                    live.append(p)
            except Exception:
                continue
        if live and data.get("rcon_port") and data.get("rcon_pass"):
            try:
                rcon_command(data["rcon_port"], data["rcon_pass"], "stop", timeout=15)
                psutil.wait_procs(live, timeout=180)
            except Exception:
                log_swallowed("Graceful stop over RCON failed during recovery", expected=False)
        for p in live:
            try:
                if p.is_running():
                    p.kill()
                    p.wait(20)
            except Exception:
                continue
        with self._lock:
            self._session = {"id": rec["id"], "name": rec["name"], "dir": sdir, "status": "saving", "players": set(),
                             "started": data.get("started", 0), "address": "", "error": "", "proc": None,
                             "stop_requested": True, "level": data.get("level", "world")}
        has_world = os.path.isdir(sdir) and bool(self._world_dirs(sdir, data.get("level", "world")))

        def job(tid):
            if has_world:
                self._finish_session(rec, tid=tid)
            else:
                try:
                    self._release_lock(rec)
                finally:
                    _force_rmtree(sdir)
                    with self._lock:
                        self._session = None
                    self._save_session_file()

        self._task(f"Finish saving: {rec['name']}", job, busy_key=f"stop:{rec['id']}")

    def shutdown(self, timeout=600):
        with self._lock:
            s = self._session
            if not s:
                return
            sid = s["id"]
            online = s.get("status") in ("online", "starting")
        if online:
            try:
                self._finish_session(self._record(sid))
            except Exception:
                log_swallowed("Shared server save on exit failed", expected=False)

    def play(self, server_id):
        try:
            rec = self._record(server_id)
            st = self._read_state(rec, force=True)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        with self._lock:
            sess = self._session if self._session and self._session.get("id") == server_id else None
        if sess:
            address = "127.0.0.1:" + str(self.api._server_mgr.get_playit_status().get("local_port") or 25565)
        else:
            lk = st.get("lk") if lock_active(st) else None
            if not lk or lk.get("st") != "online" or not lk.get("a"):
                return {"ok": False, "error": "The server is offline"}
            address = lk["a"]
        if not st.get("cl"):
            return {"ok": True, "instance": "", "address": address, "name": rec["name"]}
        inst = rec.get("client_instance") or ""
        if inst and os.path.isdir(self.api._instance_path(inst)) and int(rec.get("client_ver") or 0) == int(st.get("cv") or 0):
            return {"ok": True, "instance": inst, "address": address, "name": rec["name"]}

        def job(tid):
            tmp = self._tmp_file(".mrpack")
            new_name = self.api._safe_name(f"{rec['name']} new {secrets.token_hex(2)}")
            new_dir = self.api._instance_path(new_name)
            try:
                download_blob(self._hook(rec), self._key(rec), st["cl"], tmp, self._progress(tid, 2, 20, "Downloading the modpack"))
                self.api._execute_modpack_import(source=tmp, inst_dir=new_dir, tid=tid)
                old = rec.get("client_instance") or ""
                old_dir = self.api._instance_path(old) if old else ""
                final = old if old and os.path.isdir(old_dir) else self._free_instance_name(rec["name"])
                if old and os.path.isdir(old_dir):
                    for keep in ("saves", "screenshots", "options.txt", "optionsof.txt", "servers.dat", "journeymap", "xaero", "XaeroWaypoints"):
                        src = os.path.join(old_dir, keep)
                        if os.path.exists(src):
                            dst = os.path.join(new_dir, keep)
                            if os.path.isdir(dst):
                                _force_rmtree(dst)
                            elif os.path.exists(dst):
                                os.remove(dst)
                            shutil.move(src, dst)
                    _force_rmtree(old_dir)
                cfg_p = os.path.join(new_dir, "config.json")
                cfg = self.api._read_json(cfg_p, {})
                cfg["name"] = final
                cfg["shared_server_id"] = rec["id"]
                self.api._write_json(cfg_p, cfg)
                os.replace(new_dir, self.api._instance_path(final))
                self._update_record(rec["id"], client_instance=final, client_ver=int(st.get("cv") or 0))
                self.api._update_task(tid, status="Ready", progress=100, result_path=final, instance=final)
            except Exception:
                if os.path.isdir(new_dir):
                    _force_rmtree(new_dir)
                raise
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

        res = self._task(f"Install modpack: {rec['name']}", job, busy_key=f"play:{server_id}", cancellable=True)
        if res.get("ok"):
            res.update({"installing": True, "address": address, "name": rec["name"]})
        return res

    def _free_instance_name(self, base):
        base = self.api._safe_name(base) or "Shared server"
        name, n = base, 2
        while os.path.exists(self.api._instance_path(name)):
            name = f"{base} ({n})"
            n += 1
        return name
