from io import BytesIO
import hashlib
import json
import os
import shutil
import threading
import time

from PIL import Image #type: ignore
import requests

from app_log import swallowed as log_swallowed
from updater import USER_AGENT

from .file_utils import HashMismatchError, clean_expected_hashes


class ModrinthMixin:
    def search_modrinth(self, query="", project_type="modpack", sort_by="relevance", limit=20, offset=0, game_versions=None, loaders=None, categories=None):
        facets = [[f"project_type:{project_type}"]]
        if game_versions:
            facets.append([f"versions:{v}" for v in game_versions])
        if loaders and project_type in ("mod", "modpack"):
            facets.append([f"categories:{l}" for l in loaders])
        if categories:
            for c in categories:
                facets.append([f"categories:{c}"])
        params = {
            "query": query or "",
            "facets": json.dumps(facets),
            "index": sort_by or "relevance",
            "limit": int(limit or 20),
            "offset": int(offset or 0),
        }
        try:
            r = requests.get("https://api.modrinth.com/v2/search", params=params, headers={"User-Agent": USER_AGENT}, timeout=10)
            if r.status_code == 200:
                return r.json()
        except Exception as e:
            return {"hits": [], "total_hits": 0, "error": str(e)}
        return {"hits": [], "total_hits": 0}

    def get_modrinth_project(self, project_id):
        headers = {"User-Agent": USER_AGENT}
        try:
            pr = requests.get(f"https://api.modrinth.com/v2/project/{project_id}", headers=headers, timeout=10)
            if pr.status_code != 200:
                return None
            data = pr.json()
            vr = requests.get(f"https://api.modrinth.com/v2/project/{project_id}/version", headers=headers, timeout=15)
            versions = vr.json()[:300] if vr.status_code == 200 else []
            mr = requests.get(f"https://api.modrinth.com/v2/project/{project_id}/members", headers=headers, timeout=10)
            members = mr.json() if mr.status_code == 200 else []
            author = members[0].get("user", {}).get("username", "") if members else ""
            return {"project": data, "versions": versions, "author": author}
        except Exception:
            log_swallowed(f"Modrinth project fetch failed for {project_id}", expected=False)
            return None

    def _pick_best_modrinth_version(self, versions):
        if not versions:
            return None
        for vtype in ("release", "beta", "alpha"):
            match = next((v for v in versions if str(v.get("version_type") or "").lower() == vtype), None)
            if match:
                return match
        return versions[0]

    def install_modrinth_project(self, project_id, project_type="mod", target_instance="", version_id=None, project_title="", project_slug="", game_versions=None, loaders=None):
        headers = {"User-Agent": USER_AGENT}
        if project_type == "modpack":
            base_name = self._safe_name(target_instance or project_title or project_id or "Modpack") or "Modpack"
            inst_name = base_name
            idx = 2
            while os.path.exists(self._instance_path(inst_name)):
                inst_name = f"{base_name} {idx}"
                idx += 1

            tid = self._create_task(f"Modpack: {inst_name}", cancellable=True)

            def worker():
                inst_dir = self._instance_path(inst_name)
                mrpack_path = os.path.join(self._temp_dir, f"{tid}.mrpack")
                try:
                    os.makedirs(self._temp_dir, exist_ok=True)
                    self._update_task(tid, status="Fetching project metadata...", progress=4)
                    pdata = {}
                    pr = requests.get(f"https://api.modrinth.com/v2/project/{project_id}", headers=headers, timeout=15)
                    if pr.status_code == 200:
                        pdata = pr.json()

                    if version_id:
                        vr = requests.get(f"https://api.modrinth.com/v2/version/{version_id}", headers=headers, timeout=15)
                        v_obj = vr.json() if vr.status_code == 200 else None
                    else:
                        v_obj = None
                        gv_list = [str(x).strip() for x in (game_versions or []) if str(x).strip()]
                        ld_list = [str(x).strip().lower() for x in (loaders or []) if str(x).strip()]
                        queries = []
                        if gv_list and ld_list:
                            queries.append({"game_versions": json.dumps(gv_list), "loaders": json.dumps(ld_list)})
                        if gv_list:
                            queries.append({"game_versions": json.dumps(gv_list)})
                        if ld_list:
                            queries.append({"loaders": json.dumps(ld_list)})
                        queries.append({})
                        for qp in queries:
                            vr = requests.get(f"https://api.modrinth.com/v2/project/{project_id}/version", params=qp, headers=headers, timeout=15)
                            v_list = vr.json() if vr.status_code == 200 else []
                            if v_list:
                                v_obj = self._pick_best_modrinth_version(v_list)
                                if v_obj:
                                    break
                    if not v_obj or not v_obj.get("files"):
                        raise ValueError("No downloadable mrpack version found")
                    f_obj = next((f for f in v_obj["files"] if f.get("primary")), v_obj["files"][0])
                    self._update_task(tid, status=f"Downloading {f_obj['filename']}...", progress=10)
                    dl = requests.get(f_obj["url"], headers=headers, stream=True, timeout=60)
                    if dl.status_code != 200:
                        raise ValueError(f"Download failed (HTTP {dl.status_code})")
                    total_sz = int(dl.headers.get("content-length") or 0)
                    done_sz = 0
                    t0 = time.time()
                    with open(mrpack_path, "wb") as f:
                        for chunk in dl.iter_content(chunk_size=32768):
                            if chunk:
                                f.write(chunk)
                                done_sz += len(chunk)
                                dt = max(0.1, time.time() - t0)
                                spd = f"{(done_sz / 1048576) / dt:.2f} MB/s"
                                pct = int((done_sz / total_sz) * 35) if total_sz else 20
                                self._update_task(tid, progress=pct, speed=spd)

                    os.makedirs(inst_dir, exist_ok=True)
                    installed_id, mc_v, ldr, lv_used = self._install_mrpack_safe(mrpack_path, inst_dir, tid)
                    icon_url = pdata.get("icon_url")
                    if icon_url:
                        try:
                            ir = requests.get(icon_url, timeout=8)
                            if ir.status_code == 200:
                                img = Image.open(BytesIO(ir.content)).convert("RGBA")
                                img.thumbnail((128, 128), Image.Resampling.LANCZOS)
                                img.save(os.path.join(inst_dir, "icon.png"), "PNG")
                        except Exception:
                            log_swallowed(f"Could not download modpack icon {icon_url}", expected=True)
                    cfg = {
                        "version_id": installed_id,
                        "loader": ldr,
                        "mc_version": mc_v,
                        "loader_version": lv_used,
                        "update_channel": "release",
                        "project_id": project_id,
                        "created_at": int(time.time()),
                    }
                    self._write_json(os.path.join(inst_dir, "config.json"), cfg)
                    self._finish_task(tid)
                except Exception as e:
                    shutil.rmtree(inst_dir, ignore_errors=True)
                    self._finish_task(tid, error=str(e))
                finally:
                    if os.path.exists(mrpack_path):
                        try:
                            os.remove(mrpack_path)
                        except Exception:
                            pass

            threading.Thread(target=worker, daemon=True).start()
            return {"ok": True, "task_id": tid, "instance": inst_name}

        if not target_instance:
            return {"ok": False, "error": "Select an instance"}
        inst = self.get_instance(target_instance)
        if not inst:
            return {"ok": False, "error": "Instance not found"}

        label = project_title or project_id
        tid = self._create_task(f"{label} -> {target_instance}", cancellable=True)

        def _download_version_file(v_obj, proj_id, proj_slug, proj_title, ctype, target_folder, inst_path, progress_base=20, progress_span=78):
            files = v_obj.get("files") or []
            if not files:
                raise ValueError("No downloadable file found")
            target_file = next((f for f in files if f.get("primary")), files[0])
            out_path = os.path.join(target_folder, target_file["filename"])
            part_path = out_path + ".part"
            want_hashes = clean_expected_hashes(target_file.get("hashes"))
            if os.path.exists(out_path) and self._file_matches_hashes(out_path, want_hashes):
                self._record_content_meta(
                    inst_path,
                    target_file["filename"],
                    project_id=proj_id,
                    slug=proj_slug,
                    title=proj_title or "",
                    ctype=ctype,
                )
                return target_file["filename"]
            self._update_task(tid, status=f"Downloading {target_file['filename']}...", progress=progress_base)
            dl = requests.get(target_file["url"], headers=headers, stream=True, timeout=30)
            if dl.status_code != 200:
                raise ValueError(f"Download failed (HTTP {dl.status_code})")
            total_sz = int(dl.headers.get("content-length") or target_file.get("size") or 0)
            done_sz = 0
            t0 = time.time()
            hashers = {a: hashlib.new(a) for a in want_hashes}
            try:
                with open(part_path, "wb") as f:
                    for chunk in dl.iter_content(chunk_size=32768):
                        if chunk:
                            f.write(chunk)
                            for h in hashers.values():
                                h.update(chunk)
                            done_sz += len(chunk)
                            dt = max(0.1, time.time() - t0)
                            spd = f"{(done_sz / 1048576) / dt:.2f} MB/s"
                            pct = progress_base + int((done_sz / total_sz) * progress_span) if total_sz else min(98, progress_base + progress_span // 2)
                            self._update_task(tid, progress=min(98, pct), speed=spd)
                for algo, want in want_hashes.items():
                    if hashers[algo].hexdigest() != want:
                        raise HashMismatchError(f"{target_file['filename']} failed the {algo} check (corrupted or altered download)")
                os.replace(part_path, out_path)
                part_path = None
            finally:
                if part_path and os.path.exists(part_path):
                    try:
                        os.remove(part_path)
                    except Exception:
                        pass
            self._record_content_meta(
                inst_path,
                target_file["filename"],
                project_id=proj_id,
                slug=proj_slug,
                title=proj_title or "",
                ctype=ctype,
            )
            return target_file["filename"]

        def _remove_other_versions(inst_path, keep_fn, ids):
            for fname, info in self._read_content_meta(inst_path).items():
                if (info or {}).get("type") != "mod" or info.get("project_id") not in ids:
                    continue
                for old in [fname + ".disabled"] + ([fname] if fname != keep_fn else []):
                    old_p = os.path.join(inst_path, "mods", os.path.basename(old))
                    if os.path.isfile(old_p):
                        try:
                            os.remove(old_p)
                        except OSError:
                            log_swallowed(f"Could not remove old version {old}", expected=False)

        def _get_installed_project_ids(inst_path):
            meta = self._read_content_meta(inst_path)
            active_ids = set()
            disabled_map = {}
            for fname, info in meta.items():
                pid_val = (info or {}).get("project_id")
                if pid_val:
                    mods_p = os.path.join(inst_path, "mods", fname)
                    if os.path.exists(mods_p):
                        active_ids.add(pid_val)
                    elif os.path.exists(mods_p + ".disabled"):
                        disabled_map[pid_val] = fname
            return active_ids, disabled_map

        def _resolve_compatible_version(pid, mc_ver, loader, ctype, preferred_vid=None, exact_choice=False):
            if preferred_vid:
                vr = requests.get(f"https://api.modrinth.com/v2/version/{preferred_vid}", headers=headers, timeout=20)
                if vr.status_code == 200:
                    v_obj = vr.json()
                    if exact_choice or ctype != "mod" or not pid:
                        return v_obj
                    gvs = v_obj.get("game_versions") or []
                    lds = [str(x).lower() for x in (v_obj.get("loaders") or [])]
                    mc_ok = (not mc_ver) or (mc_ver in gvs)
                    ld_ok = (not loader) or (loader == "vanilla") or (loader in lds) or (loader == "quilt" and "fabric" in lds)
                    if mc_ok and ld_ok:
                        return v_obj
            if not pid:
                return None
            ver_params = {}
            if mc_ver:
                ver_params["game_versions"] = json.dumps([mc_ver])
            if ctype == "mod" and loader and loader != "vanilla":
                ver_params["loaders"] = json.dumps([loader])
            vr = requests.get(f"https://api.modrinth.com/v2/project/{pid}/version", params=ver_params, headers=headers, timeout=20)
            versions = vr.json() if vr.status_code == 200 else []
            if not versions and ctype == "mod" and loader == "quilt":
                q_params = dict(ver_params)
                q_params["loaders"] = json.dumps(["fabric"])
                vr = requests.get(f"https://api.modrinth.com/v2/project/{pid}/version", params=q_params, headers=headers, timeout=20)
                versions = vr.json() if vr.status_code == 200 else []
            if not versions and ctype in ("resourcepack", "shader", "datapack") and mc_ver:
                m_parts = mc_ver.split(".")
                if len(m_parts) >= 2:
                    minor_ver = ".".join(m_parts[:2])
                    vr = requests.get(f"https://api.modrinth.com/v2/project/{pid}/version", params={"game_versions": json.dumps([minor_ver])}, headers=headers, timeout=20)
                    versions = vr.json() if vr.status_code == 200 else []
            if not versions and ctype in ("resourcepack", "shader", "datapack"):
                vr = requests.get(f"https://api.modrinth.com/v2/project/{pid}/version", headers=headers, timeout=20)
                versions = vr.json() if vr.status_code == 200 else []
            return self._pick_best_modrinth_version(versions)

        def item_worker():
            folder_map = {
                "mod": "mods",
                "resourcepack": "resourcepacks",
                "shader": "shaderpacks",
                "datapack": "datapacks",
            }
            sub_dir = folder_map.get(project_type)
            try:
                if not sub_dir:
                    raise ValueError(f"Unsupported project type: {project_type}")
                self._update_task(tid, status="Finding compatible file...", progress=10)
                mc_ver = str(inst.get("mc_version") or "").strip()
                loader = str(inst.get("loader") or "").strip().lower()
                inst_path = self._instance_path(target_instance)
                target_folder = os.path.join(inst_path, sub_dir)
                os.makedirs(target_folder, exist_ok=True)

                main_ver = _resolve_compatible_version(project_id, mc_ver, loader, project_type, preferred_vid=version_id, exact_choice=bool(version_id))
                if not main_ver:
                    raise ValueError(f"No compatible version found for {loader} {mc_ver}")

                main_fn = _download_version_file(main_ver, project_id, project_slug, project_title or "", project_type, target_folder, inst_path, progress_base=15, progress_span=55)

                if project_type == "mod":
                    _remove_other_versions(inst_path, main_fn, {project_id, main_ver.get("project_id")} - {None, ""})
                    active_ids, disabled_map = _get_installed_project_ids(inst_path)
                    visited = {project_id} | active_ids
                    queue = [
                        d for d in (main_ver.get("dependencies") or [])
                        if d.get("dependency_type") == "required" and (d.get("project_id") or d.get("version_id"))
                    ]
                    mods_folder = os.path.join(inst_path, "mods")
                    os.makedirs(mods_folder, exist_ok=True)
                    dep_count = 0
                    while queue:
                        dep = queue.pop(0)
                        dep_pid = dep.get("project_id")
                        dep_vid = dep.get("version_id")
                        if dep_pid and dep_pid in visited:
                            continue
                        if dep_pid and dep_pid in disabled_map:
                            dis_fn = disabled_map[dep_pid]
                            dis_p = os.path.join(mods_folder, dis_fn + ".disabled")
                            en_p = os.path.join(mods_folder, dis_fn)
                            if os.path.exists(dis_p) and not os.path.exists(en_p):
                                os.replace(dis_p, en_p)
                                self._update_task(tid, status=f"Re-enabled dependency: {dis_fn}...")
                            visited.add(dep_pid)
                            continue
                        dep_ver = _resolve_compatible_version(dep_pid, mc_ver, loader, "mod", preferred_vid=dep_vid)
                        if not dep_ver:
                            continue
                        if not dep_pid:
                            dep_pid = dep_ver.get("project_id")
                        if not dep_pid or dep_pid in visited:
                            continue
                        if dep_pid in disabled_map:
                            dis_fn = disabled_map[dep_pid]
                            dis_p = os.path.join(mods_folder, dis_fn + ".disabled")
                            en_p = os.path.join(mods_folder, dis_fn)
                            if os.path.exists(dis_p) and not os.path.exists(en_p):
                                os.replace(dis_p, en_p)
                                self._update_task(tid, status=f"Re-enabled dependency: {dis_fn}...")
                            visited.add(dep_pid)
                            continue
                        visited.add(dep_pid)
                        dep_title = dep_pid
                        dep_slug = ""
                        try:
                            dpr = requests.get(f"https://api.modrinth.com/v2/project/{dep_pid}", headers=headers, timeout=10)
                            if dpr.status_code == 200:
                                dp_json = dpr.json()
                                dep_title = dp_json.get("title") or dep_pid
                                dep_slug = dp_json.get("slug") or ""
                        except Exception:
                            log_swallowed(f"Modrinth dependency lookup failed for {dep_pid}", expected=False)
                        dep_count += 1
                        self._update_task(tid, status=f"Installing dependency: {dep_title}...", progress=min(95, 70 + dep_count * 5))
                        _download_version_file(dep_ver, dep_pid, dep_slug, dep_title, "mod", mods_folder, inst_path, progress_base=min(92, 70 + dep_count * 5), progress_span=5)
                        for sub_dep in (dep_ver.get("dependencies") or []):
                            spid = sub_dep.get("project_id")
                            svid = sub_dep.get("version_id")
                            if sub_dep.get("dependency_type") == "required" and (spid or svid) and (not spid or spid not in visited):
                                queue.append(sub_dep)

                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))

        threading.Thread(target=item_worker, daemon=True).start()
        return {"ok": True, "task_id": tid}
