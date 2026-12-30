import hashlib
import json
import os
import re
import threading
import time
import uuid
import zipfile
import zlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import app_log
from app_log import swallowed as log_swallowed

from . import shared_servers as ss

SYNC_PREFIX = "DLSYNC-"
SYNC_RE = re.compile(r"DLSYNC-([A-Za-z0-9_-]{20,})")
PACK_FOLDERS = ["mods", "config", "defaultconfigs", "shaderpacks", "resourcepacks"]
WATCH_FOLDERS = ("mods", "shaderpacks", "resourcepacks")


def encode_sync_code(rec):
    payload = {"v": 1, "i": rec["id"], "n": rec["name"], "w": rec["hook"], "m": rec["msg"], "k": rec["key"], "p": rec["pub"]}
    return SYNC_PREFIX + ss._b64e(zlib.compress(json.dumps(payload, separators=(",", ":")).encode("utf-8"), 9))


def decode_sync_code(text):
    m = SYNC_RE.search(re.sub(r"\s+", "", str(text or "")))
    if not m:
        raise ss.SharedError("That is not an auto-updating pack code (they start with DLSYNC-)")
    try:
        data = json.loads(zlib.decompress(ss._b64d(m.group(1))).decode("utf-8"))
    except Exception:
        raise ss.SharedError("The code is incomplete or damaged. Copy it again.")
    if data.get("v") != 1 or not all(data.get(k) for k in ("i", "n", "w", "m", "k", "p")):
        raise ss.SharedError("This code is from a newer launcher version. Update the launcher.")
    if not ss.WEBHOOK_RE.match(data["w"]):
        raise ss.SharedError("The code is damaged")
    return {"id": data["i"], "name": data["n"], "hook": data["w"], "msg": str(data["m"]), "key": data["k"], "pub": data["p"]}


def render_pack_state(name, st):
    lines = [f"## 📦 {name}"]
    if st.get("pv"):
        lines.append(f"Versión **{st['pv']}** · {st.get('c', 0)} archivos · actualizada <t:{int(st.get('t') or time.time())}:R>")
        lines.append("Se actualiza sola en el launcher de todos los que tengan el código.")
    else:
        lines.append("Preparando...")
    packed = ss._b64e(zlib.compress(json.dumps(st, separators=(",", ":")).encode("utf-8"), 9))
    lines.append(f"-# Daniel's Launcher · no borres este mensaje ||dl1:{packed}||")
    return "\n".join(lines)


def _sig_payload(pack_id, pv, sha):
    return f"dlsync1|{pack_id}|{int(pv)}|{sha}".encode("utf-8")


def pack_files_of(mrpack_path):
    out = set()
    with zipfile.ZipFile(mrpack_path) as z:
        idx = json.loads(z.read("modrinth.index.json").decode("utf-8"))
        for f in idx.get("files") or []:
            if str((f.get("env") or {}).get("client") or "").lower() == "unsupported":
                continue
            p = str(f.get("path") or "").replace("\\", "/").lstrip("/")
            if p:
                out.add(p)
        for n in z.namelist():
            for pref in ("overrides/", "client-overrides/"):
                if n.startswith(pref) and not n.endswith("/") and len(n) > len(pref):
                    out.add(n[len(pref):])
    return out


