"""Ollama embedding client (/api/embed).

Fail-closed: any transport or payload problem raises EmbedError — callers
decide whether to degrade (ingestion marks the run failed) or surface an
error (ask returns the "not in the data" fallback).
"""
from __future__ import annotations

import logging
import time
from typing import Optional

import httpx

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class EmbedError(Exception):
    """Embedding backend unavailable or returned unusable output."""


def _endpoint(settings: Settings) -> tuple[str, str]:
    base = (settings.ollama_url or "").rstrip("/")
    model = settings.rag_embed_model
    if not base or not model:
        raise EmbedError("ollama embeddings not configured")
    return f"{base}/api/embed", model


def embed_texts(texts: list[str],
                settings: Optional[Settings] = None,
                ) -> list[list[float]]:
    """Embed a batch of strings. Returns one vector per input, in order.

    Raises EmbedError on any failure — never returns partial garbage.
    """
    if not texts:
        return []
    settings = settings or get_settings()
    url, model = _endpoint(settings)
    timeout = settings.rag_embed_timeout_seconds
    batch = max(1, settings.rag_embed_batch)

    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        chunk = texts[i:i + batch]
        payload = {"model": model, "input": chunk}
        last_exc: Optional[Exception] = None
        for attempt in range(2):  # one retry
            try:
                resp = httpx.post(url, json=payload, timeout=timeout)
                if resp.status_code != 200:
                    raise EmbedError(
                        f"embed HTTP {resp.status_code}")
                data = resp.json()
                vecs = data.get("embeddings")
                if not isinstance(vecs, list) or len(vecs) != len(chunk):
                    raise EmbedError("embed response shape mismatch")
                for v in vecs:
                    if not isinstance(v, list) or not v:
                        raise EmbedError("empty embedding vector")
                    out.append([float(x) for x in v])
                break
            except EmbedError:
                raise
            except Exception as exc:  # noqa: BLE001 — transport/JSON errors
                last_exc = exc
                logger.warning("embed attempt %d failed: %s",
                               attempt + 1, type(exc).__name__)
                time.sleep(0.5 * (attempt + 1))
        else:
            raise EmbedError(
                f"embed failed after retry: {type(last_exc).__name__}")
    return out


def embed_one(text: str,
              settings: Optional[Settings] = None) -> list[float]:
    return embed_texts([text], settings)[0]


def embedding_literal(vec: list[float]) -> str:
    """pgvector text literal for a vector."""
    return "[" + ",".join(repr(float(x)) for x in vec) + "]"


def embedding_dim(vec: list[float]) -> int:
    return len(vec)
