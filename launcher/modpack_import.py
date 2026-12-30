import base64
import concurrent.futures
from io import BytesIO
import json
import os
import re
import shutil
import threading
import time
import tomllib
from urllib.parse import unquote
import uuid
import zipfile

import gdown
import minecraft_launcher_lib as mll #type: ignore
import requests

from app_log import swallowed as log_swallowed
from updater import USER_AGENT

from .file_utils import HashMismatchError


class ModpackImportMixin:
    def _resolve_modpack_source(self, raw_source, tid=None):
        s = str(raw_source or "").strip().strip('"').strip("'")
        if self._is_share_code(s):
            if tid:
                self._update_task(tid, status="Reading pack code...", progress=6)
            return self._materialize_share_code(s), True
        if s.lower().startswith("file:///"):
            s = unquote(s[8:]).replace("/", os.sep)
        elif s.lower().startswith("file://"):
            s = unquote(s[7:]).replace("/", os.sep)
        if os.path.isdir(s):
            return os.path.abspath(s), False
        if os.path.isfile(s):
            if not zipfile.is_zipfile(s):
                raise ValueError("Selected file is not a valid .zip or .mrpack archive")
            return os.path.abspath(s), False

        is_url = s.lower().startswith(("http://", "https://")) or "drive.google.com" in s.lower()
        if not is_url:
            raise ValueError(f"Modpack source not found: {s}")

        os.makedirs(self._temp_dir, exist_ok=True)
        url = s
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        if "dropbox.com" in url.lower() and "dl=0" in url.lower():
            url = url.replace("dl=0", "dl=1").replace("DL=0", "dl=1")
        ext = ".mrpack" if url.lower().split("?")[0].endswith(".mrpack") else ".zip"
        tag = tid or uuid.uuid4().hex[:8]
        local_archive = os.path.join(self._temp_dir, f"src_{tag}{ext}")
        if tid:
            self._update_task(tid, status="Downloading modpack archive...", progress=8)

        if "drive.google.com" in url.lower() or "drive.usercontent.google.com" in url.lower():
            if "drive.usercontent.google.com" in url.lower():
                m_ufid = re.search(r"[?&]id=([a-zA-Z0-9_-]+)", url)
                if m_ufid:
                    url = f"https://drive.google.com/uc?id={m_ufid.group(1)}"
            t_start = time.time()

            def gd_prog(done, total):
                if tid:
                    dt = max(0.05, time.time() - t_start)
                    pct = 8 + (int((done / total) * 20) if total else 10)
                    spd = f"{(done / 1048576) / dt:.2f} MB/s"
                    self._update_task(tid, progress=min(28, pct), speed=spd)

            gdown.download(url, output=local_archive, quiet=True, progress=gd_prog)
        else:
            def prog(done, total, dt):
                if tid:
                    pct = 8 + (int((done / total) * 20) if total else 10)
                    spd = f"{(done / 1048576) / dt:.2f} MB/s"
                    self._update_task(tid, progress=min(28, pct), speed=spd)
            self._download_url_with_retries(url, local_archive, tid=tid, progress_cb=prog)

        if not os.path.isfile(local_archive) or os.path.getsize(local_archive) < 4:
            if os.path.exists(local_archive):
                os.remove(local_archive)
            raise ValueError("Download failed or returned an empty file")
        if not zipfile.is_zipfile(local_archive):
            with open(local_archive, "rb") as f:
                head = f.read(128).lower()
            os.remove(local_archive)
            if b"<html" in head or b"<!doctype" in head:
                raise ValueError("URL returned an HTML webpage instead of a .zip / .mrpack file")
            raise ValueError("Downloaded file is not a valid .zip / .mrpack archive")
        return local_archive, True

    def _extract_mc_ver_from_range(self, raw_range):
        if isinstance(raw_range, list):
            for item in raw_range:
                res = self._extract_mc_ver_from_range(item)
                if res:
                    return res
            return ""
        s = str(raw_range or "").strip()
        if not s or s in ("*", ">=1.0"):
            return ""
        m = re.findall(r"(1\.\d{1,2}(?:\.\d{1,2})?|26\.\d+(?:\.\d+)?)", s)
        if m:
            return m[0]
        return ""

    def _parse_jar_metadata_bytes(self, jar_bytes, jar_filename=""):
        ldr = ""
        mc_v = ""
        try:
            with zipfile.ZipFile(BytesIO(jar_bytes), "r") as jf:
                names = set(jf.namelist())
                if "fabric.mod.json" in names:
                    ldr = "fabric"
                    try:
                        fm = json.loads(jf.read("fabric.mod.json").decode("utf-8", errors="replace"))
                        mc_v = self._extract_mc_ver_from_range((fm.get("depends") or {}).get("minecraft"))
                    except Exception:
                        log_swallowed(f"Bad fabric.mod.json in {jar_filename}", expected=True)
                elif "quilt.mod.json" in names:
                    ldr = "quilt"
                    try:
                        qm = json.loads(jf.read("quilt.mod.json").decode("utf-8", errors="replace"))
                        for dep in ((qm.get("quilt_loader") or {}).get("depends") or []):
                            if isinstance(dep, dict) and dep.get("id") == "minecraft":
                                mc_v = self._extract_mc_ver_from_range(dep.get("versions"))
                                if mc_v:
                                    break
                    except Exception:
                        log_swallowed(f"Bad quilt.mod.json in {jar_filename}", expected=True)
                elif "META-INF/neoforge.mods.toml" in names:
                    ldr = "neoforge"
                    try:
                        td = tomllib.loads(jf.read("META-INF/neoforge.mods.toml").decode("utf-8", errors="replace"))
                        for dep_list in (td.get("dependencies") or {}).values():
                            if isinstance(dep_list, list):
                                for dep in dep_list:
                                    if isinstance(dep, dict) and str(dep.get("modId") or "").lower() == "minecraft":
                                        mc_v = self._extract_mc_ver_from_range(dep.get("versionRange"))
                                        if mc_v:
                                            break
                    except Exception:
                        log_swallowed(f"Bad neoforge.mods.toml in {jar_filename}", expected=True)
                elif "META-INF/mods.toml" in names:
                    ldr = "forge"
                    try:
                        td = tomllib.loads(jf.read("META-INF/mods.toml").decode("utf-8", errors="replace"))
                        for dep_list in (td.get("dependencies") or {}).values():
                            if isinstance(dep_list, list):
                                for dep in dep_list:
                                    if not isinstance(dep, dict):
                                        continue
                                    mid = str(dep.get("modId") or "").lower()
                                    if mid == "neoforge":
                                        ldr = "neoforge"
                                    elif mid == "minecraft" and not mc_v:
                                        mc_v = self._extract_mc_ver_from_range(dep.get("versionRange"))
                    except Exception:
                        log_swallowed(f"Bad mods.toml in {jar_filename}", expected=True)
                elif "mcmod.info" in names:
                    ldr = "forge"
                    try:
                        mc_info = json.loads(jf.read("mcmod.info").decode("utf-8", errors="replace"))
                        if isinstance(mc_info, list) and mc_info:
                            mc_v = self._extract_mc_ver_from_range(mc_info[0].get("mcversion"))
                    except Exception:
                        log_swallowed(f"Bad mcmod.info in {jar_filename}", expected=True)
        except Exception:
            log_swallowed(f"Could not open jar {jar_filename}", expected=True)
        if not mc_v and jar_filename:
            m_fn = re.search(r"(?:^|[-_+])(1\.(?:7|8|9|1\d|2\d)(?:\.\d{1,2})?|26\.\d+(?:\.\d+)?)(?:[-_+.]|$)", jar_filename)
            if m_fn:
                mc_v = m_fn.group(1)
        return ldr, mc_v

    def _detect_loader_mc_from_zip_jars(self, zf, norm_map):
        jar_keys = [nk for nk in norm_map if nk.lower().endswith((".jar", ".jar.disabled"))][:25]
        ldr_votes = {}
        mc_votes = {}
        for nk in jar_keys:
            try:
                raw = zf.read(norm_map[nk])
                ldr, mv = self._parse_jar_metadata_bytes(raw, os.path.basename(nk))
                if ldr:
                    ldr_votes[ldr] = ldr_votes.get(ldr, 0) + 1
                if mv:
                    mc_votes[mv] = mc_votes.get(mv, 0) + 1
            except Exception:
                log_swallowed(f"Could not inspect jar {nk}", expected=True)
                continue
        best_ldr = max(ldr_votes, key=ldr_votes.get) if ldr_votes else ""
        best_mc = max(mc_votes, key=mc_votes.get) if mc_votes else ""
        return best_mc, best_ldr

    def _detect_loader_mc_from_dir_jars(self, root_dir):
        jar_paths = []
        for r, dir_names, fs in os.walk(root_dir):
            dir_names[:] = [d for d in dir_names if not self._is_junk_entry(d)]
            for fn in fs:
                if fn.lower().endswith((".jar", ".jar.disabled")):
                    jar_paths.append(os.path.join(r, fn))
                    if len(jar_paths) >= 25:
                        break
            if len(jar_paths) >= 25:
                break
        ldr_votes = {}
        mc_votes = {}
        for jp in jar_paths:
            try:
                with open(jp, "rb") as f:
                    ldr, mv = self._parse_jar_metadata_bytes(f.read(), os.path.basename(jp))
                if ldr:
                    ldr_votes[ldr] = ldr_votes.get(ldr, 0) + 1
                if mv:
                    mc_votes[mv] = mc_votes.get(mv, 0) + 1
            except Exception:
                log_swallowed(f"Could not inspect jar {jp}", expected=True)
                continue
        best_ldr = max(ldr_votes, key=ldr_votes.get) if ldr_votes else ""
        best_mc = max(mc_votes, key=mc_votes.get) if mc_votes else ""
        return best_mc, best_ldr

    def _parse_multimc_components(self, mmc_data):
        mc_v = ""
        ldr = "vanilla"
        lv = ""
        for comp in (mmc_data.get("components") or []):
            if not isinstance(comp, dict):
                continue
            uid = str(comp.get("uid") or "").lower()
            ver = str(comp.get("version") or "").strip()
            if uid == "net.minecraft" and ver:
                mc_v = ver
            elif uid == "net.fabricmc.fabric-loader":
                ldr = "fabric"
                lv = ver
            elif uid == "org.quiltmc.quilt-loader":
                ldr = "quilt"
                lv = ver
            elif uid == "net.neoforged":
                ldr = "neoforge"
                lv = ver
            elif uid == "net.minecraftforge":
                ldr = "forge"
                lv = ver
        return mc_v, ldr, lv

    def _parse_curseforge_manifest(self, mf):
        mc_obj = mf.get("minecraft") or {}
        mc_v = str(mc_obj.get("version") or "").strip()
        ldr = "vanilla"
        lv = ""
        loaders = mc_obj.get("modLoaders") or []
        chosen = next((m for m in loaders if isinstance(m, dict) and m.get("primary")), loaders[0] if loaders else None)
        if isinstance(chosen, dict):
            mid = str(chosen.get("id") or "").strip()
            low = mid.lower()
            for pref, lname in [("neoforge-", "neoforge"), ("forge-", "forge"), ("fabric-", "fabric"), ("quilt-", "quilt")]:
                if low.startswith(pref):
                    ldr = lname
                    lv = mid[len(pref):]
                    break
        return {
            "name": str(mf.get("name") or "").strip(),
            "version": str(mf.get("version") or "1.0.0").strip(),
            "author": str(mf.get("author") or "").strip(),
            "mc_version": mc_v,
            "loader": ldr,
            "loader_version": lv,
            "overrides": str(mf.get("overrides") or "overrides").strip("/\\") or "overrides",
            "files": mf.get("files") or [],
        }

    def _install_mrpack_safe(self, mrpack_path, inst_dir, tid, mc_override="", ldr_override="", lv_override=""):
        self._ensure_dirs()
        with zipfile.ZipFile(mrpack_path, "r") as z:
            raw_names = [zi.filename for zi in z.infolist() if not zi.is_dir() and not str(zi.filename).endswith(("/", "\\"))]
            norm_map = {}
            for rn in raw_names:
                parts = self._normalize_zip_member(rn)
                if parts:
                    norm_map["/".join(parts)] = rn
            strip_pref = ""
            if "modrinth.index.json" not in norm_map:
                cand_idx = next((k for k in norm_map if k.endswith("/modrinth.index.json") and k.count("/") <= 2), None)
                if cand_idx:
                    strip_pref = cand_idx[:-len("modrinth.index.json")]
            idx_key = strip_pref + "modrinth.index.json"
            if idx_key not in norm_map:
                raise ValueError("Missing modrinth.index.json in .mrpack")
            idx = json.loads(z.read(norm_map[idx_key]).decode("utf-8", errors="replace"))

            self._update_task(tid, status="Extracting modpack overrides...", progress=14)
            self._safe_extract_zip_tree(
                z,
                inst_dir,
                member_prefixes=["overrides/", "client-overrides/"],
                strip_prefix=strip_pref,
            )

        deps = idx.get("dependencies") or {}
        mc_v = str(mc_override or deps.get("minecraft") or "").strip()
        ldr = str(ldr_override or "vanilla").lower().strip()
        lv = str(lv_override or "").strip()
        if not ldr_override:
            for dk, ln in [("fabric-loader", "fabric"), ("neoforge", "neoforge"), ("forge", "forge"), ("quilt-loader", "quilt")]:
                if dk in deps:
                    ldr = ln
                    if not lv:
                        lv = str(deps[dk] or "")
                    break
        if not mc_v:
            info = mll.mrpack.get_mrpack_information(mrpack_path)
            mc_v = str(info.get("minecraftVersion") or "")
        if not mc_v:
            raise ValueError("Missing Minecraft version in modpack")

        files = idx.get("files") or []
        dl_items = []
        for fobj in files:
            env_obj = fobj.get("env") or {}
            if str(env_obj.get("client") or "").lower() == "unsupported":
                continue
            rel_path = str(fobj.get("path") or "").replace("\\", "/").lstrip("/")
            if not rel_path:
                continue
            clean_parts = self._sanitize_win_rel_parts(rel_path.split("/"))
            if not clean_parts:
                continue
            dest = self._safe_subpath(inst_dir, os.path.join(*clean_parts))
            urls = list(fobj.get("downloads") or [])
            hashes = fobj.get("hashes") or {}
            sha1 = str(hashes.get("sha1") or "").strip().lower()
            dl_items.append((dest, urls, sha1, os.path.basename(dest), hashes))

        warnings = []
        missing = []
        total = len(dl_items)
        if total > 0:
            self._update_task(tid, status=f"Downloading 0/{total} modpack files...", progress=22)
            done_lock = threading.Lock()
            completed = [0]
            max_workers = min(24, self._effective_max_downloads(16))

            def fetch_one(item):
                dest, urls, sha1, fname, hashes = item
                if os.path.isfile(self._win_long_path(dest)) and self._file_matches_hashes(dest, hashes):
                    with done_lock:
                        completed[0] += 1
                    return
                ok = False
                for u in urls:
                    try:
                        self._download_url_with_retries(u, dest, retries=2, expected_hashes=hashes)
                        ok = True
                        break
                    except HashMismatchError:
                        log_swallowed(f"Hash mismatch from {u}", expected=False)
                        continue
                    except Exception:
                        log_swallowed(f"Download mirror failed: {u}", expected=True)
                        continue
                if not ok and sha1:
                    try:
                        hr = requests.get(f"https://api.modrinth.com/v2/version_file/{sha1}", params={"algorithm": "sha1"}, headers={"User-Agent": USER_AGENT}, timeout=15)
                        if hr.status_code == 200:
                            hv = hr.json()
                            hf = next((x for x in (hv.get("files") or []) if (x.get("hashes") or {}).get("sha1") == sha1), None) or (hv.get("files") or [None])[0]
                            if hf and hf.get("url"):
                                self._download_url_with_retries(hf["url"], dest, retries=2, expected_hashes={"sha1": sha1})
                                ok = True
                    except Exception:
                        log_swallowed(f"Modrinth sha1 fallback failed for {sha1}", expected=False)
                if not ok:
                    with done_lock:
                        warnings.append(f"Failed to download {fname} ({urls[0] if urls else 'no URL'})")
                        missing.append({"name": fname, "url": urls[0] if urls else ""})
                with done_lock:
                    completed[0] += 1
                    pct = 22 + int((completed[0] / total) * 43)
                    self._update_task(tid, status=f"Downloading modpack files ({completed[0]}/{total})...", progress=min(65, pct))

            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
                list(pool.map(fetch_one, dl_items))

        if warnings:
            with open(os.path.join(inst_dir, "import_warnings.txt"), "w", encoding="utf-8") as wf:
                wf.write("Some modpack files could not be downloaded automatically:\n")
                for w in warnings:
                    wf.write(f"- {w}\n")
            self._update_task(tid, missing=missing, instance=os.path.basename(inst_dir))

        self._update_task(tid, status=f"Installing {ldr} {mc_v}...", progress=68)
        installed_id, lv_used = self._install_loader_core(ldr, mc_v, lv, tid, allow_loader_fallback=True)
        return installed_id, mc_v, ldr, lv_used

    def _install_curseforge_zip(self, zip_path, inst_dir, tid, mc_override="", ldr_override="", lv_override=""):
        self._ensure_dirs()
        with zipfile.ZipFile(zip_path, "r") as z:
            raw_names = [zi.filename for zi in z.infolist() if not zi.is_dir() and not str(zi.filename).endswith(("/", "\\"))]
            norm_map = {}
            for rn in raw_names:
                parts = self._normalize_zip_member(rn)
                if parts:
                    norm_map["/".join(parts)] = rn
            strip_pref = ""
            if "manifest.json" not in norm_map:
                cand_mf = next((k for k in norm_map if k.endswith("/manifest.json") and k.count("/") <= 2), None)
                if cand_mf:
                    strip_pref = cand_mf[:-len("manifest.json")]
            mf_key = strip_pref + "manifest.json"
            if mf_key not in norm_map:
                raise ValueError("Missing manifest.json in CurseForge archive")
            mf_json = json.loads(z.read(norm_map[mf_key]).decode("utf-8", errors="replace"))
            parsed = self._parse_curseforge_manifest(mf_json)

            self._update_task(tid, status="Extracting CurseForge overrides...", progress=14)
            ov_pref = parsed["overrides"].strip("/") + "/"
            self._safe_extract_zip_tree(z, inst_dir, member_prefixes=[ov_pref, "overrides/", "client-overrides/"], strip_prefix=strip_pref)

        mc_v = str(mc_override or parsed["mc_version"] or "").strip()
        ldr = str(ldr_override or parsed["loader"] or "forge").lower().strip()
        lv = str(lv_override or parsed["loader_version"] or "").strip()
        if not mc_v:
            raise ValueError("Minecraft version missing in CurseForge manifest")

        cf_files = parsed["files"] or []
        mods_dir = os.path.join(inst_dir, "mods")
        os.makedirs(mods_dir, exist_ok=True)
        warnings = []
        missing = []
        total = len(cf_files)
        if total > 0:
            self._update_task(tid, status=f"Resolving {total} CurseForge mods...", progress=22)
            proj_cache = {}
            cache_lock = threading.Lock()
            completed = [0]
            max_workers = min(20, self._effective_max_downloads(16))

            def fetch_cf(fentry):
                pid = fentry.get("projectID")
                fid = fentry.get("fileID")
                if not pid or not fid:
                    return
                url = ""
                fname = f"cf-{pid}-{fid}.jar"
                with cache_lock:
                    pdata = proj_cache.get(pid)
                if pdata is None:
                    try:
                        r = requests.get(f"https://api.cfwidget.com/{pid}", headers={"User-Agent": USER_AGENT}, timeout=15)
                        if r.status_code == 200:
                            pdata = r.json()
                            with cache_lock:
                                proj_cache[pid] = pdata
                    except Exception:
                        pdata = None
                if isinstance(pdata, dict):
                    for fl in (pdata.get("files") or []):
                        if fl.get("id") == fid:
                            fname = fl.get("name") or fname
                            dl_u = fl.get("url") or ""
                            if dl_u and "/files/" in dl_u and "forgecdn.net" in dl_u:
                                url = dl_u
                            break
                if not url and fname != f"cf-{pid}-{fid}.jar":
                    fid_s = str(fid)
                    if len(fid_s) > 4:
                        p1 = fid_s[:4]
                        p2 = str(int(fid_s[4:])) if fid_s[4:].isdigit() else fid_s[4:]
                        url = f"https://edge.forgecdn.net/files/{p1}/{p2}/{fname}"
                if not url:
                    try:
                        cr = requests.get(f"https://api.curse.tools/v1/cf/mods/{pid}/files/{fid}", headers={"User-Agent": USER_AGENT}, timeout=15)
                        if cr.status_code == 200:
                            cdata = (cr.json() or {}).get("data") or {}
                            fname = cdata.get("fileName") or fname
                            url = cdata.get("downloadUrl") or ""
                            if not url and fname:
                                fid_s = str(fid)
                                if len(fid_s) > 4:
                                    p1 = fid_s[:4]
                                    p2 = str(int(fid_s[4:])) if fid_s[4:].isdigit() else fid_s[4:]
                                    url = f"https://edge.forgecdn.net/files/{p1}/{p2}/{fname}"
                    except Exception:
                        log_swallowed(f"CurseForge file lookup failed for project {pid} file {fid}", expected=False)

                ok = False
                if url:
                    dest = self._safe_subpath(mods_dir, self._sanitize_win_rel_parts([fname])[0])
                    if os.path.isfile(self._win_long_path(dest)):
                        ok = True
                    else:
                        try:
                            self._download_url_with_retries(url, dest, retries=2)
                            ok = True
                        except Exception:
                            ok = False
                if not ok:
                    with cache_lock:
                        warnings.append(f"CurseForge project {pid} file {fid} ({fname}): https://www.curseforge.com/projects/{pid}/files/{fid}")
                        missing.append({"name": fname, "url": f"https://www.curseforge.com/projects/{pid}/files/{fid}"})
                with cache_lock:
                    completed[0] += 1
                    pct = 22 + int((completed[0] / total) * 43)
                    self._update_task(tid, status=f"Downloading CurseForge mods ({completed[0]}/{total})...", progress=min(65, pct))

            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
                list(pool.map(fetch_cf, cf_files))

        if warnings:
            with open(os.path.join(inst_dir, "import_warnings.txt"), "w", encoding="utf-8") as wf:
                wf.write("Some CurseForge mods restrict third-party downloads and must be dropped into mods/ manually:\n")
                for w in warnings:
                    wf.write(f"- {w}\n")
            self._update_task(tid, missing=missing, instance=os.path.basename(inst_dir))

        self._update_task(tid, status=f"Installing {ldr} {mc_v}...", progress=68)
        installed_id, lv_used = self._install_loader_core(ldr, mc_v, lv, tid, allow_loader_fallback=True)
        return installed_id, mc_v, ldr, lv_used

    def inspect_modpack_archive(self, archive_path):
        clean = str(archive_path or "").strip().strip('"').strip("'")
        if clean.lower().startswith("file:///"):
            clean = unquote(clean[8:]).replace("/", os.sep)
        elif clean.lower().startswith("file://"):
            clean = unquote(clean[7:]).replace("/", os.sep)
        if not clean:
            return {"ok": False, "error": "Enter a file path, folder, URL or pack code"}

        if self._is_share_code(clean):
            try:
                local = self._materialize_share_code(clean)
            except Exception as e:
                return {"ok": False, "error": str(e)}
            res = self.inspect_modpack_archive(local)
            if res.get("ok"):
                res["source_kind"] = "share_code"
                res["size_bytes"] = 0
            return res

        if clean.lower().startswith(("http://", "https://")) or "drive.google.com" in clean.lower():
            base_url_name = clean.split("?")[0].rstrip("/").split("/")[-1] or "Remote Modpack"
            if "." in base_url_name:
                base_url_name = os.path.splitext(base_url_name)[0]
            if base_url_name in ("uc", "open", "view", "file", ""):
                base_url_name = "Remote Modpack"
            return {
                "ok": True,
                "path": clean,
                "format": "url",
                "is_url": True,
                "name": base_url_name,
                "suggested_instance_name": self._dedupe_instance_name(base_url_name),
                "version": "1.0.0",
                "author": "",
                "description": "Remote archive URL will be downloaded, inspected, and installed automatically.",
                "mc_version": "",
                "loader": "",
                "loader_version": "",
                "counts": {"mods": 0, "shaderpacks": 0, "resourcepacks": 0, "datapacks": 0, "configs": 0, "worlds": 0},
                "has_servers": False,
                "has_options": False,
                "icon": "",
                "size_bytes": 0,
                "needs_version_input": False,
            }

        mc_folders = {"mods", "config", "defaultconfigs", "resourcepacks", "shaderpacks", "datapacks", "saves", "overrides", "client-overrides", ".minecraft", "minecraft"}

        if os.path.isdir(clean):
            try:
                src_root = os.path.abspath(clean)
                for _ in range(4):
                    entries = [e for e in os.listdir(src_root) if not self._is_junk_entry(e)]
                    if len(entries) == 1 and os.path.isdir(os.path.join(src_root, entries[0])) and entries[0].lower() not in mc_folders:
                        src_root = os.path.join(src_root, entries[0])
                    else:
                        break
                for sub_mc in (".minecraft", "minecraft"):
                    cand_mc = os.path.join(src_root, sub_mc)
                    if os.path.isdir(cand_mc) and not os.path.exists(os.path.join(src_root, "daniels_modpack.json")):
                        src_root = cand_mc

                base_title = os.path.basename(os.path.abspath(clean)) or "Imported Folder"
                dm = self._read_json(os.path.join(src_root, "daniels_modpack.json"), {})
                mf = self._read_json(os.path.join(src_root, "manifest.json"), {})
                mmc = self._read_json(os.path.join(src_root, "mmc-pack.json"), {})
                raw_cfg = self._read_json(os.path.join(src_root, "config.json"), {})
                counts = {"mods": 0, "shaderpacks": 0, "resourcepacks": 0, "datapacks": 0, "configs": 0, "worlds": 0}
                for fn_sub, key in [("mods", "mods"), ("shaderpacks", "shaderpacks"), ("resourcepacks", "resourcepacks"), ("datapacks", "datapacks"), ("config", "configs"), ("saves", "worlds")]:
                    sp = os.path.join(src_root, fn_sub)
                    if os.path.isdir(sp):
                        counts[key] = sum(1 for e in os.listdir(sp) if not self._is_junk_entry(e))
                if not counts["mods"]:
                    for r, _, fs in os.walk(src_root):
                        counts["mods"] += sum(1 for fn in fs if fn.lower().endswith((".jar", ".jar.disabled")))

                mc_ver, loader, lv = ("", "", "")
                fmt = "folder"
                pack_name = base_title
                if dm:
                    fmt = "daniels"
                    pack_name = str(dm.get("name") or base_title)
                    mc_ver = str(dm.get("mc_version") or "").strip()
                    loader = str(dm.get("loader") or "").lower().strip()
                    lv = str(dm.get("loader_version") or "").strip()
                elif mf and "minecraft" in mf:
                    fmt = "curseforge"
                    p_cf = self._parse_curseforge_manifest(mf)
                    pack_name = p_cf["name"] or base_title
                    mc_ver, loader, lv = p_cf["mc_version"], p_cf["loader"], p_cf["loader_version"]
                elif mmc and "components" in mmc:
                    fmt = "multimc"
                    mc_ver, loader, lv = self._parse_multimc_components(mmc)
                elif raw_cfg:
                    mc_ver, loader = self._infer_loader_and_mc(raw_cfg.get("version_id", ""), raw_cfg)
                    lv = str(raw_cfg.get("loader_version") or "")

                if not mc_ver or not loader:
                    j_mc, j_ldr = self._detect_loader_mc_from_dir_jars(src_root)
                    mc_ver = mc_ver or j_mc
                    loader = loader or j_ldr

                icon_data = ""
                icon_fp = os.path.join(src_root, "icon.png")
                if os.path.isfile(icon_fp) and os.path.getsize(icon_fp) <= 512 * 1024:
                    try:
                        with open(icon_fp, "rb") as f:
                            icon_data = "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
                    except Exception:
                        log_swallowed(f"Could not read icon {icon_fp}", expected=True)

                return {
                    "ok": True,
                    "path": os.path.abspath(clean),
                    "format": fmt,
                    "name": pack_name,
                    "suggested_instance_name": self._dedupe_instance_name(pack_name),
                    "version": str(dm.get("version") or (mf.get("version") if mf else "") or "1.0.0"),
                    "author": str(dm.get("author") or (mf.get("author") if mf else "") or ""),
                    "description": str(dm.get("description") or ""),
                    "mc_version": mc_ver,
                    "loader": loader or "forge",
                    "loader_version": lv,
                    "counts": counts,
                    "has_servers": os.path.isfile(os.path.join(src_root, "servers.dat")),
                    "has_options": os.path.isfile(os.path.join(src_root, "options.txt")),
                    "icon": icon_data,
                    "size_bytes": self._dir_size(src_root),
                    "needs_version_input": not bool(mc_ver),
                }
            except Exception as e:
                return {"ok": False, "error": f"Failed inspecting folder: {e}"}

        if not os.path.isfile(clean):
            return {"ok": False, "error": "Archive file not found"}
        if not zipfile.is_zipfile(clean):
            return {"ok": False, "error": "Selected file is not a valid .zip / .mrpack archive"}

        try:
            with zipfile.ZipFile(clean, "r") as z:
                raw_names = [zi.filename for zi in z.infolist() if not zi.is_dir() and not str(zi.filename).endswith(("/", "\\"))]
                norm_map = {}
                for rn in raw_names:
                    parts = self._normalize_zip_member(rn)
                    if parts:
                        norm_map["/".join(parts)] = rn

                prefix = ""
                for _ in range(4):
                    rem_keys = [k[len(prefix):] if prefix and k.startswith(prefix) else k for k in norm_map if not prefix or k.startswith(prefix)]
                    top_names = {rk.split("/")[0] for rk in rem_keys if rk}
                    if len(top_names) == 1:
                        only_top = next(iter(top_names))
                        if "/" in rem_keys[0] and only_top.lower() not in mc_folders:
                            prefix = prefix + only_top + "/"
                            continue
                    break

                def find_key(target):
                    for base_p in (prefix, prefix + ".minecraft/", prefix + "minecraft/", prefix + "overrides/", ""):
                        cand = base_p + target
                        if cand in norm_map:
                            return cand
                    return None

                def read_zip_json(norm_key):
                    if not norm_key:
                        return None
                    try:
                        return json.loads(z.read(norm_map[norm_key]).decode("utf-8", errors="replace"))
                    except Exception:
                        log_swallowed(f"Bad JSON in archive entry {norm_key}", expected=True)
                        return None

                icon_data = ""
                icon_key = find_key("icon.png")
                if icon_key:
                    try:
                        raw_icon = z.read(norm_map[icon_key])
                        if len(raw_icon) <= 512 * 1024:
                            icon_data = "data:image/png;base64," + base64.b64encode(raw_icon).decode("ascii")
                    except Exception:
                        log_swallowed("Could not read archive icon", expected=True)

                base_title = os.path.splitext(os.path.basename(clean))[0]
                if base_title.lower().endswith("_modpack"):
                    base_title = base_title[:-8]
                elif base_title.lower().endswith("_export"):
                    base_title = base_title[:-7]

                dm_key = find_key("daniels_modpack.json")
                mr_key = find_key("modrinth.index.json")
                cf_key = find_key("manifest.json")
                mmc_key = find_key("mmc-pack.json")
                icfg_key = find_key("instance.cfg")

                counts = {
                    "mods": 0,
                    "shaderpacks": 0,
                    "resourcepacks": 0,
                    "datapacks": 0,
                    "configs": 0,
                    "worlds": 0,
                }
                world_dirs = set()
                for nk in norm_map:
                    rel = nk[len(prefix):] if (prefix and nk.startswith(prefix)) else nk
                    for sub_pref in (".minecraft/", "minecraft/", "overrides/", "client-overrides/"):
                        if rel.startswith(sub_pref):
                            rel = rel[len(sub_pref):]
                    low = rel.lower()
                    if low.startswith("mods/") and low.endswith((".jar", ".jar.disabled")):
                        counts["mods"] += 1
                    elif low.startswith("shaderpacks/") and "/" not in rel[len("shaderpacks/"):]:
                        counts["shaderpacks"] += 1
                    elif low.startswith("resourcepacks/") and "/" not in rel[len("resourcepacks/"):]:
                        counts["resourcepacks"] += 1
                    elif low.startswith("datapacks/") and "/" not in rel[len("datapacks/"):]:
                        counts["datapacks"] += 1
                    elif low.startswith(("config/", "defaultconfigs/")):
                        counts["configs"] += 1
                    elif low.startswith("saves/"):
                        rest = rel[len("saves/"):]
                        if "/" in rest:
                            world_dirs.add(rest.split("/", 1)[0])
                counts["worlds"] = len(world_dirs)

                has_servers = bool(find_key("servers.dat"))
                has_options = bool(find_key("options.txt"))

                if dm_key and not mr_key:
                    dm = read_zip_json(dm_key) or {}
                    pack_name = str(dm.get("name") or base_title).strip() or base_title
                    mc_ver = str(dm.get("mc_version") or "").strip()
                    loader = str(dm.get("loader") or "").lower().strip()
                    loader_ver = str(dm.get("loader_version") or "").strip()
                    if not mc_ver or not loader:
                        j_mc, j_ldr = self._detect_loader_mc_from_zip_jars(z, norm_map)
                        mc_ver = mc_ver or j_mc
                        loader = loader or j_ldr
                    return {
                        "ok": True,
                        "path": clean,
                        "format": "daniels",
                        "name": pack_name,
                        "suggested_instance_name": self._dedupe_instance_name(pack_name),
                        "version": str(dm.get("version") or "1.0.0"),
                        "author": str(dm.get("author") or ""),
                        "description": str(dm.get("description") or ""),
                        "mc_version": mc_ver,
                        "loader": loader or "fabric",
                        "loader_version": loader_ver,
                        "counts": counts,
                        "has_servers": has_servers,
                        "has_options": has_options,
                        "icon": icon_data,
                        "size_bytes": os.path.getsize(clean),
                        "needs_version_input": not bool(mc_ver),
                    }

                if mr_key:
                    mr = read_zip_json(mr_key) or {}
                    deps = mr.get("dependencies") or {}
                    mc_ver = str(deps.get("minecraft") or "")
                    loader = "vanilla"
                    loader_ver = ""
                    for dk, l_name in [("fabric-loader", "fabric"), ("neoforge", "neoforge"), ("forge", "forge"), ("quilt-loader", "quilt")]:
                        if dk in deps:
                            loader = l_name
                            loader_ver = str(deps[dk])
                            break
                    pack_name = str(mr.get("name") or base_title).strip() or base_title
                    counts["mods"] = len(mr.get("files") or []) + counts["mods"]
                    return {
                        "ok": True,
                        "path": clean,
                        "format": "mrpack",
                        "name": pack_name,
                        "suggested_instance_name": self._dedupe_instance_name(pack_name),
                        "version": str(mr.get("versionId") or "1.0.0"),
                        "author": "",
                        "description": str(mr.get("summary") or ""),
                        "mc_version": mc_ver,
                        "loader": loader,
                        "loader_version": loader_ver,
                        "counts": counts,
                        "has_servers": has_servers,
                        "has_options": has_options,
                        "icon": icon_data,
                        "size_bytes": os.path.getsize(clean),
                        "needs_version_input": not bool(mc_ver),
                    }

                if cf_key:
                    mf = read_zip_json(cf_key) or {}
                    if isinstance(mf, dict) and ("minecraft" in mf or "files" in mf):
                        p_cf = self._parse_curseforge_manifest(mf)
                        pack_name = p_cf["name"] or base_title
                        counts["mods"] = len(p_cf["files"]) + counts["mods"]
                        return {
                            "ok": True,
                            "path": clean,
                            "format": "curseforge",
                            "name": pack_name,
                            "suggested_instance_name": self._dedupe_instance_name(pack_name),
                            "version": p_cf["version"] or "1.0.0",
                            "author": p_cf["author"],
                            "description": "",
                            "mc_version": p_cf["mc_version"],
                            "loader": p_cf["loader"] or "forge",
                            "loader_version": p_cf["loader_version"],
                            "counts": counts,
                            "has_servers": has_servers,
                            "has_options": has_options,
                            "icon": icon_data,
                            "size_bytes": os.path.getsize(clean),
                            "needs_version_input": not bool(p_cf["mc_version"]),
                        }

                if mmc_key:
                    mmc = read_zip_json(mmc_key) or {}
                    mc_ver, loader, loader_ver = self._parse_multimc_components(mmc)
                    pack_name = base_title
                    if icfg_key:
                        try:
                            cfg_txt = z.read(norm_map[icfg_key]).decode("utf-8", errors="replace")
                            m_nm = re.search(r"(?m)^name=(.+)$", cfg_txt)
                            if m_nm:
                                pack_name = m_nm.group(1).strip() or pack_name
                        except Exception:
                            log_swallowed("Could not read instance.cfg from archive", expected=True)
                    return {
                        "ok": True,
                        "path": clean,
                        "format": "multimc",
                        "name": pack_name,
                        "suggested_instance_name": self._dedupe_instance_name(pack_name),
                        "version": "1.0.0",
                        "author": "",
                        "description": "",
                        "mc_version": mc_ver,
                        "loader": loader,
                        "loader_version": loader_ver,
                        "counts": counts,
                        "has_servers": has_servers,
                        "has_options": has_options,
                        "icon": icon_data,
                        "size_bytes": os.path.getsize(clean),
                        "needs_version_input": not bool(mc_ver),
                    }

                cfg_key = find_key("config.json")
                cfg = read_zip_json(cfg_key) or {}
                mc_ver, loader = ("", "")
                if cfg and ("version_id" in cfg or "mc_version" in cfg):
                    mc_ver, loader = self._infer_loader_and_mc(cfg.get("version_id", ""), cfg)
                if not mc_ver or not loader:
                    j_mc, j_ldr = self._detect_loader_mc_from_zip_jars(z, norm_map)
                    mc_ver = mc_ver or j_mc
                    loader = loader or j_ldr
                if not counts["mods"]:
                    counts["mods"] = sum(1 for nk in norm_map if nk.lower().endswith((".jar", ".jar.disabled")))
                return {
                    "ok": True,
                    "path": clean,
                    "format": "generic",
                    "name": base_title,
                    "suggested_instance_name": self._dedupe_instance_name(base_title),
                    "version": "1.0.0",
                    "author": "",
                    "description": "",
                    "mc_version": mc_ver,
                    "loader": loader or "forge",
                    "loader_version": str(cfg.get("loader_version") or ""),
                    "counts": counts,
                    "has_servers": has_servers,
                    "has_options": has_options,
                    "icon": icon_data,
                    "size_bytes": os.path.getsize(clean),
                    "needs_version_input": not bool(mc_ver),
                }
        except Exception as e:
            return {"ok": False, "error": f"Failed inspecting modpack: {e}"}

    def _classify_loose_file(self, src_file, inst_dir):
        fn = os.path.basename(src_file)
        low = fn.lower()
        if low.endswith((".jar", ".jar.disabled")):
            sub = "mods"
        elif low.endswith(".zip"):
            sub = "resourcepacks"
            try:
                with zipfile.ZipFile(src_file, "r") as zf:
                    names = {n.lower().lstrip("/") for n in zf.namelist()}
                    if any(n.startswith("shaders/") for n in names):
                        sub = "shaderpacks"
                    elif any(n.startswith("data/") for n in names) and "pack.mcmeta" in names:
                        sub = "datapacks"
            except Exception:
                log_swallowed(f"Could not classify zip {src_file}", expected=True)
        elif low in ("options.txt", "optionsof.txt", "servers.dat", "icon.png"):
            sub = ""
        elif low.endswith((".toml", ".cfg", ".conf", ".properties", ".json5", ".snbt")):
            sub = "config"
        elif low.endswith(".json") and low not in ("daniels_modpack.json", "config.json", "manifest.json", "mmc-pack.json", "modrinth.index.json", "tlauncheradditional.json"):
            sub = "config"
        else:
            return
        dst_dir = os.path.join(inst_dir, sub) if sub else inst_dir
        os.makedirs(dst_dir, exist_ok=True)
        shutil.copy2(self._win_long_path(src_file), self._win_long_path(os.path.join(dst_dir, fn)))

    def _execute_modpack_import(self, source, inst_dir, tid, mc_override="", ldr_override="", lv_override="", icon_seed=0):
        local_src, is_temp = self._resolve_modpack_source(source, tid=tid)
        ext_dir = os.path.join(self._temp_dir, f"imp_mp_{tid}")
        try:
            info_res = self.inspect_modpack_archive(local_src)
            if not info_res.get("ok"):
                raise ValueError(info_res.get("error") or "Invalid modpack source")
            fmt = info_res.get("format", "generic")
            os.makedirs(inst_dir, exist_ok=True)

            if fmt == "mrpack":
                installed_id, mc_v, ldr, lv_used = self._install_mrpack_safe(
                    local_src, inst_dir, tid,
                    mc_override=mc_override, ldr_override=ldr_override, lv_override=lv_override,
                )
                cfg = {
                    "version_id": installed_id,
                    "loader": ldr,
                    "mc_version": mc_v,
                    "loader_version": lv_used,
                    "update_channel": "release",
                    "icon_seed": int(icon_seed or 0),
                    "created_at": int(time.time()),
                }
                with zipfile.ZipFile(local_src) as z:
                    if "daniels_modpack.json" in z.namelist():
                        rec_ram = int(json.loads(z.read("daniels_modpack.json")).get("recommended_ram_mb") or 0)
                        if rec_ram > 0:
                            cfg["recommended_ram_mb"] = rec_ram
                self._write_json(os.path.join(inst_dir, "config.json"), cfg)
                self._pack_link_after_import(local_src, inst_dir)
                return

            if fmt == "curseforge":
                installed_id, mc_v, ldr, lv_used = self._install_curseforge_zip(
                    local_src, inst_dir, tid,
                    mc_override=mc_override, ldr_override=ldr_override, lv_override=lv_override,
                )
                cfg = {
                    "version_id": installed_id,
                    "loader": ldr,
                    "mc_version": mc_v,
                    "loader_version": lv_used,
                    "update_channel": "release",
                    "icon_seed": int(icon_seed or 0),
                    "created_at": int(time.time()),
                }
                self._write_json(os.path.join(inst_dir, "config.json"), cfg)
                return

            if os.path.isdir(local_src):
                src_root = local_src
            else:
                self._update_task(tid, status="Extracting modpack archive...", progress=15)
                self._safe_extract_zip(local_src, ext_dir)
                src_root = ext_dir

            mc_folders = {"mods", "config", "defaultconfigs", "resourcepacks", "shaderpacks", "datapacks", "saves", "overrides", "client-overrides", ".minecraft", "minecraft"}
            for _ in range(4):
                top_items = [e for e in os.listdir(src_root) if not self._is_junk_entry(e)]
                if len(top_items) == 1 and os.path.isdir(os.path.join(src_root, top_items[0])) and top_items[0].lower() not in mc_folders:
                    cand_sub = os.path.join(src_root, top_items[0])
                    if any(os.path.exists(os.path.join(cand_sub, x)) for x in ("daniels_modpack.json", "config.json", "mmc-pack.json", "mods", "overrides", ".minecraft", "minecraft")):
                        src_root = cand_sub
                        continue
                break

            dm = self._read_json(os.path.join(src_root, "daniels_modpack.json"), {})
            mmc = self._read_json(os.path.join(src_root, "mmc-pack.json"), {})
            raw_cfg = self._read_json(os.path.join(src_root, "config.json"), {})
            mmc_mc, mmc_ldr, mmc_lv = self._parse_multimc_components(mmc) if mmc else ("", "", "")
            cfg_mc, cfg_ldr = self._infer_loader_and_mc(raw_cfg.get("version_id", ""), raw_cfg) if raw_cfg else ("", "")

            base_mc = str(dm.get("mc_version") or mmc_mc or cfg_mc or info_res.get("mc_version") or "").strip()
            base_ldr = str(dm.get("loader") or mmc_ldr or cfg_ldr or info_res.get("loader") or "").lower().strip()
            base_lv = str(dm.get("loader_version") or mmc_lv or raw_cfg.get("loader_version") or "").strip()

            mc_ver = mc_override or base_mc
            loader = ldr_override or base_ldr or "forge"
            loader_ver = lv_override
            if not loader_ver and mc_ver == base_mc and loader == base_ldr:
                loader_ver = base_lv

            if not mc_ver:
                for r, _, fs in os.walk(src_root):
                    for fn in fs:
                        if fn.endswith(".json") and fn not in ("TLauncherAdditional.json", "daniels_modpack.json", "config.json", "mmc-pack.json"):
                            d = self._read_json(os.path.join(r, fn), {})
                            found = d.get("inheritsFrom") or d.get("jar")
                            if found:
                                mc_ver = str(found)
                                if not loader:
                                    _, loader = self._infer_loader_and_mc(str(d.get("id") or fn[:-5]), {})
                                break
                    if mc_ver:
                        break
            if not mc_ver or not loader:
                j_mc, j_ldr = self._detect_loader_mc_from_dir_jars(src_root)
                mc_ver = mc_ver or j_mc
                loader = loader or j_ldr or "forge"
            if not mc_ver:
                raise ValueError("Minecraft version could not be detected; specify Minecraft version before importing")

            installed_id, lv_used = self._install_loader_core(loader, mc_ver, loader_ver, tid, allow_loader_fallback=True)
            self._update_task(tid, status="Installing modpack content...", progress=82)

            copy_roots = [src_root]
            for extra_sub in (".minecraft", "minecraft", "overrides", "client-overrides"):
                sub_p = os.path.join(src_root, extra_sub)
                if os.path.isdir(sub_p):
                    copy_roots.append(sub_p)

            copied_any_section = False
            for croot in copy_roots:
                for folder in ["mods", "config", "defaultconfigs", "resourcepacks", "shaderpacks", "datapacks", "saves", "kubejs", "scripts", "schematics", "screenshots"]:
                    sp = os.path.join(croot, folder)
                    if os.path.isdir(sp):
                        shutil.copytree(sp, os.path.join(inst_dir, folder), dirs_exist_ok=True)
                        copied_any_section = True
                for ef in ["options.txt", "optionsof.txt", "servers.dat", "icon.png"]:
                    ep = os.path.join(croot, ef)
                    if os.path.isfile(ep):
                        shutil.copy2(ep, os.path.join(inst_dir, ef))

            if not copied_any_section:
                for r, dir_names, fs in os.walk(src_root):
                    dir_names[:] = [d for d in dir_names if not self._is_junk_entry(d)]
                    for fn in fs:
                        if not self._is_junk_entry(fn):
                            self._classify_loose_file(os.path.join(r, fn), inst_dir)

            for req_dir in ["mods", "resourcepacks", "shaderpacks", "saves", "screenshots"]:
                os.makedirs(os.path.join(inst_dir, req_dir), exist_ok=True)

            cfg = {
                "version_id": installed_id,
                "loader": loader,
                "mc_version": mc_ver,
                "loader_version": lv_used,
                "update_channel": str(raw_cfg.get("update_channel") or "release"),
                "icon_seed": int(dm.get("icon_seed") or raw_cfg.get("icon_seed") or icon_seed or 0),
                "created_at": int(time.time()),
            }
            rec_ram = int(dm.get("recommended_ram_mb") or raw_cfg.get("memory_mb") or 0)
            if rec_ram > 0:
                cfg["recommended_ram_mb"] = rec_ram
            self._write_json(os.path.join(inst_dir, "config.json"), cfg)
        finally:
            shutil.rmtree(ext_dir, ignore_errors=True)
            if is_temp and local_src and os.path.exists(local_src):
                try:
                    os.remove(local_src)
                except Exception:
                    pass

    def import_modpack_archive(self, payload):
        payload = dict(payload or {})
        raw_source = str(payload.get("archive_path") or payload.get("source") or "").strip().strip('"').strip("'")
        if not raw_source:
            return {"ok": False, "error": "Select a .zip, .mrpack, folder, or URL"}

        info_res = self.inspect_modpack_archive(raw_source)
        if not info_res.get("ok"):
            return info_res

        name = self._safe_name(payload.get("instance_name") or info_res.get("suggested_instance_name") or "Imported Modpack")
        if not name:
            return {"ok": False, "error": "Instance name is required"}
        inst_dir = self._instance_path(name)
        if os.path.exists(inst_dir):
            return {"ok": False, "error": f"Instance '{name}' already exists"}

        mc_override = str(payload.get("mc_version") or "").strip()
        ldr_override = str(payload.get("loader") or "").strip().lower()
        lv_override = str(payload.get("loader_version") or "").strip()
        tid = self._create_task(f"Import Modpack: {name}", cancellable=True)

        def worker():
            try:
                self._execute_modpack_import(
                    source=raw_source,
                    inst_dir=inst_dir,
                    tid=tid,
                    mc_override=mc_override,
                    ldr_override=ldr_override,
                    lv_override=lv_override,
                    icon_seed=int(payload.get("icon_seed") or 0),
                )
                self._finish_task(tid)
            except Exception as e:
                shutil.rmtree(inst_dir, ignore_errors=True)
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid, "name": name}
