import os
import numpy as np
from openai import OpenAI
from dotenv import load_dotenv

# Lazy client initialization to ensure .env is loaded before creating the client
_client: OpenAI | None = None

def _get_client() -> OpenAI:
    global _client
    if _client is None:
        # Load environment variables from .env if present
        load_dotenv()
        _client = OpenAI()
    return _client

def _get_model() -> str:
    return os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-large")

def embed_texts(texts: list[str]) -> np.ndarray:
    resp = _get_client().embeddings.create(model=_get_model(), input=texts)
    return np.array([d.embedding for d in resp.data], dtype="float32")

def embed_query(text: str) -> np.ndarray:
    resp = _get_client().embeddings.create(model=_get_model(), input=text)
    return np.array(resp.data[0].embedding, dtype="float32")
