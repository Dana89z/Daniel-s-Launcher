from collections import deque
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
import zipfile

import minecraft_launcher_lib as mll
import psutil
import requests

from updater import USER_AGENT
from app_log import swallowed as log_swallowed

JOIN_RE = re.compile(r"\]: ([A-Za-z0-9_]{1,16})(?:\[[^\]]*\])? joined the game")
LEFT_RE = re.compile(r"\]: ([A-Za-z0-9_]{1,16}) left the game")
AUTOMATION_TICK = 20

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[78]|[\x00-\x08\x0b-\x1f]")


def strip_ansi(text):
    return ANSI_RE.sub("", text or "")


KNOWN_CLIENT_MODS = {
    "3dskinlayers",
    "advancementplaques",
    "ambientsounds",
    "animatica",
    "armorchroma",
    "authme",
    "betterf3",
    "bettermounthud",
    "betterthirdperson",
    "blur",
    "bobby",
    "borderlessmining",
    "cameraoverhaul",
    "capes",
    "cem",
    "chat_heads",
    "chatanimation",
    "chatpatches",
    "cherishedworlds",
    "citresewn",
    "colormatic",
    "continuity",
    "controllable",
    "controlify",
    "cubeswithoutborders",
    "cullleaves",
    "customcredits",
    "customskinloader",
    "dark-loading-screen",
    "detailab",
    "distanthorizons",
    "drippyloadingscreen",
    "dynamiccrosshair",
    "dynamicfps",
    "e4mc",
    "eatinganimation",
    "effective",
    "embeddium",
    "enhancedblockentities",
    "entity_model_features",
    "entity_texture_features",
    "entityculling",
    "entitymodelfeatures",
    "entitytexturefeatures",
    "essential",
    "fabrishot",
    "fabrictailor",
    "fallingleaves",
    "fancymenu",
    "fastquit",
    "firstperson",
    "flywheel",
    "fpsreducer",
    "freecam",
    "fullscreenwindowed",
    "helditeminfo",
    "iceberg",
    "immediatelyfast",
    "indium",
    "inventoryprofilesnext",
    "iris",
    "irisflw",
    "itemphysiclite",
    "justenoughresources",
    "konkrete",
    "lambdabettergrass",
    "lambdynamiclights",
    "language-reload",
    "lanworldplugnplay",
    "legendarytooltips",
    "litematica",
    "main_menu_credits",
    "make_bubbles_pop",
    "malilib",
    "melody",
    "midnightcontrols",
    "minihud",
    "modelfix",
    "modelgapfix",
    "modmenu",
    "morechathistory",
    "moreculling",
    "mousetweaks",
    "mousewheelie",
    "notenoughanimations",
    "nvidium",
    "oculus",
    "ok_zoomer",
    "optifabric",
    "optifine",
    "paginatedadvancements",
    "paginators",
    "particlerain",
    "particular",
    "physicsmod",
    "pickuptip",
    "pingwheel",
    "polytone",
    "presencefootsteps",
    "prism",
    "puzzle",
    "raised",
    "reauth",
    "reeses_sodium_options",
    "replaymod",
    "rubidium",
    "shoulder_surfing",
    "shulkerboxtooltip",
    "skinlayers3d",
    "smoothboot",
    "sodium",
    "sodium-extra",
    "sound_physics",
    "status_effect_bars",
    "subtle_effects",
    "toastcontrol",
    "tweakeroo",
    "visuality",
    "voxy",
    "waveycapes",
    "wi_zoom",
    "worldhost",
    "yosbr",
    "zoomify",
}

DEFAULT_SERVER_PROPERTIES = {
    "allow-flight": "true",
    "allow-nether": "true",
    "difficulty": "normal",
    "enable-command-block": "false",
    "enable-query": "false",
    "enable-rcon": "false",
    "enable-status": "true",
    "enforce-secure-profile": "false",
    "enforce-whitelist": "false",
    "entity-broadcast-range-percentage": "100",
    "force-gamemode": "false",
    "function-permission-level": "2",
    "gamemode": "survival",
    "generate-structures": "true",
    "hardcore": "false",
    "hide-online-players": "false",
    "level-name": "world",
    "level-seed": "",
    "level-type": "minecraft\\:normal",
    "max-players": "20",
    "max-tick-time": "60000",
    "max-world-size": "29999984",
    "motd": "A Daniel's Launcher Minecraft Server",
    "network-compression-threshold": "256",
    "online-mode": "false",
    "op-permission-level": "4",
    "player-idle-timeout": "0",
    "prevent-proxy-connections": "false",
    "pvp": "true",
    "query.port": "25565",
    "rate-limit": "0",
    "rcon.password": "",
    "rcon.port": "25575",
    "require-resource-pack": "false",
    "resource-pack": "",
    "resource-pack-sha1": "",
    "server-ip": "",
    "server-port": "25565",
    "simulation-distance": "10",
    "spawn-animals": "true",
    "spawn-monsters": "true",
    "spawn-npcs": "true",
    "spawn-protection": "16",
    "sync-chunk-writes": "true",
    "view-distance": "10",
    "white-list": "false",
}


def read_server_properties(path):
    props = dict(DEFAULT_SERVER_PROPERTIES)
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith(chr(35)) or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    props[k.strip()] = v.strip()
        except Exception:
            log_swallowed(f"Could not read server.properties {path}", expected=False)
    return props


