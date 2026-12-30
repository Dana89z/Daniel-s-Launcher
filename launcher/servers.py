import glob
import gzip
import os
import re
import time
import uuid

from app_log import swallowed as log_swallowed
from nbt_servers import read_servers_dat
from nbt_servers import write_servers_dat

from .constants import minecraft_folder


class ServersMixin:
    def _normalize_server_addr(self, addr):
        s = str(addr or "").strip()
        if s.endswith(":25565"):
            s = s[:-6]
        return s

    def _record_recent_server(self, instance_name, address, server_name="", icon=""):
        norm = self._normalize_server_addr(address)
        if not norm or not instance_name:
            return
        with self._lock:
            recent = self._read_json(self._recent_servers_path, [])
            if not isinstance(recent, list):
                recent = []
            key = (instance_name.lower(), norm.lower())
            existing = next((r for r in recent if (str(r.get("instance", "")).lower(), self._normalize_server_addr(r.get("address", "")).lower()) == key), None)
            now_ts = int(time.time())
            if existing:
                existing["last_visited"] = now_ts
                existing["instance"] = instance_name
                existing["address"] = norm
                if server_name:
                    existing["name"] = server_name
                if icon:
                    existing["icon"] = icon
            else:
                recent.append({
                    "instance": instance_name,
                    "address": norm,
                    "name": server_name or norm,
                    "icon": icon or "",
                    "last_visited": now_ts,
                })
            recent.sort(key=lambda x: int(x.get("last_visited", 0)), reverse=True)
            self._write_json(self._recent_servers_path, recent[:40])

    def _lookup_server_meta(self, inst_dir, address):
        norm = self._normalize_server_addr(address).lower()
        for s in read_servers_dat(os.path.join(inst_dir, "servers.dat")):
            if self._normalize_server_addr(s.get("ip", "")).lower() == norm:
                return s.get("name", ""), s.get("icon", "")
        return "", ""

    def list_servers(self):
        return self._read_json(self._servers_path, [])

    def add_server(self, name, address, version="1.20.1"):
        servers = self.list_servers()
        servers.append({
            "id": uuid.uuid4().hex[:8],
            "name": str(name).strip() or "Minecraft Server",
            "address": str(address).strip(),
            "version": str(version).strip() or "1.20.1",
        })
        self._write_json(self._servers_path, servers)
        return servers

    def delete_server(self, server_id):
        servers = [s for s in self.list_servers() if s.get("id") != server_id]
        self._write_json(self._servers_path, servers)
        return servers

    def list_all_instance_servers(self):
        os.makedirs(self._instances_dir, exist_ok=True)
        running_set = set(self.get_running_instances())
        groups = []
        for name in sorted(os.listdir(self._instances_dir), key=lambda s: s.lower()):
            inst_dir = os.path.join(self._instances_dir, name)
            if not os.path.isdir(inst_dir):
                continue
            cfg = self._read_json(os.path.join(inst_dir, "config.json"), {})
            mc_ver, loader = self._infer_loader_and_mc(cfg.get("version_id", ""), cfg)
            sdat_path = os.path.join(inst_dir, "servers.dat")
            raw_srvs = read_servers_dat(sdat_path)
            servers = []
            for idx, srv in enumerate(raw_srvs):
                servers.append({
                    "index": idx,
                    "name": srv["name"],
                    "ip": srv["ip"],
                    "icon": srv["icon"],
                })
            groups.append({
                "instance": name,
                "mc_version": mc_ver,
                "loader": loader,
                "icon": self._read_icon_b64(inst_dir),
                "icon_seed": cfg.get("icon_seed", sum(ord(c) for c in name) % 8),
                "running": name in running_set,
                "servers": servers,
            })
        vanilla_dat = os.path.join(minecraft_folder, "servers.dat")
        vanilla_srvs = read_servers_dat(vanilla_dat)
        return {
            "instances": groups,
            "has_vanilla_servers": len(vanilla_srvs) > 0,
            "vanilla_servers_count": len(vanilla_srvs),
        }

    def add_instance_server(self, target_instance, name, address):
        addr = str(address or "").strip()
        if not addr:
            return {"ok": False, "error": "Server IP is required"}
        sname = str(name or "").strip() or addr
        os.makedirs(self._instances_dir, exist_ok=True)
        if target_instance == "__ALL__":
            targets = [
                n for n in sorted(os.listdir(self._instances_dir), key=lambda s: s.lower())
                if os.path.isdir(os.path.join(self._instances_dir, n))
            ]
        else:
            targets = [target_instance]
        if not targets:
            return {"ok": False, "error": "No instances found"}
        added = 0
        for inst_name in targets:
            inst_dir = self._instance_path(inst_name)
            if not os.path.isdir(inst_dir):
                continue
            sdat_path = os.path.join(inst_dir, "servers.dat")
            existing = read_servers_dat(sdat_path)
            matched = False
            for item in existing:
                if self._normalize_server_addr(item.get("ip", "")).lower() == self._normalize_server_addr(addr).lower():
                    item["name"] = sname
                    item["ip"] = addr
                    matched = True
                    break
            if not matched:
                existing.append({"name": sname, "ip": addr, "icon": ""})
            write_servers_dat(sdat_path, existing)
            added += 1
        return {"ok": True, "added_count": added}

    def delete_instance_server(self, instance_name, address, index=None):
        inst_dir = self._instance_path(instance_name)
        if not os.path.isdir(inst_dir):
            return {"ok": False, "error": "Instance not found"}
        sdat_path = os.path.join(inst_dir, "servers.dat")
        existing = read_servers_dat(sdat_path)
        target_norm = self._normalize_server_addr(address).lower()
        new_list = []
        removed = False
        for i, item in enumerate(existing):
            if not removed and index is not None and i == int(index) and self._normalize_server_addr(item.get("ip", "")).lower() == target_norm:
                removed = True
                continue
            if not removed and index is None and self._normalize_server_addr(item.get("ip", "")).lower() == target_norm:
                removed = True
                continue
            new_list.append(item)
        write_servers_dat(sdat_path, new_list)
        return {"ok": True}

    def copy_server_to_instance(self, from_instance, to_instance, address, name=""):
        src_dir = self._instance_path(from_instance)
        src_srvs = read_servers_dat(os.path.join(src_dir, "servers.dat"))
        addr_norm = self._normalize_server_addr(address).lower()
        src_entry = next((s for s in src_srvs if self._normalize_server_addr(s.get("ip", "")).lower() == addr_norm), None)
        if not src_entry:
            src_entry = {"name": name or address, "ip": address, "icon": ""}
        if to_instance == "__ALL__":
            targets = [
                n for n in sorted(os.listdir(self._instances_dir), key=lambda s: s.lower())
                if os.path.isdir(os.path.join(self._instances_dir, n)) and n != from_instance
            ]
        else:
            targets = [to_instance]
        copied = 0
        for tname in targets:
            tdir = self._instance_path(tname)
            if not os.path.isdir(tdir):
                continue
            sdat_path = os.path.join(tdir, "servers.dat")
            cur = read_servers_dat(sdat_path)
            matched = False
            for item in cur:
                if self._normalize_server_addr(item.get("ip", "")).lower() == addr_norm:
                    item["name"] = src_entry["name"]
                    if src_entry.get("icon"):
                        item["icon"] = src_entry["icon"]
                    matched = True
                    break
            if not matched:
                cur.append(dict(src_entry))
            write_servers_dat(sdat_path, cur)
            copied += 1
        return {"ok": True, "copied_count": copied}

    def import_vanilla_servers(self, target_instance="__ALL__"):
        vanilla_srvs = read_servers_dat(os.path.join(minecraft_folder, "servers.dat"))
        if not vanilla_srvs:
            return {"ok": False, "error": "No servers in .minecraft/servers.dat"}
        if target_instance == "__ALL__":
            targets = [
                n for n in sorted(os.listdir(self._instances_dir), key=lambda s: s.lower())
                if os.path.isdir(os.path.join(self._instances_dir, n))
            ]
        else:
            targets = [target_instance]
        imported = 0
        for inst_name in targets:
            inst_dir = self._instance_path(inst_name)
            if not os.path.isdir(inst_dir):
                continue
            sdat_path = os.path.join(inst_dir, "servers.dat")
            cur = read_servers_dat(sdat_path)
            existing_ips = {self._normalize_server_addr(x.get("ip", "")).lower() for x in cur}
            changed = False
            for vs in vanilla_srvs:
                vn = self._normalize_server_addr(vs.get("ip", "")).lower()
                if vn and vn not in existing_ips:
                    cur.append(dict(vs))
                    existing_ips.add(vn)
                    changed = True
                    imported += 1
            if changed:
                write_servers_dat(sdat_path, cur)
        return {"ok": True, "imported": imported}

    def get_recent_servers(self):
        os.makedirs(self._instances_dir, exist_ok=True)
        running_set = set(self.get_running_instances())
        inst_meta = {}
        saved_lookup = {}
        merged = {}

        def upsert(inst_name, addr, srv_name, icon, ts, visited):
            if inst_name not in inst_meta:
                return
            norm = self._normalize_server_addr(addr)
            if not norm:
                return
            key = (inst_name.lower(), norm.lower())
            s_info = saved_lookup.get(key)
            final_name = srv_name or (s_info["name"] if s_info else norm)
            final_icon = icon or (s_info["icon"] if s_info else "")
            meta = inst_meta[inst_name]
            cur = merged.get(key)
            if cur:
                if visited and not cur["visited"]:
                    cur["visited"] = True
                    cur["last_visited"] = ts
                elif bool(visited) == cur["visited"] and ts > cur["last_visited"]:
                    cur["last_visited"] = ts
                if final_name and cur["name"] == cur["address"]:
                    cur["name"] = final_name
                if final_icon and not cur["icon"]:
                    cur["icon"] = final_icon
            else:
                merged[key] = {
                    "instance": inst_name,
                    "mc_version": meta["mc_version"],
                    "loader": meta["loader"],
                    "inst_icon": meta["icon"],
                    "inst_seed": meta["icon_seed"],
                    "running": meta["running"],
                    "name": final_name or norm,
                    "address": norm,
                    "icon": final_icon or "",
                    "last_visited": int(ts or 0),
                    "visited": bool(visited),
                }

        for name in sorted(os.listdir(self._instances_dir), key=lambda s: s.lower()):
            inst_dir = os.path.join(self._instances_dir, name)
            if not os.path.isdir(inst_dir):
                continue
            cfg = self._read_json(os.path.join(inst_dir, "config.json"), {})
            mc_ver, loader = self._infer_loader_and_mc(cfg.get("version_id", ""), cfg)
            inst_meta[name] = {
                "mc_version": mc_ver,
                "loader": loader,
                "icon": self._read_icon_b64(inst_dir),
                "icon_seed": cfg.get("icon_seed", sum(ord(c) for c in name) % 8),
                "running": name in running_set,
                "dir": inst_dir,
            }
            sdat_path = os.path.join(inst_dir, "servers.dat")
            if os.path.isfile(sdat_path):
                try:
                    sdat_mtime = int(os.path.getmtime(sdat_path))
                except Exception:
                    sdat_mtime = 0
                for s in read_servers_dat(sdat_path):
                    addr = self._normalize_server_addr(s.get("ip", ""))
                    if addr:
                        saved_lookup[(name.lower(), addr.lower())] = {"name": s["name"], "icon": s["icon"]}
                        upsert(name, addr, s["name"], s["icon"], sdat_mtime, False)

        recent_json = self._read_json(self._recent_servers_path, [])
        if isinstance(recent_json, list):
            for entry in recent_json:
                upsert(
                    entry.get("instance", ""),
                    entry.get("address", ""),
                    entry.get("name", ""),
                    entry.get("icon", ""),
                    entry.get("last_visited", 0),
                    True,
                )

        for name, meta in inst_meta.items():
            log_dir = os.path.join(meta["dir"], "logs")
            if not os.path.isdir(log_dir):
                continue
            log_files = glob.glob(os.path.join(log_dir, "*.log")) + glob.glob(os.path.join(log_dir, "*.log.gz"))
            log_files.sort(key=os.path.getmtime, reverse=True)
            for lf in log_files[:8]:
                try:
                    lmtime = int(os.path.getmtime(lf))
                    if lf.endswith(".gz"):
                        with gzip.open(lf, "rt", encoding="utf-8", errors="replace") as f:
                            txt = f.read()
                    else:
                        with open(lf, "r", encoding="utf-8", errors="replace") as f:
                            txt = f.read()
                    for host, port in re.findall(r"Connecting to ([^,\s/]+)(?:/[^\s,]+)?,\s*(\d+)", txt):
                        addr = host if port == "25565" else f"{host}:{port}"
                        upsert(name, addr, "", "", lmtime, True)
                except Exception:
                    log_swallowed(f"Could not parse log {lf} for recent servers", expected=True)

        items = list(merged.values())
        items.sort(key=lambda x: (1 if x["visited"] else 0, x["last_visited"]), reverse=True)
        return items[:8]
