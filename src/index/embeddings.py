import os
import numpy as np
from openai import OpenAI

MODEL = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-large")
_client = OpenAI()

def embed_texts(texts: list[str]) -> np.ndarray:
    resp = _client.embeddings.create(model=MODEL, input=texts)
    return np.array([d.embedding for d in resp.data], dtype="float32")

def embed_query(text: str) -> np.ndarray:
    resp = _client.embeddings.create(model=MODEL, input=text)
    return np.array(resp.data[0].embedding, dtype="float32")
