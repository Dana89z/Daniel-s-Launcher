import io
import json
import os
import re
import shutil
import tomllib
import zipfile

import psutil
import requests

from app_log import swallowed as log_swallowed

from .sharing import MODRINTH_API

BUILTIN_IDS = {
    "minecraft", "java", "fabricloader", "fabric-loader", "quilt_loader", "quilt-loader",
    "forge", "neoforge", "javafml", "lowcodefml", "mcp", "fml",
}
LOADER_LABEL = {"fabric": "Fabric", "quilt": "Quilt", "forge": "Forge", "neoforge": "NeoForge", "vanilla": "Vanilla"}
NESTED_DEPTH = 2
FORGE_PORT_DEPS = {"fabric_api": ("Forgified Fabric API", "forgified-fabric-api"), "connectormod": ("Sinytra Connector", "connector")}
FABRIC_API_MODULE = re.compile(r"^fabric-[a-z0-9-]+-(v\d+|api)$|^fabric-api-base$|^fabric$")


def _vtuple(raw):
    s = str(raw or "").strip().lstrip("=v")
    s = s.split("+", 1)[0].strip()
    core, sep, pre = s.partition("-")
    out = []
    for p in core.split("."):
        if p in ("x", "X", "*"):
            break
        if not p.isdigit():
            return None
        out.append(int(p))
    if not out:
        return None
    return (tuple(out), tuple(pre.split(".")) if pre else (() if sep else None))


def _pre_cmp(a, b):
    if a is None and b is None:
        return 0
    if a is None:
        return 1
    if b is None:
        return -1
    for x, y in zip(a, b):
        if x == y:
            continue
        xd, yd = x.isdigit(), y.isdigit()
        if xd and yd:
            return (int(x) > int(y)) - (int(x) < int(y))
        if xd != yd:
            return -1 if xd else 1
        return (x > y) - (x < y)
    return (len(a) > len(b)) - (len(a) < len(b))


def _cmp(a, b):
    an, bn = a[0], b[0]
    n = max(len(an), len(bn))
    an = an + (0,) * (n - len(an))
    bn = bn + (0,) * (n - len(bn))
    if an != bn:
        return (an > bn) - (an < bn)
    return _pre_cmp(a[1], b[1])


def _bump(t, index):
    nums = list(t[0]) + [0] * (index + 1 - len(t[0]))
    nums = nums[: index + 1]
    nums[index] += 1
    return (tuple(nums), None)


def _fabric_single(pred, mc):
    pred = pred.strip()
    if pred in ("", "*", "x", "X"):
        return True
    m = re.match(r"^(>=|<=|>|<|=|~|\^)?\s*(.+)$", pred)
    op, ver = m.group(1) or "", m.group(2).strip()
    wildcard = bool(re.search(r"\.(x|X|\*)$", ver)) or ver.endswith(".x")
    t = _vtuple(ver)
    if t is None:
        return None
    if wildcard and op in ("", "="):
        return _cmp(mc, t) >= 0 and _cmp(mc, _bump(t, len(t[0]) - 1)) < 0
    if op in ("", "="):
        return _cmp(mc, t) == 0
    if op == ">=":
        return _cmp(mc, t) >= 0
    if op == "<=":
        return _cmp(mc, t) <= 0
    if op == ">":
        return _cmp(mc, t) > 0
    if op == "<":
        return _cmp(mc, t) < 0
    if op == "~":
        upper = _bump(t, 1) if len(t[0]) >= 2 else _bump(t, 0)
        return _cmp(mc, t) >= 0 and _cmp(mc, upper) < 0
    if op == "^":
        return _cmp(mc, t) >= 0 and _cmp(mc, _bump(t, 0)) < 0
    return None


def fabric_match(rng, version):
    ver = _vtuple(version)
    if ver is None:
        return None
    alternatives = rng if isinstance(rng, list) else [rng]
    unknown = False
    for alt in alternatives:
        parts = str(alt or "").replace(",", " ").split()
        if not parts:
            return True
        results = [_fabric_single(p, ver) for p in parts]
        if None in results:
            unknown = True
            continue
        if all(results):
            return True
    return None if unknown else False


