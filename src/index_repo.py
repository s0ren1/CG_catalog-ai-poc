# drop-in replacement
import argparse
from pathlib import Path
from dotenv import load_dotenv
from tqdm import tqdm
import yaml
from git import Repo

# Load .env as early as possible before other imports may use env vars
load_dotenv()

from src.utils.ids import workspace_paths
from src.ingest.filters import load_globs, allow
from src.ingest.chunker import chunk_text
from src.index.embeddings import embed_texts
from src.index.vector_store import VectorStore, Doc

p = argparse.ArgumentParser()
p.add_argument("--source", required=True, help="Git URL or local path")
p.add_argument("--branch", default=None, help="Optional branch; empty = repo default")
p.add_argument("--work", default=None, help="Override workspace root (optional)")
p.add_argument("--store", default=None, help="Override store root (optional)")
p.add_argument("--cfg_globs", default="configs/file_globs.yaml")
p.add_argument("--cfg_index", default="configs/indexing.yaml")
args = p.parse_args()

rid, work_dir, store_dir, repo_path = workspace_paths(args.source, args.work, args.store)

cfg_index = yaml.safe_load(Path(args.cfg_index).read_text())
max_file = cfg_index.get("max_file_bytes", 1_000_000)
chunk_chars = cfg_index.get("chunk_chars", 3500)
chunk_overlap = cfg_index.get("chunk_overlap", 400)
include, exclude = load_globs(Path(args.cfg_globs))

# Ensure checkout (idempotent)
if repo_path.exists() and (repo_path / ".git").exists():
    print(f"[index_repo] Using existing checkout: {repo_path}")
    repo = Repo(str(repo_path))
    if args.branch:
        repo.git.checkout(args.branch)
        repo.remotes.origin.pull()
else:
    print(f"[index_repo] Cloning {args.source} → {repo_path}")
    repo_path.parent.mkdir(parents=True, exist_ok=True)
    Repo.clone_from(args.source, str(repo_path))
    if args.branch:
        Repo(str(repo_path)).git.checkout(args.branch)

# Collect files
files = [p for p in repo_path.rglob("*")
         if p.is_file() and allow(p, include, exclude) and p.stat().st_size <= max_file]

# Chunk
docs = []
for path in tqdm(files, desc="Chunking"):
    text = path.read_text(errors="ignore")
    for ix, part in enumerate(chunk_text(text, chunk_chars, chunk_overlap)):
        docs.append(Doc(path=str(path), chunk_id=ix, text=part))

# Embed + save
emb = embed_texts([d.text for d in docs])
VectorStore(store_dir).index(docs, emb)

print(f"[index_repo] Indexed {len(docs)} chunks from {len(files)} files")
print(f"[index_repo] Repo ID: {rid}")
print(f"[index_repo] Store:   {store_dir}")
print(f"[index_repo] Repo:    {repo_path}")