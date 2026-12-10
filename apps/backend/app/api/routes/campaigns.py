"""Stage 10 campaign routes."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity, get_current_identity, get_db_session,
    get_job_queue, get_project_service,
)
from app.services import campaigns as svc
from app.services import campaign_planning as planning
from app.services import campaign_channels as channels
from app.services.project import ProjectService

router = APIRouter()


def _p(pid, ident, ps):
    return ps.get_project(pid, owner=ident.owner)


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    objective: Optional[str] = None
    campaign_type: str = "custom"
    channel: str = "email"
    audience_filter: Optional[dict] = None
    content: Optional[dict] = None
    scheduled_at: Optional[str] = None
    max_recipients: int = 100
    max_per_day: int = 50
    metadata: Optional[dict] = None


class TransitionIn(BaseModel):
    to_status: str
    actor: str = "user"


class ApprovalIn(BaseModel):
    action: str = "send_campaign"
    max_recipients: Optional[int] = None
    max_per_day: Optional[int] = None
    expires_at: Optional[str] = None
    scope: Optional[dict] = None


class SuppressionIn(BaseModel):
    channel: Optional[str] = None
    address: str
    reason: str = "manual"
    source: Optional[str] = None


def _out(c):
    return {k: getattr(c, k) for k in (
        "id", "project_id", "name", "description", "objective",
        "campaign_type", "channel", "status", "scheduled_at",
        "started_at", "completed_at", "max_recipients", "max_per_day",
        "approval_id", "created_at", "updated_at")}


def _aout(a):
    return {k: getattr(a, k) for k in (
        "id", "campaign_id", "action", "channel", "max_recipients",
        "max_per_day", "expires_at", "status", "approver", "decided_at",
        "revoked_at", "created_at")}


def _rout(r):
    return {k: getattr(r, k) for k in (
        "id", "campaign_id", "prospect_id", "contact_id",
        "organization_id", "channel_address", "state", "attempts",
        "last_error", "provider_message_id", "sent_at",
        "eligibility_reason", "created_at")}


@router.get("/campaigns", response_model=dict)
def list_campaigns(project_id_or_slug: str,
                   status_filter: Optional[str] = Query(default=None, alias="status"),
                   limit: int = 50, offset: int = 0,
                   identity: AuthIdentity = Depends(get_current_identity),
                   ps: ProjectService = Depends(get_project_service),
                   session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    rows, total = svc.list_campaigns(session, p.id, status=status_filter,
                                     limit=limit, offset=offset)
    return {"items": [_out(c) for c in rows], "total": total}


@router.post("/campaigns", status_code=201)
def create_campaign(project_id_or_slug: str, data: CampaignIn,
                    identity: AuthIdentity = Depends(get_current_identity),
                    ps: ProjectService = Depends(get_project_service),
                    session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    d = data.model_dump()
    if d.get("scheduled_at"):
        from datetime import datetime
        d["scheduled_at"] = datetime.fromisoformat(
            d["scheduled_at"].replace("Z", "+00:00"))
    c = svc.create_campaign(session, p.id, d)
    return _out(c)


@router.get("/campaigns/{cid}")
def get_campaign(project_id_or_slug: str, cid: str,
                 identity: AuthIdentity = Depends(get_current_identity),
                 ps: ProjectService = Depends(get_project_service),
                 session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    c = svc.get_campaign(session, p.id, cid)
    if not c:
        raise HTTPException(404, "not found")
    return {**_out(c), "stats": svc.campaign_stats(session, p.id, cid)}


@router.patch("/campaigns/{cid}")
def update_campaign(project_id_or_slug: str, cid: str, data: CampaignIn,
                    identity: AuthIdentity = Depends(get_current_identity),
                    ps: ProjectService = Depends(get_project_service),
                    session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    d = data.model_dump(exclude_unset=True)
    c = svc.update_campaign(session, p.id, cid, d)
    if not c:
        raise HTTPException(404, "not found")
    return _out(c)


@router.post("/campaigns/{cid}/transition")
def transition(project_id_or_slug: str, cid: str, data: TransitionIn,
               identity: AuthIdentity = Depends(get_current_identity),
               ps: ProjectService = Depends(get_project_service),
               session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    c, err = svc.transition_campaign(session, p.id, cid, data.to_status,
                                     actor=data.actor)
    if err == "not_found":
        raise HTTPException(404, "not found")
    if err:
        raise HTTPException(409, err)
    return _out(c)


@router.post("/campaigns/{cid}/duplicate", status_code=201)
def duplicate(project_id_or_slug: str, cid: str,
              identity: AuthIdentity = Depends(get_current_identity),
              ps: ProjectService = Depends(get_project_service),
              session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    c = svc.duplicate_campaign(session, p.id, cid)
    if not c:
        raise HTTPException(404, "not found")
    return _out(c)


@router.post("/campaigns/{cid}/approvals", status_code=201)
def request_approval(project_id_or_slug: str, cid: str, data: ApprovalIn,
                     identity: AuthIdentity = Depends(get_current_identity),
                     ps: ProjectService = Depends(get_project_service),
                     session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    d = data.model_dump(exclude_none=True)
    if d.get("expires_at"):
        from datetime import datetime
        d["expires_at"] = datetime.fromisoformat(
            d["expires_at"].replace("Z", "+00:00"))
    a, err = svc.request_approval(session, p.id, cid, d)
    if err:
        raise HTTPException(404, err)
    return _aout(a)


@router.post("/approvals/{aid}/decide")
def decide(project_id_or_slug: str, aid: str, approve: bool,
           approver: str = "user",
           identity: AuthIdentity = Depends(get_current_identity),
           ps: ProjectService = Depends(get_project_service),
           session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    a, err = svc.decide_approval(session, p.id, aid, approve, approver)
    if err:
        raise HTTPException(404 if err == "not_found" else 409, err)
    return _aout(a)


@router.post("/approvals/{aid}/revoke")
def revoke(project_id_or_slug: str, aid: str,
           identity: AuthIdentity = Depends(get_current_identity),
           ps: ProjectService = Depends(get_project_service),
           session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    a = svc.revoke_approval(session, p.id, aid)
    if not a:
        raise HTTPException(404, "not found")
    return _aout(a)


@router.get("/campaigns/{cid}/recipients")
def recipients(project_id_or_slug: str, cid: str,
               state: Optional[str] = None,
               identity: AuthIdentity = Depends(get_current_identity),
               ps: ProjectService = Depends(get_project_service),
               session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    rows = svc.list_recipients(session, p.id, cid, state=state)
    return {"items": [_rout(r) for r in rows], "total": len(rows)}


@router.post("/campaigns/{cid}/build-recipients")
def build_recipients(project_id_or_slug: str, cid: str,
                     identity: AuthIdentity = Depends(get_current_identity),
                     ps: ProjectService = Depends(get_project_service),
                     session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    res, err = svc.build_recipients(session, p.id, cid)
    if err:
        raise HTTPException(404, err)
    return res


@router.post("/campaigns/{cid}/execute")
def execute(project_id_or_slug: str, cid: str,
            identity: AuthIdentity = Depends(get_current_identity),
            ps: ProjectService = Depends(get_project_service),
            session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return svc.execute_campaign(session, p.id, cid, actor="api")


@router.get("/campaigns/{cid}/stats")
def stats(project_id_or_slug: str, cid: str,
          identity: AuthIdentity = Depends(get_current_identity),
          ps: ProjectService = Depends(get_project_service),
          session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return svc.campaign_stats(session, p.id, cid)


@router.get("/channels")
def list_channels(identity: AuthIdentity = Depends(get_current_identity)):
    return {"items": [channels.channel_status("email"),
                      channels.channel_status("log")]}


@router.get("/suppressions")
def suppressions(project_id_or_slug: str,
                 identity: AuthIdentity = Depends(get_current_identity),
                 ps: ProjectService = Depends(get_project_service),
                 session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    rows = svc.list_suppressions(session, p.id)
    return {"items": [{"id": s.id, "channel": s.channel,
                       "address": s.address, "reason": s.reason,
                       "created_at": s.created_at.isoformat()}
                      for s in rows]}


@router.post("/suppressions", status_code=201)
def add_suppression(project_id_or_slug: str, data: SuppressionIn,
                    identity: AuthIdentity = Depends(get_current_identity),
                    ps: ProjectService = Depends(get_project_service),
                    session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    try:
        s = svc.add_suppression(session, p.id, data.model_dump())
    except svc.CampaignError as e:
        raise HTTPException(422, str(e))
    return {"id": s.id, "address": s.address, "reason": s.reason}


@router.delete("/suppressions/{sid}", status_code=204)
def del_suppression(project_id_or_slug: str, sid: str,
                    identity: AuthIdentity = Depends(get_current_identity),
                    ps: ProjectService = Depends(get_project_service),
                    session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    if not svc.remove_suppression(session, p.id, sid):
        raise HTTPException(404, "not found")


@router.get("/stats")
def project_stats(project_id_or_slug: str,
                  identity: AuthIdentity = Depends(get_current_identity),
                  ps: ProjectService = Depends(get_project_service),
                  session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return svc.project_stats(session, p.id)


# ── Stage 10 completion endpoints ─────────────────────────────────────────



class ScheduleIn(BaseModel):
    scheduled_at: Optional[str] = None


class KillSwitchIn(BaseModel):
    disabled: bool
    actor: str = "user"


class PermissionIn(BaseModel):
    permission_status: str = "unknown"
    permission_source: Optional[str] = None
    channel: Optional[str] = None
    unsubscribed: bool = False
    email: Optional[str] = None


class ExperimentIn(BaseModel):
    name: str
    hypothesis: Optional[str] = None
    campaign_id: Optional[str] = None
    variants: Optional[list] = None


@router.post("/campaigns/{cid}/schedule", status_code=201)
def schedule(project_id_or_slug: str, cid: str, data: ScheduleIn,
             identity: AuthIdentity = Depends(get_current_identity),
             ps: ProjectService = Depends(get_project_service),
             queue=Depends(get_job_queue),
             session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    from datetime import datetime
    sa = None
    if data.scheduled_at:
        sa = datetime.fromisoformat(data.scheduled_at.replace("Z", "+00:00"))
    res, err = svc.schedule_campaign(session, p.id, cid,
                                     queue, scheduled_at=sa,
                                     actor=identity.owner)
    if err:
        raise HTTPException(404 if err == "not_found" else 409, err)
    return res


@router.post("/execution/kill-switch")
def kill_switch(project_id_or_slug: str, data: KillSwitchIn,
                identity: AuthIdentity = Depends(get_current_identity),
                ps: ProjectService = Depends(get_project_service),
                session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return svc.set_kill_switch(session, p.id, data.disabled,
                               actor=data.actor)


class BudgetIn(BaseModel):
    daily_limit: Optional[float] = None
    monthly_limit: Optional[float] = None
    currency: str = "USD"
    paid_execution_enabled: bool = False


@router.post("/budget")
def set_budget(project_id_or_slug: str, data: BudgetIn,
               identity: AuthIdentity = Depends(get_current_identity),
               ps: ProjectService = Depends(get_project_service),
               session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    err = svc.require_admin("api", "set_budget")
    from app.database.models import Project as _P
    proj = session.get(_P, p.id)
    meta = dict(proj.metadata_json or {})
    meta["budget"] = {k: v for k, v in data.model_dump().items()
                      if v is not None}
    meta["paid_execution_enabled"] = data.paid_execution_enabled
    proj.metadata_json = meta
    session.commit()
    return meta["budget"] | {"paid_execution_enabled":
                             data.paid_execution_enabled}


@router.get("/budget")
def get_budget(project_id_or_slug: str,
               identity: AuthIdentity = Depends(get_current_identity),
               ps: ProjectService = Depends(get_project_service),
               session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    proj = session.get(__import__('app.database.models',
                   fromlist=['Project']).Project, p.id)
    meta = proj.metadata_json or {}
    return {"budget": meta.get("budget", {}),
            "paid_execution_enabled":
                meta.get("paid_execution_enabled", False),
            "frequency_caps": meta.get("frequency_caps", {}),
            "execution_disabled": svc.execution_disabled(session, p.id)}


@router.post("/frequency-caps")
def set_freq_caps(project_id_or_slug: str, data: dict,
                  identity: AuthIdentity = Depends(get_current_identity),
                  ps: ProjectService = Depends(get_project_service),
                  session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    from app.database.models import Project as _P
    proj = session.get(_P, p.id)
    meta = dict(proj.metadata_json or {})
    meta["frequency_caps"] = {
        "per_contact": int(data.get("per_contact", 1)),
        "window_hours": int(data.get("window_hours", 24)),
        "per_campaign_day": int(data.get("per_campaign_day", 50)),
    }
    proj.metadata_json = meta
    session.commit()
    return meta["frequency_caps"]


@router.get("/autonomy")
def get_autonomy(project_id_or_slug: str,
                 identity: AuthIdentity = Depends(get_current_identity),
                 ps: ProjectService = Depends(get_project_service),
                 session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return {"level": svc.autonomy_level(session, p.id),
            "levels": svc.AUTONOMY_LEVELS}


@router.post("/autonomy")
def set_autonomy(project_id_or_slug: str, data: dict,
                 identity: AuthIdentity = Depends(get_current_identity),
                 ps: ProjectService = Depends(get_project_service),
                 session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return svc.set_autonomy(session, p.id, data.get("level","manual"),
                            actor=identity.owner)


@router.post("/segments/preview")
def segment_preview(project_id_or_slug: str, data: dict,
                    identity: AuthIdentity = Depends(get_current_identity),
                    ps: ProjectService = Depends(get_project_service),
                    session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return svc.preview_segment(session, p.id, data)


@router.get("/campaigns/{cid}/export.csv")
def export_csv(project_id_or_slug: str, cid: str,
               identity: AuthIdentity = Depends(get_current_identity),
               ps: ProjectService = Depends(get_project_service),
               session: Session = Depends(get_db_session)):
    from fastapi.responses import PlainTextResponse
    p = _p(project_id_or_slug, identity, ps)
    csv_text = svc.campaign_csv(session, p.id, cid)
    if not csv_text:
        raise HTTPException(404, "campaign not found")
    return PlainTextResponse(csv_text, media_type="text/csv",
        headers={"Content-Disposition":
                 f"attachment; filename=campaign_{cid[:8]}.csv"})


@router.post("/segments", status_code=201)
def save_segment(project_id_or_slug: str, data: dict,
                 identity: AuthIdentity = Depends(get_current_identity),
                 ps: ProjectService = Depends(get_project_service),
                 session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return svc.save_segment(session, p.id, data.get("name","segment"),
                            data.get("filters", {}))


@router.get("/segments")
def list_segments(project_id_or_slug: str,
                  identity: AuthIdentity = Depends(get_current_identity),
                  ps: ProjectService = Depends(get_project_service),
                  session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return {"items": svc.list_segments(session, p.id)}


@router.delete("/segments/{sid}")
def delete_segment(project_id_or_slug: str, sid: str,
                   identity: AuthIdentity = Depends(get_current_identity),
                   ps: ProjectService = Depends(get_project_service),
                   session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    if not svc.delete_segment(session, p.id, sid):
        raise HTTPException(404, "segment not found")
    return {"deleted": True}


@router.get("/execution/status")
def exec_status(project_id_or_slug: str,
                identity: AuthIdentity = Depends(get_current_identity),
                ps: ProjectService = Depends(get_project_service),
                session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return {"execution_disabled": svc.execution_disabled(session, p.id),
            "channels": [channels.channel_status("email"),
                         channels.channel_status("log")]}


@router.patch("/contacts/{contact_id}/permission")
def set_permission(project_id_or_slug: str, contact_id: str,
                   data: PermissionIn,
                   identity: AuthIdentity = Depends(get_current_identity),
                   ps: ProjectService = Depends(get_project_service),
                   session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    ct = svc.set_contact_permission(session, p.id, contact_id,
                                    data.model_dump())
    if not ct:
        raise HTTPException(404, "contact not found")
    return {"id": ct.id, "permission": (ct.metadata_json or {}).get("permission")}


@router.post("/experiments", status_code=201)
def create_experiment(project_id_or_slug: str, data: ExperimentIn,
                      identity: AuthIdentity = Depends(get_current_identity),
                      ps: ProjectService = Depends(get_project_service),
                      session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    e = svc.create_experiment(session, p.id, data.model_dump())
    return {"id": e.id, "name": e.name, "status": e.status,
            "variants": e.variants}


@router.get("/plan")
def plan(project_id_or_slug: str,
         identity: AuthIdentity = Depends(get_current_identity),
         ps: ProjectService = Depends(get_project_service),
         session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return planning.plan_campaigns(session, p.id)


class ContentIn(BaseModel):
    draft_type: str = "intro"
    contact_id: Optional[str] = None
    use_llm: bool = True


@router.post("/campaigns/{cid}/content", status_code=201)
def gen_content(project_id_or_slug: str, cid: str, data: ContentIn,
                identity: AuthIdentity = Depends(get_current_identity),
                ps: ProjectService = Depends(get_project_service),
                session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return planning.generate_campaign_content(
        session, p.id, cid, draft_type=data.draft_type,
        contact_id=data.contact_id, use_llm=data.use_llm)


@router.get("/approvals")
def list_approvals(project_id_or_slug: str,
                   identity: AuthIdentity = Depends(get_current_identity),
                   ps: ProjectService = Depends(get_project_service),
                   session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    from app.database.models import CampaignApproval
    rows = session.execute(select(CampaignApproval).where(
        CampaignApproval.project_id == p.id)
        .order_by(CampaignApproval.created_at.desc()).limit(100)
    ).scalars().all()
    return {"items": [_aout(a) for a in rows], "total": len(rows)}


@router.get("/experiments")
def list_experiments(project_id_or_slug: str,
                     identity: AuthIdentity = Depends(get_current_identity),
                     ps: ProjectService = Depends(get_project_service),
                     session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    from app.database.models import GrowthExperiment
    rows = session.execute(select(GrowthExperiment).where(
        GrowthExperiment.project_id == p.id)
        .order_by(GrowthExperiment.created_at.desc()).limit(100)
    ).scalars().all()
    return {"items": [{"id": e.id, "name": e.name, "status": e.status,
                       "campaign_id": e.campaign_id,
                       "variants": e.variants}
                      for e in rows], "total": len(rows)}


@router.get("/experiments/{eid}/assign/{key}")
def assign_variant(project_id_or_slug: str, eid: str, key: str,
                   identity: AuthIdentity = Depends(get_current_identity),
                   ps: ProjectService = Depends(get_project_service),
                   session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    v = svc.assign_variant(session, p.id, eid, key)
    if v is None:
        raise HTTPException(404, "not found")
    return {"variant": v}


@router.get("/experiments/{eid}/metrics")
def exp_metrics(project_id_or_slug: str, eid: str,
                identity: AuthIdentity = Depends(get_current_identity),
                ps: ProjectService = Depends(get_project_service),
                session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    m = svc.experiment_metrics(session, p.id, eid)
    if m is None:
        raise HTTPException(404, "not found")
    return m


# ── Webhook event ingestion (token-gated, dedup'd) ────────────────────────

import os as _os  # noqa: E402
import hmac as _hmac  # noqa: E402


@router.post("/webhooks/events/{token}")
def ingest_event(token: str, payload: dict,
                 project_id_or_slug: str,
                 session: Session = Depends(get_db_session)):
    """Accept provider events only with a valid shared-secret token.

    Token = HMAC of 'campaign-webhook' keyed by UGA_WEBHOOK_SECRET.
    Without a configured secret the endpoint rejects everything.
    """
    secret = _os.environ.get("UGA_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(503, "webhook not configured")
    expected = _hmac.new(secret.encode(), b"campaign-webhook",
                         "sha256").hexdigest()
    if not _hmac.compare_digest(token, expected):
        raise HTTPException(401, "invalid token")
    # resolve project from payload or query
    pid = payload.get("project_id") or project_id_or_slug
    if not pid:
        raise HTTPException(422, "project_id required")
    from app.database.models import Project as _P
    proj = session.execute(select(_P).where(
        (_P.id == pid) | (_P.slug == pid))).scalar_one_or_none()
    if not proj:
        raise HTTPException(404, "project not found")
    from app.database.models import CampaignEvent as _CE
    # timestamp validation: reject events older than 10 minutes
    import time as _t
    ts = payload.get("timestamp")
    if ts is not None:
        try:
            evt_ts = float(ts)
            if evt_ts > 1e12:  # ms epoch
                evt_ts /= 1000
            if abs(_t.time() - evt_ts) > 600:
                raise HTTPException(400, "event timestamp expired")
        except (TypeError, ValueError):
            raise HTTPException(400, "invalid timestamp")
    peid = payload.get("provider_event_id") or payload.get("id")
    dup = peid and session.execute(select(_CE.id).where(
        _CE.provider_event_id == peid,
        _CE.event_type == payload.get("event_type", "event"))).first()
    if dup:
        return {"status": "duplicate"}
    ev = _CE(project_id=proj.id,
             campaign_id=payload.get("campaign_id"),
             recipient_id=payload.get("recipient_id"),
             event_type=(payload.get("event_type") or "event")[:40],
             provider_event_id=peid,
             payload=payload)
    session.add(ev)
    session.commit()

    # Process event for suppressions and recipient state updates
    from app.services.campaigns import process_campaign_event
    process_result = process_campaign_event(session, proj.id, payload)

    return {"status": "recorded", "id": ev.id, "processing": process_result}
