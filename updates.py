import json
import os
import threading

import requests

from app_log import swallowed as log_swallowed

from .sharing import MODRINTH_API, SHARE_FOLDERS

STABILITY = {"release": 2, "beta": 1, "alpha": 0}


class UpdatesMixin:
    def _all_content_files(self, inst_dir):
        out = []
        for folder in SHARE_FOLDERS:
            fp = os.path.join(inst_dir, folder)
            if not os.path.isdir(fp):
                continue
            for fn in sorted(os.listdir(fp), key=str.lower):
                full = os.path.join(fp, fn)
                if not self._is_junk_entry(fn) and os.path.isfile(full) and not fn.endswith(".part"):
                    out.append((folder, fn, full))
        return out

    def _modrinth_latest_for_hashes(self, sha1_list, loaders, game_versions):
        if not sha1_list:
            return {}
        body = {"hashes": sha1_list, "algorithm": "sha1"}
        if loaders:
            body["loaders"] = loaders
        if game_versions:
            body["game_versions"] = game_versions
        r = requests.post(f"{MODRINTH_API}/version_files/update", json=body, headers=self._mr_headers(), timeout=40)
        if r.status_code != 200:
            raise ValueError(f"Modrinth update check failed (HTTP {r.status_code})")
        return r.json() or {}

    def _modrinth_project_titles(self, ids):
        titles = {}
        for i in range(0, len(ids), 150):
            try:
                r = requests.get(f"{MODRINTH_API}/projects", params={"ids": json.dumps(ids[i:i + 150])}, headers=self._mr_headers(), timeout=30)
                if r.status_code == 200:
                    for p in r.json() or []:
                        titles[p.get("id")] = (p.get("title") or "", p.get("slug") or "")
            except requests.RequestException:
                log_swallowed("Could not fetch Modrinth project titles", expected=False)
        return titles

    def check_content_updates(self, name):
        try:
            inst_dir, cfg, mc_v, ldr, lv = self._instance_pack_info(name)
            files = self._all_content_files(inst_dir)
            sha_of = {}
            for folder, fn, full in files:
                try:
                    sha_of[(folder, fn)] = self._cached_sha1(full)
                except OSError:
                    log_swallowed(f"Could not hash {full}", expected=False)
            current = self._modrinth_versions_by_hash(sorted(set(sha_of.values())))

            per_folder = {}
            for (folder, fn), sha in sha_of.items():
                if sha in current:
                    per_folder.setdefault(folder, []).append(sha)

            latest = {}
            gv = [mc_v] if mc_v else []
            if ldr and ldr != "vanilla" and per_folder.get("mods"):
                mod_loaders = [ldr] + (["fabric"] if ldr == "quilt" else [])
                latest.update(self._modrinth_latest_for_hashes(per_folder["mods"], mod_loaders, gv))
            if per_folder.get("resourcepacks"):
                latest.update(self._modrinth_latest_for_hashes(per_folder["resourcepacks"], ["minecraft"], gv))
            if per_folder.get("shaderpacks"):
                latest.update(self._modrinth_latest_for_hashes(per_folder["shaderpacks"], [], gv))
        except requests.RequestException:
            return {"ok": False, "error": "Could not reach Modrinth. Check your internet connection."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

        updates = []
        for (folder, fn), sha in sha_of.items():
            cur = current.get(sha)
            new = latest.get(sha)
            if not cur or not new or new.get("id") == cur.get("id"):
                continue
            if str(new.get("date_published") or "") <= str(cur.get("date_published") or ""):
                continue
            if STABILITY.get(new.get("version_type"), 0) < STABILITY.get(cur.get("version_type"), 0):
                continue
            updates.append({
                "folder": folder,
                "filename": fn,
                "enabled": not fn.endswith(".disabled"),
                "project_id": new.get("project_id") or cur.get("project_id") or "",
                "current": cur.get("version_number") or "",
                "latest": new.get("version_number") or "",
                "version_id": new.get("id"),
                "version_type": new.get("version_type") or "release",
            })
        titles = self._modrinth_project_titles(sorted({u["project_id"] for u in updates if u["project_id"]}))
        for u in updates:
            u["title"] = titles.get(u["project_id"], ("", ""))[0] or u["filename"]
        updates.sort(key=lambda u: (u["folder"] != "mods", u["title"].lower()))
        return {
            "ok": True,
            "updates": updates,
            "checked": len(sha_of),
            "not_on_modrinth": sum(1 for s in sha_of.values() if s not in current),
        }

    def apply_content_updates(self, name, items):
        try:
            inst_dir, cfg, mc_v, ldr, lv = self._instance_pack_info(name)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        if name in self.get_running_instances():
            return {"ok": False, "error": "Close the game before updating its mods"}
        todo = []
        for it in items or []:
            folder = str((it or {}).get("folder") or "")
            fn = os.path.basename(str((it or {}).get("filename") or ""))
            vid = str((it or {}).get("version_id") or "")
            if folder in SHARE_FOLDERS and fn and vid and os.path.isfile(os.path.join(inst_dir, folder, fn)):
                todo.append((folder, fn, vid))
        if not todo:
            return {"ok": False, "error": "Nothing to update"}

        tid = self._create_task(f"Update {len(todo)} items: {name}")

        def worker():
            failed = []
            try:
                versions = self._modrinth_versions_by_id(sorted({t[2] for t in todo}))
                meta = self._read_content_meta(inst_dir)
                for idx, (folder, old_fn, vid) in enumerate(todo):
                    self._update_task(tid, status=f"Updating {old_fn} ({idx + 1}/{len(todo)})...", progress=5 + int(idx / len(todo) * 90))
                    ver = versions.get(vid) or {}
                    vfiles = ver.get("files") or []
                    vfile = next((f for f in vfiles if f.get("primary")), vfiles[0] if vfiles else None)
                    if not vfile or not vfile.get("url"):
                        failed.append(old_fn)
                        continue
                    was_disabled = old_fn.endswith(".disabled")
                    new_fn = os.path.basename(vfile["filename"]) + (".disabled" if was_disabled else "")
                    dest = os.path.join(inst_dir, folder, new_fn)
                    try:
                        self._download_url_with_retries(vfile["url"], dest, retries=2, expected_hashes=vfile.get("hashes"))
                    except Exception:
                        log_swallowed(f"Update download failed for {old_fn}", expected=False)
                        failed.append(old_fn)
                        continue
                    if new_fn != old_fn:
                        try:
                            os.remove(os.path.join(inst_dir, folder, old_fn))
                        except OSError:
                            log_swallowed(f"Could not remove old file {old_fn}", expected=False)
                    old_key = old_fn[:-9] if was_disabled else old_fn
                    old_meta = meta.get(old_key) or {}
                    ctype = {"mods": "mod", "resourcepacks": "resourcepack", "shaderpacks": "shader"}[folder]
                    self._record_content_meta(inst_dir, new_fn, project_id=ver.get("project_id") or old_meta.get("project_id", ""),
                                              slug=old_meta.get("slug", ""), title=old_meta.get("title", ""), ctype=ctype)
                    if new_fn != old_fn and old_key in meta:
                        with self._lock:
                            cur = self._read_content_meta(inst_dir)
                            cur.pop(old_key, None)
                            self._write_json(self._content_meta_path(inst_dir), cur)
                if failed:
                    self._finish_task(tid, error=f"{len(failed)} could not be updated: {', '.join(failed[:5])}")
                else:
                    self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}
