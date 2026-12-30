import os
import re

import minecraft_launcher_lib as mll #type: ignore

from app_log import swallowed as log_swallowed

from .constants import tlauncher_versions_folder

OLDEST_WORKING_FORGE = (1, 7, 10)
LOG4J_SAFE_CONFIG = """<?xml version="1.0" encoding="UTF-8"?>
<Configuration status="WARN">
    <Appenders>
        <Console name="SysOut" target="SYSTEM_OUT">
            <PatternLayout pattern="[%d{HH:mm:ss}] [%t/%level]: {MSG}%n" />
        </Console>
        <RollingRandomAccessFile name="File" fileName="logs/latest.log" filePattern="logs/%d{yyyy-MM-dd}-%i.log.gz">
            <PatternLayout pattern="[%d{HH:mm:ss}] [%t/%level]: {MSG}%n" />
            <Policies>
                <TimeBasedTriggeringPolicy />
                <OnStartupTriggeringPolicy />
            </Policies>
        </RollingRandomAccessFile>
    </Appenders>
    <Loggers>
        <Root level="info">
            <filters>
                <MarkerFilter marker="NETWORK_PACKETS" onMatch="DENY" onMismatch="NEUTRAL" />
                <RegexFilter regex="(?s).*\\$\\{[^}]*\\}.*" onMatch="DENY" onMismatch="NEUTRAL" />
            </filters>
            <AppenderRef ref="SysOut" />
            <AppenderRef ref="File" />
        </Root>
    </Loggers>
</Configuration>
"""