def fabric_range_ok(rng, mc_version):
    return fabric_match(rng, mc_version) is not False


def maven_match(rng, version):
    mc = _vtuple(version)
    s = str(rng or "").strip()
    if not s or s == "*":
        return True
    if mc is None or s[0] not in "[(":
        return None
    groups = re.findall(r"([\[(])([^\[\]()]*)([\])])", s)
    if not groups:
        return None
    for lo_b, body, hi_b in groups:
        if "," not in body:
            t = _vtuple(body)
            if t is None or _cmp(mc, t) == 0:
                return True
            continue
        lo_s, hi_s = [x.strip() for x in body.split(",", 1)]
        lo, hi = _vtuple(lo_s) if lo_s else None, _vtuple(hi_s) if hi_s else None
        if (lo_s and lo is None) or (hi_s and hi is None):
            return None
        ok = True
        if lo is not None:
            c = _cmp(mc, lo)
            ok = ok and (c > 0 or (c == 0 and lo_b == "["))
        if hi is not None:
            c = _cmp(mc, hi)
            ok = ok and (c < 0 or (c == 0 and hi_b == "]"))
        if ok:
            return True
    return False


def maven_range_ok(rng, mc_version):
    if maven_match(rng, mc_version) is not False:
        return True
    v = _vtuple(mc_version)
    if v is None or len(v[0]) < 2:
        return True
    base = f"{v[0][0]}.{v[0][1]}"
    for cand in [base] + [f"{base}.{i}" for i in range(0, 12)]:
        if maven_match(rng, cand):
            return True
    return False


def _new_section():
    return {"ids": [], "version": "", "provides": set(), "depends": {}, "breaks": {}, "mc_ranges": [], "name": ""}


