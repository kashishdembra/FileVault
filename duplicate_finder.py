import os
import hashlib
from pathlib import Path
from collections import defaultdict


def find_duplicates(folder: str) -> dict:
    """
    Scan all files in folder (recursively) and group duplicates by MD5 hash.
    Returns { hash: [Path, Path, ...] } only for groups with 2+ files.
    """
    folder = Path(folder)
    hash_map = defaultdict(list)

    for root, _, files in os.walk(folder):
        for fname in files:
            fpath = Path(root) / fname
            try:
                h = _md5(fpath)
                hash_map[h].append(fpath)
            except Exception:
                pass

    # keep only groups with duplicates
    return {h: paths for h, paths in hash_map.items() if len(paths) > 1}


def _md5(path: Path, chunk=8192) -> str:
    md5 = hashlib.md5()
    with open(path, "rb") as f:
        while chunk_data := f.read(chunk):
            md5.update(chunk_data)
    return md5.hexdigest()
