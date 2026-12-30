import os
import re
import shutil
import threading
import time
import uuid
import zipfile

from app_log import swallowed as log_swallowed


AUTO_BACKUPS_KEPT = 3
AUTO_BACKUP_FREE_BYTES = 2 * 1024 ** 3


class BackupsMixin:
    def _zip_files(self, out_zip, base_dir, files):
        part = out_zip + ".part"
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
                for full in files:
                    if os.path.basename(full) != "session.lock":
                        z.write(self._win_long_path(full), os.path.relpath(full, base_dir))
            os.replace(part, out_zip)
        finally:
            if os.path.exists(part):
                os.remove(part)

    def _replace_dir(self, src, dst):
        os.makedirs(self._temp_dir, exist_ok=True)
        old = os.path.join(self._temp_dir, ".old-" + uuid.uuid4().hex[:8])
        had_old = os.path.isdir(dst)
        if had_old:
            os.rename(dst, old)
        try:
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("session.lock"))
        except Exception:
            shutil.rmtree(dst, ignore_errors=True)
            if had_old:
                os.rename(old, dst)
            raise
        if had_old:
            shutil.rmtree(old, ignore_errors=True)

    def _register_backup(self, filename, backup_type, instance_name, world_name="", auto=False):
        with self._lock:
            idx = self._read_json(self._backups_index_path, {})
            if not isinstance(idx, dict):
                idx = {}
            idx[filename] = {
                "type": backup_type,
                "instance": instance_name,
                "world": world_name,
                "created_at": int(time.time()),
                "auto": auto,
            }
            self._write_json(self._backups_index_path, idx)

    def _infer_backup_meta(self, filename, zip_path, instance_names):
        btype = "world"
        inst = ""
        world = ""
        try:
            with zipfile.ZipFile(zip_path, "r") as z:
                names = z.namelist()
            if "config.json" in names:
                btype = "instance"
            else:
                for n in names:
                    if n.endswith("/level.dat"):
                        world = n.split("/")[0]
                        break
        except Exception:
            log_swallowed(f"Could not read backup metadata from {zip_path}", expected=True)
        for cand in sorted(instance_names, key=len, reverse=True):
            if filename.startswith(cand + "_"):
                inst = cand
                break
        if btype == "world" and not world and inst:
            rest = filename[len(inst) + 1:]
            m = re.match(r"(.+?)_\d{8}_\d{6}\.zip$", rest)
            if m:
                world = m.group(1)
        return {"type": btype, "instance": inst, "world": world}

    def list_backups(self, instance_name=None):
        os.makedirs(self._backups_dir, exist_ok=True)
        idx = self._read_json(self._backups_index_path, {})
        if not isinstance(idx, dict):
            idx = {}
        known_insts = []
        if os.path.isdir(self._instances_dir):
            known_insts = [n for n in os.listdir(self._instances_dir) if os.path.isdir(os.path.join(self._instances_dir, n))]
        items = []
        for fn in os.listdir(self._backups_dir):
            if not fn.lower().endswith(".zip") or fn.startswith("debug_info_"):
                continue
            fp = os.path.join(self._backups_dir, fn)
            if not os.path.isfile(fp):
                continue
            meta = idx.get(fn)
            if not meta:
                meta = self._infer_backup_meta(fn, fp, known_insts)
            inst = meta.get("instance", "")
            if instance_name and inst != instance_name:
                continue
            try:
                sz = os.path.getsize(fp)
                mt = int(meta.get("created_at") or os.path.getmtime(fp))
            except Exception:
                sz = 0
                mt = 0
            items.append({
                "filename": fn,
                "type": meta.get("type", "instance"),
                "instance": inst,
                "world": meta.get("world", ""),
                "size_bytes": sz,
                "created_at": mt,
                "auto": bool(meta.get("auto")),
            })
        items.sort(key=lambda x: x["created_at"], reverse=True)
        return items

    def _auto_backup_worlds(self, name, since):
        saves = os.path.join(self._instance_path(name), "saves")
        if not os.path.isdir(saves):
            return
        os.makedirs(self._backups_dir, exist_ok=True)
        for fn in os.listdir(self._backups_dir):
            if fn.startswith(f"{name}_") and fn.endswith("_auto.zip.part"):
                os.remove(os.path.join(self._backups_dir, fn))
        for world in sorted(os.listdir(saves)):
            wp = os.path.join(saves, world)
            level = os.path.join(wp, "level.dat")
            if not os.path.isfile(level) or os.path.getmtime(level) < since:
                continue

            def files():
                for r, _, fs in os.walk(wp):
                    for f in fs:
                        if name in self._launching or name in self._running_procs:
                            raise InterruptedError
                        yield os.path.join(r, f)

            fn = f"{name}_{world}_{time.strftime('%Y%m%d_%H%M%S')}_auto.zip"
            try:
                if shutil.disk_usage(self._backups_dir).free < self._dir_size(wp) + AUTO_BACKUP_FREE_BYTES:
                    raise OSError("not enough free disk space")
                self._zip_files(os.path.join(self._backups_dir, fn), saves, files())
                self._register_backup(fn, "world", name, world, auto=True)
                autos = [b for b in self.list_backups(name) if b["auto"] and b["world"] == world]
                for old in autos[AUTO_BACKUPS_KEPT:]:
                    self.delete_backup(old["filename"])
            except InterruptedError:
                self._log_event("INFO", f"Automatic backup of '{world}' skipped: the game was started again")
                return
            except Exception as e:
                self._finish_task(self._create_task(f"Automatic backup of {world}"), error=str(e))

    def delete_backup(self, filename):
        bn = os.path.basename(str(filename or ""))
        if not bn or not bn.lower().endswith(".zip"):
            return {"ok": False, "error": "Invalid backup filename"}
        fp = os.path.join(self._backups_dir, bn)
        if not os.path.isfile(fp):
            return {"ok": False, "error": "Backup not found"}
        try:
            os.remove(fp)
            with self._lock:
                idx = self._read_json(self._backups_index_path, {})
                if isinstance(idx, dict) and bn in idx:
                    del idx[bn]
                    self._write_json(self._backups_index_path, idx)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def create_instance_backup(self, name, include_worlds=True):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}
        os.makedirs(self._backups_dir, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        fn = f"{name}_backup_{ts}.zip"
        out_zip = os.path.join(self._backups_dir, fn)
        tid = self._create_task(f"Backup {name}")

        def worker():
            try:
                self._update_task(tid, status=f"Backing up {name}...", progress=25)
                folders = ["mods", "config", "resourcepacks", "shaderpacks", "datapacks", "defaultconfigs"]
                if include_worlds:
                    folders.append("saves")
                files = [os.path.join(inst_dir, item) for item in ["config.json", "options.txt", "servers.dat", "icon.png"]]
                files = [fp for fp in files if os.path.isfile(fp)]
                for folder in folders:
                    for r, _, fs in os.walk(os.path.join(inst_dir, folder)):
                        files.extend(os.path.join(r, f_name) for f_name in fs)
                self._zip_files(out_zip, inst_dir, files)
                self._register_backup(fn, "instance", name, "")
                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid, "filename": fn}

    def restore_backup(self, filename, target_instance=None):
        bn = os.path.basename(str(filename or ""))
        fp = os.path.join(self._backups_dir, bn)
        if not os.path.isfile(fp):
            return {"ok": False, "error": "Backup file not found"}
        known_insts = []
        if os.path.isdir(self._instances_dir):
            known_insts = [n for n in os.listdir(self._instances_dir) if os.path.isdir(os.path.join(self._instances_dir, n))]
        idx = self._read_json(self._backups_index_path, {})
        meta = idx.get(bn) if isinstance(idx, dict) else None
        if not meta:
            meta = self._infer_backup_meta(bn, fp, known_insts)
        inst_name = str(target_instance or meta.get("instance") or "").strip()
        if not inst_name:
            return {"ok": False, "error": "Target instance unknown"}
        if inst_name in self.get_running_instances():
            return {"ok": False, "error": f"Stop '{inst_name}' before restoring backup"}
        inst_dir = self._instance_path(inst_name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Target instance does not exist"}

        tid = self._create_task(f"Restore -> {inst_name}")

        def worker():
            ext_dir = os.path.join(self._temp_dir, f"restore_{tid}")
            try:
                self._update_task(tid, status="Extracting backup...", progress=25)
                os.makedirs(ext_dir, exist_ok=True)
                with zipfile.ZipFile(fp, "r") as z:
                    z.extractall(ext_dir)
                btype = meta.get("type", "instance")
                if btype == "world" or not os.path.isfile(os.path.join(ext_dir, "config.json")):
                    world_src = None
                    world_name = meta.get("world") or "Restored World"
                    for r, _, fs in os.walk(ext_dir):
                        if "level.dat" in fs:
                            world_src = r
                            world_name = os.path.basename(r) if os.path.abspath(r) != os.path.abspath(ext_dir) else world_name
                            break
                    if not world_src:
                        subs = [d for d in os.listdir(ext_dir) if os.path.isdir(os.path.join(ext_dir, d))]
                        if subs:
                            world_src = os.path.join(ext_dir, subs[0])
                            world_name = subs[0]
                    if not world_src:
                        raise ValueError("Backup does not contain a valid world folder")
                    self._update_task(tid, status=f"Restoring world {world_name}...", progress=65)
                    dst_w = self._safe_subpath(inst_dir, os.path.join("saves", self._safe_name(world_name) or "World"))
                    os.makedirs(os.path.dirname(dst_w), exist_ok=True)
                    self._replace_dir(world_src, dst_w)
                else:
                    self._update_task(tid, status=f"Restoring {inst_name}...", progress=65)
                    for item in ["config.json", "options.txt", "servers.dat", "icon.png"]:
                        sp = os.path.join(ext_dir, item)
                        if os.path.isfile(sp):
                            shutil.copy2(sp, os.path.join(inst_dir, item))
                    for folder in ["mods", "config", "resourcepacks", "shaderpacks", "datapacks", "defaultconfigs", "saves"]:
                        sp = os.path.join(ext_dir, folder)
                        if os.path.isdir(sp):
                            self._replace_dir(sp, os.path.join(inst_dir, folder))
                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))
            finally:
                shutil.rmtree(ext_dir, ignore_errors=True)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def open_backups_folder(self):
        os.makedirs(self._backups_dir, exist_ok=True)
        os.startfile(self._backups_dir)
        return {"ok": True, "path": self._backups_dir}