def write_server_properties(path, props):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    merged = dict(DEFAULT_SERVER_PROPERTIES)
    for k, v in (props or {}).items():
        if k is not None and str(k).strip():
            merged[str(k).strip()] = "" if v is None else str(v)
    lines = [f"{k}={merged[k]}" for k in sorted(merged.keys())]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _norm_id(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _filename_stem_tokens(fn):
    stem = fn[:-4].lower() if fn.lower().endswith(".jar") else fn.lower()
    stem = re.split(r"[-+_](?:mc)?\d+\.\d+", stem)[0]
    parts = [p for p in re.split(r"[-_.\s]+", stem) if p and not p.isdigit()]
    candidates = [_norm_id(stem)]
    for p in parts:
        candidates.append(_norm_id(p))
    return candidates


def classify_instance_mods(mods_dir):
    if not os.path.isdir(mods_dir):
        return []
    norm_blacklist = {_norm_id(k) for k in KNOWN_CLIENT_MODS}
    jars = sorted(
        [f for f in os.listdir(mods_dir) if f.lower().endswith(".jar") and os.path.isfile(os.path.join(mods_dir, f))],
        key=lambda s: s.lower(),
    )
    items = []
    need_modrinth = []
    hash_to_idx = {}

    for fn in jars:
        fp = os.path.join(mods_dir, fn)
        try:
            size_b = os.path.getsize(fp)
        except Exception:
            size_b = 0
        mod_id = ""
        mod_name = fn[:-4]
        provides = []
        depends = []
        client_only = False
        strict_client = False
        reason = "Server compatible"

        try:
            with zipfile.ZipFile(fp, "r") as z:
                names = set(z.namelist())
                if "fabric.mod.json" in names:
                    d = json.loads(z.read("fabric.mod.json").decode("utf-8", errors="replace"))
                    mod_id = str(d.get("id") or "")
                    mod_name = str(d.get("name") or mod_id or mod_name)
                    if isinstance(d.get("provides"), list):
                        provides.extend(str(p) for p in d["provides"] if p)
                    deps = d.get("depends") or {}
                    if isinstance(deps, dict):
                        for dk in deps.keys():
                            if dk and dk not in ("minecraft", "java", "fabricloader", "fabric-api", "fabric"):
                                depends.append(str(dk))
                    for nj in d.get("jars") or []:
                        npath = str((nj or {}).get("file") or "")
                        if npath and npath in names:
                            try:
                                from io import BytesIO
                                with zipfile.ZipFile(BytesIO(z.read(npath)), "r") as nz:
                                    if "fabric.mod.json" in nz.namelist():
                                        nd = json.loads(nz.read("fabric.mod.json").decode("utf-8", errors="replace"))
                                        if nd.get("id"):
                                            provides.append(str(nd["id"]))
                            except Exception:
                                log_swallowed(f"Could not inspect nested jar {npath}", expected=True)
                    env = str(d.get("environment") or "*").lower()
                    if env == "client":
                        client_only = True
                        strict_client = True
                        reason = "fabric.mod.json (client)"
                elif "quilt.mod.json" in names:
                    d = json.loads(z.read("quilt.mod.json").decode("utf-8", errors="replace"))
                    ql = d.get("quilt_loader") or {}
                    mod_id = str(ql.get("id") or "")
                    meta = ql.get("metadata") or {}
                    mod_name = str(meta.get("name") or mod_id or mod_name)
                    for qd in ql.get("depends") or []:
                        if isinstance(qd, dict):
                            did = qd.get("id")
                            if did and not qd.get("optional"):
                                depends.append(str(did))
                        elif isinstance(qd, str):
                            depends.append(qd)
                    mc_env = str((d.get("minecraft") or {}).get("environment") or "").lower()
                    if mc_env in ("client", "client_only"):
                        client_only = True
                        strict_client = True
                        reason = "quilt.mod.json (client)"
                elif "META-INF/mods.toml" in names or "META-INF/neoforge.mods.toml" in names:
                    tname = "META-INF/neoforge.mods.toml" if "META-INF/neoforge.mods.toml" in names else "META-INF/mods.toml"
                    txt = z.read(tname).decode("utf-8", errors="replace")
                    m_id = re.search(r'modId\s*=\s*"([^"]+)"', txt)
                    if m_id:
                        mod_id = m_id.group(1)
                    m_disp = re.search(r'displayName\s*=\s*"([^"]+)"', txt)
                    if m_disp:
                        mod_name = m_disp.group(1)
                    elif mod_id:
                        mod_name = mod_id
                    for blk in re.split(r"\[\[dependencies[^\]]*\]\]", txt)[1:]:
                        dm = re.search(r'modId\s*=\s*"([^"]+)"', blk)
                        if not dm:
                            continue
                        did = dm.group(1)
                        is_req = bool(re.search(r'mandatory\s*=\s*true', blk, re.I) or re.search(r'type\s*=\s*"required"', blk, re.I))
                        if is_req and did not in ("minecraft", "forge", "neoforge"):
                            depends.append(did)
                    if re.search(r"clientSideOnly\s*=\s*true", txt, re.I):
                        client_only = True
                        strict_client = True
                        reason = "mods.toml (clientSideOnly)"
                    else:
                        sides = [s.upper() for s in re.findall(r'side\s*=\s*"([^"]+)"', txt, re.I)]
                        if sides and all(s == "CLIENT" for s in sides):
                            client_only = True
                            strict_client = True
                            reason = "mods.toml (CLIENT side)"
        except Exception:
            log_swallowed(f"Could not inspect mod jar {fp}", expected=True)

        if not client_only:
            candidates = [_norm_id(mod_id or fn[:-4])] + _filename_stem_tokens(fn)
            if any(c and c in norm_blacklist for c in candidates):
                client_only = True
                strict_client = True
                reason = "Known client-only mod"

        idx = len(items)
        items.append({
            "filename": fn,
            "mod_id": mod_id or _norm_id(fn[:-4]),
            "mod_name": mod_name,
            "client_only": client_only,
            "strict_client": strict_client,
            "reason": reason,
            "size_bytes": size_b,
            "depends": depends,
            "provides": provides,
        })

        if not client_only:
            try:
                h = hashlib.sha1()
                with open(fp, "rb") as f:
                    while True:
                        chunk = f.read(65536)
                        if not chunk:
                            break
                        h.update(chunk)
                digest = h.hexdigest().lower()
                need_modrinth.append(digest)
                hash_to_idx[digest] = idx
            except Exception:
                log_swallowed(f"Could not hash mod {fp}", expected=True)

    if need_modrinth:
        try:
            headers = {"User-Agent": USER_AGENT}
            r = requests.post(
                "https://api.modrinth.com/v2/version_files",
                json={"hashes": need_modrinth, "algorithm": "sha1"},
                headers=headers,
                timeout=12,
            )
            if r.status_code == 200:
                vmap = r.json() or {}
                pids = sorted({v.get("project_id") for v in vmap.values() if v.get("project_id")})
                pmap = {}
                if pids:
                    pr = requests.get(
                        "https://api.modrinth.com/v2/projects",
                        params={"ids": json.dumps(pids)},
                        headers=headers,
                        timeout=12,
                    )
                    if pr.status_code == 200:
                        for p in pr.json() or []:
                            pmap[p["id"]] = p
                for h_hex, ver_obj in vmap.items():
                    idx = hash_to_idx.get(h_hex.lower())
                    if idx is None:
                        continue
                    proj = pmap.get(ver_obj.get("project_id"))
                    if not proj:
                        continue
                    ss = str(proj.get("server_side") or "").lower()
                    if ss == "unsupported":
                        items[idx]["client_only"] = True
                        items[idx]["strict_client"] = True
                        items[idx]["reason"] = "Modrinth (server unsupported)"
                    elif ss in ("required", "optional"):
                        items[idx]["reason"] = f"Modrinth (server {ss})"
        except Exception:
            log_swallowed("Modrinth client/server side lookup failed", expected=False)

    id_map = {}
    for item in items:
        id_map[item["mod_id"].lower()] = item
        for pid in item["provides"]:
            id_map[pid.lower()] = item

    for _ in range(8):
        changed = False
        for item in items:
            if item["client_only"]:
                continue
            for dep_id in item["depends"]:
                dep_item = id_map.get(dep_id.lower())
                if dep_item and dep_item["strict_client"]:
                    item["client_only"] = True
                    item["strict_client"] = True
                    item["reason"] = f"Depends on client mod ({dep_id})"
                    changed = True
                    break
        if not changed:
            break

    return items


class ServerManager:
    def __init__(self, api):
        self.api = api
        self._srv_procs = {}
        self._srv_logs = {}
        self._srv_started = {}
        self._srv_ps = {}
        self._srv_players = {}
        self._srv_saved = {}
        self._srv_restart = set()
        self._playit_proc = None
        self._playit_logs = deque(maxlen=250)
        self._playit_claim_url = ""
        self._tunnels_cache = None
        self._tunnels_cache_ts = 0.0
        self._playit_secret_cache = ""
        self._playit_setup = {}
        self._playit_exchange_proc = None

    @property
    def _servers_dir(self):
        legacy = os.path.join(self.api._app_dir, "hosted_servers")
        modern = os.path.join(self.api._app_dir, "servers")
        if os.path.isdir(legacy) and os.listdir(legacy) and (not os.path.isdir(modern) or not os.listdir(modern)):
            return legacy
        return modern

    def _server_path(self, name):
        clean = self.api._safe_name(name)
        if not clean:
            raise ValueError("Invalid server name")
        full = os.path.abspath(os.path.join(self._servers_dir, clean))
        base = os.path.abspath(self._servers_dir)
        if not full.startswith(base + os.sep):
            raise ValueError("Invalid server path")
        return full

    def _resolve_server_java(self, mc_ver, explicit_path="", tid=None):
        cands = []
        if explicit_path:
            cands.append(explicit_path)
        mj = self.api._match_java_major(mc_ver)
        cfg = self.api.get_settings()
        jp = (cfg.get("java_paths") or {}).get(mj, "")
        if jp:
            cands.append(jp)
        rt_name = self.api._runtime_map.get(mj) if hasattr(self.api, "_runtime_map") else None
        if rt_name:
            try:
                exe = mll.runtime.get_executable_path(rt_name, self.api._app_dir)
                if exe:
                    cands.append(exe)
            except Exception:
                log_swallowed(f"Runtime lookup failed for {rt_name}", expected=True)
        for cand in cands:
            if not cand:
                continue
            if os.path.basename(cand).lower() == "javaw.exe":
                console_exe = os.path.join(os.path.dirname(cand), "java.exe")
                if os.path.isfile(console_exe):
                    return console_exe
            if os.path.isfile(cand):
                return cand
        sys_java = shutil.which("java")
        if sys_java and os.path.isfile(sys_java):
            return sys_java
        return self.api._ensure_java_for_mc(mc_ver, tid=tid, prefer_console=True)

    def _download_file(self, url, dest, tid=None, base_pct=10, span_pct=45):
        headers = {"User-Agent": USER_AGENT}
        r = requests.get(url, headers=headers, stream=True, timeout=60)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} downloading {url}")
        total = int(r.headers.get("content-length") or 0)
        done = 0
        t0 = time.time()
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=32768):
                if chunk:
                    f.write(chunk)
                    done += len(chunk)
                    if tid and total:
                        dt = max(0.1, time.time() - t0)
                        spd = f"{(done / 1048576) / dt:.2f} MB/s"
                        pct = base_pct + int((done / total) * span_pct)
                        self.api._update_task(tid, progress=min(95, pct), speed=spd)

    def _fabric_server_from_local(self, srv_dir, mc_ver, loader_ver, tid):
        vdir = os.path.join(self.api._app_dir, "versions")
        wanted = f"fabric-loader-{loader_ver}-{mc_ver}" if loader_ver and loader_ver.lower() not in ("stable", "latest", "auto", "default") else ""
        cands = [wanted] if wanted else sorted(
            (d for d in (os.listdir(vdir) if os.path.isdir(vdir) else []) if d.startswith("fabric-loader-") and d.endswith(f"-{mc_ver}")),
            key=lambda d: [int(x) if x.isdigit() else 0 for x in re.split(r"[.+-]", d[len("fabric-loader-"):-len(mc_ver) - 1])], reverse=True)
        prof = next((os.path.join(vdir, d, f"{d}.json") for d in cands if os.path.isfile(os.path.join(vdir, d, f"{d}.json"))), None)
        if not prof:
            raise RuntimeError(f"Can't reach Fabric's servers (meta.fabricmc.net). In Spain this often happens during football matches, "
                               f"when internet providers block Cloudflare. Play a Fabric {mc_ver} instance once when it works, or try again later.")
        self.api._update_task(tid, status="Fabric's servers are unreachable, using the Fabric files on this PC...", progress=16)
        data = self.api._read_json(prof, {})
        rel_paths = []
        for lib in data.get("libraries") or []:
            parts = str(lib.get("name") or "").split(":")
            if len(parts) < 3:
                continue
            group, art, ver = parts[0], parts[1], parts[2]
            fn = f"{art}-{ver}" + (f"-{parts[3]}" if len(parts) > 3 else "") + ".jar"
            rel = "/".join(["libraries", *group.split("."), art, ver, fn])
            src = os.path.join(self.api._app_dir, *rel.split("/"))
            if not os.path.isfile(src):
                raise RuntimeError(f"Can't reach Fabric's servers and {fn} is missing on this PC. Try again later.")
            dst = os.path.join(srv_dir, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            rel_paths.append(rel)
        lv = next((str(l["name"]).split(":")[2] for l in data.get("libraries") or [] if str(l.get("name", "")).startswith("net.fabricmc:fabric-loader:")), loader_ver)
        self.api._update_task(tid, status=f"Fetching Vanilla {mc_ver} server...", progress=18)
        man = requests.get("https://piston-meta.mojang.com/mc/game/version_manifest_v2.json", headers={"User-Agent": USER_AGENT}, timeout=15).json()
        ver_entry = next((v for v in man.get("versions", []) if v.get("id") == mc_ver), None)
        vjson = requests.get(ver_entry["url"], headers={"User-Agent": USER_AGENT}, timeout=15).json() if ver_entry else {}
        srv_url = ((vjson.get("downloads") or {}).get("server") or {}).get("url")
        if not srv_url:
            raise RuntimeError(f"No official server jar for {mc_ver}")
        self._download_file(srv_url, os.path.join(srv_dir, "server.jar"), tid, 20, 45)
        with open(os.path.join(srv_dir, "fabric-server-launcher.properties"), "w", encoding="utf-8") as f:
            f.write("serverJar=server.jar\n")
        manifest = "Manifest-Version: 1.0\nMain-Class: net.fabricmc.loader.impl.launch.server.FabricServerLauncher\n"
        cp = "Class-Path: " + " ".join(rel_paths)
        manifest += "\n ".join(cp[i:i + 70] for i in range(0, len(cp), 70)) + "\n\n"
        with zipfile.ZipFile(os.path.join(srv_dir, "fabric-server-launch.jar"), "w") as z:
            z.writestr("META-INF/MANIFEST.MF", manifest)
            z.writestr("fabric-server-launch.properties", "launch.mainClass=net.fabricmc.loader.impl.launch.knot.KnotServer\n")
        return lv

    def _install_server_core(self, srv_dir, loader, mc_ver, loader_ver, java_exe, tid):
        headers = {"User-Agent": USER_AGENT}
        ldr = str(loader or "vanilla").lower().strip()
        if ldr == "vanilla":
            self.api._update_task(tid, status=f"Fetching Vanilla {mc_ver} server...", progress=15)
            man = requests.get("https://piston-meta.mojang.com/mc/game/version_manifest_v2.json", headers=headers, timeout=15).json()
            ver_entry = next((v for v in man.get("versions", []) if v.get("id") == mc_ver), None)
            if not ver_entry:
                raise ValueError(f"Vanilla version {mc_ver} not found")
            vjson = requests.get(ver_entry["url"], headers=headers, timeout=15).json()
            srv_url = ((vjson.get("downloads") or {}).get("server") or {}).get("url")
            if not srv_url:
                raise ValueError(f"No official server jar for {mc_ver}")
            self._download_file(srv_url, os.path.join(srv_dir, "server.jar"), tid, 20, 45)
            return ldr, ""

        if ldr == "paper":
            self.api._update_task(tid, status=f"Fetching Paper {mc_ver}...", progress=15)
            r = requests.get(f"https://fill.papermc.io/v3/projects/paper/versions/{mc_ver}/builds", headers=headers, timeout=15)
            if r.status_code != 200 or not r.json():
                raise ValueError(f"Paper builds not available for {mc_ver}")
            builds = r.json()
            dl_obj = ((builds[0].get("downloads") or {}).get("server:default"))
            if not dl_obj or not dl_obj.get("url"):
                raise ValueError(f"Paper download URL missing for {mc_ver}")
            self._download_file(dl_obj["url"], os.path.join(srv_dir, "server.jar"), tid, 20, 45)
            return ldr, f"build-{builds[0].get('id', '')}"

        if ldr == "fabric":
            self.api._update_task(tid, status=f"Fetching Fabric {mc_ver} server...", progress=15)
            try:
                inst_r = requests.get("https://meta.fabricmc.net/v2/versions/installer", headers=headers, timeout=15)
                inst_ver = inst_r.json()[0]["version"]
            except (requests.RequestException, ValueError, LookupError):
                return ldr, self._fabric_server_from_local(srv_dir, mc_ver, loader_ver, tid)
            lv = loader_ver
            if not lv or lv.lower() in ("stable", "latest", "auto", "default"):
                lr = requests.get(f"https://meta.fabricmc.net/v2/versions/loader/{mc_ver}", headers=headers, timeout=15)
                l_list = lr.json() if lr.status_code == 200 else []
                if not l_list:
                    raise ValueError(f"Fabric loader not found for {mc_ver}")
                lv = l_list[0]["loader"]["version"]
            jar_url = f"https://meta.fabricmc.net/v2/versions/loader/{mc_ver}/{lv}/{inst_ver}/server/jar"
            self._download_file(jar_url, os.path.join(srv_dir, "fabric-server-launch.jar"), tid, 20, 45)
            return ldr, lv

        if ldr == "forge":
            self.api._update_task(tid, status=f"Installing Forge {mc_ver} server...", progress=15)
            lv = loader_ver
            if not lv or lv.lower() in ("stable", "latest", "auto", "default"):
                lv = mll.mod_loader.get_mod_loader("forge").get_latest_loader_version(mc_ver)
            url = f"https://maven.minecraftforge.net/net/minecraftforge/forge/{mc_ver}-{lv}/forge-{mc_ver}-{lv}-installer.jar"
            inst_jar = os.path.join(srv_dir, "forge-installer.jar")
            self._download_file(url, inst_jar, tid, 20, 25)
            self.api._update_task(tid, status="Running Forge server installer (takes ~30s)...", progress=50)
            res = subprocess.run(
                [java_exe, "-jar", inst_jar, "--installServer"],
                cwd=srv_dir,
                capture_output=True,
                text=True,
                creationflags=self.api._create_no_window,
            )
            try:
                os.remove(inst_jar)
                os.remove(inst_jar + ".log")
            except Exception:
                pass
            if res.returncode != 0:
                raise RuntimeError((res.stderr or res.stdout or "Forge server installer failed")[-400:])
            return ldr, lv

        if ldr == "neoforge":
            self.api._update_task(tid, status=f"Installing NeoForge {mc_ver} server...", progress=15)
            lv = loader_ver
            if not lv or lv.lower() in ("stable", "latest", "auto", "default"):
                lv = mll.mod_loader.get_mod_loader("neoforge").get_latest_loader_version(mc_ver)
            url = f"https://maven.neoforged.net/releases/net/neoforged/neoforge/{lv}/neoforge-{lv}-installer.jar"
            inst_jar = os.path.join(srv_dir, "neoforge-installer.jar")
            self._download_file(url, inst_jar, tid, 20, 25)
            self.api._update_task(tid, status="Running NeoForge server installer...", progress=50)
            res = subprocess.run(
                [java_exe, "-jar", inst_jar, "--installServer"],
                cwd=srv_dir,
                capture_output=True,
                text=True,
                creationflags=self.api._create_no_window,
            )
            try:
                os.remove(inst_jar)
                os.remove(inst_jar + ".log")
            except Exception:
                pass
            if res.returncode != 0:
                raise RuntimeError((res.stderr or res.stdout or "NeoForge server installer failed")[-400:])
            return ldr, lv

        if ldr == "quilt":
            self.api._update_task(tid, status=f"Installing Quilt {mc_ver} server...", progress=15)
            xml_r = requests.get(
                "https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-installer/maven-metadata.xml",
                headers=headers,
                timeout=15,
            )
            root = ET.fromstring(xml_r.text)
            rel_ver = root.findtext("./versioning/release") or root.findtext("./versioning/latest")
            if not rel_ver:
                raise ValueError("Could not find Quilt installer version")
            url = f"https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-installer/{rel_ver}/quilt-installer-{rel_ver}.jar"
            inst_jar = os.path.join(srv_dir, "quilt-installer.jar")
            self._download_file(url, inst_jar, tid, 20, 20)
            self.api._update_task(tid, status="Running Quilt server installer...", progress=45)
            res = subprocess.run(
                [java_exe, "-jar", inst_jar, "install", "server", mc_ver, "--download-server", "--install-dir=."],
                cwd=srv_dir,
                capture_output=True,
                text=True,
                creationflags=self.api._create_no_window,
            )
            try:
                os.remove(inst_jar)
            except Exception:
                pass
            if res.returncode != 0:
                raise RuntimeError((res.stderr or res.stdout or "Quilt server installer failed")[-400:])
            return ldr, loader_ver or ""

        raise ValueError(f"Unsupported server loader: {loader}")

    def preview_instance_server_mods(self, instance_name):
        inst_dir = self.api._instance_path(instance_name)
        mods_dir = os.path.join(inst_dir, "mods")
        items = classify_instance_mods(mods_dir)
        synced = [x for x in items if not x["client_only"]]
        skipped = [x for x in items if x["client_only"]]
        return {
            "mods": items,
            "total": len(items),
            "server_count": len(synced),
            "client_count": len(skipped),
        }

    def _sync_mods_core(self, srv_dir, linked_instance, manual_overrides=None):
        inst_dir = self.api._instance_path(linked_instance)
        src_mods = os.path.join(inst_dir, "mods")
        dst_mods = os.path.join(srv_dir, "mods")
        os.makedirs(dst_mods, exist_ok=True)
        overrides = dict(manual_overrides or {})
        classified = classify_instance_mods(src_mods)

        id_map = {}
        for item in classified:
            ov = overrides.get(item["filename"])
            if ov == "include":
                item["included"] = True
            elif ov == "exclude":
                item["included"] = False
            else:
                item["included"] = not item["client_only"]
            item["override"] = ov or ""
            id_map[item["mod_id"].lower()] = item
            for pid in item.get("provides") or []:
                id_map[pid.lower()] = item

        for _ in range(8):
            changed = False
            for item in classified:
                if not item["included"]:
                    continue
                for dep_id in item.get("depends") or []:
                    dep_item = id_map.get(dep_id.lower())
                    if not dep_item or dep_item["included"]:
                        continue
                    dep_ov = overrides.get(dep_item["filename"])
                    if not dep_item.get("strict_client") and dep_ov != "exclude":
                        dep_item["included"] = True
                        dep_item["reason"] = f"Required by {item['mod_name']}"
                        changed = True
                    elif overrides.get(item["filename"]) != "include":
                        item["included"] = False
                        item["reason"] = f"Missing dependency ({dep_id})"
                        changed = True
                        break
            if not changed:
                break

        included = []
        skipped = []
        keep_files = set()
        for item in classified:
            fn = item["filename"]
            if item["included"]:
                keep_files.add(fn)
                src_fp = os.path.join(src_mods, fn)
                dst_fp = os.path.join(dst_mods, fn)
                if not os.path.isfile(dst_fp) or os.path.getsize(dst_fp) != os.path.getsize(src_fp):
                    shutil.copy2(src_fp, dst_fp)
                included.append(item)
            else:
                skipped.append(item)

        for existing in os.listdir(dst_mods):
            if existing.lower().endswith(".jar") and existing not in keep_files:
                try:
                    os.remove(os.path.join(dst_mods, existing))
                except Exception:
                    log_swallowed(f"Could not remove old server mod {existing}", expected=False)

        src_cfg = os.path.join(inst_dir, "config")
        dst_cfg = os.path.join(srv_dir, "config")
        if os.path.isdir(src_cfg) and not os.path.isdir(dst_cfg):
            try:
                shutil.copytree(src_cfg, dst_cfg, dirs_exist_ok=True)
            except Exception:
                log_swallowed(f"Could not copy config folder {src_cfg}", expected=False)

        return {
            "mods": classified,
            "synced_count": len(included),
            "skipped_count": len(skipped),
            "synced_at": int(time.time()),
        }

    def list_hosted_servers(self, linked_instance=None):
        os.makedirs(self._servers_dir, exist_ok=True)
        running_set = set(self.get_running_hosted_servers())
        out = []
        for name in sorted(os.listdir(self._servers_dir), key=lambda s: s.lower()):
            sdir = os.path.join(self._servers_dir, name)
            meta_p = os.path.join(sdir, "server_meta.json")
            if not os.path.isdir(sdir) or not os.path.isfile(meta_p):
                continue
            meta = self.api._read_json(meta_p, {})
            if linked_instance and meta.get("linked_instance") != linked_instance:
                continue
            props = read_server_properties(os.path.join(sdir, "server.properties"))
            sr = meta.get("sync_report") or {}
            out.append({
                "name": meta.get("name") or name,
                "loader": meta.get("loader", "vanilla"),
                "mc_version": meta.get("mc_version", "1.20.1"),
                "loader_version": meta.get("loader_version", ""),
                "linked_instance": meta.get("linked_instance", ""),
                "memory_mb": int(meta.get("memory_mb") or 4096),
                "auto_playit": bool(meta.get("auto_playit", False)),
                "running": name in running_set,
                "port": props.get("server-port", "25565"),
                "motd": props.get("motd", ""),
                "gamemode": props.get("gamemode", "survival"),
                "difficulty": props.get("difficulty", "normal"),
                "max_players": props.get("max-players", "20"),
                "online_mode": props.get("online-mode", "false"),
                "synced_count": int(sr.get("synced_count", 0)),
                "skipped_count": int(sr.get("skipped_count", 0)),
                "created_at": int(meta.get("created_at", 0)),
            })
        return out

    def get_hosted_server(self, name):
        sdir = self._server_path(name)
        meta_p = os.path.join(sdir, "server_meta.json")
        if not os.path.isfile(meta_p):
            return None
        meta = self.api._read_json(meta_p, {})
        props = read_server_properties(os.path.join(sdir, "server.properties"))
        eula_accepted = False
        eula_p = os.path.join(sdir, "eula.txt")
        if os.path.isfile(eula_p):
            try:
                with open(eula_p, "r", encoding="utf-8", errors="replace") as f:
                    eula_accepted = "eula=true" in f.read().lower()
            except Exception:
                log_swallowed(f"Could not read eula.txt {eula_p}", expected=True)
        linked = meta.get("linked_instance", "")
        linked_worlds = []
        if linked:
            try:
                saves_dir = os.path.join(self.api._instance_path(linked), "saves")
                if os.path.isdir(saves_dir):
                    linked_worlds = [
                        d for d in sorted(os.listdir(saves_dir), key=lambda s: s.lower())
                        if os.path.isdir(os.path.join(saves_dir, d))
                    ]
            except Exception:
                log_swallowed(f"Could not list worlds of linked instance {linked}", expected=True)
        return {
            "name": meta.get("name") or name,
            "path": sdir,
            "loader": meta.get("loader", "vanilla"),
            "mc_version": meta.get("mc_version", "1.20.1"),
            "loader_version": meta.get("loader_version", ""),
            "linked_instance": linked,
            "linked_instance_worlds": linked_worlds,
            "memory_mb": int(meta.get("memory_mb") or 4096),
            "java_path": meta.get("java_path", ""),
            "jvm_args": meta.get("jvm_args", ""),
            "auto_playit": bool(meta.get("auto_playit", False)),
            "manual_overrides": meta.get("manual_overrides", {}),
            "sync_report": meta.get("sync_report", {"mods": [], "synced_count": 0, "skipped_count": 0}),
            "properties": props,
            "eula": eula_accepted,
            "running": name in set(self.get_running_hosted_servers()),
            "ops": self.api._read_json(os.path.join(sdir, "ops.json"), []),
            "whitelist": self.api._read_json(os.path.join(sdir, "whitelist.json"), []),
            "players": sorted(self._srv_players.get(name, ())),
            "auto": self._auto_cfg(meta),
        }

    def create_hosted_server(self, payload):
        raw_name = payload.get("name", "")
        name = self.api._safe_name(raw_name)
        if not name:
            return {"ok": False, "error": "Server name is required"}
        srv_dir = self._server_path(name)
        if os.path.exists(srv_dir):
            return {"ok": False, "error": f"Server '{name}' already exists"}

        linked_instance = str(payload.get("linked_instance") or "").strip()
        mc_ver = str(payload.get("mc_version") or "1.20.1").strip()
        loader = str(payload.get("loader") or "fabric").lower().strip()
        loader_ver = str(payload.get("loader_ver") or "").strip()
        sync_mods = bool(payload.get("sync_mods", True))
        copy_world = str(payload.get("copy_world") or "").strip()
        accept_eula = bool(payload.get("accept_eula", True))
        memory_mb = int(payload.get("memory_mb") or self.api.get_settings().get("memory_mb") or 4096)
        jvm_args = str(payload.get("jvm_args") or "").strip()
        auto_playit = bool(payload.get("auto_playit", True))
        props_patch = dict(payload.get("properties") or {})
        manual_overrides = dict(payload.get("manual_overrides") or {})

        tid = self.api._create_task(f"Server: {name}")

        def worker():
            try:
                os.makedirs(srv_dir, exist_ok=True)
                java_exe = self._resolve_server_java(mc_ver, tid=tid)
                ldr_used, lv_used = self._install_server_core(srv_dir, loader, mc_ver, loader_ver, java_exe, tid)

                self.api._update_task(tid, status="Writing configuration...", progress=72)
                with open(os.path.join(srv_dir, "eula.txt"), "w", encoding="utf-8") as f:
                    f.write("eula=true\n" if accept_eula else "eula=false\n")

                write_server_properties(os.path.join(srv_dir, "server.properties"), props_patch)
                final_props = read_server_properties(os.path.join(srv_dir, "server.properties"))

                sync_report = {"mods": [], "synced_count": 0, "skipped_count": 0}
                if linked_instance and sync_mods and ldr_used not in ("vanilla", "paper"):
                    self.api._update_task(tid, status="Filtering & syncing server mods...", progress=82)
                    sync_report = self._sync_mods_core(srv_dir, linked_instance, manual_overrides)

                if linked_instance and copy_world:
                    self.api._update_task(tid, status=f"Copying world '{copy_world}'...", progress=90)
                    src_w = os.path.join(self.api._instance_path(linked_instance), "saves", copy_world)
                    if os.path.isdir(src_w):
                        level_name = self.api._safe_name(final_props.get("level-name", "world")) or "world"
                        shutil.copytree(src_w, os.path.join(srv_dir, level_name), dirs_exist_ok=True)

                meta = {
                    "name": name,
                    "loader": ldr_used,
                    "mc_version": mc_ver,
                    "loader_version": lv_used,
                    "linked_instance": linked_instance,
                    "memory_mb": memory_mb,
                    "java_path": "",
                    "jvm_args": jvm_args,
                    "auto_playit": auto_playit,
                    "manual_overrides": manual_overrides,
                    "sync_report": sync_report,
                    "created_at": int(time.time()),
                }
                self.api._write_json(os.path.join(srv_dir, "server_meta.json"), meta)
                self.api._finish_task(tid)
            except Exception as e:
                shutil.rmtree(srv_dir, ignore_errors=True)
                self.api._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid, "name": name}

    def save_hosted_server_settings(self, name, payload):
        sdir = self._server_path(name)
        meta_p = os.path.join(sdir, "server_meta.json")
        if not os.path.isfile(meta_p):
            return {"ok": False, "error": "Server not found"}
        meta = self.api._read_json(meta_p, {})
        for k in ["memory_mb", "java_path", "jvm_args", "auto_playit", "linked_instance", "manual_overrides"]:
            if k in payload:
                meta[k] = payload[k]
        if isinstance(payload.get("auto"), dict):
            meta["auto"] = self._auto_cfg({"auto": payload["auto"]})
        if "eula" in payload:
            with open(os.path.join(sdir, "eula.txt"), "w", encoding="utf-8") as f:
                f.write("eula=true\n" if payload["eula"] else "eula=false\n")
        if "properties" in payload and isinstance(payload["properties"], dict):
            write_server_properties(os.path.join(sdir, "server.properties"), payload["properties"])
        self.api._write_json(meta_p, meta)
        return {"ok": True, "server": self.get_hosted_server(name)}

    def sync_hosted_server_mods(self, name):
        sdir = self._server_path(name)
        meta_p = os.path.join(sdir, "server_meta.json")
        if not os.path.isfile(meta_p):
            return {"ok": False, "error": "Server not found"}
        meta = self.api._read_json(meta_p, {})
        linked = meta.get("linked_instance", "")
        if not linked:
            return {"ok": False, "error": "This server is not linked to an instance"}
        if meta.get("loader") in ("vanilla", "paper"):
            return {"ok": False, "error": f"{meta.get('loader')} servers do not load Forge/Fabric mods"}
        tid = self.api._create_task(f"Sync Mods -> {name}")

        def worker():
            try:
                self.api._update_task(tid, status="Classifying & syncing mods...", progress=40)
                report = self._sync_mods_core(sdir, linked, meta.get("manual_overrides"))
                latest = self.api._read_json(meta_p, {})
                latest["sync_report"] = report
                self.api._write_json(meta_p, latest)
                self.api._finish_task(tid)
            except Exception as e:
                self.api._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def toggle_hosted_server_mod(self, name, filename, include_mod):
        sdir = self._server_path(name)
        meta_p = os.path.join(sdir, "server_meta.json")
        if not os.path.isfile(meta_p):
            return {"ok": False, "error": "Server not found"}
        meta = self.api._read_json(meta_p, {})
        linked = meta.get("linked_instance", "")
        if not linked:
            return {"ok": False, "error": "Server is not linked to an instance"}
        overrides = dict(meta.get("manual_overrides") or {})
        overrides[filename] = "include" if include_mod else "exclude"
        meta["manual_overrides"] = overrides

        src_fp = os.path.join(self.api._instance_path(linked), "mods", filename)
        dst_mods = os.path.join(sdir, "mods")
        os.makedirs(dst_mods, exist_ok=True)
        dst_fp = os.path.join(dst_mods, filename)
        if include_mod:
            if os.path.isfile(src_fp):
                shutil.copy2(src_fp, dst_fp)
        else:
            if os.path.isfile(dst_fp):
                os.remove(dst_fp)

        report = meta.get("sync_report") or {"mods": [], "synced_count": 0, "skipped_count": 0}
        synced_c = 0
        skipped_c = 0
        for m in report.get("mods", []):
            if m.get("filename") == filename:
                m["included"] = bool(include_mod)
                m["override"] = overrides[filename]
            if m.get("included"):
                synced_c += 1
            else:
                skipped_c += 1
        report["synced_count"] = synced_c
        report["skipped_count"] = skipped_c
        meta["sync_report"] = report
        self.api._write_json(meta_p, meta)
        return {"ok": True, "server": self.get_hosted_server(name)}

    def _build_server_launch_cmd(self, sdir, meta, java_exe):
        mem = int(meta.get("memory_mb") or 4096)
        extra_args = self.api._log4shell_args(meta.get("mc_version"))
        if str(meta.get("jvm_args") or "").strip():
            try:
                extra_args += shlex.split(str(meta["jvm_args"]))
            except Exception:
                extra_args += str(meta["jvm_args"]).split()

        win_args = glob.glob(os.path.join(sdir, "libraries", "**", "win_args.txt"), recursive=True)
        if win_args:
            user_jvm_p = os.path.join(sdir, "user_jvm_args.txt")
            jvm_lines = [f"-Xmx{mem}M", f"-Xms{min(mem, 1024)}M"] + extra_args
            with open(user_jvm_p, "w", encoding="utf-8") as f:
                f.write("\n".join(jvm_lines) + "\n")
            rel_win = os.path.relpath(win_args[0], sdir).replace("\\", "/")
            return [java_exe, "@user_jvm_args.txt", f"@{rel_win}", "nogui"]

        jar_cands = ["fabric-server-launch.jar", "quilt-server-launch.jar", "server.jar"]
        chosen = None
        for jc in jar_cands:
            if os.path.isfile(os.path.join(sdir, jc)):
                chosen = jc
                break
        if not chosen:
            for fn in os.listdir(sdir):
                if fn.lower().endswith(".jar") and "installer" not in fn.lower():
                    chosen = fn
                    break
        if not chosen:
            raise FileNotFoundError("No runnable server .jar found in server folder")

        return [java_exe, f"-Xmx{mem}M", f"-Xms{min(mem, 1024)}M"] + extra_args + ["-jar", chosen, "nogui"]

    def start_hosted_server(self, name):
        if name in self.get_running_hosted_servers():
            return {"ok": False, "error": "Server is already running"}
        sdir = self._server_path(name)
        meta_p = os.path.join(sdir, "server_meta.json")
        if not os.path.isfile(meta_p):
            return {"ok": False, "error": "Server not found"}
        meta = self.api._read_json(meta_p, {})
        with open(os.path.join(sdir, "eula.txt"), "w", encoding="utf-8") as f:
            f.write("eula=true\n")

        java_exe = self._resolve_server_java(meta.get("mc_version", "1.20.1"), meta.get("java_path", ""))
        cmd = self._build_server_launch_cmd(sdir, meta, java_exe)

        with self.api._lock:
            self._srv_logs[name] = deque(maxlen=800)

        def append_log(msg):
            with self.api._lock:
                if name in self._srv_logs:
                    self._srv_logs[name].append(msg)

        if meta.get("auto_playit") and not self.is_playit_running() and self._find_playit_exe():
            try:
                self.start_playit()
            except Exception:
                log_swallowed("Auto-start of playit failed", expected=False)

        def runner():
            try:
                append_log(f"[Server] Starting {name} with {os.path.basename(java_exe)}...")
                proc = subprocess.Popen(
                    cmd,
                    cwd=sdir,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=self.api._create_no_window,
                )
                with self.api._lock:
                    self._srv_procs[name] = proc
                    self._srv_started[name] = time.time()
                try:
                    p = psutil.Process(proc.pid)
                    p.cpu_percent(interval=None)
                    self._srv_ps[proc.pid] = p
                except Exception:
                    log_swallowed("Could not attach process monitor to server", expected=True)
                self.api._notify_rpc()
                threading.Thread(target=self._automation_loop, args=(name, proc), daemon=True).start()
                tail, ready = deque(maxlen=60), False
                if proc.stdout:
                    for line in proc.stdout:
                        line = line.rstrip("\r\n")
                        append_log(line)
                        self._track_line(name, line)
                        tail.append(line)
                        ready = ready or "Done (" in line
                proc.wait()
                with self.api._lock:
                    self._srv_procs.pop(name, None)
                    self._srv_started.pop(name, None)
                    self._srv_players.pop(name, None)
                    restart = name in self._srv_restart
                    self._srv_restart.discard(name)
                self.api._notify_rpc()
                append_log(f"[Server] Process exited with code {proc.returncode}")
                if not ready and not restart:
                    from launcher.shared_servers import start_failure_reason
                    mods_dir = os.path.join(sdir, "mods")
                    has_mods = os.path.isdir(mods_dir) and any(f.endswith(".jar") for f in os.listdir(mods_dir))
                    append_log(f"[Error] Could not start: {start_failure_reason(list(tail), proc.returncode, has_mods)}")
                if restart:
                    self.start_hosted_server(name)
            except Exception as e:
                with self.api._lock:
                    self._srv_procs.pop(name, None)
                    self._srv_started.pop(name, None)
                self.api._notify_rpc()
                append_log(f"[Error] {e}")

        threading.Thread(target=runner, daemon=True).start()
        return {"ok": True}

    def stop_hosted_server(self, name, force=False):
        with self.api._lock:
            proc = self._srv_procs.get(name)
        if not proc or proc.poll() is not None:
            return {"ok": False, "error": "Server is not running"}
        try:
            if force:
                proc.kill()
            elif proc.stdin:
                proc.stdin.write("stop\n")
                proc.stdin.flush()
            else:
                proc.terminate()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def stop_all_hosted_servers(self, timeout=120):
        with self.api._lock:
            self._srv_restart.clear()
            procs = [p for p in self._srv_procs.values() if p.poll() is None]
        for p in procs:
            try:
                p.stdin.write("stop\n")
                p.stdin.flush()
            except Exception:
                log_swallowed("Could not send stop to server", expected=True)
        deadline = time.time() + timeout
        for p in procs:
            try:
                p.wait(max(1, deadline - time.time()))
            except Exception:
                log_swallowed("Server did not stop in time, killing it", expected=False)
                p.kill()
                p.wait(10)

    def _track_line(self, name, line):
        m = JOIN_RE.search(line)
        if m:
            with self.api._lock:
                self._srv_players.setdefault(name, set()).add(m.group(1))
            return
        m = LEFT_RE.search(line)
        if m:
            with self.api._lock:
                self._srv_players.setdefault(name, set()).discard(m.group(1))
            return
        if "Saved the game" in line or "Saved the world" in line:
            self._srv_saved[name] = time.time()

    def _auto_cfg(self, meta):
        raw = meta.get("auto") if isinstance(meta.get("auto"), dict) else {}

        def num(k, default, lo, hi):
            try:
                return max(lo, min(hi, int(raw.get(k, default))))
            except (TypeError, ValueError):
                return default

        at = str(raw.get("restart_at") or "").strip()
        return {
            "backup_hours": num("backup_hours", 0, 0, 168),
            "backup_keep": num("backup_keep", 5, 1, 50),
            "idle_stop_min": num("idle_stop_min", 0, 0, 1440),
            "restart_at": at if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at) else "",
        }

    def _srv_log(self, name, msg):
        with self.api._lock:
            buf = self._srv_logs.get(name)
            if buf is not None:
                buf.append(msg)

    def _stdin(self, proc, cmd):
        try:
            proc.stdin.write(cmd + "\n")
            proc.stdin.flush()
            return True
        except Exception:
            return False

    def _automation_loop(self, name, proc):
        started = last_backup = last_player = time.time()
        while proc.poll() is None:
            time.sleep(AUTOMATION_TICK)
            if proc.poll() is not None:
                return
            auto = self._auto_cfg(self.api._read_json(os.path.join(self._server_path(name), "server_meta.json"), {}))
            now = time.time()
            if self._srv_players.get(name):
                last_player = now
            if auto["idle_stop_min"] and now - last_player >= auto["idle_stop_min"] * 60:
                self._srv_log(name, f"[Launcher] Nobody online for {auto['idle_stop_min']} min, stopping the server.")
                self._stdin(proc, "stop")
                return
            if auto["backup_hours"] and now - last_backup >= auto["backup_hours"] * 3600:
                last_backup = now
                try:
                    self._backup_server(name, auto["backup_keep"])
                    self._srv_log(name, "[Launcher] Automatic backup done.")
                except Exception as e:
                    log_swallowed(f"Automatic backup of {name} failed", expected=False)
                    self._srv_log(name, f"[Launcher] Automatic backup failed: {e}")
            if auto["restart_at"]:
                h, m = map(int, auto["restart_at"].split(":"))
                target = time.mktime(time.localtime(now)[:3] + (h, m, 0, 0, 0, -1))
                if started < target <= now:
                    self._srv_log(name, f"[Launcher] Daily restart ({auto['restart_at']}).")
                    self._stdin(proc, "say Daily restart in 1 minute")
                    time.sleep(60)
                    if proc.poll() is not None:
                        return
                    with self.api._lock:
                        self._srv_restart.add(name)
                    self._stdin(proc, "stop")
                    return

    def _server_backups_dir(self, name):
        return os.path.join(self.api._app_dir, "backups", "servers", self.api._safe_name(name))

    def _world_dirs(self, sdir):
        level = read_server_properties(os.path.join(sdir, "server.properties")).get("level-name") or "world"
        return [d for d in os.listdir(sdir) if os.path.isdir(os.path.join(sdir, d)) and (d == level or d.startswith(level + "_"))]

    def _backup_server(self, name, keep=None):
        sdir = self._server_path(name)
        with self.api._lock:
            proc = self._srv_procs.get(name)
        live = bool(proc and proc.poll() is None)
        if live:
            self._srv_saved.pop(name, None)
            self._stdin(proc, "save-off")
            self._stdin(proc, "save-all flush")
            for _ in range(120):
                if self._srv_saved.get(name):
                    break
                time.sleep(0.5)
        try:
            out_dir = self._server_backups_dir(name)
            os.makedirs(out_dir, exist_ok=True)
            out = os.path.join(out_dir, time.strftime("%Y-%m-%d_%H-%M-%S") + ".zip")
            with zipfile.ZipFile(out + ".part", "w", zipfile.ZIP_DEFLATED) as z:
                for d in self._world_dirs(sdir):
                    for r, _, fs in os.walk(os.path.join(sdir, d)):
                        for f in fs:
                            if f != "session.lock":
                                full = os.path.join(r, f)
                                z.write(full, os.path.relpath(full, sdir))
            os.replace(out + ".part", out)
        finally:
            if live:
                self._stdin(proc, "save-on")
        if keep is None:
            keep = self._auto_cfg(self.api._read_json(os.path.join(sdir, "server_meta.json"), {}))["backup_keep"]
        for old in self.list_hosted_server_backups(name)[keep:]:
            os.remove(os.path.join(out_dir, old["file"]))
        return out

    def list_hosted_server_backups(self, name):
        d = self._server_backups_dir(name)
        if not os.path.isdir(d):
            return []
        items = [{"file": f, "size": os.path.getsize(os.path.join(d, f)), "time": int(os.path.getmtime(os.path.join(d, f)))}
                 for f in os.listdir(d) if f.endswith(".zip")]
        return sorted(items, key=lambda x: x["file"], reverse=True)

    def backup_hosted_server(self, name):
        if not os.path.isfile(os.path.join(self._server_path(name), "server_meta.json")):
            return {"ok": False, "error": "Server not found"}
        tid = self.api._create_task(f"Backup: {name}")

        def worker():
            try:
                self.api._update_task(tid, status="Saving and zipping the world...", progress=30)
                self._backup_server(name)
                self.api._finish_task(tid)
            except Exception as e:
                self.api._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def restore_hosted_server_backup(self, name, filename):
        if name in self.get_running_hosted_servers():
            return {"ok": False, "error": "Stop the server before restoring a backup"}
        src = os.path.join(self._server_backups_dir(name), os.path.basename(str(filename)))
        if not src.endswith(".zip") or not os.path.isfile(src):
            return {"ok": False, "error": "Backup not found"}
        sdir = self._server_path(name)
        tid = self.api._create_task(f"Restore: {name}")

        def worker():
            try:
                self.api._update_task(tid, status="Backing up the current world first...", progress=20)
                if self._world_dirs(sdir):
                    self._backup_server(name, keep=1000)
                self.api._update_task(tid, status="Restoring the world...", progress=60)
                root = os.path.realpath(sdir)
                with zipfile.ZipFile(src) as z:
                    for n in z.namelist():
                        if not os.path.realpath(os.path.join(sdir, n)).startswith(root + os.sep):
                            raise ValueError("Backup contains unsafe paths")
                    for d in self._world_dirs(sdir):
                        shutil.rmtree(os.path.join(sdir, d))
                    z.extractall(sdir)
                self.api._finish_task(tid)
            except Exception as e:
                self.api._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def send_server_command(self, name, cmd):
        c = str(cmd or "").strip()
        if not c:
            return {"ok": False}
        with self.api._lock:
            proc = self._srv_procs.get(name)
            buf = self._srv_logs.get(name)
        if not proc or proc.poll() is not None or not proc.stdin:
            return {"ok": False, "error": "Server is not running"}
        try:
            proc.stdin.write(c + "\n")
            proc.stdin.flush()
            if buf is not None:
                with self.api._lock:
                    buf.append(f"> {c}")
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_running_hosted_servers(self):
        alive = []
        dead = []
        with self.api._lock:
            for name, proc in self._srv_procs.items():
                if proc.poll() is None:
                    alive.append(name)
                else:
                    dead.append(name)
            for name in dead:
                self._srv_procs.pop(name, None)
                self._srv_started.pop(name, None)
        return alive

    def get_running_hosted_servers_info(self):
        snapshot = []
        dead = []
        now = time.time()
        with self.api._lock:
            for name, proc in self._srv_procs.items():
                if proc.poll() is None:
                    started_at = float(self._srv_started.get(name) or now)
                    self._srv_started.setdefault(name, started_at)
                    snapshot.append((name, proc.pid, started_at))
                else:
                    dead.append(name)
            for name in dead:
                self._srv_procs.pop(name, None)
                self._srv_started.pop(name, None)

        active_pids = set()
        cpus = psutil.cpu_count(logical=True) or 1
        out = []
        for name, pid, started_at in snapshot:
            meta = {}
            try:
                meta = self.api._read_json(os.path.join(self._server_path(name), "server_meta.json"), {})
            except Exception:
                meta = {}
            ram_max_mb = int(meta.get("memory_mb") or 4096)
            loader = str(meta.get("loader") or "vanilla")
            mc_version = str(meta.get("mc_version") or "")

            total_rss = 0
            total_cpu = 0.0
            try:
                root_p = self._srv_ps.get(pid)
                if root_p is None:
                    root_p = psutil.Process(pid)
                    root_p.cpu_percent(interval=None)
                    self._srv_ps[pid] = root_p
                procs = [root_p]
                try:
                    procs.extend(root_p.children(recursive=True))
                except Exception:
                    log_swallowed(f"Could not list child processes of {pid}", expected=True)
                for pr in procs:
                    active_pids.add(pr.pid)
                    cached = self._srv_ps.get(pr.pid)
                    if cached is None:
                        cached = pr
                        try:
                            cached.cpu_percent(interval=None)
                        except Exception:
                            log_swallowed("Could not prime CPU counter", expected=True)
                        self._srv_ps[pr.pid] = cached
                    try:
                        total_rss += cached.memory_info().rss
                        total_cpu += float(cached.cpu_percent(interval=None))
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

            ram_used_mb = round(total_rss / (1024 * 1024), 1)
            cpu_pct = round(min(100.0, max(0.0, total_cpu / cpus)), 1)
            out.append({
                "name": name,
                "loader": loader,
                "mc_version": mc_version,
                "ram_used_mb": ram_used_mb,
                "ram_max_mb": ram_max_mb,
                "cpu_percent": cpu_pct,
                "started_at": int(started_at),
                "elapsed_sec": max(0, int(now - started_at)),
            })

        stale_pids = [k for k in list(self._srv_ps.keys()) if k not in active_pids]
        for k in stale_pids:
            self._srv_ps.pop(k, None)
        return out

    def get_hosted_server_logs(self, name):
        with self.api._lock:
            buf = list(self._srv_logs.get(name, []))
        running = name in set(self.get_running_hosted_servers())
        if buf:
            return {"lines": buf, "running": running}
        try:
            sdir = self._server_path(name)
            lf = os.path.join(sdir, "logs", "latest.log")
            if os.path.isfile(lf):
                with open(lf, "r", encoding="utf-8", errors="replace") as f:
                    return {"lines": f.read().splitlines()[-500:], "running": running}
        except Exception:
            log_swallowed(f"Could not read logs of hosted server {name}", expected=False)
        return {"lines": [], "running": running}

    def delete_hosted_server(self, name):
        if name in self.get_running_hosted_servers():
            return {"ok": False, "error": "Stop the server before deleting"}
        sdir = self._server_path(name)
        if os.path.isdir(sdir):
            try:
                shutil.rmtree(sdir)
                return {"ok": True}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "Server not found"}

    def open_hosted_server_folder(self, name):
        sdir = self._server_path(name)
        if os.path.isdir(sdir):
            os.startfile(sdir)
            return {"ok": True}
        return {"ok": False}

    def copy_world_to_server(self, server_name, instance_name, world_name):
        if server_name in self.get_running_hosted_servers():
            return {"ok": False, "error": "Stop the server before replacing its world"}
        sdir = self._server_path(server_name)
        src_w = self.api._safe_subpath(self.api._instance_path(instance_name), os.path.join("saves", world_name))
        if not os.path.isdir(src_w):
            return {"ok": False, "error": "World not found"}
        props = read_server_properties(os.path.join(sdir, "server.properties"))
        level_name = self.api._safe_name(props.get("level-name", "world")) or "world"
        dst_w = os.path.join(sdir, level_name)
        tid = self.api._create_task(f"Copy World -> {server_name}")

        def worker():
            try:
                self.api._update_task(tid, status=f"Copying {world_name}...", progress=30)
                self.api._replace_dir(src_w, dst_w)
                self.api._finish_task(tid)
            except Exception as e:
                self.api._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def _find_playit_exe(self):
        cands = [
            os.path.join(self.api._app_dir, "bin", "playit", "playit.exe"),
            os.path.join(self.api._app_dir, "runtime", "playit", "playit.exe"),
            shutil.which("playit"),
            os.path.join(os.environ.get("ProgramFiles", ""), "playit_gg", "bin", "playit.exe"),
            os.path.join(os.environ.get("ProgramFiles(x86)", ""), "playit_gg", "bin", "playit.exe"),
        ]
        for c in cands:
            if c and os.path.isfile(c):
                return c
        return ""

    def _playit_run(self, args, timeout=20):
        exe = self._find_playit_exe()
        if not exe:
            raise RuntimeError("Playit.gg is not installed")
        res = subprocess.run(
            [exe, "--secret_path", self._playit_secret_path()] + list(args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=self.api._create_no_window,
        )
        return res.returncode, strip_ansi(res.stdout or ""), strip_ansi(res.stderr or "")

    def _playit_secret_path(self):
        if self._playit_secret_cache:
            return self._playit_secret_cache
        default = os.path.join(os.environ.get("LOCALAPPDATA") or self.api._app_dir, "playit_gg", "playit.toml")
        exe = self._find_playit_exe()
        if exe:
            try:
                res = subprocess.run(
                    [exe, "secret-path"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=8,
                    creationflags=self.api._create_no_window,
                )
                lines = [ln.strip() for ln in strip_ansi(res.stdout or "").splitlines() if ln.strip()]
                if res.returncode == 0 and lines and lines[-1].lower().endswith(".toml"):
                    default = os.path.normpath(lines[-1])
            except Exception:
                log_swallowed("playit secret-path failed", expected=True)
        self._playit_secret_cache = default
        return default

    def _playit_claimed(self):
        path = self._playit_secret_path()
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                m = re.search(r'secret_key\s*=\s*"([0-9a-fA-F]{16,})"', f.read())
            return bool(m)
        except OSError:
            return False

    def _external_playit_running(self):
        own = None
        with self.api._lock:
            if self._playit_proc and self._playit_proc.poll() is None:
                own = self._playit_proc.pid
        try:
            for p in psutil.process_iter(["pid", "name"]):
                nm = (p.info.get("name") or "").lower()
                if nm in ("playit.exe", "playit") and p.info.get("pid") != own:
                    return True
        except Exception:
            log_swallowed("Could not scan for playit processes", expected=True)
        return False

    def is_playit_running(self):
        with self.api._lock:
            p = self._playit_proc
        if p and p.poll() is None:
            return True
        return self._external_playit_running()

    def _fetch_tunnels(self, exe_path, force=False):
        now = time.time()
        if not force and self._tunnels_cache is not None and (now - self._tunnels_cache_ts) < 15:
            return self._tunnels_cache
        tunnels = []
        if not exe_path or not self._playit_claimed():
            return tunnels
        try:
            rc, out, _err = self._playit_run(["tunnels", "list"], timeout=12)
            start = out.find("{")
            if rc == 0 and start >= 0:
                raw = json.loads(out[start:])
                for t in raw.get("tunnels", []):
                    alloc = (t.get("alloc") or {}).get("data") or {}
                    origin = (t.get("origin") or {}).get("data") or {}
                    ip_host = alloc.get("assigned_domain") or alloc.get("assigned_srv") or alloc.get("ip_hostname") or ""
                    port_start = alloc.get("port_start")
                    ip_port = f"{alloc.get('ip_hostname') or alloc.get('static_ip4')}:{port_start}" if port_start else ""
                    public = ip_host
                    if ip_host and port_start and not alloc.get("assigned_srv") and t.get("tunnel_type") != "minecraft-java":
                        public = f"{ip_host}:{port_start}"
                    tunnels.append({
                        "id": t.get("id", ""),
                        "name": t.get("name", "tunnel"),
                        "tunnel_type": t.get("tunnel_type", "") or "",
                        "port_type": t.get("port_type", "tcp"),
                        "active": bool(t.get("active", False)),
                        "disabled": bool(t.get("disabled_reason")),
                        "local_port": int(origin.get("local_port") or 25565),
                        "agent_name": origin.get("agent_name", ""),
                        "public_address": public or ip_port,
                        "public_ip_port": ip_port,
                    })
                self._tunnels_cache = tunnels
                self._tunnels_cache_ts = now
                return tunnels
        except Exception:
            log_swallowed("playit tunnels list failed", expected=False)
        return self._tunnels_cache or tunnels

    def _minecraft_tunnel(self, tunnels):
        mc = [t for t in tunnels if t.get("public_address") and not t.get("disabled") and t.get("port_type") in ("tcp", "both")]
        for pick in (
            lambda t: t.get("tunnel_type") == "minecraft-java" and t.get("local_port") == 25565,
            lambda t: t.get("tunnel_type") == "minecraft-java",
            lambda t: t.get("local_port") == 25565,
        ):
            for t in mc:
                if pick(t):
                    return t
        return None

    def get_playit_status(self, force_tunnels=False):
        exe = self._find_playit_exe()
        running = self.is_playit_running()
        claimed = bool(exe) and self._playit_claimed()
        tunnels = self._fetch_tunnels(exe, force=force_tunnels) if claimed else []
        mc = self._minecraft_tunnel(tunnels)
        with self.api._lock:
            logs = list(self._playit_logs)
            claim = self._playit_claim_url
            setup = dict(self._playit_setup)
        if not exe:
            stage = "not_installed"
        elif not claimed:
            stage = "not_linked"
        elif not mc:
            stage = "no_tunnel"
        elif not running:
            stage = "stopped"
        else:
            stage = "ready"
        return {
            "installed": bool(exe),
            "exe_path": exe,
            "claimed": claimed,
            "running": running,
            "tunnels": tunnels,
            "mc_tunnel": mc,
            "address": (mc or {}).get("public_address", ""),
            "local_port": (mc or {}).get("local_port", 25565),
            "stage": stage,
            "setup": setup,
            "claim_url": setup.get("url") or claim,
            "logs": logs,
        }

    def _download_playit_sync(self, tid=None, base_pct=20, span_pct=75):
        out_path = os.path.join(self.api._app_dir, "bin", "playit", "playit.exe")
        dl_url = "https://github.com/playit-cloud/playit-agent/releases/download/v0.16.2/playit-windows-x86_64-signed.exe"
        try:
            rel = requests.get(
                "https://api.github.com/repos/playit-cloud/playit-agent/releases/latest",
                headers={"User-Agent": USER_AGENT},
                timeout=10,
            )
            if rel.status_code == 200:
                for a in rel.json().get("assets", []):
                    if a.get("name") == "playit-windows-x86_64-signed.exe":
                        dl_url = a["browser_download_url"]
                        break
        except Exception:
            log_swallowed("Could not fetch latest playit release", expected=False)
        tmp = out_path + ".part"
        self._download_file(dl_url, tmp, tid, base_pct, span_pct)
        with open(tmp, "rb") as f:
            if f.read(2) != b"MZ":
                os.remove(tmp)
                raise RuntimeError("The downloaded playit file is not a valid program")
        os.replace(tmp, out_path)
        self._playit_secret_cache = ""
        return out_path

    def download_playit(self):
        tid = self.api._create_task("Install Playit.gg")

        def worker():
            try:
                self.api._update_task(tid, status="Fetching latest playit.gg release...", progress=10)
                self._download_playit_sync(tid)
                self.api._finish_task(tid)
            except Exception as e:
                self.api._finish_task(tid, error=str(e))

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def _set_setup(self, **kw):
        with self.api._lock:
            self._playit_setup.update(kw)

    def playit_setup(self):
        with self.api._lock:
            if self._playit_setup.get("active"):
                return {"ok": True, "task_id": self._playit_setup.get("task_id"), "already": True}
            self._playit_setup = {"active": True, "step": "start", "url": "", "error": ""}
        tid = self.api._create_task("Set up playit.gg")
        self._set_setup(task_id=tid)

        def worker():
            try:
                if not self._find_playit_exe():
                    self._set_setup(step="download")
                    self.api._update_task(tid, status="Downloading playit.gg...", progress=5)
                    self._download_playit_sync(tid, 5, 25)

                if not self._playit_claimed():
                    self._set_setup(step="link")
                    self.api._update_task(tid, status="Preparing the link with your playit account...", progress=35)
                    rc, out, err = self._playit_run(["claim", "generate"], timeout=15)
                    code = (out.strip().splitlines() or [""])[-1].strip()
                    if rc != 0 or not re.fullmatch(r"[0-9a-fA-F]{6,64}", code):
                        raise RuntimeError(err.strip() or "playit could not create a link code")
                    rc, out, err = self._playit_run(["claim", "url", code, "--name", "Daniels Launcher"], timeout=15)
                    url = (out.strip().splitlines() or [""])[-1].strip()
                    if rc != 0 or not url.startswith("https://playit.gg/"):
                        raise RuntimeError(err.strip() or "playit could not create the link page")
                    self._set_setup(step="waiting_browser", url=url)
                    self.api._update_task(tid, status="Accept the link in your browser...", progress=45)
                    try:
                        webbrowser.open(url)
                    except Exception:
                        log_swallowed("Could not open the playit link page", expected=False)
                    exe = self._find_playit_exe()
                    proc = subprocess.Popen(
                        [exe, "--secret_path", self._playit_secret_path(), "claim", "exchange", code, "--wait", "900"],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        creationflags=self.api._create_no_window,
                    )
                    with self.api._lock:
                        self._playit_exchange_proc = proc
                    try:
                        out, err = proc.communicate(timeout=960)
                    finally:
                        with self.api._lock:
                            self._playit_exchange_proc = None
                    if self._playit_setup.get("cancelled"):
                        raise RuntimeError("Setup cancelled")
                    secret = ""
                    for ln in reversed(strip_ansi(out or "").splitlines()):
                        m = re.search(r"\b([0-9a-fA-F]{32,})\b", ln)
                        if m:
                            secret = m.group(1)
                            break
                    if proc.returncode != 0 or not secret:
                        raise RuntimeError(strip_ansi(err or "").strip() or "The link was not accepted in time. Try again.")
                    path = self._playit_secret_path()
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(f'secret_key = "{secret}"\n')
                    self._set_setup(url="")

                self._set_setup(step="tunnel")
                self.api._update_task(tid, status="Creating your Minecraft tunnel...", progress=75)
                if not self._minecraft_tunnel(self._fetch_tunnels(self._find_playit_exe(), force=True)):
                    rc, out, err = self._playit_run(["tunnels", "prepare", "tcp", "1", "--type", "minecraft-java", "--name", "minecraft"], timeout=30)
                    if rc != 0:
                        raise RuntimeError((err or out).strip() or "playit could not create the tunnel")

                self._set_setup(step="start")
                self.api._update_task(tid, status="Starting playit...", progress=85)
                if not self.is_playit_running():
                    self.start_playit()
                addr = ""
                for _ in range(30):
                    mc = self._minecraft_tunnel(self._fetch_tunnels(self._find_playit_exe(), force=True))
                    if mc:
                        addr = mc.get("public_address", "")
                        break
                    time.sleep(2)
                if not addr:
                    raise RuntimeError("The tunnel was created but has no address yet. Wait a minute and press Set up again.")
                self._set_setup(step="done", address=addr)
                self.api._update_task(tid, status=f"Ready: {addr}", result_path="")
                self.api._finish_task(tid)
            except Exception as e:
                self._set_setup(step="error", error=str(e))
                self.api._finish_task(tid, error=str(e))
            finally:
                self._set_setup(active=False, cancelled=False)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "task_id": tid}

    def playit_setup_cancel(self):
        self._set_setup(cancelled=True)
        with self.api._lock:
            proc = self._playit_exchange_proc
        if proc and proc.poll() is None:
            proc.kill()
        return {"ok": True}

    def playit_unlink(self):
        if self.is_playit_running():
            self.stop_playit()
        try:
            path = self._playit_secret_path()
            if os.path.isfile(path):
                os.remove(path)
        except OSError as e:
            return {"ok": False, "error": str(e)}
        self._tunnels_cache = None
        self._tunnels_cache_ts = 0.0
        return {"ok": True}

    def start_playit(self):
        exe = self._find_playit_exe()
        if not exe:
            return {"ok": False, "error": "Playit.gg is not installed"}
        if self.is_playit_running():
            return {"ok": True}
        with self.api._lock:
            self._playit_logs.clear()
            self._playit_claim_url = ""

        def runner():
            try:
                proc = subprocess.Popen(
                    [exe, "--secret_path", self._playit_secret_path(), "--stdout", "start"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=self.api._create_no_window,
                )
                with self.api._lock:
                    self._playit_proc = proc
                if proc.stdout:
                    for line in proc.stdout:
                        clean = strip_ansi(line.rstrip("\r\n"))
                        with self.api._lock:
                            self._playit_logs.append(clean)
                            m_claim = re.search(r"(https://playit\.gg/claim/[A-Za-z0-9_-]+)", clean)
                            if m_claim:
                                self._playit_claim_url = m_claim.group(1)
                        if "tunnel running" in clean.lower() or "registered" in clean.lower():
                            self._tunnels_cache_ts = 0.0
                proc.wait()
            except Exception as e:
                with self.api._lock:
                    self._playit_logs.append(f"[Error] {e}")
            finally:
                with self.api._lock:
                    self._playit_proc = None

        threading.Thread(target=runner, daemon=True).start()
        return {"ok": True}

    def stop_playit(self):
        with self.api._lock:
            proc = self._playit_proc
        if proc and proc.poll() is None:
            proc.terminate()
            return {"ok": True}
        return {"ok": False, "error": "Playit.gg is not running"}

    def create_playit_mc_tunnel(self, name="mc"):
        if not self._find_playit_exe():
            return {"ok": False, "error": "Playit.gg is not installed"}
        if not self._playit_claimed():
            return {"ok": False, "error": "Link playit.gg to your account first"}
        safe_t = self.api._safe_name(name) or "mc"
        try:
            rc, out, err = self._playit_run(["tunnels", "prepare", "tcp", "1", "--type", "minecraft-java", "--name", safe_t], timeout=30)
            self._tunnels_cache_ts = 0.0
            if rc != 0:
                return {"ok": False, "error": (err or out or "Failed to create tunnel").strip()}
            return {"ok": True, "status": self.get_playit_status(True)}
        except Exception as e:
            return {"ok": False, "error": str(e)}
