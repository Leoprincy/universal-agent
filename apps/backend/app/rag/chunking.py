"""Structure-aware text chunking for RAG ingestion.

Targets ~300-500 tokens per chunk (chars/4 heuristic, configurable via
settings.rag_chunk_chars) with configurable overlap. Splits on paragraph
and sentence boundaries first so chunks stay coherent; hard-splits only
when a single block exceeds the target size.
"""
from __future__ import annotations

import re
from typing import Optional

from app.core.config import Settings, get_settings

_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


def _hard_split(text: str, size: int) -> list[str]:
    return [text[i:i + size] for i in range(0, len(text), size)]


def chunk_text(text: str,
               settings: Optional[Settings] = None) -> list[str]:
    """Split text into overlapping chunks. Returns [] for empty input."""
    settings = settings or get_settings()
    size = settings.rag_chunk_chars
    overlap = min(settings.rag_chunk_overlap, size // 4)
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]

    # 1) Paragraph blocks.
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    # 2) Sentences inside oversized paragraphs.
    blocks: list[str] = []
    for p in paragraphs:
        if len(p) <= size:
            blocks.append(p)
        else:
            blocks.extend(s.strip() for s in _SENTENCE.split(p) if s.strip())

    chunks: list[str] = []
    cur = ""
    for b in blocks:
        if len(b) > size:
            # Flush current, then hard-split the oversized block.
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.extend(_hard_split(b, size))
            continue
        candidate = f"{cur}\n\n{b}" if cur else b
        if len(candidate) <= size:
            cur = candidate
        else:
            if cur:
                chunks.append(cur)
            cur = b
    if cur:
        chunks.append(cur)

    if not chunks:
        return [text[:size]]

    # Apply overlap: prepend the tail of the previous chunk.
    if overlap <= 0 or len(chunks) == 1:
        return chunks
    merged: list[str] = [chunks[0]]
    for prev, cur in zip(chunks, chunks[1:]):
        tail = prev[-overlap:] if len(prev) > overlap else prev
        merged.append(tail + "\n" + cur)
    return merged
