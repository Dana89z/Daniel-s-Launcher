import json
import os
import threading
import time
import zipfile

from app_log import swallowed as log_swallowed


class ModpackExportMixin:
    def _build_portable_config(self, cfg, datos_name=""):
        version_id = str(cfg.get("version_id") or "")
        mc_v, ldr = self._infer_loader_and_mc(version_id, cfg)
        out = {
            "version_id": version_id,
            "loader": ldr,
            "mc_version": mc_v,
            "loader_version": str(cfg.get("loader_version") or ""),
            "update_channel": str(cfg.get("update_channel") or "release"),
            "icon_seed": int(cfg.get("icon_seed") or 0),
        }
        if datos_name:
            out["source_name"] = datos_name
        return out

    def _collect_export_files(self, inst_dir, selected_folders, include_disabled=False, include_options=True, include_servers=True):
        file_pairs = []
        for folder in selected_folders:
            fp = os.path.join(inst_dir, folder)
            if not os.path.isdir(fp):
                continue
            for r, dir_names, fs in os.walk(fp):
                dir_names[:] = [d for d in dir_names if not self._is_junk_entry(d)]
                for fn in fs:
                    if self._is_junk_entry(fn):
                        continue
                    if folder == "mods" and not include_disabled and fn.endswith(".disabled"):
                        continue
                    full = os.path.join(r, fn)
                    rel = os.path.relpath(full, inst_dir).replace("\\", "/")
                    file_pairs.append((full, rel))
        extra_files = ["icon.png"]
        if include_options:
            extra_files.append("options.txt")
        if include_servers:
            extra_files.append("servers.dat")
        for ef in extra_files:
            ep = os.path.join(inst_dir, ef)
            if os.path.isfile(ep):
                file_pairs.append((ep, ef))
        return file_pairs

    def get_instance_export_summary(self, name):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}
        cfg = self._read_json(os.path.join(inst_dir, "config.json"), {})
        mc_v, ldr = self._infer_loader_and_mc(cfg.get("version_id", ""), cfg)

        def count_entries(sub, skip_disabled=False):
            p = os.path.join(inst_dir, sub)
            if not os.path.isdir(p):
                return 0
            total = 0
            for e in os.listdir(p):
                if self._is_junk_entry(e):
                    continue
                if skip_disabled and e.endswith(".disabled"):
                    continue
                total += 1
            return total

        mods_dir = os.path.join(inst_dir, "mods")
        mods_enabled = 0
        mods_disabled = 0
        if os.path.isdir(mods_dir):
            for e in os.listdir(mods_dir):
                if self._is_junk_entry(e):
                    continue
                if os.path.isfile(os.path.join(mods_dir, e)):
                    if e.endswith(".disabled"):
                        mods_disabled += 1
                    else:
                        mods_enabled += 1

        cfg_count = 0
        for sub in ("config", "defaultconfigs"):
            sp = os.path.join(inst_dir, sub)
            if os.path.isdir(sp):
                for _, _, fs in os.walk(sp):
                    cfg_count += sum(1 for fn in fs if not self._is_junk_entry(fn))

        worlds_count = 0
        saves_dir = os.path.join(inst_dir, "saves")
        if os.path.isdir(saves_dir):
            worlds_count = sum(
                1 for d in os.listdir(saves_dir)
                if not self._is_junk_entry(d) and os.path.isdir(os.path.join(saves_dir, d))
            )

        safe_pack = self._safe_name(name) or "modpack"
        return {
            "ok": True,
            "name": name,
            "mc_version": mc_v,
            "loader": ldr,
            "loader_version": str(cfg.get("loader_version") or ""),
            "counts": {
                "mods": mods_enabled,
                "disabled_mods": mods_disabled,
                "shaderpacks": count_entries("shaderpacks"),
                "resourcepacks": count_entries("resourcepacks"),
                "datapacks": count_entries("datapacks"),
                "configs": cfg_count,
                "worlds": worlds_count,
            },
            "has_servers": os.path.isfile(os.path.join(inst_dir, "servers.dat")),
            "has_options": os.path.isfile(os.path.join(inst_dir, "options.txt")),
            "has_icon": os.path.isfile(os.path.join(inst_dir, "icon.png")),
            "default_output_path": os.path.join(self._backups_dir, f"{safe_pack}_modpack.zip"),
        }

    def export_modpack_zip(self, payload):
        payload = dict(payload or {})
        if str(payload.get("format") or "").lower() == "mrpack":
            return self.export_mrpack(payload)
        inst_name = str(payload.get("instance_name") or "").strip()
        if not inst_name:
            return {"ok": False, "error": "Select an instance to export"}
        inst_dir = self._instance_path(inst_name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}

        pack_name = str(payload.get("pack_name") or inst_name).strip() or inst_name
        pack_ver = str(payload.get("version") or "1.0.0").strip() or "1.0.0"
        author = str(payload.get("author") or self.get_settings().get("username") or "").strip()
        description = str(payload.get("description") or "").strip()
        inc = dict(payload.get("include") or {})
        include_mods = bool(inc.get("mods", True))
        include_disabled = bool(inc.get("include_disabled_mods", False))
        include_config = bool(inc.get("config", True))
        include_shaders = bool(inc.get("shaderpacks", True))
        include_rp = bool(inc.get("resourcepacks", True))
        include_dp = bool(inc.get("datapacks", True))
        include_servers = bool(inc.get("servers", True))
        include_options = bool(inc.get("options", True))
        include_worlds = bool(inc.get("worlds", False))

        raw_out = str(payload.get("output_path") or "").strip()
        if raw_out:
            out_zip = os.path.abspath(raw_out)
            if not out_zip.lower().endswith(".zip"):
                out_zip += ".zip"
            os.makedirs(os.path.dirname(out_zip), exist_ok=True)
        else:
            os.makedirs(self._backups_dir, exist_ok=True)
            safe_pack = self._safe_name(pack_name) or "modpack"
            out_zip = os.path.join(self._backups_dir, f"{safe_pack}_modpack.zip")

        summary = self.get_instance_export_summary(inst_name)
        cfg_raw = self._read_json(os.path.join(inst_dir, "config.json"), {})
        portable_cfg = self._build_portable_config(cfg_raw, pack_name)
        mc_v = portable_cfg["mc_version"]
        ldr = portable_cfg["loader"]
        ldr_v = portable_cfg["loader_version"]

        tid = self._create_task(f"Export Modpack: {pack_name}")

        def worker():
            try:
                self._update_task(tid, status=f"Packaging {pack_name}...", progress=15)
                selected_folders = []
                if include_mods:
                    selected_folders.append("mods")
                if include_config:
                    selected_folders.extend(["config", "defaultconfigs"])
                if include_shaders:
                    selected_folders.append("shaderpacks")
                if include_rp:
                    selected_folders.append("resourcepacks")
                if include_dp:
                    selected_folders.append("datapacks")
                if include_worlds:
                    selected_folders.append("saves")

                manifest = {
                    "format": "daniels-launcher-modpack",
                    "format_version": 1,
                    "name": pack_name,
                    "version": pack_ver,
                    "author": author,
                    "description": description,
                    "mc_version": mc_v,
                    "loader": ldr,
                    "loader_version": ldr_v,
                    "recommended_ram_mb": int(cfg_raw.get("memory_mb") or self.get_settings().get("memory_mb") or 4096),
                    "icon_seed": int(cfg_raw.get("icon_seed") or 0),
                    "exported_at": int(time.time()),
                    "included": {
                        "mods": include_mods,
                        "include_disabled_mods": include_disabled,
                        "config": include_config,
                        "shaderpacks": include_shaders,
                        "resourcepacks": include_rp,
                        "datapacks": include_dp,
                        "servers": include_servers,
                        "options": include_options,
                        "worlds": include_worlds,
                    },
                    "counts": summary.get("counts", {}),
                }

                file_pairs = self._collect_export_files(inst_dir, selected_folders, include_disabled, include_options, include_servers)

                total = max(1, len(file_pairs))
                with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
                    z.writestr("daniels_modpack.json", json.dumps(manifest, indent=4))
                    z.writestr("config.json", json.dumps(portable_cfg, indent=4))
                    for idx, (src_fp, rel_arc) in enumerate(file_pairs):
                        z.write(src_fp, rel_arc)
                        if idx % 20 == 0 or idx == len(file_pairs) - 1:
                            pct = 15 + int(((idx + 1) / total) * 80)
                            self._update_task(tid, status=f"Compressing ({idx + 1}/{total})...", progress=pct)

                try:
                    if os.path.dirname(os.path.abspath(out_zip)) == os.path.abspath(self._backups_dir):
                        self._register_backup(os.path.basename(out_zip), "instance", inst_name, "")
                except Exception:
                    log_swallowed(f"Could not register backup {out_zip}", expected=False)
                self._update_task(tid, result_path=out_zip)
                self._finish_task(tid)
            except Exception as e:
                self._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid, "path": out_zip}

    def export_instance_zip(self, name):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}
        os.makedirs(self._backups_dir, exist_ok=True)
        out_zip = os.path.join(self._backups_dir, f"{name}_export.zip")
        return self.export_modpack_zip({
            "instance_name": name,
            "pack_name": name,
            "version": "1.0.0",
            "output_path": out_zip,
            "include": {
                "mods": True,
                "include_disabled_mods": True,
                "config": True,
                "shaderpacks": True,
                "resourcepacks": True,
                "datapacks": True,
                "servers": True,
                "options": True,
                "worlds": False,
            },
        })