class PackSyncMixin:
    @property
    def _pack_keys_dir(self):
        return os.path.join(self._app_dir, "shared_host", "packs")

    def _pack_cfg(self, name):
        p = os.path.join(self._instance_path(name), "config.json")
        if not os.path.isfile(p):
            raise ss.SharedError("Instance not found")
        return p, self._read_json(p, {})

    def _pack_owner_rec(self, pack_id):
        rec = self._read_json(os.path.join(self._pack_keys_dir, f"{pack_id}.json"), None)
        return rec if isinstance(rec, dict) and rec.get("priv") else None

    def _pack_fingerprint(self, inst_dir):
        h = hashlib.sha1()
        for folder in WATCH_FOLDERS:
            base = os.path.join(inst_dir, folder)
            if not os.path.isdir(base):
                continue
            for root, _d, files in os.walk(base):
                for fn in sorted(files):
                    if fn.endswith(".disabled"):
                        continue
                    full = os.path.join(root, fn)
                    h.update(f"{os.path.relpath(full, inst_dir)}|{os.path.getsize(full)}\n".encode("utf-8"))
        return h.hexdigest()

    def _pack_state(self, rec):
        msg = ss.DiscordHook(rec["hook"]).get(rec["msg"])
        if msg is None:
            raise ss.SharedError("The pack message was deleted from Discord. Ask the owner for a new code.")
        st = ss.parse_state(msg.get("content", ""))
        if not st:
            raise ss.SharedError("The pack message in Discord is damaged")
        return st

    def _pack_fetch(self, rec, dest):
        st = self._pack_state(rec)
        if not st.get("b"):
            raise ss.SharedError("The owner has not published this pack yet")
        ss.download_blob(ss.DiscordHook(rec["hook"]), ss._b64d(rec["key"]), st["b"], dest)
        sha = ss._sha256_file(dest)
        try:
            Ed25519PublicKey.from_public_bytes(ss._b64d(rec["pub"])).verify(ss._b64d(st.get("g") or ""), _sig_payload(rec["id"], st.get("pv"), sha))
        except (InvalidSignature, ValueError):
            raise ss.SharedError("This pack update was NOT made by the pack owner. Refusing it.")
        return st

    def _pack_task(self, name, label, fn):
        busy = self.__dict__.setdefault("_pack_busy", set())
        with self._lock:
            if name in busy:
                return {"ok": False, "error": "Already working on this pack"}
            busy.add(name)
        tid = self._create_task(label)

        def worker():
            try:
                fn(tid)
                self._finish_task(tid)
            except ss.SharedError as e:
                self._finish_task(tid, error=str(e))
            except Exception as e:
                app_log.get().warning("Pack sync task failed: %s", label, exc_info=True)
                self._finish_task(tid, error=str(e))
            finally:
                with self._lock:
                    busy.discard(name)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def _pack_publish_version(self, rec, name, tid):
        inst_dir, cfg, mc_v, ldr, lv = self._instance_pack_info(name)
        hook, key = ss.DiscordHook(rec["hook"]), ss._b64d(rec["key"])
        st = self._pack_state(rec)
        pv = int(st.get("pv") or 0) + 1
        tmp = os.path.join(self._app_dir, "cache", f".pack-{uuid.uuid4().hex[:8]}.mrpack")
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        try:
            self._update_task(tid, status="Packing the modpack...", progress=10)
            fp = self._pack_fingerprint(inst_dir)
            self._build_mrpack(inst_dir, cfg, mc_v, ldr, lv, PACK_FOLDERS, False, False, False, tmp, rec["name"], str(pv))
            sha = ss._sha256_file(tmp)
            count = len(pack_files_of(tmp))
            priv = Ed25519PrivateKey.from_private_bytes(ss._b64d(rec["priv"]))
            idx = ss.upload_blob(hook, key, tmp, "modpack", lambda d, t: self._update_task(tid, status=f"Uploading ({d}/{t})", progress=30 + int(60 * d / max(1, t))))
        finally:
            for p in (tmp, tmp + ".part"):
                if os.path.exists(p):
                    os.remove(p)
        old = st.get("b")
        new_st = {"v": 1, "pv": pv, "b": idx, "g": ss._b64e(priv.sign(_sig_payload(rec["id"], pv, sha))), "t": int(time.time()), "c": count, "mc": mc_v, "ld": ldr}
        hook.edit(rec["msg"], render_pack_state(rec["name"], new_st))
        if old and old != idx:
            ss.delete_blob(hook, key, old)
        cfg_p, cfg = self._pack_cfg(name)
        cfg["pack_sync"] = {"id": rec["id"], "owner": True, "ver": pv, "fp": fp}
        self._write_json(cfg_p, cfg)
        return pv

    def pack_share(self, name, webhook_url):
        try:
            _p, cfg = self._pack_cfg(name)
            hook = ss.DiscordHook(webhook_url)
        except ss.SharedError as e:
            return {"ok": False, "error": str(e)}
        if (cfg.get("pack_sync") or {}).get("id"):
            return {"ok": False, "error": "This instance is already linked to an auto-updating pack"}

        def job(tid):
            self._update_task(tid, status="Checking the Discord webhook...", progress=3)
            hook.info()
            priv = Ed25519PrivateKey.generate()
            rec = {
                "id": uuid.uuid4().hex[:16],
                "name": name,
                "hook": hook.base,
                "msg": "",
                "key": ss._b64e(AESGCM.generate_key(bit_length=256)),
                "priv": ss._b64e(priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())),
                "pub": ss._b64e(priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)),
                "created": int(time.time()),
            }
            rec["msg"] = hook.send(render_pack_state(name, {"v": 1}))["id"]
            os.makedirs(self._pack_keys_dir, exist_ok=True)
            self._write_json(os.path.join(self._pack_keys_dir, f"{rec['id']}.json"), rec)
            try:
                self._pack_publish_version(rec, name, tid)
            except Exception:
                hook.delete(rec["msg"])
                os.remove(os.path.join(self._pack_keys_dir, f"{rec['id']}.json"))
                raise
            self._update_task(tid, status="Shared! Send the code to your friends.", progress=100, result_path=encode_sync_code(rec))

        return self._pack_task(name, f"Share pack: {name}", job)

    def pack_publish(self, name):
        try:
            _p, cfg = self._pack_cfg(name)
        except ss.SharedError as e:
            return {"ok": False, "error": str(e)}
        rec = self._pack_owner_rec((cfg.get("pack_sync") or {}).get("id", ""))
        if not rec:
            return {"ok": False, "error": "Only the owner of this pack can publish updates"}

        def job(tid):
            pv = self._pack_publish_version(rec, name, tid)
            self._update_task(tid, status=f"Published version {pv}", progress=100)

        return self._pack_task(name, f"Publish pack: {name}", job)

    def pack_unshare(self, name):
        try:
            cfg_p, cfg = self._pack_cfg(name)
        except ss.SharedError as e:
            return {"ok": False, "error": str(e)}
        ps = cfg.get("pack_sync") or {}
        rec = self._pack_owner_rec(ps.get("id", ""))
        if not rec:
            cfg.pop("pack_sync", None)
            self._write_json(cfg_p, cfg)
            return {"ok": True}

        def job(tid):
            hook = ss.DiscordHook(rec["hook"])
            try:
                st = self._pack_state(rec)
                if st.get("b"):
                    ss.delete_blob(hook, ss._b64d(rec["key"]), st["b"])
            except ss.SharedError:
                log_swallowed("Pack state unreadable while unsharing", expected=False)
            hook.delete(rec["msg"])
            os.remove(os.path.join(self._pack_keys_dir, f"{rec['id']}.json"))
            _p, latest = self._pack_cfg(name)
            latest.pop("pack_sync", None)
            self._write_json(cfg_p, latest)

        return self._pack_task(name, f"Stop sharing pack: {name}", job)

    def pack_info(self, name):
        try:
            _p, cfg = self._pack_cfg(name)
        except ss.SharedError as e:
            return {"ok": False, "error": str(e)}
        ps = cfg.get("pack_sync") or {}
        if not ps.get("id"):
            return {"ok": True, "linked": False}
        rec = self._pack_owner_rec(ps["id"]) if ps.get("owner") else None
        out = {"ok": True, "linked": True, "owner": bool(rec), "ver": int(ps.get("ver") or 0), "frozen": bool(ps.get("frozen"))}
        if rec:
            out["code"] = encode_sync_code(rec)
            out["changed"] = self._pack_fingerprint(self._instance_path(name)) != ps.get("fp")
        return out

    def pack_list(self):
        out, last_hook = [], ""
        names = sorted(os.listdir(self._instances_dir), key=str.lower) if os.path.isdir(self._instances_dir) else []
        for name in names:
            info = self.pack_info(name)
            if info.get("linked"):
                out.append(dict(info, name=name))
                if info.get("owner"):
                    last_hook = self._pack_owner_rec(self._pack_cfg(name)[1]["pack_sync"]["id"])["hook"]
        return {"ok": True, "packs": out, "last_hook": last_hook}

    def pack_set_frozen(self, name, frozen):
        cfg_p, cfg = self._pack_cfg(name)
        if not cfg.get("pack_sync"):
            return {"ok": False, "error": "This instance is not an auto-updating pack"}
        cfg["pack_sync"]["frozen"] = bool(frozen)
        self._write_json(cfg_p, cfg)
        return {"ok": True}

    def _materialize_sync_code(self, text):
        rec = decode_sync_code(text)
        os.makedirs(self._temp_dir, exist_ok=True)
        out = os.path.join(self._temp_dir, f"sync_{rec['id']}_{uuid.uuid4().hex[:6]}.mrpack")
        st = self._pack_fetch(rec, out)
        self.__dict__.setdefault("_sync_sources", {})[os.path.abspath(out)] = dict(rec, ver=int(st.get("pv") or 0))
        return out

    def _pack_link_after_import(self, local_src, inst_dir):
        rec = self.__dict__.get("_sync_sources", {}).pop(os.path.abspath(local_src), None)
        if not rec:
            return
        cfg_p = os.path.join(inst_dir, "config.json")
        cfg = self._read_json(cfg_p, {})
        cfg["pack_sync"] = {k: rec[k] for k in ("id", "name", "hook", "msg", "key", "pub", "ver")}
        cfg["pack_sync"]["files"] = sorted(pack_files_of(local_src))
        self._write_json(cfg_p, cfg)

    def pack_check_update(self, name):
        try:
            _p, cfg = self._pack_cfg(name)
        except ss.SharedError:
            return {"ok": True}
        ps = cfg.get("pack_sync") or {}
        if not ps.get("hook") or ps.get("owner") or ps.get("frozen") or name in self.get_running_instances():
            return {"ok": True}
        try:
            st = self._pack_state(ps)
        except Exception:
            log_swallowed(f"Could not check pack updates for {name}", expected=True)
            return {"ok": True, "offline": True}
        if int(st.get("pv") or 0) <= int(ps.get("ver") or 0):
            return {"ok": True}
        return self._pack_update(name)

    def _pack_update(self, name):
        def job(tid):
            cfg_p, cfg = self._pack_cfg(name)
            ps = cfg["pack_sync"]
            inst_dir = self._instance_path(name)
            tmp = os.path.join(self._temp_dir, f"syncupd_{ps['id']}_{uuid.uuid4().hex[:6]}.mrpack")
            os.makedirs(self._temp_dir, exist_ok=True)
            try:
                self._update_task(tid, status="Downloading the new pack version...", progress=5)
                st = self._pack_fetch(ps, tmp)
                old, new = set(ps.get("files") or []), pack_files_of(tmp)
                installed_id, mc_v, ldr, lv = self._install_mrpack_safe(tmp, inst_dir, tid)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
            for rel in old - new:
                try:
                    p = self._safe_subpath(inst_dir, rel)
                    if os.path.isfile(p):
                        os.remove(p)
                except Exception:
                    log_swallowed(f"Could not remove old pack file {rel}", expected=False)
            _p, cfg = self._pack_cfg(name)
            cfg.update({"version_id": installed_id, "mc_version": mc_v, "loader": ldr, "loader_version": lv})
            cfg["pack_sync"].update({"ver": int(st.get("pv") or 0), "files": sorted(new)})
            self._write_json(cfg_p, cfg)
            mods = lambda s: {p for p in s if p.startswith("mods/")}
            added, removed = len(mods(new) - mods(old)), len(mods(old) - mods(new))
            self._update_task(tid, status=f"Updated to version {st.get('pv')}: +{added} mods, -{removed} mods", progress=100)

        return self._pack_task(name, f"Update pack: {name}", job)

    def pack_check_all(self):
        def run():
            for name in os.listdir(self._instances_dir) if os.path.isdir(self._instances_dir) else []:
                self.pack_check_update(name)

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    def _pack_after_exit(self, name):
        try:
            _p, cfg = self._pack_cfg(name)
            ps = cfg.get("pack_sync") or {}
            if ps.get("owner") and self._pack_owner_rec(ps.get("id", "")) and self._pack_fingerprint(self._instance_path(name)) != ps.get("fp"):
                with self._lock:
                    notices = self.__dict__.setdefault("_pack_notices", [])
                    if name not in notices:
                        notices.append(name)
        except Exception:
            log_swallowed(f"Could not check pack changes for {name}", expected=False)

    def pack_pop_notices(self):
        with self._lock:
            out = list(self.__dict__.get("_pack_notices", []))
            self.__dict__["_pack_notices"] = []
        return out
