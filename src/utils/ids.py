# src/utils/ids.py
import hashlib
from pathlib import Path

def short_id(source: str) -> str:
    return hashlib.sha1(source.encode("utf-8")).hexdigest()[:8]

def workspace_paths(source: str, work: str | None = None, store: str | None = None):
    rid = short_id(source)
    work_dir = Path(work) if work else Path("data/cache") / rid
    store_dir = Path(store) if store else Path("data/stores") / rid
    return rid, work_dir, store_dir, work_dir / "repo"