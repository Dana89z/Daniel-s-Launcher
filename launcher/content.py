import json
import os
import re
import shutil
import uuid
import zipfile

from app_log import swallowed as log_swallowed

from .constants import CONTENT_DIR_NAMES, CONTENT_FOLDER_MAP


class ContentMixin:
    def _content_meta_path(self, inst_dir):
        return os.path.join(inst_dir, "content_meta.json")

    def _read_content_meta(self, inst_dir):
        data = self._read_json(self._content_meta_path(inst_dir), {})
        return data if isinstance(data, dict) else {}

    def _record_content_meta(self, inst_dir, filename, project_id="", slug="", title="", ctype="mod"):
        base_key = filename[:-9] if str(filename).endswith(".disabled") else str(filename)
        if not base_key:
            return
        with self._lock:
            meta = self._read_content_meta(inst_dir)
            meta[base_key] = {
                "project_id": str(project_id or ""),
                "slug": str(slug or ""),
                "title": str(title or ""),
                "type": str(ctype or "mod"),
            }
            self._write_json(self._content_meta_path(inst_dir), meta)

    def _read_jar_mod_meta(self, jar_path):
        try:
            st = os.stat(jar_path)
            cache_key = (jar_path, int(st.st_mtime), int(st.st_size))
        except Exception:
            return {"mod_id": "", "display_name": ""}
        cache = self._cache.setdefault("jar_meta", {})
        if cache_key in cache:
            return cache[cache_key]
        mod_id = ""
        disp = ""
        try:
            with zipfile.ZipFile(jar_path, "r") as z:
                names = set(z.namelist())
                if "fabric.mod.json" in names:
                    d = json.loads(z.read("fabric.mod.json").decode("utf-8", errors="replace"))
                    mod_id = str(d.get("id") or "")
                    disp = str(d.get("name") or mod_id)
                elif "quilt.mod.json" in names:
                    d = json.loads(z.read("quilt.mod.json").decode("utf-8", errors="replace"))
                    ql = d.get("quilt_loader") or {}
                    mod_id = str(ql.get("id") or "")
                    disp = str((ql.get("metadata") or {}).get("name") or mod_id)
                elif "META-INF/neoforge.mods.toml" in names or "META-INF/mods.toml" in names:
                    tname = "META-INF/neoforge.mods.toml" if "META-INF/neoforge.mods.toml" in names else "META-INF/mods.toml"
                    txt = z.read(tname).decode("utf-8", errors="replace")
                    m_id = re.search(r'modId\s*=\s*"([^"]+)"', txt)
                    if m_id:
                        mod_id = m_id.group(1)
                    m_disp = re.search(r'displayName\s*=\s*"([^"]+)"', txt)
                    disp = m_disp.group(1) if m_disp else mod_id
        except Exception:
            log_swallowed(f"Could not read mod metadata from {jar_path}", expected=True)
        res = {"mod_id": mod_id, "display_name": disp}
        cache[cache_key] = res
        return res

    def list_instance_content(self, name):
        inst_dir = self._instance_path(name)
        meta_map = self._read_content_meta(inst_dir)
        folders = [
            ("mod", "mods"),
            ("resourcepack", "resourcepacks"),
            ("shader", "shaderpacks"),
            ("datapack", "datapacks"),
        ]
        items = []
        for ctype, fname in folders:
            fpath = os.path.join(inst_dir, fname)
            if not os.path.isdir(fpath):
                continue
            for fn in sorted(os.listdir(fpath), key=lambda s: s.lower()):
                if self._is_junk_entry(fn):
                    continue
                full = os.path.join(fpath, fn)
                is_dir = os.path.isdir(full)
                if ctype == "mod":
                    if not os.path.isfile(full):
                        continue
                else:
                    if not (os.path.isfile(full) or is_dir):
                        continue
                enabled = not fn.endswith(".disabled")
                display = fn[:-9] if not enabled else fn
                try:
                    size = self._dir_size(full) if is_dir else os.path.getsize(full)
                except Exception:
                    size = 0
                m = meta_map.get(display) or {}
                jmeta = {"mod_id": "", "display_name": ""}
                if ctype == "mod" and not is_dir and display.lower().endswith(".jar"):
                    jmeta = self._read_jar_mod_meta(full)
                items.append({
                    "name": display,
                    "filename": fn,
                    "type": ctype,
                    "enabled": enabled,
                    "is_dir": is_dir,
                    "size_bytes": size,
                    "display_name": str(m.get("title") or jmeta.get("display_name") or display),
                    "mod_id": str(jmeta.get("mod_id") or ""),
                    "project_id": str(m.get("project_id") or ""),
                    "slug": str(m.get("slug") or ""),
                })
        return items

    def toggle_content_item(self, name, content_type, filename):
        folder_map = {"mod": "mods", "resourcepack": "resourcepacks", "shader": "shaderpacks", "datapack": "datapacks"}
        sub = folder_map.get(content_type)
        if not sub:
            return {"ok": False}
        inst_dir = self._instance_path(name)
        src = self._safe_subpath(inst_dir, os.path.join(sub, filename))
        if not (os.path.isfile(src) or os.path.isdir(src)):
            return {"ok": False}
        if filename.endswith(".disabled"):
            new_fn = filename[:-9]
        else:
            new_fn = filename + ".disabled"
        dst = self._safe_subpath(inst_dir, os.path.join(sub, new_fn))
        if os.path.exists(dst):
            return {"ok": False, "error": "Target already exists"}
        os.rename(src, dst)
        return {"ok": True, "filename": new_fn}

    def delete_content_item(self, name, content_type, filename):
        folder_map = {"mod": "mods", "resourcepack": "resourcepacks", "shader": "shaderpacks", "datapack": "datapacks"}
        sub = folder_map.get(content_type)
        if not sub:
            return {"ok": False}
        inst_dir = self._instance_path(name)
        target = self._safe_subpath(inst_dir, os.path.join(sub, filename))
        deleted = False
        if os.path.isfile(target):
            os.remove(target)
            deleted = True
        elif os.path.isdir(target):
            shutil.rmtree(target)
            deleted = True
        if deleted:
            base_key = filename[:-9] if str(filename).endswith(".disabled") else str(filename)
            with self._lock:
                meta = self._read_content_meta(inst_dir)
                if base_key in meta:
                    del meta[base_key]
                    self._write_json(self._content_meta_path(inst_dir), meta)
            return {"ok": True}
        return {"ok": False}

    def set_all_content_enabled(self, name, content_type="all", enabled=True):
        want = bool(enabled)
        ctype = str(content_type or "all").lower()
        changed = 0
        for item in self.list_instance_content(name):
            if ctype != "all" and item.get("type") != ctype:
                continue
            if bool(item.get("enabled")) != want:
                res = self.toggle_content_item(name, item["type"], item["filename"])
                if res and res.get("ok"):
                    changed += 1
        return {"ok": True, "changed": changed}

    def _classify_zip_structure(self, zip_path):
        entries = []
        file_entries = []
        with zipfile.ZipFile(zip_path, "r") as zf:
            for zi in zf.infolist():
                parts = self._normalize_zip_member(zi.filename)
                if not parts:
                    continue
                is_dir = zi.is_dir() or str(zi.filename).endswith(("/", "\\"))
                entries.append(parts)
                if not is_dir:
                    file_entries.append(parts)
        if not entries:
            return {"kind": "unknown"}

        top_level_names = {p[0] for p in entries}
        single_root = None
        if len(top_level_names) == 1 and any(len(p) > 1 for p in entries):
            single_root = next(iter(top_level_names))

        def check_bundle(prefix):
            plen = len(prefix)
            sections = set()
            for parts in entries:
                if len(parts) <= plen or parts[:plen] != prefix:
                    continue
                if len(parts) > plen + 1 or (len(parts) == plen + 1 and parts in file_entries):
                    child_low = parts[plen].lower()
                    if child_low in CONTENT_DIR_NAMES:
                        if parts not in file_entries or len(parts) > plen + 1:
                            sections.add(child_low)
            for parts in entries:
                if len(parts) > plen + 1 and parts[:plen] == prefix:
                    child_low = parts[plen].lower()
                    if child_low in CONTENT_DIR_NAMES:
                        sections.add(child_low)
            return sorted(sections)

        bundle_candidates = [[]]
        if any(p[0].lower() == "overrides" and len(p) > 1 for p in entries):
            ov_name = next(p[0] for p in entries if p[0].lower() == "overrides")
            bundle_candidates.append([ov_name])
        if single_root:
            bundle_candidates.append([single_root])
            if any(len(p) > 2 and p[0] == single_root and p[1].lower() == "overrides" for p in entries):
                ov_name = next(p[1] for p in entries if len(p) > 2 and p[0] == single_root and p[1].lower() == "overrides")
                bundle_candidates.append([single_root, ov_name])

        for prefix in bundle_candidates:
            sections = check_bundle(prefix)
            if sections:
                return {"kind": "bundle", "prefix": "/".join(prefix), "sections": sections}

        jar_count = sum(1 for p in file_entries if p[-1].lower().endswith((".jar", ".jar.disabled")))
        zip_count = sum(1 for p in file_entries if p[-1].lower().endswith(".zip"))

        def detect_single_pack(prefix):
            if jar_count > 0:
                return None
            plen = len(prefix)
            rel_files = [p[plen:] for p in file_entries if len(p) > plen and p[:plen] == prefix]
            rel_all = [p[plen:] for p in entries if len(p) > plen and p[:plen] == prefix]
            if not rel_all:
                return None
            child_dirs = {p[0].lower() for p in rel_all if len(p) > 1}
            root_files = {p[0].lower() for p in rel_files if len(p) == 1}
            has_shader_ext = any(
                len(p) <= 2 and p[-1].lower().endswith((".fsh", ".vsh", ".glsl"))
                for p in rel_files
            )
            if "shaders" in child_dirs or "shaders.properties" in root_files or has_shader_ext:
                return "shader"
            if "pack.mcmeta" in root_files:
                if "data" in child_dirs and "assets" not in child_dirs:
                    return "datapack"
                return "resourcepack"
            return None

        root_pack = detect_single_pack([])
        if root_pack:
            return {"kind": root_pack, "wrapped": False, "root": ""}
        if single_root:
            wrapped_pack = detect_single_pack([single_root])
            if wrapped_pack:
                return {"kind": wrapped_pack, "wrapped": True, "root": single_root}

        if jar_count > 0 or zip_count > 0:
            return {"kind": "archive_files", "jar_count": jar_count, "zip_count": zip_count}
        return {"kind": "unknown"}

    def _classify_folder_structure(self, folder_path, depth=0):
        try:
            raw_entries = [e for e in os.listdir(folder_path) if not self._is_junk_entry(e)]
        except Exception:
            return {"kind": "folder_files", "jar_count": 0, "zip_count": 0, "dir_count": 0}

        dirs = {}
        files = {}
        for entry in raw_entries:
            full = os.path.join(folder_path, entry)
            if os.path.isdir(full):
                dirs[entry.lower()] = entry
            elif os.path.isfile(full):
                files[entry.lower()] = entry

        sections = sorted(k for k in dirs if k in CONTENT_DIR_NAMES)
        has_overrides = False
        ov_sections = []
        if "overrides" in dirs:
            has_overrides = True
            ov_path = os.path.join(folder_path, dirs["overrides"])
            try:
                for sub in os.listdir(ov_path):
                    if not self._is_junk_entry(sub) and os.path.isdir(os.path.join(ov_path, sub)):
                        if sub.lower() in CONTENT_DIR_NAMES:
                            ov_sections.append(sub.lower())
            except Exception:
                log_swallowed(f"Could not scan overrides folder {ov_path}", expected=True)
        if sections:
            combined = sorted(set(sections) | set(ov_sections))
            return {"kind": "bundle", "sections": combined, "overrides": has_overrides}
        if ov_sections:
            return {"kind": "bundle", "overrides_only": True, "sections": sorted(set(ov_sections)), "overrides": True}

        has_shader_ext = any(fn.endswith((".fsh", ".vsh", ".glsl")) for fn in files)
        if "shaders" in dirs or "shaders.properties" in files or has_shader_ext:
            return {"kind": "shader"}

        if "pack.mcmeta" in files:
            if "data" in dirs and "assets" not in dirs:
                return {"kind": "datapack"}
            return {"kind": "resourcepack"}

        if len(files) == 0 and len(dirs) == 1 and depth < 2:
            only_dir = next(iter(dirs.values()))
            inner_path = os.path.join(folder_path, only_dir)
            child_info = self._classify_folder_structure(inner_path, depth + 1)
            if child_info.get("kind") in ("bundle", "shader", "resourcepack", "datapack"):
                return {"kind": "wrapped", "inner_path": inner_path, "inner": child_info}

        jar_count = sum(1 for fn in files if fn.endswith((".jar", ".jar.disabled")))
        zip_count = sum(1 for fn in files if fn.endswith(".zip"))
        return {"kind": "folder_files", "jar_count": jar_count, "zip_count": zip_count, "dir_count": len(dirs)}

    def _copy_file_to_content(self, src_file, inst_dir, ctype, breakdown, imported, rel_subpath=None):
        sub = CONTENT_FOLDER_MAP[ctype]
        dst = self._safe_subpath(inst_dir, os.path.join(sub, rel_subpath or os.path.basename(src_file)))
        if os.path.abspath(src_file) == os.path.abspath(dst):
            return False
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src_file, dst)
        breakdown[ctype] = breakdown.get(ctype, 0) + 1
        imported.append({"name": os.path.basename(dst), "type": ctype, "is_dir": False})
        return True

    def _copy_folder_to_content(self, src_dir, inst_dir, ctype, breakdown, imported, folder_name=None, merge=False):
        src_abs = os.path.abspath(src_dir)
        sub = CONTENT_FOLDER_MAP[ctype]
        if merge:
            dst_root = self._safe_subpath(inst_dir, sub)
            if dst_root == src_abs or dst_root.startswith(src_abs + os.sep) or src_abs.startswith(dst_root + os.sep):
                return False
            copied_any = False
            for root_dir, dir_names, file_names in os.walk(src_abs):
                dir_names[:] = [d for d in dir_names if not self._is_junk_entry(d)]
                for fn in file_names:
                    if self._is_junk_entry(fn):
                        continue
                    full = os.path.join(root_dir, fn)
                    rel = os.path.relpath(full, src_abs)
                    if self._copy_file_to_content(full, inst_dir, ctype, breakdown, imported, rel_subpath=rel):
                        copied_any = True
            return copied_any

        clean_name = self._safe_name(folder_name or os.path.basename(src_abs))
        if not clean_name:
            return False
        dst = self._safe_subpath(inst_dir, os.path.join(sub, clean_name))
        if dst == src_abs or dst.startswith(src_abs + os.sep) or src_abs.startswith(dst + os.sep):
            return False
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.isdir(dst):
            shutil.rmtree(dst)
        elif os.path.isfile(dst):
            os.remove(dst)
        shutil.copytree(src_abs, dst, ignore=lambda _, names: [n for n in names if self._is_junk_entry(n)])
        breakdown[ctype] = breakdown.get(ctype, 0) + 1
        imported.append({"name": clean_name, "type": ctype, "is_dir": True})
        return True

    def _import_single_source(self, src_path, inst_dir, target_type, breakdown, imported, skipped, depth=0):
        if depth > 3:
            return
        if not src_path or not os.path.exists(src_path):
            skipped.append({"name": os.path.basename(str(src_path)) or str(src_path), "reason": "Path not found"})
            return

        src_abs = os.path.abspath(src_path)
        inst_abs = os.path.abspath(inst_dir)
        if os.path.isdir(src_abs) and (inst_abs == src_abs or inst_abs.startswith(src_abs + os.sep)):
            skipped.append({"name": os.path.basename(src_abs) or src_abs, "reason": "Cannot import the instance folder itself"})
            return

        if os.path.isfile(src_abs):
            fname = os.path.basename(src_abs)
            if self._is_junk_entry(fname):
                return
            low = fname.lower()
            if low.endswith((".jar", ".jar.disabled")):
                dest_type = "mod" if target_type in ("auto", "mod") else target_type
                if dest_type in CONTENT_FOLDER_MAP:
                    self._copy_file_to_content(src_abs, inst_dir, dest_type, breakdown, imported)
                return

            if low.endswith(".zip"):
                try:
                    info = self._classify_zip_structure(src_abs)
                except zipfile.BadZipFile:
                    skipped.append({"name": fname, "reason": "Invalid or corrupted .zip archive"})
                    return
                except Exception as e:
                    skipped.append({"name": fname, "reason": f"Failed reading .zip: {e}"})
                    return

                if target_type == "auto":
                    kind = info.get("kind")
                    if kind == "bundle":
                        tmp = os.path.join(self._temp_dir, "imp_" + uuid.uuid4().hex[:10])
                        try:
                            self._safe_extract_zip(src_abs, tmp)
                            prefix = info.get("prefix") or ""
                            root_target = os.path.join(tmp, *prefix.split("/")) if prefix else tmp
                            self._import_single_source(root_target, inst_dir, "auto", breakdown, imported, skipped, depth + 1)
                        finally:
                            shutil.rmtree(tmp, ignore_errors=True)
                    elif kind in ("shader", "resourcepack", "datapack"):
                        if info.get("wrapped"):
                            tmp = os.path.join(self._temp_dir, "imp_" + uuid.uuid4().hex[:10])
                            try:
                                self._safe_extract_zip(src_abs, tmp)
                                inner_dir = os.path.join(tmp, info["root"])
                                if os.path.isdir(inner_dir):
                                    self._copy_folder_to_content(inner_dir, inst_dir, kind, breakdown, imported, folder_name=info["root"])
                            finally:
                                shutil.rmtree(tmp, ignore_errors=True)
                        else:
                            self._copy_file_to_content(src_abs, inst_dir, kind, breakdown, imported)
                    elif kind == "archive_files":
                        tmp = os.path.join(self._temp_dir, "imp_" + uuid.uuid4().hex[:10])
                        try:
                            self._safe_extract_zip(src_abs, tmp)
                            self._import_single_source(tmp, inst_dir, "auto", breakdown, imported, skipped, depth + 1)
                        finally:
                            shutil.rmtree(tmp, ignore_errors=True)
                    else:
                        skipped.append({"name": fname, "reason": "Could not auto-detect .zip type; choose a target category"})
                    return

                if target_type == "mod":
                    before = breakdown.get("mod", 0)
                    tmp = os.path.join(self._temp_dir, "imp_" + uuid.uuid4().hex[:10])
                    try:
                        self._safe_extract_zip(src_abs, tmp)
                        self._import_single_source(tmp, inst_dir, "mod", breakdown, imported, skipped, depth + 1)
                    finally:
                        shutil.rmtree(tmp, ignore_errors=True)
                    if breakdown.get("mod", 0) == before:
                        skipped.append({"name": fname, "reason": "No .jar mod files found inside .zip"})
                    return

                if target_type in ("shader", "resourcepack", "datapack"):
                    kind = info.get("kind")
                    section_name = CONTENT_FOLDER_MAP[target_type]
                    if kind == target_type and info.get("wrapped"):
                        tmp = os.path.join(self._temp_dir, "imp_" + uuid.uuid4().hex[:10])
                        try:
                            self._safe_extract_zip(src_abs, tmp)
                            inner_dir = os.path.join(tmp, info["root"])
                            if os.path.isdir(inner_dir):
                                self._copy_folder_to_content(inner_dir, inst_dir, target_type, breakdown, imported, folder_name=info["root"])
                        finally:
                            shutil.rmtree(tmp, ignore_errors=True)
                    elif kind == "archive_files" and info.get("zip_count", 0) > 0:
                        tmp = os.path.join(self._temp_dir, "imp_" + uuid.uuid4().hex[:10])
                        try:
                            self._safe_extract_zip(src_abs, tmp)
                            self._import_single_source(tmp, inst_dir, target_type, breakdown, imported, skipped, depth + 1)
                        finally:
                            shutil.rmtree(tmp, ignore_errors=True)
                    elif kind == "bundle" and section_name in info.get("sections", []):
                        tmp = os.path.join(self._temp_dir, "imp_" + uuid.uuid4().hex[:10])
                        try:
                            self._safe_extract_zip(src_abs, tmp)
                            prefix = info.get("prefix") or ""
                            base_dir = os.path.join(tmp, *prefix.split("/")) if prefix else tmp
                            sec_dir = os.path.join(base_dir, section_name)
                            if not os.path.isdir(sec_dir):
                                for e in os.listdir(base_dir):
                                    if e.lower() == section_name and os.path.isdir(os.path.join(base_dir, e)):
                                        sec_dir = os.path.join(base_dir, e)
                                        break
                            if os.path.isdir(sec_dir):
                                self._import_single_source(sec_dir, inst_dir, target_type, breakdown, imported, skipped, depth + 1)
                        finally:
                            shutil.rmtree(tmp, ignore_errors=True)
                    else:
                        self._copy_file_to_content(src_abs, inst_dir, target_type, breakdown, imported)
                    return

                if target_type == "config":
                    tmp = os.path.join(self._temp_dir, "imp_" + uuid.uuid4().hex[:10])
                    try:
                        self._safe_extract_zip(src_abs, tmp)
                        cfg_sub = None
                        for e in os.listdir(tmp):
                            if e.lower() == "config" and os.path.isdir(os.path.join(tmp, e)):
                                cfg_sub = os.path.join(tmp, e)
                                break
                        self._copy_folder_to_content(cfg_sub or tmp, inst_dir, "config", breakdown, imported, merge=True)
                    finally:
                        shutil.rmtree(tmp, ignore_errors=True)
                    return

            if target_type != "auto" and target_type in CONTENT_FOLDER_MAP:
                self._copy_file_to_content(src_abs, inst_dir, target_type, breakdown, imported)
                return
            if low.endswith(".zip.txt"):
                self._copy_file_to_content(src_abs, inst_dir, "shader", breakdown, imported)
                return
            if low.endswith((".toml", ".json", ".json5", ".cfg", ".properties", ".yaml", ".yml")):
                self._copy_file_to_content(src_abs, inst_dir, "config", breakdown, imported)
                return
            skipped.append({"name": fname, "reason": "Unknown file type for Auto-detect; select a target category"})
            return

        if os.path.isdir(src_abs):
            info = self._classify_folder_structure(src_abs)
            if target_type == "auto":
                kind = info.get("kind")
                if kind == "wrapped":
                    self._import_single_source(info["inner_path"], inst_dir, "auto", breakdown, imported, skipped, depth + 1)
                    return
                if kind == "bundle":
                    roots = [src_abs]
                    for entry in sorted(os.listdir(src_abs)):
                        if not self._is_junk_entry(entry) and entry.lower() == "overrides":
                            ov_dir = os.path.join(src_abs, entry)
                            if os.path.isdir(ov_dir):
                                roots.append(ov_dir)
                    for rdir in roots:
                        for entry in sorted(os.listdir(rdir)):
                            if self._is_junk_entry(entry):
                                continue
                            full = os.path.join(rdir, entry)
                            ctype = CONTENT_DIR_NAMES.get(entry.lower())
                            if not ctype or not os.path.isdir(full):
                                continue
                            if ctype == "config":
                                self._copy_folder_to_content(full, inst_dir, "config", breakdown, imported, merge=True)
                            else:
                                for child in sorted(os.listdir(full)):
                                    if self._is_junk_entry(child):
                                        continue
                                    self._import_single_source(os.path.join(full, child), inst_dir, ctype, breakdown, imported, skipped, depth + 1)
                    return
                if kind in ("shader", "resourcepack", "datapack"):
                    self._copy_folder_to_content(src_abs, inst_dir, kind, breakdown, imported)
                    return
                for entry in sorted(os.listdir(src_abs)):
                    if self._is_junk_entry(entry):
                        continue
                    self._import_single_source(os.path.join(src_abs, entry), inst_dir, "auto", breakdown, imported, skipped, depth + 1)
                return

            if target_type == "mod":
                for root_dir, dir_names, file_names in os.walk(src_abs):
                    dir_names[:] = [d for d in dir_names if not self._is_junk_entry(d)]
                    for fn in sorted(file_names):
                        if self._is_junk_entry(fn):
                            continue
                        full = os.path.join(root_dir, fn)
                        low = fn.lower()
                        if low.endswith((".jar", ".jar.disabled")):
                            self._copy_file_to_content(full, inst_dir, "mod", breakdown, imported)
                        elif low.endswith(".zip"):
                            self._import_single_source(full, inst_dir, "mod", breakdown, imported, skipped, depth + 1)
                return

            if target_type in ("shader", "resourcepack", "datapack"):
                kind = info.get("kind")
                section_name = CONTENT_FOLDER_MAP[target_type]
                if kind in ("shader", "resourcepack", "datapack"):
                    self._copy_folder_to_content(src_abs, inst_dir, target_type, breakdown, imported)
                    return
                if kind == "bundle" and section_name in info.get("sections", []):
                    for entry in sorted(os.listdir(src_abs)):
                        if self._is_junk_entry(entry):
                            continue
                        full = os.path.join(src_abs, entry)
                        if os.path.isdir(full) and entry.lower() == section_name:
                            self._import_single_source(full, inst_dir, target_type, breakdown, imported, skipped, depth + 1)
                        elif os.path.isdir(full) and entry.lower() == "overrides":
                            for sub in sorted(os.listdir(full)):
                                if not self._is_junk_entry(sub) and sub.lower() == section_name and os.path.isdir(os.path.join(full, sub)):
                                    self._import_single_source(os.path.join(full, sub), inst_dir, target_type, breakdown, imported, skipped, depth + 1)
                    return
                if kind == "wrapped":
                    self._import_single_source(info["inner_path"], inst_dir, target_type, breakdown, imported, skipped, depth + 1)
                    return
                for entry in sorted(os.listdir(src_abs)):
                    if self._is_junk_entry(entry):
                        continue
                    full = os.path.join(src_abs, entry)
                    low = entry.lower()
                    if os.path.isfile(full):
                        if low.endswith(".zip") or (target_type == "shader" and low.endswith(".zip.txt")):
                            self._import_single_source(full, inst_dir, target_type, breakdown, imported, skipped, depth + 1)
                        else:
                            self._copy_file_to_content(full, inst_dir, target_type, breakdown, imported)
                    elif os.path.isdir(full):
                        sub_info = self._classify_folder_structure(full)
                        if sub_info.get("kind") in ("shader", "resourcepack", "datapack"):
                            self._copy_folder_to_content(full, inst_dir, target_type, breakdown, imported)
                        else:
                            self._import_single_source(full, inst_dir, target_type, breakdown, imported, skipped, depth + 1)
                return

            if target_type == "config":
                entries = [e for e in os.listdir(src_abs) if not self._is_junk_entry(e)]
                cfg_src = src_abs
                if len(entries) == 1 and entries[0].lower() == "config" and os.path.isdir(os.path.join(src_abs, entries[0])):
                    cfg_src = os.path.join(src_abs, entries[0])
                self._copy_folder_to_content(cfg_src, inst_dir, "config", breakdown, imported, merge=True)

    def inspect_local_content(self, paths, target_type="auto"):
        if isinstance(paths, str):
            raw_paths = [paths]
        else:
            raw_paths = list(paths or [])
        results = []
        for p in raw_paths:
            clean = str(p or "").strip().strip('"').strip("'")
            if not clean:
                continue
            name = os.path.basename(clean) or clean
            if not os.path.exists(clean):
                results.append({"path": clean, "name": name, "source_kind": "missing", "badge": "Missing", "detail": "Path does not exist", "warn": True})
                continue

            if os.path.isfile(clean):
                low = name.lower()
                if low.endswith((".jar", ".jar.disabled")):
                    dest = "mods/" if target_type in ("auto", "mod") else f"{CONTENT_FOLDER_MAP.get(target_type, 'mods')}/"
                    results.append({"path": clean, "name": name, "source_kind": "file", "badge": dest, "detail": "Mod file (.jar)", "warn": False})
                elif low.endswith(".zip"):
                    try:
                        info = self._classify_zip_structure(clean)
                    except Exception:
                        results.append({"path": clean, "name": name, "source_kind": "zip", "badge": "Invalid .zip", "detail": "Cannot read .zip archive", "warn": True})
                        continue
                    kind = info.get("kind")
                    if target_type != "auto":
                        dest = f"{CONTENT_FOLDER_MAP.get(target_type, 'mods')}/"
                        if target_type == "mod" and kind in ("shader", "resourcepack", "datapack", "unknown"):
                            results.append({"path": clean, "name": name, "source_kind": "zip", "badge": dest, "detail": "Will scan .zip for .jar mods", "warn": kind != "archive_files"})
                        else:
                            results.append({"path": clean, "name": name, "source_kind": "zip", "badge": dest, "detail": f"Import as {target_type}", "warn": False})
                    elif kind == "bundle":
                        secs = ", ".join(info.get("sections", []))
                        results.append({"path": clean, "name": name, "source_kind": "zip", "badge": "Bundle .zip", "detail": f"Auto-routes into: {secs}", "warn": False})
                    elif kind in ("shader", "resourcepack", "datapack"):
                        dest = f"{CONTENT_FOLDER_MAP[kind]}/"
                        note = "Wrapped folder pack -> extract to folder" if info.get("wrapped") else f"Detected {kind} .zip"
                        results.append({"path": clean, "name": name, "source_kind": "zip", "badge": dest, "detail": note, "warn": False})
                    elif kind == "archive_files":
                        parts = []
                        if info.get("jar_count"):
                            parts.append(f"{info['jar_count']} .jar")
                        if info.get("zip_count"):
                            parts.append(f"{info['zip_count']} .zip")
                        results.append({"path": clean, "name": name, "source_kind": "zip", "badge": "Archive", "detail": f"Extracts & auto-sorts {', '.join(parts)}", "warn": False})
                    else:
                        results.append({"path": clean, "name": name, "source_kind": "zip", "badge": "Needs type", "detail": "Pick Mods / Shaders / Resource Packs / Datapacks above", "warn": True})
                elif low.endswith(".zip.txt"):
                    dest = f"{CONTENT_FOLDER_MAP.get(target_type, 'shaderpacks')}/" if target_type != "auto" else "shaderpacks/"
                    results.append({"path": clean, "name": name, "source_kind": "file", "badge": dest, "detail": "Shader config (.zip.txt)", "warn": False})
                elif low.endswith((".toml", ".json", ".json5", ".cfg", ".properties", ".yaml", ".yml")):
                    dest = f"{CONTENT_FOLDER_MAP.get(target_type, 'config')}/" if target_type != "auto" else "config/"
                    results.append({"path": clean, "name": name, "source_kind": "file", "badge": dest, "detail": "Config file", "warn": False})
                elif target_type != "auto" and target_type in CONTENT_FOLDER_MAP:
                    results.append({"path": clean, "name": name, "source_kind": "file", "badge": f"{CONTENT_FOLDER_MAP[target_type]}/", "detail": f"Copy to {target_type}", "warn": False})
                else:
                    results.append({"path": clean, "name": name, "source_kind": "file", "badge": "Needs type", "detail": "Select a target category above", "warn": True})
            elif os.path.isdir(clean):
                info = self._classify_folder_structure(clean)
                inner = info.get("inner") if info.get("kind") == "wrapped" else info
                kind = inner.get("kind")
                if target_type != "auto":
                    dest = f"{CONTENT_FOLDER_MAP.get(target_type, 'mods')}/"
                    results.append({"path": clean, "name": name, "source_kind": "folder", "badge": dest, "detail": f"Folder -> {target_type}", "warn": False})
                elif kind == "bundle":
                    secs = ", ".join(inner.get("sections", []))
                    results.append({"path": clean, "name": name, "source_kind": "folder", "badge": "Bundle folder", "detail": f"Auto-routes into: {secs}", "warn": False})
                elif kind in ("shader", "resourcepack", "datapack"):
                    dest = f"{CONTENT_FOLDER_MAP[kind]}/"
                    results.append({"path": clean, "name": name, "source_kind": "folder", "badge": dest, "detail": f"Unpacked {kind} folder", "warn": False})
                else:
                    parts = []
                    if inner.get("jar_count"):
                        parts.append(f"{inner['jar_count']} .jar")
                    if inner.get("zip_count"):
                        parts.append(f"{inner['zip_count']} .zip")
                    if inner.get("dir_count"):
                        parts.append(f"{inner['dir_count']} subfolder(s)")
                    summary = ", ".join(parts) if parts else "Empty folder"
                    results.append({"path": clean, "name": name, "source_kind": "folder", "badge": "Auto-scan folder", "detail": f"Scans & imports ({summary})", "warn": len(parts) == 0})
        return results

    def import_local_content(self, name, paths, target_type="auto"):
        inst_dir = self._instance_path(name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}
        if isinstance(paths, str):
            raw_paths = [paths]
        else:
            raw_paths = list(paths or [])
        clean_paths = [str(p or "").strip().strip('"').strip("'") for p in raw_paths if str(p or "").strip()]
        if not clean_paths:
            return {"ok": False, "error": "No files or folders selected"}

        ttype = str(target_type or "auto").lower()
        if ttype != "auto" and ttype not in CONTENT_FOLDER_MAP:
            return {"ok": False, "error": f"Invalid target type: {target_type}"}

        tid = self._create_task(f"Importing local content to {name}")
        breakdown = {"mod": 0, "shader": 0, "resourcepack": 0, "datapack": 0, "config": 0}
        imported = []
        skipped = []
        try:
            total = len(clean_paths)
            for idx, p in enumerate(clean_paths):
                self._update_task(
                    tid,
                    status=f"Importing {os.path.basename(p) or p}...",
                    progress=idx,
                    max=max(1, total),
                )
                self._import_single_source(p, inst_dir, ttype, breakdown, imported, skipped, 0)
            self._finish_task(tid)
            return {
                "ok": True,
                "added": sum(breakdown.values()),
                "breakdown": breakdown,
                "imported": imported[:100],
                "skipped": skipped,
            }
        except Exception as e:
            self._finish_task(tid, str(e))
            return {"ok": False, "error": str(e)}

    def upload_content_files(self, name, content_type="auto"):
        ft = ("Minecraft Content (*.jar;*.zip)", "All files (*.*)")
        paths = self.pick_files("Select files", ft)
        if not paths:
            return {"ok": True, "added": 0, "breakdown": {}}
        return self.import_local_content(name, paths, content_type or "auto")
