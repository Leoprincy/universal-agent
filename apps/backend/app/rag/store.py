"""RAG persistence — documents, chunks, capability detection.

Vector operations go through raw SQL because the embedding column is
``vector(n)`` under pgvector and plain ``text`` without it. The
``embedding`` ORM column is never written via the ORM.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
import json
import uuid
from typing import Optional

from sqlalchemy import select, text as sql_text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database.models import RagDocument, RagIndexRun
from app.rag.chunking import CHUNKER_VERSION, chunk_text
from app.rag.embeddings import EmbedError, embed_texts, embedding_dim, \
    embedding_literal
from app.rag.sources import SourceDocument

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ── Capability detection ──────────────────────────────────────────────────

_CAPABLE: dict[int, bool] = {}


def vector_capable(session: Session) -> bool:
    """True when the vector extension AND a vector-typed embedding column
    exist. Cached per session-bindent (cheap catalog probe)."""
    bind = session.get_bind()
    key = str(getattr(bind, "url", bind))
    if key in _CAPABLE:
        return _CAPABLE[key]
    try:
        row = session.execute(sql_text(
            "SELECT udt_name FROM information_schema.columns "
            "WHERE table_name = 'rag_chunks' "
            "AND column_name = 'embedding'")).scalar()
        ok = (row or "").lower() == "vector"
    except Exception:  # noqa: BLE001 — table/DB may not exist yet
        ok = False
    _CAPABLE[key] = ok
    return ok


def tsquery(text: str) -> str:
    """Sanitise user text into a safe tsquery string (terms ANDed)."""
    terms = [t for t in "".join(
        c if c.isalnum() else " " for c in text.lower()).split() if len(t) > 1]
    return " & ".join(terms[:24])


# ── Document upsert ───────────────────────────────────────────────────────

def upsert_document(session: Session, doc: SourceDocument
                    ) -> tuple[RagDocument, bool]:
    """Insert or update the document row. Returns (doc, changed)."""
    existing = session.scalars(
        select(RagDocument).where(
            RagDocument.project_id == doc.project_id,
            RagDocument.source_type == doc.source_type,
            RagDocument.source_id == doc.source_id)
    ).first()
    now = _utcnow()
    if existing is None:
        row = RagDocument(
            id=str(uuid.uuid4()),
            project_id=doc.project_id, source_type=doc.source_type,
            source_id=doc.source_id, source_url=doc.source_url,
            title=doc.title[:500], content_hash=doc.content_hash,
            metadata_json=doc.metadata, created_at=now, updated_at=now)
        session.add(row)
        session.flush()
        return row, True
    changed = (existing.content_hash != doc.content_hash
               or existing.deleted_at is not None)
    existing.title = doc.title[:500]
    existing.source_url = doc.source_url
    existing.content_hash = doc.content_hash
    existing.metadata_json = doc.metadata
    existing.deleted_at = None
    existing.updated_at = now
    session.flush()
    return existing, changed


def delete_document(session: Session, document_id: str) -> int:
    """Soft-delete doc + hard-delete its chunks. Returns chunks removed."""
    n = session.execute(sql_text(
        "DELETE FROM rag_chunks WHERE document_id = :d"
    ), {"d": document_id}).rowcount or 0
    doc = session.get(RagDocument, document_id)
    if doc is not None:
        doc.deleted_at = _utcnow()
        doc.updated_at = _utcnow()
        session.flush()
    return n


def mark_missing_deleted(session: Session, project_id: str,
                         source_type: str,
                         seen_ids: set[str]) -> int:
    """Soft-delete documents whose source disappeared. Returns count."""
    docs = session.scalars(select(RagDocument).where(
        RagDocument.project_id == project_id,
        RagDocument.source_type == source_type,
        RagDocument.deleted_at.is_(None))).all()
    removed = 0
    for d in docs:
        if d.source_id not in seen_ids:
            removed += delete_document(session, d.id)
    return removed


# ── Chunk write ───────────────────────────────────────────────────────────

def _chunk_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def chunks_need_rebuild(session: Session, document_id: str,
                        settings: Settings) -> bool:
    """True when a doc's chunks are missing or embedded under another
    model — unchanged content still needs a rewrite then."""
    existing = session.execute(sql_text(
        "SELECT COUNT(*) FROM rag_chunks WHERE document_id = :d "
        "AND deleted_at IS NULL"), {"d": document_id}).scalar() or 0
    if existing == 0:
        return True
    if not vector_capable(session):
        vers = session.execute(sql_text(
            "SELECT DISTINCT metadata_json->>'_chunker' "
            "FROM rag_chunks WHERE document_id = :d "
            "AND deleted_at IS NULL"),
            {"d": document_id}).scalars().all()
        return any(v != CHUNKER_VERSION for v in vers)
    models = session.execute(sql_text(
        "SELECT DISTINCT embedding_model FROM rag_chunks "
        "WHERE document_id = :d AND deleted_at IS NULL"),
        {"d": document_id}).scalars().all()
    if any(m != settings.rag_embed_model for m in models):
        return True
    vers = session.execute(sql_text(
        "SELECT DISTINCT metadata_json->>'_chunker' "
        "FROM rag_chunks WHERE document_id = :d "
        "AND deleted_at IS NULL"),
        {"d": document_id}).scalars().all()
    return any(v != CHUNKER_VERSION for v in vers)


def write_chunks(session: Session, document: RagDocument,
                 doc: SourceDocument, settings: Settings
                 ) -> tuple[int, int]:
    """Chunk + embed + insert a document's chunks. Returns
    (chunks_written, embed_failures)."""
    chunks = chunk_text(doc.text, settings)
    if not chunks:
        return 0, 0
    capable = vector_capable(session)
    model = settings.rag_embed_model

    # Replace chunks wholesale — simplest correct re-index.
    session.execute(sql_text(
        "DELETE FROM rag_chunks WHERE document_id = :d"),
        {"d": document.id})

    embeddings: list[list[float]] = []
    embed_failures = 0
    if capable:
        try:
            embeddings = embed_texts(chunks, settings)
        except EmbedError as exc:
            logger.warning("rag embed failed for doc %s: %s",
                           document.id, exc)
            embed_failures = len(chunks)
            embeddings = []
    dim = embedding_dim(embeddings[0]) if embeddings else None

    written = 0
    for idx, text in enumerate(chunks):
        emb_lit = None
        emb_dim = None
        if embeddings:
            emb_lit = embedding_literal(embeddings[idx])
            emb_dim = dim
        elif capable:
            emb_lit = None  # embed failed — row kept for FTS
        session.execute(sql_text(
            "INSERT INTO rag_chunks (id, document_id, project_id, "
            "source_type, source_id, source_url, title, chunk_index, "
            "text, embedding, embedding_model, embedding_dim, "
            "content_hash, metadata_json, created_at, updated_at) "
            "VALUES (:id, :did, :pid, :st, :sid, :url, :title, :ci, "
            ":text, CAST(:emb AS vector), :em, :ed, :ch, "
            "CAST(:meta AS jsonb), now(), now())"
            if capable else
            "INSERT INTO rag_chunks (id, document_id, project_id, "
            "source_type, source_id, source_url, title, chunk_index, "
            "text, embedding, embedding_model, embedding_dim, "
            "content_hash, metadata_json, created_at, updated_at) "
            "VALUES (:id, :did, :pid, :st, :sid, :url, :title, :ci, "
            ":text, :emb, :em, :ed, :ch, "
            "CAST(:meta AS jsonb), now(), now())"),
            {"id": str(uuid.uuid4()),
             "did": document.id, "pid": doc.project_id,
             "st": doc.source_type, "sid": doc.source_id,
             "url": doc.source_url, "title": doc.title[:500],
             "ci": idx, "text": text, "emb": emb_lit,
             "em": model if embeddings else None, "ed": emb_dim,
             "ch": _chunk_hash(text),
             "meta": json.dumps({**(doc.metadata or {}),
                                 "_chunker": CHUNKER_VERSION})})
        written += 1
    return written, embed_failures


# ── Index run tracking ────────────────────────────────────────────────────

def start_run(session: Session, project_id: str, trigger: str,
              source_types: Optional[list[str]]) -> RagIndexRun:
    run = RagIndexRun(id=str(uuid.uuid4()),
                      project_id=project_id, status="running",
                      trigger=trigger, source_types=source_types)
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def finish_run(session: Session, run: RagIndexRun, status: str,
               docs_seen: int = 0, docs_written: int = 0,
               chunks_written: int = 0, chunks_deleted: int = 0,
               errors: int = 0, error_detail: Optional[str] = None
               ) -> RagIndexRun:
    run.status = status
    run.documents_seen = docs_seen
    run.documents_written = docs_written
    run.chunks_written = chunks_written
    run.chunks_deleted = chunks_deleted
    run.errors = errors
    run.error_detail = (error_detail or "")[:2000] or None
    run.finished_at = _utcnow()
    session.commit()
    session.refresh(run)
    return run
