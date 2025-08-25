import json
from dataclasses import dataclass
from pathlib import Path
import numpy as np

@dataclass
class Doc:
    path: str
    chunk_id: int
    text: str

class VectorStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._emb = None
        self._docs: list[Doc] = []

    def load(self):
        e = self.root / "embeddings.npy"
        d = self.root / "docs.jsonl"
        if e.exists() and d.exists():
            self._emb = np.load(e)
            with d.open() as fh:
                self._docs = [Doc(**json.loads(line)) for line in fh]
        return self

    def save(self):
        import numpy as np
        np.save(self.root / "embeddings.npy", self._emb)
        with (self.root / "docs.jsonl").open("w") as fh:
            for doc in self._docs:
                fh.write(json.dumps(doc.__dict__) + "\n")

    def index(self, docs: list[Doc], emb: np.ndarray):
        self._docs = docs
        self._emb = emb
        self.save()

    def top_k(self, q_vec: np.ndarray, k: int = 8):
        A = self._emb
        denom = (np.linalg.norm(A, axis=1) * np.linalg.norm(q_vec) + 1e-12)
        sims = (A @ q_vec) / denom
        idx = sims.argsort()[-k:][::-1]
        return [self._docs[i] for i in idx]
