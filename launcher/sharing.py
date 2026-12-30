import base64
import hashlib
import json
import os
import re
import threading
import time
import zipfile
import zlib

import requests

from app_log import swallowed as log_swallowed
from updater import USER_AGENT
from .pack_sync import SYNC_RE

MODRINTH_API = "https://api.modrinth.com/v2"
SHARE_PREFIX = "DLPACK-"
SHARE_RE = re.compile(r"DLPACK-([A-Za-z0-9_-]{8,})")
SHARE_FOLDERS = ("mods", "resourcepacks", "shaderpacks")
LOADER_DEP_KEYS = {"fabric": "fabric-loader", "quilt": "quilt-loader", "forge": "forge", "neoforge": "neoforge"}


class SharingMixin:
    def _mr_headers(self):
        return {"User-Agent": USER_AGENT}

    def _cached_sha1(self, path):
        try:
            st = os.stat(path)
        except OSError:
            return ""
        key = (path, int(st.st_mtime), int(st.st_size))
        cache = self._cache.setdefault("sha1", {})
        if key not in cache:
            cache[key] = self._file_hashes(path, ("sha1",))["sha1"]
        return cache[key]

    def _modrinth_versions_by_hash(self, sha1_list):
        out = {}
        for i in range(0, len(sha1_list), 400):
            chunk = sha1_list[i:i + 400]
            r = requests.post(f"{MODRINTH_API}/version_files", json={"hashes": chunk, "algorithm": "sha1"}, headers=self._mr_headers(), timeout=30)
            if r.status_code != 200:
                raise ValueError(f"Modrinth lookup failed (HTTP {r.status_code})")
            out.update(r.json() or {})
        return out

    def _modrinth_versions_by_id(self, ids):
        out = {}
        for i in range(0, len(ids), 150):
            chunk = ids[i:i + 150]
            r = requests.get(f"{MODRINTH_API}/versions", params={"ids": json.dumps(chunk)}, headers=self._mr_headers(), timeout=30)
            if r.status_code != 200:
                raise ValueError(f"Modrinth lookup failed (HTTP {r.status_code})")
            for v in r.json() or []:
                out[v.get("id")] = v
        return out

    def _shareable_files(self, inst_dir):
        found = []
        disabled = 0
        for folder in SHARE_FOLDERS:
            fp = os.path.join(inst_dir, folder)
            if not os.path.isdir(fp):
                continue
            for fn in sorted(os.listdir(fp), key=str.lower):
                full = os.path.join(fp, fn)
                if self._is_junk_entry(fn) or not os.path.isfile(full):
                    continue
                if fn.endswith(".disabled"):
                    disabled += 1
                    continue
                found.append((folder, fn, full))
        return found, disabled

    def _match_files_on_modrinth(self, files):
        hashes = {}
        for folder, fn, full in files:
            try:
                hashes[(folder, fn)] = self._cached_sha1(full)
            except OSError:
                log_swallowed(f"Could not hash {full}", expected=False)
        lookup = self._modrinth_versions_by_hash(sorted({h for h in hashes.values() if h}))
        matched, unmatched = [], []
        for folder, fn, full in files:
            sha1 = hashes.get((folder, fn), "")
            ver = lookup.get(sha1) if sha1 else None
            vfile = None
            if ver:
                vfile = next((f for f in (ver.get("files") or []) if (f.get("hashes") or {}).get("sha1") == sha1), None)
            if ver and vfile:
                matched.append({"folder": folder, "filename": fn, "full": full, "version": ver, "file": vfile})
            else:
                unmatched.append({"folder": folder, "filename": fn, "full": full})
        return matched, unmatched

    def _instance_pack_info(self, name):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            raise ValueError("Instance not found")
        cfg = self._read_json(os.path.join(inst_dir, "config.json"), {})
        mc_v, ldr = self._infer_loader_and_mc(cfg.get("version_id", ""), cfg)
        return inst_dir, cfg, mc_v, ldr, str(cfg.get("loader_version") or "")

    def create_share_code(self, name):
        try:
            inst_dir, cfg, mc_v, ldr, lv = self._instance_pack_info(name)
            files, disabled = self._shareable_files(inst_dir)
            matched, unmatched = self._match_files_on_modrinth(files)
        except requests.RequestException:
            return {"ok": False, "error": "Could not reach Modrinth. Check your internet connection."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

        groups = {}
        for m in matched:
            entry = m["version"]["id"]
            primary = next((f for f in (m["version"].get("files") or []) if f.get("primary")), None)
            if primary is not None and primary.get("filename") != m["file"].get("filename"):
                entry = f"{entry}|{m['file'].get('filename')}"
            groups.setdefault(m["folder"], []).append(entry)

        payload = {"v": 1, "n": name, "mc": mc_v, "l": ldr, "lv": lv, "f": groups}
        ram = int(cfg.get("memory_mb") or 0)
        if ram:
            payload["ram"] = ram
        raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        code = SHARE_PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode("ascii").rstrip("=")
        return {
            "ok": True,
            "code": code,
            "length": len(code),
            "included": {k: len(v) for k, v in groups.items()},
            "not_included": [f"{u['folder']}/{u['filename']}" for u in unmatched],
            "disabled_skipped": disabled,
        }

    def _is_share_code(self, text):
        return bool(SHARE_RE.search(str(text or "")) or SYNC_RE.search(str(text or "")))

    def _parse_share_code(self, text):
        m = SHARE_RE.search(re.sub(r"\s+", "", str(text or "")))
        if not m:
            raise ValueError("This is not a valid pack code")
        body = m.group(1)
        try:
            raw = zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            raise ValueError("The pack code is incomplete or damaged. Ask for it again and copy all of it.")
        if not isinstance(data, dict) or data.get("v") != 1 or not data.get("mc"):
            raise ValueError("This pack code was made by a newer launcher version. Update the launcher.")
        return data

    def _materialize_share_code(self, text):
        if SYNC_RE.search(re.sub(r"\s+", "", str(text or ""))):
            return self._materialize_sync_code(text)
        data = self._parse_share_code(text)
        digest = hashlib.sha1(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        os.makedirs(self._temp_dir, exist_ok=True)
        out_path = os.path.join(self._temp_dir, f"share_{digest}.mrpack")
        if os.path.isfile(out_path):
            return out_path

        groups = data.get("f") or {}
        wanted = []
        for folder, entries in groups.items():
            if folder not in SHARE_FOLDERS:
                continue
            for entry in entries or []:
                vid, _, fname = str(entry).partition("|")
                if vid:
                    wanted.append((folder, vid, fname))
        try:
            versions = self._modrinth_versions_by_id(sorted({w[1] for w in wanted}))
        except requests.RequestException:
            raise ValueError("Could not reach Modrinth. Check your internet connection.")

        files_out, missing = [], 0
        for folder, vid, fname in wanted:
            ver = versions.get(vid)
            vfiles = (ver or {}).get("files") or []
            vfile = None
            if fname:
                vfile = next((f for f in vfiles if f.get("filename") == fname), None)
            if vfile is None:
                vfile = next((f for f in vfiles if f.get("primary")), vfiles[0] if vfiles else None)
            if not vfile or not vfile.get("url"):
                missing += 1
                continue
            files_out.append({
                "path": f"{folder}/{vfile['filename']}",
                "hashes": {k: v for k, v in (vfile.get("hashes") or {}).items() if k in ("sha1", "sha512")},
                "downloads": [vfile["url"]],
                "fileSize": int(vfile.get("size") or 0),
            })

        ldr = str(data.get("l") or "vanilla").lower()
        deps = {"minecraft": str(data["mc"])}
        if ldr in LOADER_DEP_KEYS:
            deps[LOADER_DEP_KEYS[ldr]] = str(data.get("lv") or "")
        name = str(data.get("n") or "Shared Pack")[:80]
        summary = f"Shared with a pack code: {len(files_out)} files from Modrinth."
        if missing:
            summary += f" {missing} files are no longer on Modrinth and will be skipped."
        index = {
            "formatVersion": 1,
            "game": "minecraft",
            "versionId": "shared",
            "name": name,
            "summary": summary,
            "files": files_out,
            "dependencies": deps,
        }
        tmp = out_path + ".part"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("modrinth.index.json", json.dumps(index, indent=2))
            if data.get("ram"):
                z.writestr("daniels_modpack.json", json.dumps({"format": "daniels-launcher-modpack", "name": name, "recommended_ram_mb": int(data["ram"])}))
        os.replace(tmp, out_path)
        return out_path

    def _build_mrpack(self, inst_dir, cfg, mc_v, ldr, lv, folders, include_disabled, include_options, include_servers,
                      out_path, pack_name, pack_ver="1.0.0", description="", progress=None):
        if progress is None:
            def progress(**_kw):
                return None
        progress(status="Collecting files...", progress=5)
        pairs = self._collect_export_files(inst_dir, folders, include_disabled,
                                           include_options, include_servers)
        lookup_candidates = []
        for full, rel in pairs:
            top, _, rest = rel.partition("/")
            if top in SHARE_FOLDERS and rest and "/" not in rest and not rest.endswith(".disabled"):
                lookup_candidates.append((top, rest, full))

        progress(status="Looking up files on Modrinth...", progress=15)
        matched = []
        offline = False
        try:
            matched, _ = self._match_files_on_modrinth(lookup_candidates)
        except requests.RequestException:
            offline = True
            log_swallowed("Modrinth unreachable during light export", expected=False)
        matched_rel = {f"{m['folder']}/{m['filename']}": m for m in matched}

        files_out = []
        for rel, m in matched_rel.items():
            vf = m["file"]
            files_out.append({
                "path": rel,
                "hashes": {k: v for k, v in (vf.get("hashes") or {}).items() if k in ("sha1", "sha512")},
                "downloads": [vf["url"]],
                "fileSize": int(vf.get("size") or 0),
            })
        deps = {"minecraft": mc_v}
        if ldr in LOADER_DEP_KEYS:
            deps[LOADER_DEP_KEYS[ldr]] = lv
        index = {
            "formatVersion": 1,
            "game": "minecraft",
            "versionId": pack_ver,
            "name": pack_name,
            "summary": description,
            "files": files_out,
            "dependencies": deps,
        }
        meta = {
            "format": "daniels-launcher-modpack",
            "format_version": 1,
            "name": pack_name,
            "version": pack_ver,
            "recommended_ram_mb": int(cfg.get("memory_mb") or self.get_settings().get("memory_mb") or 4096),
            "exported_at": int(time.time()),
        }
        overrides = [(full, rel) for full, rel in pairs if rel not in matched_rel]
        tmp = out_path + ".part"
        total = max(1, len(overrides))
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("modrinth.index.json", json.dumps(index, indent=2))
            z.writestr("daniels_modpack.json", json.dumps(meta, indent=2))
            for idx, (full, rel) in enumerate(overrides):
                z.write(full, "overrides/" + rel)
                if idx % 20 == 0:
                    progress(status=f"Packing extra files ({idx + 1}/{total})...", progress=25 + int((idx + 1) / total * 70))
        os.replace(tmp, out_path)
        return offline

    def export_mrpack(self, payload):
        payload = dict(payload or {})
        inst_name = str(payload.get("instance_name") or "").strip()
        if not inst_name:
            return {"ok": False, "error": "Select an instance to export"}
        try:
            inst_dir, cfg, mc_v, ldr, lv = self._instance_pack_info(inst_name)
        except Exception as e:
            return {"ok": False, "error": str(e)}

        pack_name = str(payload.get("pack_name") or inst_name).strip() or inst_name
        pack_ver = str(payload.get("version") or "1.0.0").strip() or "1.0.0"
        description = str(payload.get("description") or "").strip()
        inc = dict(payload.get("include") or {})
        include_disabled = bool(inc.get("include_disabled_mods", False))

        raw_out = str(payload.get("output_path") or "").strip()
        if raw_out:
            out_path = os.path.abspath(raw_out)
            if out_path.lower().endswith(".zip"):
                out_path = out_path[:-4]
            if not out_path.lower().endswith(".mrpack"):
                out_path += ".mrpack"
        else:
            out_path = os.path.join(self._backups_dir, f"{self._safe_name(pack_name) or 'modpack'}.mrpack")
        os.makedirs(os.path.dirname(out_path), exist_ok=True)

        folders = []
        for key, names in (("mods", ["mods"]), ("config", ["config", "defaultconfigs"]), ("shaderpacks", ["shaderpacks"]),
                           ("resourcepacks", ["resourcepacks"]), ("datapacks", ["datapacks"]), ("worlds", ["saves"])):
            if bool(inc.get(key, key != "worlds")):
                folders.extend(names)

        tid = self._create_task(f"Export light pack: {pack_name}")

        def worker():
            try:
                offline = self._build_mrpack(
                    inst_dir, cfg, mc_v, ldr, lv, folders, include_disabled,
                    bool(inc.get("options", True)), bool(inc.get("servers", True)),
                    out_path, pack_name, pack_ver, description,
                    progress=lambda **kw: self._update_task(tid, **kw),
                )
                note = "Modrinth was unreachable, so every file was packed inside." if offline else ""
                self._update_task(tid, result_path=out_path, status=note or "Done")
                self._finish_task(tid)
            except Exception as e:
                try:
                    if os.path.exists(out_path + ".part"):
                        os.remove(out_path + ".part")
                except OSError:
                    log_swallowed("Could not remove partial export", expected=True)
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid, "path": out_path}
