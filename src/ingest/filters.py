import yaml
from pathlib import Path
from fnmatch import fnmatch

def load_globs(cfg_path: Path):
    data = yaml.safe_load(cfg_path.read_text())
    return data.get("include", []), data.get("exclude", [])

def allow(path: Path, include, exclude) -> bool:
    s = str(path).replace("\\", "/")
    if any(fnmatch(s, pat) for pat in exclude):
        return False
    if any(fnmatch(s, pat) for pat in include):
        return True
    return False
