from pathlib import Path
from git import Repo
from typing import Iterable

class RepoReader:
    def __init__(self, source: str, checkout_dir: Path):
        self.source = source
        self.checkout_dir = checkout_dir

    def ensure_local(self, branch: str | None = None) -> Path:
        p = self.checkout_dir
        if p.exists() and (p / ".git").exists():
            repo = Repo(str(p))
            if branch:
                repo.git.checkout(branch)
                repo.remotes.origin.pull()
            else:
                repo.remotes.origin.pull()
            return p
        p.parent.mkdir(parents=True, exist_ok=True)
        Repo.clone_from(self.source, str(p))
        if branch:
            Repo(str(p)).git.checkout(branch)
        return p

    def iter_files(self, root: Path) -> Iterable[Path]:
        for f in root.rglob("*"):
            if f.is_file():
                yield f