class PreflightMixin:
    def _parse_mod_archive(self, zf, depth=0):
        sections = {}
        names = set(zf.namelist())
        nested = []
        if "fabric.mod.json" in names:
            try:
                d = json.loads(zf.read("fabric.mod.json").decode("utf-8", errors="replace"), strict=False)
                sec = sections.setdefault("fabric", _new_section())
                if d.get("id"):
                    sec["ids"].append(str(d["id"]))
                sec["version"] = str(d.get("version") or "")
                sec["name"] = str(d.get("name") or d.get("id") or "")
                sec["provides"].update(str(x) for x in (d.get("provides") or []))
                for dep_id, rng in (d.get("depends") or {}).items():
                    if dep_id == "minecraft":
                        sec["mc_ranges"].append(("fabric", rng))
                    else:
                        sec["depends"][str(dep_id)] = rng
                for dep_id, rng in (d.get("breaks") or {}).items():
                    sec["breaks"][str(dep_id)] = ("fabric", rng)
                nested.extend(str(j.get("file")) for j in (d.get("jars") or []) if isinstance(j, dict) and j.get("file"))
            except Exception:
                log_swallowed("Bad fabric.mod.json", expected=True)
        if "quilt.mod.json" in names:
            try:
                d = json.loads(zf.read("quilt.mod.json").decode("utf-8", errors="replace"), strict=False)
                ql = d.get("quilt_loader") or {}
                sec = sections.setdefault("quilt", _new_section())
                if ql.get("id"):
                    sec["ids"].append(str(ql["id"]))
                sec["version"] = str(ql.get("version") or "")
                sec["name"] = str((ql.get("metadata") or {}).get("name") or ql.get("id") or "")
                for p in ql.get("provides") or []:
                    sec["provides"].add(str(p.get("id") if isinstance(p, dict) else p))
                for dep in ql.get("depends") or []:
                    if isinstance(dep, list) or (isinstance(dep, dict) and dep.get("optional")):
                        continue
                    dep_id = dep.get("id") if isinstance(dep, dict) else dep
                    if dep_id == "minecraft":
                        sec["mc_ranges"].append(("fabric", dep.get("versions", "*") if isinstance(dep, dict) else "*"))
                    elif dep_id:
                        sec["depends"][str(dep_id)] = "*"
                nested.extend(str(j) for j in (ql.get("jars") or []) if isinstance(j, str))
            except Exception:
                log_swallowed("Bad quilt.mod.json", expected=True)
        for toml_name, kind in (("META-INF/neoforge.mods.toml", "neoforge"), ("META-INF/mods.toml", "forge")):
            if toml_name not in names:
                continue
            sec = sections.setdefault(kind, _new_section())
            try:
                td = tomllib.loads(zf.read(toml_name).decode("utf-8", errors="replace"))
            except Exception:
                log_swallowed(f"Bad {toml_name}", expected=True)
                continue
            for m in td.get("mods") or []:
                if m.get("modId"):
                    sec["ids"].append(str(m["modId"]))
                    sec["name"] = sec["name"] or str(m.get("displayName") or m["modId"])
                    sec["version"] = sec["version"] or str(m.get("version") or "")
            deps_tbl = td.get("dependencies") or {}
            for owner in sec["ids"]:
                entries = deps_tbl.get(owner) or []
                if isinstance(entries, dict):
                    entries = [entries]
                for dep in entries:
                    if not isinstance(dep, dict):
                        continue
                    dep_id = str(dep.get("modId") or "")
                    dtype = str(dep.get("type") or "").lower()
                    if not dtype:
                        dtype = "required" if dep.get("mandatory", False) else "optional"
                    side = str(dep.get("side") or "BOTH").upper()
                    if side == "SERVER" or not dep_id:
                        continue
                    if dep_id == "minecraft":
                        sec["mc_ranges"].append(("maven", dep.get("versionRange", "")))
                    elif dtype == "required":
                        sec["depends"][dep_id] = dep.get("versionRange", "")
                    elif dtype == "incompatible":
                        sec["breaks"][dep_id] = ("maven", dep.get("versionRange", "") or "*")
        if "META-INF/jarjar/metadata.json" in names:
            try:
                jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8", errors="replace"))
                nested.extend(str(j.get("path")) for j in (jj.get("jars") or []) if isinstance(j, dict) and j.get("path"))
            except Exception:
                log_swallowed("Bad jarjar metadata", expected=True)
        nested.extend(n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and n not in nested)
        nested_ids = set()
        if depth < NESTED_DEPTH:
            for np in nested:
                if np not in names:
                    continue
                try:
                    with zipfile.ZipFile(io.BytesIO(zf.read(np))) as inner:
                        sub = self._parse_mod_archive(inner, depth + 1)
                    for ssec in sub["sections"].values():
                        nested_ids.update(ssec["ids"])
                        nested_ids.update(ssec["provides"])
                    nested_ids.update(sub["nested_ids"])
                except Exception:
                    log_swallowed(f"Could not read nested jar {np}", expected=True)
        return {"sections": sections, "nested_ids": nested_ids}

    def _section_for_loader(self, info, ldr, mc_v):
        secs = info.get("sections") or {}
        order = {
            "fabric": ["fabric"],
            "quilt": ["quilt", "fabric"],
            "forge": ["forge"],
            "neoforge": ["neoforge", "forge"],
        }.get(ldr, [])
        for kind in order:
            if kind in secs:
                return kind, secs[kind]
        return None, None

    def _mod_info(self, path):
        try:
            st = os.stat(path)
        except OSError:
            return None
        key = (path, int(st.st_mtime), int(st.st_size))
        cache = self._cache.setdefault("preflight_jar", {})
        if key in cache:
            return cache[key]
        try:
            with zipfile.ZipFile(path) as zf:
                res = self._parse_mod_archive(zf)
        except Exception:
            log_swallowed(f"Not a readable mod jar: {path}", expected=True)
            res = {"broken": True}
        cache[key] = res
        return res

    def preflight_check(self, name):
        try:
            inst_dir, cfg, mc_v, ldr, lv = self._instance_pack_info(name)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        issues = []
        settings = self.get_settings()

        def add(level, title, detail, files=None, fix=None):
            issue = {"level": level, "title": title, "detail": detail, "files": files or []}
            if fix:
                issue["fix"] = fix
            issues.append(issue)

        overrides = cfg.get("overrides") or {}
        mem_mb = int((cfg.get("memory_mb") if overrides.get("java") else 0) or settings.get("memory_mb") or 4096)
        total_mb = int(psutil.virtual_memory().total / 1048576)
        java_path = str(cfg.get("java_path") or "") if overrides.get("java") else ""
        if java_path and not os.path.isfile(java_path):
            add("error", "The Java path for this instance doesn't exist",
                f"It points to {java_path}. Clear it in the instance settings to use the automatic Java.")

        mods_dir = os.path.join(inst_dir, "mods")
        enabled, disabled = [], []
        if os.path.isdir(mods_dir):
            for fn in sorted(os.listdir(mods_dir), key=str.lower):
                full = os.path.join(mods_dir, fn)
                if not os.path.isfile(full) or self._is_junk_entry(fn):
                    continue
                if fn.endswith(".jar"):
                    enabled.append((fn, full))
                elif fn.endswith(".jar.disabled"):
                    disabled.append((fn, full))

        if mem_mb >= total_mb:
            add("error", "More RAM than your PC has",
                f"This instance uses {mem_mb / 1024:.1f} GB but your PC has {total_mb / 1024:.1f} GB. Lower it in the settings or the game will not start.")
        elif mem_mb > total_mb - 2048:
            add("warning", "Very high RAM setting",
                f"This instance uses {mem_mb / 1024:.1f} GB of your {total_mb / 1024:.1f} GB. Windows needs some too, so your PC may freeze. Try {max(2, (total_mb - 3072) // 1024)} GB.")
        n_mods = len(enabled)
        rec = 8192 if n_mods > 200 else 6144 if n_mods > 120 else 4096 if n_mods > 50 else 0
        if rec and mem_mb < rec and rec < total_mb - 1024:
            add("warning", "Probably not enough RAM for this many mods",
                f"{n_mods} mods with {mem_mb / 1024:.1f} GB. Around {rec // 1024} GB is recommended.")

        try:
            free_mb = shutil.disk_usage(inst_dir).free / 1048576
            if free_mb < 1024:
                add("warning", "Your disk is almost full", f"Only {free_mb:.0f} MB free. Minecraft may crash while saving worlds.")
        except OSError:
            log_swallowed("Could not read disk usage", expected=True)

        if ldr == "vanilla":
            if enabled:
                add("warning", "Mods in a Vanilla instance",
                    f"This instance has no mod loader, so its {len(enabled)} mods will be ignored.")
            return {"ok": True, "issues": issues, "mods": n_mods}

        infos = {}
        container_ids = set()
        wrong_loader, maybe_wrong = [], []
        mc_t = _vtuple(mc_v) or ((0,), None)
        for fn, full in enabled:
            info = self._mod_info(full)
            if info is None:
                continue
            if info.get("broken"):
                add("error", f"{fn} is damaged", "The file can't be opened. Delete it and download it again.", [fn],
                    {"label": "Disable it", "actions": [{"type": "disable", "filename": fn}]})
                continue
            secs = info.get("sections") or {}
            if not secs:
                container_ids.update(info.get("nested_ids") or ())
                continue
            kind, sec = self._section_for_loader(info, ldr, mc_v)
            if sec is None:
                wrong_loader.append((fn, "/".join(LOADER_LABEL.get(k, k) for k in sorted(secs))))
                continue
            if ldr == "neoforge" and kind == "forge" and _cmp(mc_t, ((1, 20, 1), None)) > 0:
                maybe_wrong.append(fn)
            infos[fn] = (kind, sec, info)

        if wrong_loader:
            add("error", f"{len(wrong_loader)} mods are for a different loader",
                f"This instance uses {LOADER_LABEL.get(ldr, ldr)}. These mods are made for another one and will crash the game.",
                [f"{fn} ({k})" for fn, k in wrong_loader],
                {"label": "Disable them", "actions": [{"type": "disable", "filename": fn} for fn, _ in wrong_loader]})
        if maybe_wrong:
            add("warning", f"{len(maybe_wrong)} Forge mods in a NeoForge instance",
                "Forge mods for this Minecraft version usually don't work on NeoForge.", maybe_wrong,
                {"label": "Disable them", "actions": [{"type": "disable", "filename": fn} for fn in maybe_wrong]})

        wrong_mc = []
        for fn, (kind, sec, info) in infos.items():
            for rkind, rng in sec["mc_ranges"]:
                ok = fabric_range_ok(rng, mc_v) if rkind == "fabric" else maven_range_ok(rng, mc_v)
                if not ok:
                    wrong_mc.append((fn, rng if isinstance(rng, str) else " or ".join(map(str, rng))))
                    break
        if wrong_mc:
            add("error", f"{len(wrong_mc)} mods are for another Minecraft version",
                f"This instance is Minecraft {mc_v}.",
                [f"{fn} (needs {r})" for fn, r in wrong_mc],
                {"label": "Disable them", "actions": [{"type": "disable", "filename": fn} for fn, _ in wrong_mc]})

        owners = {}
        for fn, (kind, sec, info) in infos.items():
            for mid in set(sec["ids"]):
                owners.setdefault(mid, []).append(fn)
        for mid, fns in owners.items():
            if len(fns) < 2:
                continue
            def newest_key(f):
                v = _vtuple(infos[f][1]["version"]) or ((0,), None)
                return (v[0], 0 if v[1] else 1, os.path.getmtime(os.path.join(mods_dir, f)))
            fns_sorted = sorted(fns, key=newest_key)
            add("error", f"Duplicate mod: {infos[fns[0]][1]['name'] or mid}",
                "The same mod is installed more than once. Keep only one copy.", fns,
                {"label": "Keep the newest, disable the rest",
                 "actions": [{"type": "disable", "filename": fn} for fn in fns_sorted[:-1]]})

        present = set(BUILTIN_IDS) | container_ids
        versions = {}
        for fn, (kind, sec, info) in infos.items():
            present.update(sec["ids"])
            present.update(sec["provides"])
            present.update(info.get("nested_ids") or ())
            for mid in sec["ids"]:
                versions[mid] = sec["version"]
        disabled_ids = {}
        for fn, full in disabled:
            info = self._mod_info(full)
            if not info or info.get("broken"):
                continue
            _, sec = self._section_for_loader(info, ldr, mc_v)
            if sec:
                for mid in list(sec["ids"]) + list(sec["provides"]):
                    disabled_ids.setdefault(mid, fn)

        missing = {}
        for fn, (kind, sec, info) in infos.items():
            for dep in sec["depends"]:
                if dep not in present:
                    group = "fabric-api" if FABRIC_API_MODULE.match(dep) and ldr in ("fabric", "quilt") else dep
                    if group in present:
                        group = dep
                    missing.setdefault(group, []).append(sec["name"] or fn)
        for dep, needers in sorted(missing.items()):
            needers = sorted(set(needers))
            who = ", ".join(needers[:3]) + (f" and {len(needers) - 3} more" if len(needers) > 3 else "")
            if dep in disabled_ids:
                add("error", f"Missing mod: {dep}", f"Needed by {who}. You have it, but it's disabled.", [disabled_ids[dep]],
                    {"label": "Enable it", "actions": [{"type": "enable", "filename": disabled_ids[dep]}]})
            elif ldr in ("forge", "neoforge") and dep in FORGE_PORT_DEPS:
                add("error", f"Missing mod: {FORGE_PORT_DEPS[dep][0]}",
                    f"Needed by {who}, a Fabric mod made to run on {LOADER_LABEL[ldr]}. The game will crash without it.", [],
                    {"label": "Download it", "actions": [{"type": "install", "mod_id": dep}]})
            else:
                add("error", f"Missing mod: {dep}", f"Needed by {who}. The game will crash without it.", [],
                    {"label": "Download it", "actions": [{"type": "install", "mod_id": dep}]})

        for fn, (kind, sec, info) in infos.items():
            clash = []
            for dep_id, (rkind, rng) in sec["breaks"].items():
                if dep_id not in present or dep_id in sec["ids"]:
                    continue
                if str(rng).strip() in ("*", ""):
                    hit = True
                elif rkind == "fabric":
                    hit = fabric_match(rng, versions.get(dep_id, ""))
                else:
                    hit = maven_match(rng, versions.get(dep_id, ""))
                if hit is True:
                    clash.append(dep_id)
            if clash:
                add("error", f"{sec['name'] or fn} doesn't work with {', '.join(sorted(clash))}",
                    "The mod author says these can't be installed together.", [fn])

        return {"ok": True, "issues": issues, "mods": n_mods}

    def _find_modrinth_project_for_mod_id(self, mod_id, mc_v, ldr):
        if ldr in ("forge", "neoforge") and mod_id in FORGE_PORT_DEPS:
            mod_id = FORGE_PORT_DEPS[mod_id][1]
        norm = re.sub(r"[^a-z0-9]", "", mod_id.lower())
        for slug in dict.fromkeys([mod_id, mod_id.replace("_", "-"), mod_id.lower()]):
            try:
                r = requests.get(f"{MODRINTH_API}/project/{slug}", headers=self._mr_headers(), timeout=15)
                if r.status_code == 200 and r.json().get("project_type") == "mod":
                    return r.json()
            except requests.RequestException:
                log_swallowed(f"Modrinth lookup failed for {slug}", expected=True)
        facets = [["project_type:mod"]]
        if mc_v:
            facets.append([f"versions:{mc_v}"])
        if ldr and ldr != "vanilla":
            facets.append([f"categories:{ldr}"])
        try:
            r = requests.get(f"{MODRINTH_API}/search", params={"query": mod_id, "limit": 5, "facets": json.dumps(facets)},
                             headers=self._mr_headers(), timeout=15)
            for hit in (r.json().get("hits") or []) if r.status_code == 200 else []:
                hs = re.sub(r"[^a-z0-9]", "", str(hit.get("slug") or "").lower())
                ht = re.sub(r"[^a-z0-9]", "", str(hit.get("title") or "").lower())
                if norm and (norm == hs or norm == ht or (len(norm) >= 5 and (norm in hs or hs in norm))):
                    return {"id": hit.get("project_id"), "slug": hit.get("slug"), "title": hit.get("title")}
        except requests.RequestException:
            log_swallowed(f"Modrinth search failed for {mod_id}", expected=True)
        return None

    def apply_preflight_fixes(self, name, actions):
        try:
            inst_dir, cfg, mc_v, ldr, lv = self._instance_pack_info(name)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        mods_dir = os.path.join(inst_dir, "mods")
        done, failed, tasks = [], [], []
        for act in actions or []:
            kind = str((act or {}).get("type") or "")
            fn = os.path.basename(str((act or {}).get("filename") or ""))
            try:
                if kind == "disable" and fn and os.path.isfile(os.path.join(mods_dir, fn)) and not fn.endswith(".disabled"):
                    os.replace(os.path.join(mods_dir, fn), os.path.join(mods_dir, fn + ".disabled"))
                    done.append(f"Disabled {fn}")
                elif kind == "enable" and fn.endswith(".disabled") and os.path.isfile(os.path.join(mods_dir, fn)):
                    os.replace(os.path.join(mods_dir, fn), os.path.join(mods_dir, fn[:-9]))
                    done.append(f"Enabled {fn[:-9]}")
                elif kind == "install":
                    mod_id = str(act.get("mod_id") or "")
                    proj = self._find_modrinth_project_for_mod_id(mod_id, mc_v, ldr)
                    if not proj:
                        failed.append(f"{mod_id} was not found on Modrinth")
                        continue
                    res = self.install_modrinth_project(proj.get("id"), "mod", target_instance=name,
                                                        project_title=proj.get("title") or "", project_slug=proj.get("slug") or "")
                    if res and res.get("ok"):
                        tasks.append(res.get("task_id"))
                        done.append(f"Downloading {proj.get('title') or mod_id}")
                    else:
                        failed.append(f"{mod_id}: {(res or {}).get('error') or 'could not install'}")
            except Exception as e:
                log_swallowed(f"Preflight fix failed: {act}", expected=False)
                failed.append(str(e))
        return {"ok": not failed, "done": done, "failed": failed, "task_ids": [t for t in tasks if t]}
