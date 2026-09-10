"""Pure text helpers shared by the domain (slugs, chunking, tokens)."""
from __future__ import annotations

import re

_WORD_RE = re.compile(r"[a-záéíóúñü0-9]+", re.IGNORECASE)


def slugify(text: str) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def tokenize(text: str) -> list[str]:
    return [m.group(0).lower() for m in _WORD_RE.finditer(text or "")]


def chunk_text(text: str, chunk_size: int = 700, overlap: int = 120) -> list[str]:
    """Split text into overlapping word windows for embedding/RAG."""
    words = (text or "").split()
    if not words:
        return []
    if len(text) <= chunk_size:
        return [text.strip()]

    chunks: list[str] = []
    step = max(1, chunk_size - overlap)
    cursor = 0
    current: list[str] = []
    length = 0
    for word in words:
        current.append(word)
        length += len(word) + 1
        if length >= chunk_size:
            chunks.append(" ".join(current))
            # keep a small tail for overlap
            keep = max(0, len(current) - max(1, overlap // 6))
            current = current[keep:]
            length = sum(len(w) + 1 for w in current)
        cursor += 1
    if current:
        chunks.append(" ".join(current))
    return [c.strip() for c in chunks if c.strip()]
