import base64
import os
import shutil
import threading
import time

from PIL import Image #type: ignore

from app_log import swallowed as log_swallowed


class InstancesMixin:
    def _read_icon_b64(self, instance_dir):
        icon_path = os.path.join(instance_dir, "icon.png")
        if os.path.isfile(icon_path):
            try:
                with open(icon_path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                return f"data:image/png;base64,{b64}"
            except Exception:
                log_swallowed(f"Could not read instance icon {icon_path}", expected=True)
        return None

    def list_instances(self):
        os.makedirs(self._instances_dir, exist_ok=True)
        result = []
        running_set = set(self.get_running_instances())
        for name in sorted(os.listdir(self._instances_dir), key=lambda s: s.lower()):
            inst_dir = os.path.join(self._instances_dir, name)
            if not os.path.isdir(inst_dir):
                continue
            cfg = self._read_json(os.path.join(inst_dir, "config.json"), {})
            version_id = cfg.get("version_id", "")
            mc_ver, loader = self._infer_loader_and_mc(version_id, cfg)
            mods_dir = os.path.join(inst_dir, "mods")
            mods_count = 0
            if os.path.isdir(mods_dir):
                mods_count = sum(1 for f in os.listdir(mods_dir) if f.endswith(".jar") or f.endswith(".jar.disabled"))
            saves_dir = os.path.join(inst_dir, "saves")
            worlds_count = 0
            if os.path.isdir(saves_dir):
                worlds_count = sum(1 for d in os.listdir(saves_dir) if os.path.isdir(os.path.join(saves_dir, d)))
            result.append({
                "name": name,
                "version_id": version_id,
                "mc_version": mc_ver,
                "loader": loader,
                "loader_version": cfg.get("loader_version", ""),
                "update_channel": cfg.get("update_channel", "release"),
                "icon": self._read_icon_b64(inst_dir),
                "icon_seed": cfg.get("icon_seed", sum(ord(c) for c in name) % 8),
                "mods_count": mods_count,
                "worlds_count": worlds_count,
                "play_time_sec": int(cfg.get("play_time_sec", 0)),
                "last_played": cfg.get("last_played"),
                "running": name in running_set,
                "overrides": cfg.get("overrides", {}),
            })
        return result

    def get_instance(self, name):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return None
        cfg = self._read_json(os.path.join(inst_dir, "config.json"), {})
        version_id = cfg.get("version_id", "")
        mc_ver, loader = self._infer_loader_and_mc(version_id, cfg)
        running_set = set(self.get_running_instances())
        return {
            "name": os.path.basename(inst_dir),
            "path": inst_dir,
            "version_id": version_id,
            "mc_version": mc_ver,
            "loader": loader,
            "loader_version": cfg.get("loader_version", ""),
            "update_channel": cfg.get("update_channel", "release"),
            "icon": self._read_icon_b64(inst_dir),
            "icon_seed": cfg.get("icon_seed", sum(ord(c) for c in name) % 8),
            "play_time_sec": int(cfg.get("play_time_sec", 0)),
            "last_played": cfg.get("last_played"),
            "running": name in running_set,
            "overrides": cfg.get("overrides", {"java": False, "window": False}),
            "memory_mb": cfg.get("memory_mb"),
            "java_path": cfg.get("java_path", ""),
            "java_args": cfg.get("java_args", ""),
            "env_vars": cfg.get("env_vars", ""),
            "fullscreen": cfg.get("fullscreen"),
            "window_width": cfg.get("window_width"),
            "window_height": cfg.get("window_height"),
        }

    def create_instance(self, payload):
        mode = payload.get("mode", "custom")
        name = self._safe_name(payload.get("name", ""))
        if not name:
            return {"ok": False, "error": "Instance name is required"}
        inst_dir = self._instance_path(name)
        if os.path.exists(inst_dir):
            return {"ok": False, "error": f"Instance '{name}' already exists"}

        tid = self._create_task(name, cancellable=True)

        def worker():
            try:
                os.makedirs(inst_dir, exist_ok=True)
                for sub in ["mods", "resourcepacks", "shaderpacks", "saves", "screenshots"]:
                    os.makedirs(os.path.join(inst_dir, sub), exist_ok=True)

                icon_b64 = payload.get("icon_b64")
                if icon_b64 and "," in icon_b64:
                    raw = base64.b64decode(icon_b64.split(",", 1)[1])
                    with open(os.path.join(inst_dir, "icon.png"), "wb") as f:
                        f.write(raw)

                if mode == "custom":
                    loader_name = str(payload.get("loader", "fabric")).lower()
                    mc_ver = str(payload.get("mc_version", "1.20.1")).strip()
                    loader_ver = str(payload.get("loader_version", "")).strip()
                    installed_id, lv_used = self._install_loader_core(loader_name, mc_ver, loader_ver, tid)
                    cfg = {
                        "version_id": installed_id,
                        "loader": loader_name,
                        "mc_version": mc_ver,
                        "loader_version": lv_used,
                        "update_channel": "release",
                        "icon_seed": payload.get("icon_seed", sum(ord(c) for c in name) % 8),
                        "created_at": int(time.time()),
                    }
                    self._write_json(os.path.join(inst_dir, "config.json"), cfg)

                elif mode == "upload":
                    source = str(payload.get("source", "")).strip()
                    mc_ver_opt = str(payload.get("mc_version", "")).strip()
                    ldr_opt = str(payload.get("loader", "")).strip().lower()
                    lv_opt = str(payload.get("loader_version", "")).strip()
                    self._execute_modpack_import(
                        source=source,
                        inst_dir=inst_dir,
                        tid=tid,
                        mc_override=mc_ver_opt,
                        ldr_override=ldr_opt,
                        lv_override=lv_opt,
                        icon_seed=int(payload.get("icon_seed") or 0),
                    )

                elif mode == "import":
                    src_dir = str(payload.get("source_dir", "")).strip()
                    if not src_dir or not os.path.isdir(src_dir):
                        raise ValueError("Source folder does not exist")
                    self._update_task(tid, status="Scanning imported folder...", progress=20)
                    detected_mc = str(payload.get("mc_version", "")).strip()
                    detected_ldr = str(payload.get("loader", "")).strip().lower()
                    if not detected_mc:
                        for fn in os.listdir(src_dir):
                            if fn.endswith(".json") and fn != "TLauncherAdditional.json":
                                d = self._read_json(os.path.join(src_dir, fn), {})
                                inh = d.get("inheritsFrom") or d.get("jar")
                                if inh:
                                    detected_mc = str(inh)
                                    vid = str(d.get("id", fn[:-5]))
                                    _, detected_ldr = self._infer_loader_and_mc(vid, {})
                                    break
                                if d.get("mainClass") and d.get("id"):
                                    detected_mc = str(d["id"])
                                    detected_ldr = "vanilla"
                                    break
                    if not detected_mc:
                        detected_mc = "1.20.1"
                    if not detected_ldr:
                        detected_ldr = "forge"

                    installed_id, lv_used = self._install_loader_core(detected_ldr, detected_mc, "", tid)
                    self._update_task(tid, status="Copying mods & configs...", progress=85)
                    for sub in ["mods", "config", "resourcepacks", "shaderpacks", "saves", "screenshots", "defaultconfigs"]:
                        sp = os.path.join(src_dir, sub)
                        if os.path.isdir(sp):
                            shutil.copytree(sp, os.path.join(inst_dir, sub), dirs_exist_ok=True)
                    for ef in ["options.txt", "servers.dat"]:
                        ep = os.path.join(src_dir, ef)
                        if os.path.isfile(ep):
                            shutil.copy2(ep, os.path.join(inst_dir, ef))
                    cfg = {
                        "version_id": installed_id,
                        "loader": detected_ldr,
                        "mc_version": detected_mc,
                        "loader_version": lv_used,
                        "update_channel": "release",
                        "icon_seed": payload.get("icon_seed", 0),
                        "created_at": int(time.time()),
                    }
                    self._write_json(os.path.join(inst_dir, "config.json"), cfg)

                self._finish_task(tid)
            except Exception as e:
                shutil.rmtree(inst_dir, ignore_errors=True)
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid, "name": name}

    def update_instance(self, name, patch):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}

        cfg_path = os.path.join(inst_dir, "config.json")
        cfg = self._read_json(cfg_path, {})

        new_name = self._safe_name(patch.get("new_name", "")) if "new_name" in patch else ""
        if new_name and new_name != name:
            if name in self._running_procs:
                return {"ok": False, "error": "Stop instance before renaming"}
            new_dir = self._instance_path(new_name)
            if os.path.exists(new_dir) and os.path.normcase(new_dir) != os.path.normcase(inst_dir):
                return {"ok": False, "error": "Target name already exists"}
            os.rename(inst_dir, new_dir)
            inst_dir = new_dir
            cfg_path = os.path.join(inst_dir, "config.json")
            name = new_name

        for key in [
            "update_channel", "overrides", "memory_mb", "java_path", "java_args", "env_vars",
            "fullscreen", "window_width", "window_height",
            "loader", "mc_version", "loader_version", "icon_seed"
        ]:
            if key in patch:
                cfg[key] = patch[key]

        self._write_json(cfg_path, cfg)
        return {"ok": True, "instance": self.get_instance(name)}

    def delete_instance(self, name):
        if name in self.get_running_instances():
            return {"ok": False, "error": "Instance is running"}
        inst_dir = self._instance_path(name)
        if os.path.isdir(inst_dir):
            try:
                shutil.rmtree(inst_dir)
                return {"ok": True}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "Not found"}

    def duplicate_instance(self, name, new_name=None):
        src = self._instance_path(name)
        if not os.path.isdir(src):
            return {"ok": False, "error": "Source not found"}
        target_name = self._safe_name(new_name) if new_name else f"{name} Copy"
        idx = 2
        while os.path.exists(self._instance_path(target_name)):
            target_name = f"{name} Copy {idx}"
            idx += 1
        dst = self._instance_path(target_name)
        tid = self._create_task(f"Duplicate {target_name}")

        def worker():
            try:
                self._update_task(tid, status=f"Copying {name}...", progress=30)
                shutil.copytree(src, dst)
                self._finish_task(tid)
            except Exception as e:
                shutil.rmtree(dst, ignore_errors=True)
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "name": target_name, "task_id": tid}

    def repair_instance(self, name):
        inst = self.get_instance(name)
        if not inst:
            return {"ok": False, "error": "Instance not found"}
        tid = self._create_task(f"Repair {name}")

        def worker():
            try:
                installed_id, lv = self._install_loader_core(inst["loader"], inst["mc_version"], inst["loader_version"], tid)
                self.update_instance(name, {"loader_version": lv})
                cfg_path = os.path.join(self._instance_path(name), "config.json")
                cfg = self._read_json(cfg_path, {})
                cfg["version_id"] = installed_id
                self._write_json(cfg_path, cfg)
                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def change_instance_loader(self, name, new_loader, new_mc_ver, new_loader_ver=""):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}
        tid = self._create_task(f"Update {name}")

        def worker():
            try:
                installed_id, lv = self._install_loader_core(new_loader.lower(), new_mc_ver.strip(), new_loader_ver.strip(), tid)
                cfg_path = os.path.join(inst_dir, "config.json")
                cfg = self._read_json(cfg_path, {})
                cfg["version_id"] = installed_id
                cfg["loader"] = new_loader.lower()
                cfg["mc_version"] = new_mc_ver.strip()
                cfg["loader_version"] = lv
                self._write_json(cfg_path, cfg)
                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def upload_instance_icon(self, name):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}
        file_path = self.pick_file("Select Icon", ("Images (*.png;*.jpg;*.jpeg;*.webp)",))
        if not file_path:
            return {"ok": False, "cancelled": True}
        img = Image.open(file_path).convert("RGBA")
        img.thumbnail((128, 128), Image.Resampling.LANCZOS)
        out_path = os.path.join(inst_dir, "icon.png")
        img.save(out_path, "PNG")
        return {"ok": True, "icon": self._read_icon_b64(inst_dir)}

    def _dedupe_instance_name(self, base_name):
        clean = self._safe_name(base_name) or "Imported Modpack"
        cand = clean
        idx = 2
        while os.path.exists(self._instance_path(cand)):
            cand = f"{clean} ({idx})"
            idx += 1
        return cand
