import shutil
import json
import os
from pathlib import Path
from datetime import datetime

BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
TRASH_DIR  = os.path.join(BASE_DIR, ".trash")
TRASH_META = os.path.join(TRASH_DIR, "meta.json")

def _load_meta():
    try:
        with open(TRASH_META, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def _save_meta(meta):
    os.makedirs(TRASH_DIR, exist_ok=True)
    with open(TRASH_META, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

def send_to_trash(src_path: str) -> bool:
    src = Path(src_path)
    if not src.exists():
        return False
    os.makedirs(TRASH_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    trash_name = f"{stamp}_{src.name}"
    dest = Path(TRASH_DIR) / trash_name
    shutil.move(str(src), str(dest))
    meta = _load_meta()
    meta.append({
        "trash_name": trash_name,
        "original":   str(src),
        "deleted_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    })
    _save_meta(meta)
    return True

def list_trash() -> list:
    return _load_meta()

def restore_file(trash_name: str) -> bool:
    meta = _load_meta()
    record = next((r for r in meta if r["trash_name"] == trash_name), None)
    if not record:
        return False
    src  = Path(TRASH_DIR) / trash_name
    dest = Path(record["original"])
    if not src.exists():
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    meta = [r for r in meta if r["trash_name"] != trash_name]
    _save_meta(meta)
    return True

def delete_permanently(trash_name: str) -> bool:
    src = Path(TRASH_DIR) / trash_name
    try:
        src.unlink(missing_ok=True)
    except Exception:
        pass
    meta = [r for r in _load_meta() if r["trash_name"] != trash_name]
    _save_meta(meta)
    return True

def empty_trash():
    meta = _load_meta()
    for r in meta:
        p = Path(TRASH_DIR) / r["trash_name"]
        try:
            p.unlink(missing_ok=True)
        except Exception:
            pass
    _save_meta([])
