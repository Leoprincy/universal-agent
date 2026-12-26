"""Index orchestration — run a full or partial project reindex."""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.models import RagDocument, RagIndexRun
from app.rag import sources, store
from app.rag.sources import ALL_SOURCE_TYPES, SourceDocument

logger = logging.getLogger(__name__)


def index_document(session: Session, doc: SourceDocument,
                   settings: Settings) -> tuple[int, int]:
    """Upsert one source document; write chunks when content changed or
    the stored embeddings are stale (model change / missing chunks)."""
    row, changed = store.upsert_document(session, doc)
    if not changed and not store.chunks_need_rebuild(
            session, row.id, settings):
        return 0, 0
    written, failures = store.write_chunks(session, row, doc, settings)
    return written, failures


def run_index(session: Session, project_id: str,
              settings: Optional[Settings] = None,
              source_types: Optional[list[str]] = None,
              trigger: str = "manual",
              ) -> "RagIndexRun":
    """Full/partial reindex for a project. Idempotent via content_hash.

    Soft-deletes index rows whose source disappeared. Bounded by
    rag_max_docs_per_run — overflow marks the run 'partial'.
    """
    settings = settings or get_settings()
    wanted = list(source_types) if source_types else list(ALL_SOURCE_TYPES)
    run = store.start_run(session, project_id, trigger, wanted)

    docs_seen = docs_written = chunks_written = chunks_deleted = 0
    errors = 0
    embed_failures = 0
    error_parts: list[str] = []
    capped = False

    try:
        for doc in sources.collect_sources(
                session, project_id, settings, source_types=wanted,
                limit=settings.rag_max_docs_per_run):
            if docs_seen >= settings.rag_max_docs_per_run:
                capped = True
                break
            docs_seen += 1
            try:
                w, f = index_document(session, doc, settings)
                embed_failures += f
                if w:
                    docs_written += 1
                    chunks_written += w
                session.commit()
            except Exception as exc:  # noqa: BLE001 — one bad doc ≠ run fail
                session.rollback()
                errors += 1
                error_parts.append(f"{doc.source_type}:{doc.source_id}: "
                                   f"{exc}")
                logger.warning("rag index doc failed %s/%s: %s",
                               doc.source_type, doc.source_id, exc)

        # Delete index rows whose sources vanished (per source type).
        for stype in wanted:
            if stype == sources.FILE_SOURCE_TYPE:
                # Files: mark missing by re-scanning seen ids.
                seen = {d.source_id for d in
                        sources.collect_sources(
                            session, project_id, settings,
                            source_types=[stype],
                            limit=settings.rag_max_docs_per_run)}
                chunks_deleted += store.mark_missing_deleted(
                    session, project_id, stype, seen)
            else:
                # DB sources: compare against live source ids.
                seen = _live_source_ids(session, project_id, stype,
                                        settings.rag_max_docs_per_run)
                chunks_deleted += store.mark_missing_deleted(
                    session, project_id, stype, seen)
        session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.exception("rag index run failed")
        session.rollback()
        return store.finish_run(session, run, "failed", docs_seen,
                                docs_written, chunks_written,
                                chunks_deleted, errors + 1,
                                "; ".join(error_parts + [str(exc)]))

    status = "partial" if capped else ("failed" if errors and not docs_written
                                       else "succeeded")
    return store.finish_run(
        session, run, status, docs_seen, docs_written, chunks_written,
        chunks_deleted, errors + embed_failures,
        "; ".join(error_parts[:10]) or None)


def _live_source_ids(session: Session, project_id: str, source_type: str,
                     limit: int) -> set[str]:
    """Ids of live DB rows for a collector, without building documents."""
    from sqlalchemy import select as _sel
    from app.database.models import (Campaign, LearningRecord, Prospect,
                                     ProspectEvidence, ResearchRecord,
                                     SecurityResearchCase, ThreadMessage)
    model_map = {
        "research_record": ResearchRecord,
        "prospect": Prospect,
        "prospect_evidence": ProspectEvidence,
        "learning": LearningRecord,
        "campaign": Campaign,
        "thread_message": ThreadMessage,
        "security_case": SecurityResearchCase,
    }
    model = model_map.get(source_type)
    if model is None:
        return set()
    rows = session.scalars(_sel(model.id).where(
        model.project_id == project_id).limit(limit)).all()
    return {str(r) for r in rows}


def index_status(session: Session, project_id: str) -> dict:
    """Index health for the controls endpoint."""
    from sqlalchemy import func, select as _sel
    docs = session.scalar(_sel(func.count(RagDocument.id)).where(
        RagDocument.project_id == project_id,
        RagDocument.deleted_at.is_(None))) or 0
    chunks = session.execute(
        sql_text(
            "SELECT COUNT(*) FROM rag_chunks WHERE project_id = :p "
            "AND deleted_at IS NULL"), {"p": project_id}).scalar() or 0
    embedded = session.execute(
        sql_text(
            "SELECT COUNT(*) FROM rag_chunks WHERE project_id = :p "
            "AND deleted_at IS NULL AND embedding IS NOT NULL"),
        {"p": project_id}).scalar() or 0
    last = session.scalars(_sel(RagIndexRun).where(
        RagIndexRun.project_id == project_id)
        .order_by(RagIndexRun.started_at.desc()).limit(1)).first()
    return {
        "documents": docs, "chunks": chunks, "embedded_chunks": embedded,
        "vector_enabled": store.vector_capable(session),
        "last_run": ({
            "id": last.id, "status": last.status,
            "trigger": last.trigger,
            "started_at": last.started_at.isoformat()
            if last.started_at else None,
            "finished_at": last.finished_at.isoformat()
            if last.finished_at else None,
            "documents_seen": last.documents_seen,
            "documents_written": last.documents_written,
            "chunks_written": last.chunks_written,
            "chunks_deleted": last.chunks_deleted,
            "errors": last.errors,
            "error_detail": last.error_detail,
        } if last else None),
    }
