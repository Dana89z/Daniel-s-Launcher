import base64
from io import BytesIO
import os
import shutil
import threading
import time
import zipfile

import gdown
from PIL import Image #type: ignore

from app_log import swallowed as log_swallowed


class InstanceFilesMixin:
    def list_instance_files(self, name, rel_path=""):
        inst_dir = self._instance_path(name)
        target = self._safe_subpath(inst_dir, rel_path)
        if not os.path.isdir(target):
            return []
        entries = []
        for entry in sorted(os.listdir(target), key=lambda s: (not os.path.isdir(os.path.join(target, s)), s.lower())):
            full = os.path.join(target, entry)
            is_dir = os.path.isdir(full)
            rel = os.path.relpath(full, inst_dir).replace("\\", "/")
            try:
                size = 0 if is_dir else os.path.getsize(full)
                mtime = int(os.path.getmtime(full))
            except Exception:
                size = 0
                mtime = 0
            entries.append({"name": entry, "rel_path": rel, "is_dir": is_dir, "size_bytes": size, "mtime": mtime})
        return entries

    def read_instance_file(self, name, rel_path):
        inst_dir = self._instance_path(name)
        target = self._safe_subpath(inst_dir, rel_path)
        if not os.path.isfile(target):
            return {"ok": False, "error": "File not found"}
        if os.path.getsize(target) > 512 * 1024:
            return {"ok": False, "error": "File too large to edit (>512 KB)"}
        try:
            with open(target, "r", encoding="utf-8") as f:
                return {"ok": True, "content": f.read(), "rel_path": rel_path}
        except UnicodeDecodeError:
            return {"ok": False, "error": "Binary file cannot be edited as text"}

    def save_instance_file(self, name, rel_path, content):
        inst_dir = self._instance_path(name)
        target = self._safe_subpath(inst_dir, rel_path)
        if os.path.isdir(target):
            return {"ok": False, "error": "Target is a folder"}
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            tmp_path = target + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(str(content if content is not None else ""))
            os.replace(tmp_path, target)
            return {"ok": True}
        except Exception as e:
            self._log_event("ERROR", f"save_instance_file failed for {rel_path}: {e}")
            return {"ok": False, "error": str(e)}

    def delete_instance_file(self, name, rel_path):
        inst_dir = self._instance_path(name)
        target = self._safe_subpath(inst_dir, rel_path)
        if os.path.abspath(target) == os.path.abspath(inst_dir):
            return {"ok": False, "error": "Cannot delete root"}
        try:
            if os.path.isdir(target):
                shutil.rmtree(target)
            elif os.path.isfile(target):
                os.remove(target)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_instance_folder(self, name, rel_path=""):
        inst_dir = self._instance_path(name)
        target = self._safe_subpath(inst_dir, rel_path)
        os.makedirs(target, exist_ok=True)
        os.startfile(target)
        return {"ok": True}

    def list_instance_worlds(self, name):
        inst_dir = self._instance_path(name)
        saves_dir = os.path.join(inst_dir, "saves")
        if not os.path.isdir(saves_dir):
            return []
        worlds = []
        for w in sorted(os.listdir(saves_dir), key=lambda s: s.lower()):
            wp = os.path.join(saves_dir, w)
            if not os.path.isdir(wp):
                continue
            icon_b64 = None
            w_icon = os.path.join(wp, "icon.png")
            if os.path.isfile(w_icon):
                try:
                    with open(w_icon, "rb") as f:
                        icon_b64 = f"data:image/png;base64,{base64.b64encode(f.read()).decode('ascii')}"
                except Exception:
                    log_swallowed(f"Could not read world icon {w_icon}", expected=True)
            worlds.append({
                "name": w,
                "size_bytes": self._dir_size(wp),
                "mtime": int(os.path.getmtime(wp)),
                "has_level_dat": os.path.isfile(os.path.join(wp, "level.dat")),
                "icon": icon_b64,
            })
        return worlds

    def _free_world_dir(self, saves_dir, world_name):
        base = self._safe_name(world_name) or "World"
        dst = os.path.join(saves_dir, base)
        idx = 2
        while os.path.exists(dst):
            dst = os.path.join(saves_dir, f"{base} ({idx})")
            idx += 1
        return dst

    def install_world(self, name, source):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}
        src = str(source or "").strip().strip('"').strip("'")
        if not src:
            return {"ok": False, "error": "World source is required"}
        saves_dir = os.path.join(inst_dir, "saves")
        tid = self._create_task(f"World -> {name}")

        def worker():
            downloaded = None
            ext_dir = os.path.join(self._temp_dir, f"world_ext_{tid}")
            try:
                os.makedirs(saves_dir, exist_ok=True)
                if os.path.isdir(src):
                    self._update_task(tid, status="Copying world folder...", progress=35)
                    dst = self._free_world_dir(saves_dir, os.path.basename(src.rstrip("\\/")))
                    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("session.lock"))
                    self._finish_task(tid)
                    return

                is_url = "http://" in src or "https://" in src or "drive.google.com" in src or "drive.usercontent.google.com" in src
                if is_url:
                    os.makedirs(self._temp_dir, exist_ok=True)
                    downloaded = os.path.join(self._temp_dir, f"world_{tid}.zip")
                    self._update_task(tid, status="Downloading world archive...", progress=25)
                    dl_url = src if src.lower().startswith(("http://", "https://")) else "https://" + src
                    gdown.download(dl_url, output=downloaded, quiet=True)
                    zip_path = downloaded
                else:
                    zip_path = src

                if not os.path.isfile(zip_path) or not zipfile.is_zipfile(zip_path):
                    raise ValueError("Invalid world archive or URL")

                self._update_task(tid, status="Extracting world...", progress=65)
                self._safe_extract_zip(zip_path, ext_dir)
                worlds = []
                for r, dirs, fs in os.walk(ext_dir):
                    if "level.dat" in fs:
                        worlds.append(r)
                        dirs.clear()
                if not worlds:
                    raise ValueError("No Minecraft world (level.dat) found in this archive")
                for w in worlds:
                    w_name = os.path.splitext(os.path.basename(zip_path))[0] if w == ext_dir else os.path.basename(w)
                    shutil.move(w, self._free_world_dir(saves_dir, w_name))
                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))
            finally:
                shutil.rmtree(ext_dir, ignore_errors=True)
                if downloaded and os.path.exists(downloaded):
                    try:
                        os.remove(downloaded)
                    except Exception:
                        pass

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def delete_world(self, name, world_name):
        inst_dir = self._instance_path(name)
        wp = self._safe_subpath(inst_dir, os.path.join("saves", world_name))
        if os.path.isdir(wp):
            try:
                shutil.rmtree(wp)
                return {"ok": True}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "World not found"}

    def backup_world(self, name, world_name):
        inst_dir = self._instance_path(name)
        wp = self._safe_subpath(inst_dir, os.path.join("saves", world_name))
        if not os.path.isdir(wp):
            return {"ok": False, "error": "World not found"}
        os.makedirs(self._backups_dir, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        out = os.path.join(self._backups_dir, f"{name}_{world_name}_{ts}.zip")
        tid = self._create_task(f"Backup {world_name}")

        def worker():
            try:
                self._update_task(tid, status=f"Zipping {world_name}...", progress=30)
                files = [os.path.join(r, fn) for r, _, fs in os.walk(wp) for fn in fs]
                self._zip_files(out, os.path.dirname(wp), files)
                self._register_backup(os.path.basename(out), "world", name, world_name)
                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid, "path": out}

    def list_all_screenshots(self):
        shots = []
        if not os.path.isdir(self._instances_dir):
            return shots
        for inst_name in sorted(os.listdir(self._instances_dir)):
            sdir = os.path.join(self._instances_dir, inst_name, "screenshots")
            if not os.path.isdir(sdir):
                continue
            for fn in sorted(os.listdir(sdir), reverse=True):
                if not fn.lower().endswith((".png", ".jpg", ".jpeg")):
                    continue
                fp = os.path.join(sdir, fn)
                try:
                    img = Image.open(fp)
                    img.thumbnail((360, 220), Image.Resampling.LANCZOS)
                    buf = BytesIO()
                    img.save(buf, format="PNG")
                    thumb = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
                    shots.append({
                        "instance": inst_name,
                        "filename": fn,
                        "path": fp,
                        "mtime": int(os.path.getmtime(fp)),
                        "thumb": thumb,
                    })
                except Exception:
                    log_swallowed(f"Could not build thumbnail for {fp}", expected=True)
                if len(shots) >= 60:
                    return shots
        shots.sort(key=lambda x: x["mtime"], reverse=True)
        return shots

    def get_screenshot_full(self, path):
        if not os.path.isfile(path):
            return None
        try:
            with open(path, "rb") as f:
                return f"data:image/png;base64,{base64.b64encode(f.read()).decode('ascii')}"
        except Exception:
            log_swallowed(f"Could not read screenshot {path}", expected=False)
            return None
