from typing import List

def chunk_text(text: str, max_chars: int, overlap: int) -> List[str]:
    parts = []
    i = 0
    L = len(text)
    step = max_chars - overlap
    while i < L:
        parts.append(text[i:i+max_chars])
        i += step
    return parts