class VersionsMixin:
    def _infer_loader_and_mc(self, version_id, datos):
        mc_v = str(datos.get("mc_version") or "")
        ldr = str(datos.get("loader") or "").lower()
        if mc_v and ldr:
            return mc_v, ldr
        vid = str(version_id or "")
        if not mc_v and vid:
            vjson_path = os.path.join(self._app_dir, "versions", vid, f"{vid}.json")
            if os.path.isfile(vjson_path):
                vdata = self._read_json(vjson_path, {})
                inh = str(vdata.get("inheritsFrom") or "").strip()
                if inh:
                    mc_v = inh
        for sep, l_name in [("-neoforge-", "neoforge"), ("-forge-", "forge"), ("-fabric-", "fabric"), ("-quilt-", "quilt")]:
            if sep in vid:
                parts = vid.split(sep)
                return mc_v or parts[0], ldr or l_name
        if vid.startswith("fabric-loader-"):
            parts = vid.split("-")
            return mc_v or parts[-1], ldr or "fabric"
        if vid.startswith("quilt-loader-"):
            parts = vid.split("-")
            return mc_v or parts[-1], ldr or "quilt"
        if "neoforge" in vid.lower():
            if not mc_v:
                m_nf = re.search(r"neoforge-(\d+)\.(\d+)", vid, re.IGNORECASE)
                if m_nf:
                    maj, min_v = m_nf.group(1), m_nf.group(2)
                    mc_v = f"1.{maj}" if min_v == "0" else f"1.{maj}.{min_v}"
            return mc_v or vid.split("-")[0], ldr or "neoforge"
        if "forge" in vid.lower():
            return mc_v or vid.split("-")[0], ldr or "forge"
        return mc_v or vid, ldr or "vanilla"

    def list_importable_versions(self):
        if not os.path.isdir(tlauncher_versions_folder):
            return []
        items = []
        for entry in sorted(os.listdir(tlauncher_versions_folder), key=lambda s: s.lower()):
            full = os.path.join(tlauncher_versions_folder, entry)
            if os.path.isdir(full):
                items.append({"name": entry, "path": full})
        return items

    def _normalize_loader_mc_version(self, loader_id, mc_ver):
        lid = str(loader_id or "").lower().strip()
        mv = str(mc_ver or "").strip()
        if not mv or lid == "vanilla":
            return mv
        try:
            ml = mll.mod_loader.get_mod_loader(lid)
            if ml.is_minecraft_version_supported(mv):
                return mv
            if lid == "neoforge" and mv.startswith("26."):
                alt = "1." + mv
                if ml.is_minecraft_version_supported(alt):
                    return alt
        except Exception:
            log_swallowed(f"Loader {lid} version check failed for {mv}", expected=True)
        return mv

    def _find_installed_version_id(self, loader_name, mc_ver, loader_ver=""):
        ver_root = os.path.join(self._app_dir, "versions")
        if not os.path.isdir(ver_root):
            return ""
        lid = str(loader_name or "").lower().strip()
        mv = str(mc_ver or "").strip()
        lv = str(loader_ver or "").strip()
        cands = []
        for entry in os.listdir(ver_root):
            ep = os.path.join(ver_root, entry)
            jp = os.path.join(ep, f"{entry}.json")
            if not os.path.isfile(jp):
                continue
            low = entry.lower()
            if lid == "vanilla":
                if entry == mv:
                    return entry
            elif lid in low and (mv in entry or (lv and lv in entry)):
                cands.append((os.path.getmtime(jp), entry))
        if cands:
            cands.sort(reverse=True)
            return cands[0][1]
        return ""

    def _install_loader_core(self, loader_name, mc_ver, loader_ver, tid, allow_loader_fallback=False):
        self._ensure_dirs()
        cb = self._make_mll_callback(tid)
        lid = str(loader_name or "vanilla").lower().strip()
        mv = str(mc_ver or "").strip()
        if lid == "vanilla":
            mll.install.install_minecraft_version(version=mv, minecraft_directory=self._app_dir, callback=cb)
            return mv, ""
        norm_mc = self._normalize_loader_mc_version(lid, mv)
        ml = mll.mod_loader.get_mod_loader(lid)
        if not ml.is_minecraft_version_supported(norm_mc):
            raise ValueError(f"{lid} does not support Minecraft {mv}")
        raw_lv = str(loader_ver or "").strip()
        low_lv = raw_lv.lower()
        lv = None
        if low_lv == "stable":
            try:
                stable_list = ml.get_loader_versions(norm_mc, stable_only=True) if "stable_only" in ml.get_loader_versions.__code__.co_varnames else ml.get_loader_versions(norm_mc)
                if stable_list:
                    lv = str(stable_list[0])
            except Exception:
                lv = None
            if not lv:
                try:
                    lv = ml.get_latest_loader_version(norm_mc)
                except Exception:
                    lv = None
        elif low_lv in ("latest", "auto", ""):
            try:
                lv = ml.get_latest_loader_version(norm_mc)
            except Exception:
                lv = None
            if not lv:
                try:
                    all_list = ml.get_loader_versions(norm_mc, stable_only=False) if "stable_only" in ml.get_loader_versions.__code__.co_varnames else ml.get_loader_versions(norm_mc)
                    if all_list:
                        lv = str(all_list[0])
                except Exception:
                    lv = None
        else:
            lv = raw_lv

        java_exe = self._ensure_java_for_mc(mv, tid=tid, prefer_console=True)
        try:
            installed_id = ml.install(norm_mc, self._app_dir, loader_version=lv, callback=cb, java=java_exe)
        except Exception:
            if allow_loader_fallback and raw_lv and low_lv not in ("stable", "latest", "auto", ""):
                fallback_lv = None
                try:
                    stable_list = ml.get_loader_versions(norm_mc, stable_only=True) if "stable_only" in ml.get_loader_versions.__code__.co_varnames else ml.get_loader_versions(norm_mc)
                    if stable_list:
                        fallback_lv = str(stable_list[0])
                except Exception:
                    fallback_lv = None
                if not fallback_lv:
                    fallback_lv = ml.get_latest_loader_version(norm_mc)
                lv = fallback_lv
                installed_id = ml.install(norm_mc, self._app_dir, loader_version=lv, callback=cb, java=java_exe)
            else:
                raise
        ver_json = os.path.join(self._app_dir, "versions", str(installed_id), f"{installed_id}.json")
        if not os.path.isfile(ver_json):
            found_id = self._find_installed_version_id(lid, mv, lv or "")
            if found_id:
                installed_id = found_id
        return installed_id, (lv or "")

    def _parse_mc_tuple(self, mc_ver):
        parts = []
        for p in str(mc_ver).split("."):
            digits = "".join(c for c in p if c.isdigit())
            if digits:
                parts.append(int(digits))
            else:
                break
        if not parts:
            return (1, 20, 1)
        major = parts[0]
        minor = parts[1] if len(parts) > 1 else 0
        patch = parts[2] if len(parts) > 2 else 0
        return (major, minor, patch)

    def _log4shell_args(self, mc_ver):
        ver = self._parse_mc_tuple(mc_ver)
        if ver < (1, 7, 0) or ver > (1, 18, 0):
            return []
        if ver >= (1, 17, 0):
            return ["-Dlog4j2.formatMsgNoLookups=true"]
        old = ver < (1, 12, 0)
        path = os.path.join(self._app_dir, "assets", "log_configs", f"safe-{'1.7' if old else '1.12'}.xml")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(LOG4J_SAFE_CONFIG.replace("{MSG}", r"%replace{%msg}{\u00a7.}{}" if old else r"%replace{%msg{nolookups}}{\u00a7.}{}"))
        return [f"-Dlog4j.configurationFile={path}"]

    def get_mc_versions(self, include_snapshots=False):
        key = f"mc_vers_{bool(include_snapshots)}"
        if key in self._cache:
            return self._cache[key]
        try:
            vers = mll.utils.get_version_list()
            out = [v["id"] for v in vers if include_snapshots or v.get("type") == "release"]
            self._cache[key] = out
            return out
        except Exception:
            return ["1.21.4", "1.21.1", "1.20.4", "1.20.1", "1.19.2", "1.18.2", "1.16.5", "1.12.2"]

    def get_mc_version_catalog(self):
        if "mc_catalog" in self._cache:
            return self._cache["mc_catalog"]
        try:
            vers = mll.utils.get_version_list()
            releases = [v["id"] for v in vers if v.get("type") == "release"]
            all_items = [{"id": v["id"], "type": str(v.get("type") or "release")} for v in vers]
            cat = {"releases": releases, "all": all_items}
            self._cache["mc_catalog"] = cat
            return cat
        except Exception:
            fb = ["1.21.4", "1.21.1", "1.20.4", "1.20.1", "1.19.2", "1.18.2", "1.16.5", "1.12.2"]
            return {"releases": fb, "all": [{"id": x, "type": "release"} for x in fb]}

    def get_supported_mc_versions(self, loader_id, include_snapshots=False):
        lid = str(loader_id or "vanilla").lower().strip()
        inc = bool(include_snapshots)
        key = f"sup_mc_{lid}_{inc}"
        if key in self._cache:
            return self._cache[key]
        all_mc = self.get_mc_versions(include_snapshots=inc)
        if lid == "vanilla":
            self._cache[key] = all_mc
            return all_mc
        try:
            ml = mll.mod_loader.get_mod_loader(lid)
            raw_sup = ml.get_minecraft_versions(stable_only=not inc)
            if lid == "forge":
                raw_sup = [v for v in raw_sup if self._parse_mc_tuple(v) >= OLDEST_WORKING_FORGE]
            sup_set = set()
            for v in raw_sup:
                sv = str(v)
                sup_set.add(sv)
                if lid == "neoforge" and sv.startswith("1.26"):
                    sup_set.add(sv[2:])
            ordered = [v for v in all_mc if v in sup_set]
            if ordered:
                self._cache[key] = ordered
                return ordered
            fallback_list = list(reversed([str(v) for v in raw_sup])) if lid in ("forge", "neoforge") else [str(v) for v in raw_sup]
            self._cache[key] = fallback_list
            return fallback_list
        except Exception:
            return all_mc

    def get_loader_versions(self, loader_id, mc_ver, stable_only=False):
        lid = str(loader_id).lower().strip()
        if lid == "vanilla":
            return []
        norm_mc = self._normalize_loader_mc_version(lid, mc_ver)
        key = f"lv_{lid}_{norm_mc}_{bool(stable_only)}"
        if key in self._cache:
            return self._cache[key]
        try:
            ml = mll.mod_loader.get_mod_loader(lid)
            if not ml.is_minecraft_version_supported(norm_mc):
                return []
            vers = ml.get_loader_versions(norm_mc, stable_only=bool(stable_only)) if "stable_only" in ml.get_loader_versions.__code__.co_varnames else ml.get_loader_versions(norm_mc)
            out = [str(v) for v in vers][:80]
            self._cache[key] = out
            return out
        except Exception:
            log_swallowed(f"Could not list {lid} versions for {norm_mc}", expected=False)
            return []
