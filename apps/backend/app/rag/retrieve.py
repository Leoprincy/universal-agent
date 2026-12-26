"""Hybrid retrieval: pgvector cosine + Postgres FTS, RRF fusion.

Every query is hard-filtered by project_id — cross-project retrieval is
impossible by construction. Optional filters: source_type, date range,
group tag. De-duplicates and caps chunks per document for diversity.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.rag.embeddings import EmbedError, embed_one
from app.rag.store import tsquery, vector_capable

logger = logging.getLogger(__name__)

RRF_K = 60
MAX_CHUNKS_PER_DOC = 2
CANDIDATE_MULTIPLIER = 4


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    project_id: str
    source_type: str
    source_id: str
    source_url: Optional[str]
    title: str
    text: str
    score: float
    vector_score: Optional[float]
    fts_score: Optional[float]
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: Optional[datetime] = None


def _base_where(project_id: str, source_types: Optional[list[str]],
                date_from: Optional[datetime],
                date_to: Optional[datetime],
                tag: Optional[str]) -> tuple[str, dict]:
    clauses = ["project_id = :pid", "deleted_at IS NULL"]
    params: dict[str, Any] = {"pid": project_id}
    if source_types:
        clauses.append("source_type = ANY(:sts)")
        params["sts"] = list(source_types)
    if date_from:
        clauses.append("created_at >= :df")
        params["df"] = date_from
    if date_to:
        clauses.append("created_at <= :dt")
        params["dt"] = date_to
    if tag:
        clauses.append(
            "(metadata_json->>'group' = :tag OR "
            "metadata_json->'tags' @> CAST(:tagj AS jsonb))")
        params["tag"] = tag
        params["tagj"] = f'["{tag}"]'
    return " AND ".join(clauses), params


def _vector_search(session: Session, project_id: str, query_vec: str,
                   where: str, params: dict, limit: int,
                   min_score: float) -> list[tuple[str, float]]:
    sql = (
        "SELECT id, 1 - (embedding <=> CAST(:qv AS vector)) AS score "
        "FROM rag_chunks WHERE " + where +
        " AND embedding IS NOT NULL "
        "ORDER BY embedding <=> CAST(:qv AS vector) "
        "LIMIT :lim")
    params = dict(params, qv=query_vec, lim=limit)
    rows = session.execute(sql_text(sql), params).all()
    out = [(r[0], float(r[1])) for r in rows]
    if min_score > 0:
        out = [(i, s) for i, s in out if s >= min_score]
    return out


def _fts_search(session: Session, project_id: str, query: str,
                where: str, params: dict, limit: int
                ) -> list[tuple[str, float]]:
    q = tsquery(query)
    if not q:
        return []
    sql = (
        "SELECT id, ts_rank(to_tsvector('english', text), "
        "plainto_tsquery('english', :q)) AS score "
        "FROM rag_chunks WHERE " + where +
        " AND to_tsvector('english', text) @@ plainto_tsquery('english', :q) "
        "ORDER BY score DESC LIMIT :lim")
    rows = session.execute(
        sql_text(sql), dict(params, q=query, lim=limit)).all()
    return [(r[0], float(r[1])) for r in rows]


def _hydrate(session: Session, ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    sql = (
        "SELECT id, document_id, project_id, source_type, source_id, "
        "source_url, title, text, metadata_json, created_at "
        "FROM rag_chunks WHERE id = ANY(:ids)")
    rows = session.execute(sql_text(sql), {"ids": ids}).all()
    out = {}
    for r in rows:
        out[r[0]] = {
            "chunk_id": r[0], "document_id": r[1], "project_id": r[2],
            "source_type": r[3], "source_id": r[4], "source_url": r[5],
            "title": r[6], "text": r[7],
            "metadata": r[8] or {}, "created_at": r[9]}
    return out


def retrieve(session: Session, project_id: str, query: str,
             settings: Optional[Settings] = None,
             top_k: Optional[int] = None,
             source_types: Optional[list[str]] = None,
             date_from: Optional[datetime] = None,
             date_to: Optional[datetime] = None,
             tag: Optional[str] = None,
             ) -> list[RetrievedChunk]:
    """Hybrid search → ranked, de-duplicated chunks for one project."""
    settings = settings or get_settings()
    k = top_k or settings.rag_top_k
    where, params = _base_where(project_id, source_types, date_from,
                                date_to, tag)
    cand_limit = k * CANDIDATE_MULTIPLIER

    vec_hits: list[tuple[str, float]] = []
    fts_hits: list[tuple[str, float]] = []
    capable = vector_capable(session)

    if capable:
        try:
            qvec = embed_one(query, settings)
            from app.rag.embeddings import embedding_literal
            vec_hits = _vector_search(
                session, project_id, embedding_literal(qvec), where,
                params, cand_limit, settings.rag_min_vector_score)
        except EmbedError as exc:
            logger.warning("rag query embed failed, FTS only: %s", exc)
    fts_hits = _fts_search(session, project_id, query, where, params,
                           cand_limit)

    # RRF fusion.
    scores: dict[str, float] = {}
    vscore: dict[str, float] = {}
    fscore: dict[str, float] = {}
    for rank, (cid, s) in enumerate(vec_hits):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
        vscore[cid] = s
    for rank, (cid, s) in enumerate(fts_hits):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
        fscore[cid] = s

    if not scores:
        return []
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])

    # Hydrate in ranked order, de-dupe per document, cap total.
    hydrated = _hydrate(session, [cid for cid, _ in ranked])
    per_doc: dict[str, int] = {}
    out: list[RetrievedChunk] = []
    for cid, rrf in ranked:
        row = hydrated.get(cid)
        if row is None:
            continue
        doc_key = row["document_id"]
        if per_doc.get(doc_key, 0) >= MAX_CHUNKS_PER_DOC:
            continue
        per_doc[doc_key] = per_doc.get(doc_key, 0) + 1
        out.append(RetrievedChunk(
            chunk_id=cid, document_id=row["document_id"],
            project_id=row["project_id"], source_type=row["source_type"],
            source_id=row["source_id"], source_url=row["source_url"],
            title=row["title"], text=row["text"], score=rrf,
            vector_score=vscore.get(cid), fts_score=fscore.get(cid),
            metadata=row["metadata"], created_at=row["created_at"]))
        if len(out) >= k:
            break
    return out
