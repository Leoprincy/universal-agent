"""Stage 22 conversational outreach routes — project-scoped."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity, get_current_identity, get_db_session,
    get_project_service,
)
from app.services import conversations as svc
from app.services.project import ProjectService

router = APIRouter()


def _p(pid, ident, ps):
    p = ps.get_project(pid, owner=ident.owner)
    if p is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return p


class ReplyModeIn(BaseModel):
    reply_mode: str = Field(pattern="^(draft_only|auto_low_risk|off)$")


class LimitsIn(BaseModel):
    per_hour: Optional[int] = None
    per_day: Optional[int] = None
    per_domain_per_day: Optional[int] = None
    send_spacing_seconds: Optional[float] = None
    send_jitter_seconds: Optional[float] = None
    min_reply_delay_seconds: Optional[int] = None
    auto_reply_threshold: Optional[float] = None


class DraftEditIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    subject: Optional[str] = Field(default=None, max_length=500)


class DraftRejectIn(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


def _thread_out(t) -> dict:
    return {
        "id": t.id, "project_id": t.project_id,
        "prospect_id": t.prospect_id, "contact_id": t.contact_id,
        "channel": t.channel,
        "prospect_address": t.prospect_address,
        "our_address": t.our_address, "subject": t.subject,
        "status": t.status, "auto_reply_count": t.auto_reply_count,
        "last_inbound_at": t.last_inbound_at.isoformat()
        if t.last_inbound_at else None,
        "last_outbound_at": t.last_outbound_at.isoformat()
        if t.last_outbound_at else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


def _msg_out(m) -> dict:
    return {
        "id": m.id, "project_id": m.project_id,
        "thread_id": m.thread_id, "prospect_id": m.prospect_id,
        "direction": m.direction, "channel": m.channel,
        "from_address": m.from_address, "to_address": m.to_address,
        "subject": m.subject,
        "body_text": (m.body_text or "")[:4000],
        "rfc_message_id": m.rfc_message_id,
        "in_reply_to": m.in_reply_to, "references": m.references,
        "classification": m.classification,
        "confidence": float(m.confidence) if m.confidence is not None
        else None,
        "classification_reason": m.classification_reason,
        "classification_flags": m.classification_flags,
        "facts_used": m.facts_used,
        "requires_human": m.requires_human,
        "human_reason": m.human_reason,
        "matched": m.matched, "auto_generated": m.auto_generated,
        "status": m.status,
        "provider_message_id": m.provider_message_id,
        "error": m.error,
        "received_at": m.received_at.isoformat()
        if m.received_at else None,
        "sent_at": m.sent_at.isoformat() if m.sent_at else None,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


@router.get("/conversations/threads")
def list_threads(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    status_filter: Optional[str] = Query(None, alias="status"),
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    rows, total = svc.list_threads(
        session, p.id, limit=limit, offset=offset,
        status=status_filter)
    return {"threads": [_thread_out(t) for t in rows], "total": total,
            "limit": limit, "offset": offset}


@router.get("/conversations/threads/{thread_id}")
def get_thread(
    project_id_or_slug: str, thread_id: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    t = svc.get_thread(session, p.id, thread_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    msgs = svc.thread_messages(session, p.id, thread_id)
    return {"thread": _thread_out(t),
            "messages": [_msg_out(m) for m in msgs]}


@router.get("/conversations/unmatched")
def list_unmatched(
    project_id_or_slug: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    rows, total = svc.unmatched_messages(session, p.id,
                                         limit=limit, offset=offset)
    return {"messages": [_msg_out(m) for m in rows], "total": total,
            "limit": limit, "offset": offset}


@router.get("/conversations/reply-drafts")
def list_reply_drafts(
    project_id_or_slug: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    rows, total = svc.list_reply_drafts(session, p.id)
    return {"drafts": [_msg_out(m) for m in rows], "total": total}


@router.get("/conversations/messages/{message_id}")
def get_message(
    project_id_or_slug: str, message_id: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    m = svc.get_message(session, p.id, message_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Message not found")
    return {"message": _msg_out(m)}


@router.patch("/conversations/reply-drafts/{message_id}")
def edit_reply_draft(
    project_id_or_slug: str, message_id: str, body: DraftEditIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    m, err = svc.update_reply_draft(
        session, p.id, message_id,
        subject=body.subject, body=body.body)
    if m is None:
        raise HTTPException(status_code=404, detail=err or "not found")
    return {"message": _msg_out(m)}


@router.post("/conversations/reply-drafts/{message_id}/approve")
def approve_reply_draft(
    project_id_or_slug: str, message_id: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    m, err = svc.decide_reply_draft(
        session, p.id, message_id, approve=True, actor=ident.owner)
    if m is None:
        raise HTTPException(status_code=404, detail=err or "not found")
    # Approved drafts are sent immediately through the channel adapter.
    res = svc.send_reply(session, p.id, message_id, actor=ident.owner)
    m = svc.get_message(session, p.id, message_id)
    return {"send": res, "message": _msg_out(m) if m else None}


@router.post("/conversations/reply-drafts/{message_id}/reject")
def reject_reply_draft(
    project_id_or_slug: str, message_id: str, body: DraftRejectIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    m, err = svc.decide_reply_draft(
        session, p.id, message_id, approve=False, actor=ident.owner)
    if m is None:
        raise HTTPException(status_code=404, detail=err or "not found")
    return {"message": _msg_out(m)}


@router.get("/conversations/settings")
def get_settings(
    project_id_or_slug: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    return {"settings": svc.outreach_settings(session, p.id)}


@router.patch("/conversations/settings/reply-mode")
def set_reply_mode(
    project_id_or_slug: str, body: ReplyModeIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    res = svc.set_reply_mode(session, p.id, body.reply_mode)
    if res.get("error"):
        raise HTTPException(status_code=400, detail=res)
    return {"settings": svc.outreach_settings(session, p.id)}


@router.patch("/conversations/settings/limits")
def set_limits(
    project_id_or_slug: str, body: LimitsIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    res = svc.set_outreach_limits(
        session, p.id, body.model_dump(exclude_none=True))
    if res.get("error"):
        raise HTTPException(status_code=404, detail=res)
    return {"settings": svc.outreach_settings(session, p.id)}


@router.get("/conversations/inbox")
def get_inbox(
    project_id_or_slug: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    # Lazily create the recurring poll schedule when IMAP is configured.
    svc.ensure_inbox_schedule(session, p.id, actor=ident.owner)
    return svc.inbox_status(session, p.id)


@router.post("/conversations/inbox/poll")
def poll_inbox_now(
    project_id_or_slug: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    """Enqueue an immediate inbox poll job (worker executes it)."""
    import time as _time
    from datetime import datetime, timezone
    from app.schemas.job import JobCreate
    from app.services.job import JobService
    from app.jobs.queue import UnavailableJobQueue
    p = _p(project_id_or_slug, ident, ps)
    svc.ensure_inbox_schedule(session, p.id, actor=ident.owner)
    js = JobService(session, UnavailableJobQueue())
    job = js.create_job(
        JobCreate(
            job_type="outreach.poll_inbox",
            payload={"project_id": p.id},
            scheduled_at=datetime.now(timezone.utc),
            idempotency_key=(
                f"manual-poll:{p.id}:{int(_time.time())}")),
        project_id=p.id, actor=ident.owner)
    return {"job_id": job.id, "status": job.status}
