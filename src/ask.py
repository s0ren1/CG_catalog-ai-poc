import argparse, os
from dotenv import load_dotenv
from openai import OpenAI
from pathlib import Path
import yaml

# Load .env as early as possible
load_dotenv()

from src.utils.ids import workspace_paths
from src.index.embeddings import embed_query
from src.index.vector_store import VectorStore

pa = argparse.ArgumentParser()
pa.add_argument("--q", required=True)
pa.add_argument("--store", default=None, help="Vector store path")
pa.add_argument("--source", default=None, help="Git URL or local path; derives store automatically")
pa.add_argument("--cfg_index", default="configs/indexing.yaml")
args = pa.parse_args()

if not args.store and not args.source:
    raise SystemExit("Provide --store or --source")

if args.source and not args.store:
    _, _, store_dir, _ = workspace_paths(args.source, None, None)
    store_path = store_dir
else:
    store_path = Path(args.store)

cfg_index = yaml.safe_load(Path(args.cfg_index).read_text())
k = int(cfg_index.get("k", 8))

vs = VectorStore(Path(args.store)).load()
q_vec = embed_query(args.q)
ctx = vs.top_k(q_vec, k=k)

context_text = "\n\n---\n\n".join(f"[{c.path}#{c.chunk_id}]\n{c.text}" for c in ctx)

prompt = f"""You analyze an API repo (e.g., Swagger Petstore). Use only the provided context.
If the answer is missing, say so.

Context:
{context_text}

Question: {args.q}
Answer:"""

client = OpenAI()
model = os.getenv("OPENAI_CHAT_MODEL", "gpt-5")
resp = client.responses.create(model=model, input=prompt)
print(resp.output_text)
