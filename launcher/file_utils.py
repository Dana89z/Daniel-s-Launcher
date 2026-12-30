import hashlib
import os
import shutil
import time
import zipfile

import requests

from app_log import swallowed as log_swallowed
from updater import USER_AGENT

from .constants import JUNK_NAMES
from .core import TaskCancelled


class HashMismatchError(ValueError):
    pass


HASH_ALGOS = ("sha512", "sha1")


def clean_expected_hashes(hashes):
    out = {}
    for algo in HASH_ALGOS:
        val = str((hashes or {}).get(algo) or "").strip().lower()
        if val:
            out[algo] = val
    return out


class FileUtilsMixin:
    def _file_hashes(self, path, algos=HASH_ALGOS):
        hs = {a: hashlib.new(a) for a in algos}
        with open(self._win_long_path(path), "rb") as f:
            for chunk in iter(lambda: f.read(1048576), b""):
                for h in hs.values():
                    h.update(chunk)
        return {a: h.hexdigest() for a, h in hs.items()}

    def _file_matches_hashes(self, path, hashes):
        expected = clean_expected_hashes(hashes)
        if not expected:
            return True
        try:
            got = self._file_hashes(path, tuple(expected))
        except OSError:
            return False
        return all(got[a] == v for a, v in expected.items())

    def _dir_size(self, path):
        total = 0
        if not os.path.exists(path):
            return 0
        stack = [path]
        while stack:
            cur = stack.pop()
            try:
                with os.scandir(cur) as it:
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                total += entry.stat(follow_symlinks=False).st_size
                        except Exception:
                            log_swallowed(f"dir_size: cannot stat {entry.path}", expected=True)
            except Exception:
                log_swallowed(f"dir_size: cannot scan {cur}", expected=True)
        return total

    def _sanitize_win_rel_parts(self, parts):
        clean_parts = []
        bad = '<>:"|?*'
        for p in parts:
            seg = "".join("_" if (c in bad or ord(c) < 32) else c for c in str(p)).strip(". ")
            if seg and seg not in (".", ".."):
                clean_parts.append(seg)
        return clean_parts

    def _win_long_path(self, p):
        ap = os.path.abspath(p)
        if os.name == "nt" and len(ap) >= 240 and not ap.startswith("\\\\?\\"):
            if ap.startswith("\\\\"):
                return "\\\\?\\UNC\\" + ap[2:]
            return "\\\\?\\" + ap
        return ap

    def _safe_extract_zip_tree(self, zf, dest_dir, member_prefixes=None, strip_prefix=""):
        os.makedirs(dest_dir, exist_ok=True)
        extracted = 0
        for zi in zf.infolist():
            if zi.is_dir() or str(zi.filename).endswith(("/", "\\")):
                continue
            parts = self._normalize_zip_member(zi.filename)
            if not parts:
                continue
            rel = "/".join(parts)
            if strip_prefix and rel.startswith(strip_prefix):
                rel = rel[len(strip_prefix):]
            if member_prefixes is not None:
                matched_pref = next((mp for mp in member_prefixes if rel.startswith(mp)), None)
                if not matched_pref:
                    continue
                rel = rel[len(matched_pref):]
            if not rel:
                continue
            clean_parts = self._sanitize_win_rel_parts(rel.split("/"))
            if not clean_parts:
                continue
            try:
                out_path = self._safe_subpath(dest_dir, os.path.join(*clean_parts))
                long_out = self._win_long_path(out_path)
                os.makedirs(os.path.dirname(long_out), exist_ok=True)
                with zf.open(zi, "r") as src_f, open(long_out, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
                extracted += 1
            except Exception:
                log_swallowed(f"Failed to extract zip member {zi.filename} into {dest_dir}", expected=False)
                continue
        return extracted

    def _download_url_with_retries(self, url, out_path, headers=None, tid=None, progress_cb=None, retries=3, expected_hashes=None):
        expected = clean_expected_hashes(expected_hashes)
        hdrs = dict(headers or {})
        hdrs.setdefault("User-Agent", USER_AGENT)
        part_path = out_path + ".part"
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        last_err = None
        for attempt in range(retries):
            try:
                dl = requests.get(url, headers=hdrs, stream=True, timeout=45, allow_redirects=True)
                if dl.status_code != 200:
                    raise ValueError(f"HTTP {dl.status_code}")
                total_sz = int(dl.headers.get("content-length") or 0)
                done_sz = 0
                t0 = time.time()
                hashers = {a: hashlib.new(a) for a in expected}
                with open(self._win_long_path(part_path), "wb") as f:
                    for chunk in dl.iter_content(chunk_size=32768):
                        if chunk:
                            f.write(chunk)
                            for h in hashers.values():
                                h.update(chunk)
                            done_sz += len(chunk)
                            if progress_cb:
                                progress_cb(done_sz, total_sz, max(0.1, time.time() - t0))
                for algo, want in expected.items():
                    if hashers[algo].hexdigest() != want:
                        raise HashMismatchError(f"{os.path.basename(out_path)} failed the {algo} check (corrupted or altered download)")
                os.replace(self._win_long_path(part_path), self._win_long_path(out_path))
                return True
            except Exception as e:
                last_err = e
                if os.path.exists(part_path):
                    try:
                        os.remove(part_path)
                    except Exception:
                        pass
                if isinstance(e, TaskCancelled):
                    raise
                if attempt < retries - 1:
                    time.sleep(0.6 * (attempt + 1))
        if last_err:
            raise last_err
        return False

    def _is_junk_entry(self, name):
        if not name:
            return True
        low = str(name).lower()
        return low in JUNK_NAMES or low.startswith("._")

    def _normalize_zip_member(self, member_name):
        raw = str(member_name or "").replace("\\", "/").strip("/")
        if not raw:
            return None
        parts = [p for p in raw.split("/") if p]
        if not parts:
            return None
        for p in parts:
            if p in (".", "..") or ":" in p or self._is_junk_entry(p):
                return None
        return parts

    def _safe_extract_zip(self, zip_path, dest_dir):
        os.makedirs(dest_dir, exist_ok=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            self._safe_extract_zip_tree(zf, dest_dir)
