import gzip
import os
import shutil
import struct

from app_log import swallowed as log_swallowed


TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


class _Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, n):
        end = self.pos + n
        if end > len(self.data):
            raise EOFError("Unexpected end of NBT stream")
        out = self.data[self.pos:end]
        self.pos = end
        return out

    def u8(self):
        return self.read(1)[0]

    def i8(self):
        return struct.unpack(">b", self.read(1))[0]

    def i16(self):
        return struct.unpack(">h", self.read(2))[0]

    def u16(self):
        return struct.unpack(">H", self.read(2))[0]

    def i32(self):
        return struct.unpack(">i", self.read(4))[0]

    def i64(self):
        return struct.unpack(">q", self.read(8))[0]

    def f32(self):
        return struct.unpack(">f", self.read(4))[0]

    def f64(self):
        return struct.unpack(">d", self.read(8))[0]

    def string(self):
        length = self.u16()
        raw = self.read(length).replace(b"\xc0\x80", b"\x00")
        text = raw.decode("utf-8", errors="surrogatepass")
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")

    def payload(self, tag_id):
        if tag_id == TAG_BYTE:
            return (TAG_BYTE, self.i8())
        if tag_id == TAG_SHORT:
            return (TAG_SHORT, self.i16())
        if tag_id == TAG_INT:
            return (TAG_INT, self.i32())
        if tag_id == TAG_LONG:
            return (TAG_LONG, self.i64())
        if tag_id == TAG_FLOAT:
            return (TAG_FLOAT, self.f32())
        if tag_id == TAG_DOUBLE:
            return (TAG_DOUBLE, self.f64())
        if tag_id == TAG_BYTE_ARRAY:
            n = self.i32()
            return (TAG_BYTE_ARRAY, list(struct.unpack(f">{n}b", self.read(n))) if n > 0 else [])
        if tag_id == TAG_STRING:
            return (TAG_STRING, self.string())
        if tag_id == TAG_LIST:
            elem_type = self.u8()
            n = self.i32()
            items = [self.payload(elem_type) for _ in range(max(0, n))]
            return (TAG_LIST, (elem_type, items))
        if tag_id == TAG_COMPOUND:
            obj = {}
            while True:
                tid = self.u8()
                if tid == TAG_END:
                    break
                name = self.string()
                obj[name] = self.payload(tid)
            return (TAG_COMPOUND, obj)
        if tag_id == TAG_INT_ARRAY:
            n = self.i32()
            return (TAG_INT_ARRAY, list(struct.unpack(f">{n}i", self.read(n * 4))) if n > 0 else [])
        if tag_id == TAG_LONG_ARRAY:
            n = self.i32()
            return (TAG_LONG_ARRAY, list(struct.unpack(f">{n}q", self.read(n * 8))) if n > 0 else [])
        raise ValueError(f"Unsupported NBT tag id: {tag_id}")


def _write_string(buf, text):
    raw = str(text or "").encode("utf-16-le", "surrogatepass")
    units = struct.unpack(f"<{len(raw) // 2}H", raw)
    encoded = "".join(map(chr, units)).encode("utf-8", "surrogatepass").replace(b"\x00", b"\xc0\x80")
    buf.extend(struct.pack(">H", len(encoded)))
    buf.extend(encoded)


