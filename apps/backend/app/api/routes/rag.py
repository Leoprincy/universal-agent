"""Stage 24 RAG routes — ask, index control, status, per-project settings."""
from __future__ import annotations

import json
import logging
from typing import Optional

from fastapi import (
    APIRouter, Depends, HTTPException, Query,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity, get_current_identity, get_db_session,
    get_job_queue, get_project_service, get_settings,
)
from app.core.config import Settings
from app.rag import ask as rag_ask
from app.rag import indexer
from app.schemas.job import JobCreate
from app.services.job import JobService
from app.services.project import ProjectService

logger = logging.getLogger(__name__)
router = APIRouter()


def _p(pid, ident, ps):
    p = ps.get_project(pid, owner=ident.owner)
    if p is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return p


def _require_enabled(session: Session, project_id: str,
                     settings: Settings) -> None:
    if not rag_ask.rag_enabled_for_project(session, project_id, settings):
        raise HTTPException(status_code=409,
                            detail="RAG is disabled for this project")


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    top_k: Optional[int] = Field(default=None, ge=1, le=20)


class IndexIn(BaseModel):
    source_types: Optional[list[str]] = None
    sync: bool = False  # run inline instead of queueing a job


class RagSettingsIn(BaseModel):
    enabled: bool


@router.post("/rag/ask")
def rag_ask_endpoint(
    project_id_or_slug: str,
    data: AskIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
    settings = Depends(get_settings),
):
    p = _p(project_id_or_slug, ident, ps)
    _require_enabled(session, p.id, settings)
    return rag_ask.answer_question(session, p.id, data.question,
                                   settings, top_k=data.top_k)


@router.post("/rag/ask/stream")
def rag_ask_stream(
    project_id_or_slug: str,
    data: AskIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
    settings = Depends(get_settings),
):
    p = _p(project_id_or_slug, ident, ps)
    _require_enabled(session, p.id, settings)

    def gen():
        for ev in rag_ask.stream_answer(session, p.id, data.question,
                                        settings, top_k=data.top_k):
            yield f"data: {json.dumps(ev)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/rag/index", status_code=202)
def rag_index(
    project_id_or_slug: str,
    data: Optional[IndexIn] = None,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
    queue=Depends(get_job_queue),
    settings = Depends(get_settings),
):
    """Queue (or run synchronously) a reindex for the project."""
    p = _p(project_id_or_slug, ident, ps)
    body = data or IndexIn()
    if body.sync:
        run = indexer.run_index(session, p.id, settings,
                                source_types=body.source_types,
                                trigger="manual")
        return {"status": "completed", "run": _run_out(run)}
    job = JobService(session, queue).create_job(
        JobCreate(job_type="rag.index",
                  payload={"source_types": body.source_types},
                  max_attempts=2),
        project_id=p.id, actor=ident.owner)
    session.commit()
    return {"status": "queued", "job_id": job.id}


@router.get("/rag/index/status")
def rag_index_status(
    project_id_or_slug: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
    settings = Depends(get_settings),
):
    p = _p(project_id_or_slug, ident, ps)
    out = indexer.index_status(session, p.id)
    out["enabled"] = rag_ask.rag_enabled_for_project(session, p.id,
                                                    settings)
    out["embed_model"] = settings.rag_embed_model
    return out


@router.get("/rag/settings")
def rag_get_settings(
    project_id_or_slug: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
    settings = Depends(get_settings),
):
    p = _p(project_id_or_slug, ident, ps)
    return {"enabled": rag_ask.rag_enabled_for_project(session, p.id,
                                                       settings),
            "global_enabled": settings.rag_enabled,
            "embed_model": settings.rag_embed_model,
            "top_k": settings.rag_top_k}


@router.put("/rag/settings")
def rag_put_settings(
    project_id_or_slug: str,
    data: RagSettingsIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    rag_ask.set_project_rag(session, p.id, data.enabled)
    return {"enabled": data.enabled}


def _run_out(run) -> dict:
    return {
        "id": run.id, "status": run.status, "trigger": run.trigger,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat()
        if run.finished_at else None,
        "documents_seen": run.documents_seen,
        "documents_written": run.documents_written,
        "chunks_written": run.chunks_written,
        "chunks_deleted": run.chunks_deleted,
        "errors": run.errors, "error_detail": run.error_detail,
    }