def _write_payload(buf, typed_val):
    tag_id, val = typed_val
    if tag_id == TAG_BYTE:
        buf.extend(struct.pack(">b", int(val)))
    elif tag_id == TAG_SHORT:
        buf.extend(struct.pack(">h", int(val)))
    elif tag_id == TAG_INT:
        buf.extend(struct.pack(">i", int(val)))
    elif tag_id == TAG_LONG:
        buf.extend(struct.pack(">q", int(val)))
    elif tag_id == TAG_FLOAT:
        buf.extend(struct.pack(">f", float(val)))
    elif tag_id == TAG_DOUBLE:
        buf.extend(struct.pack(">d", float(val)))
    elif tag_id == TAG_BYTE_ARRAY:
        arr = [int(x) for x in val]
        buf.extend(struct.pack(">i", len(arr)))
        if arr:
            buf.extend(struct.pack(f">{len(arr)}b", *arr))
    elif tag_id == TAG_STRING:
        _write_string(buf, val)
    elif tag_id == TAG_LIST:
        elem_type, items = val
        buf.append(elem_type & 0xFF)
        buf.extend(struct.pack(">i", len(items)))
        for item in items:
            _write_payload(buf, item)
    elif tag_id == TAG_COMPOUND:
        for k, tv in val.items():
            buf.append(tv[0] & 0xFF)
            _write_string(buf, k)
            _write_payload(buf, tv)
        buf.append(TAG_END)
    elif tag_id == TAG_INT_ARRAY:
        arr = [int(x) for x in val]
        buf.extend(struct.pack(">i", len(arr)))
        if arr:
            buf.extend(struct.pack(f">{len(arr)}i", *arr))
    elif tag_id == TAG_LONG_ARRAY:
        arr = [int(x) for x in val]
        buf.extend(struct.pack(">i", len(arr)))
        if arr:
            buf.extend(struct.pack(f">{len(arr)}q", *arr))
    else:
        raise ValueError(f"Unsupported NBT tag id: {tag_id}")


def _unwrap_icon(raw_icon):
    if not raw_icon:
        return ""
    s = str(raw_icon).strip()
    if s.startswith("data:"):
        return s
    return f"data:image/png;base64,{s}"


def _strip_icon_prefix(icon_val):
    s = str(icon_val or "").strip()
    if s.startswith("data:") and "," in s:
        return s.split(",", 1)[1]
    return s


def _load_root(path):
    with open(path, "rb") as f:
        raw_bytes = f.read()
    if not raw_bytes:
        return {}
    if raw_bytes[:2] == b"\x1f\x8b":
        raw_bytes = gzip.decompress(raw_bytes)
    r = _Reader(raw_bytes)
    if r.u8() != TAG_COMPOUND:
        raise ValueError("servers.dat root is not a compound")
    r.string()
    return r.payload(TAG_COMPOUND)[1]


def read_servers_dat(path):
    if not path or not os.path.isfile(path):
        return []
    try:
        root_compound = _load_root(path)
        servers_tv = root_compound.get("servers")
        if not servers_tv or servers_tv[0] != TAG_LIST:
            return []
        _, (_, items) = servers_tv
        out = []
        for tv in items:
            if tv[0] != TAG_COMPOUND:
                continue
            fields = tv[1]
            name_val = fields.get("name", (TAG_STRING, ""))[1]
            ip_val = fields.get("ip", (TAG_STRING, ""))[1]
            icon_val = fields.get("icon", (TAG_STRING, ""))[1]
            out.append({
                "name": str(name_val or ip_val or "Minecraft Server"),
                "ip": str(ip_val or ""),
                "icon": _unwrap_icon(icon_val),
                "raw": fields,
            })
        return out
    except Exception:
        log_swallowed(f"Could not read servers.dat {path}", expected=False)
        return []


def write_servers_dat(path, entries):
    compounds = []
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("raw"), dict):
            fields = dict(entry["raw"])
            if "name" in entry:
                fields["name"] = (TAG_STRING, str(entry.get("name") or ""))
            if "ip" in entry:
                fields["ip"] = (TAG_STRING, str(entry.get("ip") or ""))
            if entry.get("icon"):
                fields["icon"] = (TAG_STRING, _strip_icon_prefix(entry["icon"]))
            compounds.append((TAG_COMPOUND, fields))
        else:
            fields = {
                "name": (TAG_STRING, str(entry.get("name") or entry.get("ip") or "Minecraft Server")),
                "ip": (TAG_STRING, str(entry.get("ip") or "")),
            }
            icon_raw = _strip_icon_prefix(entry.get("icon", ""))
            if icon_raw:
                fields["icon"] = (TAG_STRING, icon_raw)
            compounds.append((TAG_COMPOUND, fields))

    root = (
        TAG_COMPOUND,
        {
            "servers": (TAG_LIST, (TAG_COMPOUND, compounds)),
        },
    )
    buf = bytearray()
    buf.append(TAG_COMPOUND)
    _write_string(buf, "")
    _write_payload(buf, root)

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    if os.path.isfile(path):
        try:
            _load_root(path)
        except Exception:
            shutil.copy2(path, path + ".unreadable.bak")
    tmp_path = path + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(bytes(buf))
    os.replace(tmp_path, path)
