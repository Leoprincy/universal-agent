"""Stage 12 — Growth loop API."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencies import (AuthIdentity, get_current_identity,
                                  get_db_session, get_job_service,
                                  get_project_service)
from app.services.job import JobService
from app.api.routes.campaigns import _p
from app.database.models import GrowthCycle, GrowthLoop
from app.intelligence import loop as lp_svc
from app.services.project import ProjectService
from sqlalchemy import select

router = APIRouter(prefix="/projects/{project_id_or_slug}",
                   tags=["growth-loops"])


def _loop_dict(l: GrowthLoop) -> dict:
    return {"id": l.id, "name": l.name, "objective": l.objective,
            "target_outcome": l.target_outcome, "status": l.status,
            "mode": l.mode, "cycle_interval_hours": l.cycle_interval_hours,
            "max_cycles": l.max_cycles, "cycles_run": l.cycles_run,
            "stop_reason": l.stop_reason,
            "last_cycle_at": l.last_cycle_at.isoformat()
            if l.last_cycle_at else None,
            "next_cycle_at": l.next_cycle_at.isoformat()
            if l.next_cycle_at else None}


def _cycle_dict(c: GrowthCycle) -> dict:
    return {"id": c.id, "loop_id": c.loop_id,
            "cycle_number": c.cycle_number, "status": c.status,
            "observation": c.observation, "diagnoses": c.diagnoses,
            "decision": c.decision, "actions": c.actions,
            "measurement": c.measurement, "learnings": c.learnings,
            "error": c.error,
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "completed_at": c.completed_at.isoformat()
            if c.completed_at else None}


class LoopIn(BaseModel):
    name: str
    objective: str
    target_outcome: Optional[str] = None
    mode: str = "observe_only"
    cycle_interval_hours: int = 24
    max_cycles: Optional[int] = None


@router.get("/loops")
def list_loops(project_id_or_slug: str,
               identity: AuthIdentity = Depends(get_current_identity),
               ps: ProjectService = Depends(get_project_service),
               session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return {"items": [_loop_dict(l) for l in
                      lp_svc.list_loops(session, p.id)]}


@router.post("/loops", status_code=201)
def create_loop(project_id_or_slug: str, data: LoopIn,
                identity: AuthIdentity = Depends(get_current_identity),
                ps: ProjectService = Depends(get_project_service),
                session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    try:
        l = lp_svc.create_loop(session, p.id, data.name, data.objective,
                               data.target_outcome, data.mode,
                               data.cycle_interval_hours, data.max_cycles)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _loop_dict(l)


@router.post("/loops/{lid}/transition")
def transition_loop(project_id_or_slug: str, lid: str,
                    to: str,
                    identity: AuthIdentity = Depends(get_current_identity),
                    ps: ProjectService = Depends(get_project_service),
                    session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    l, err = lp_svc.transition_loop(session, p.id, lid, to,
                                    actor=identity.owner)
    if err:
        raise HTTPException(400, err)
    return _loop_dict(l)


@router.post("/loops/{lid}/cycle")
def run_cycle(project_id_or_slug: str, lid: str,
              identity: AuthIdentity = Depends(get_current_identity),
              ps: ProjectService = Depends(get_project_service),
              session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    try:
        c = lp_svc.run_cycle(session, p.id, lid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _cycle_dict(c)


@router.get("/loops/{lid}/cycles")
def list_cycles(project_id_or_slug: str, lid: str, limit: int = 50,
                identity: AuthIdentity = Depends(get_current_identity),
                ps: ProjectService = Depends(get_project_service),
                session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return {"items": [_cycle_dict(c) for c in
                      lp_svc.list_cycles(session, p.id, lid, limit)]}


@router.get("/growth-killswitch")
def get_killswitch(project_id_or_slug: str,
                   identity: AuthIdentity = Depends(get_current_identity),
                   ps: ProjectService = Depends(get_project_service),
                   session: Session = Depends(get_db_session)):
    import os
    p = _p(project_id_or_slug, identity, ps)
    proj = session.get(__import__("app.database.models",
                   fromlist=["Project"]).Project, p.id)
    meta = (proj.metadata_json or {}) if proj else {}
    return {"global_env_disabled": os.getenv(
                "UGA_GROWTH_LOOP_DISABLED", "").lower() in ("1","true"),
            "project_disabled": bool(meta.get("growth_loop_disabled"))}


@router.post("/growth-killswitch")
def set_killswitch(project_id_or_slug: str, disabled: bool,
                   identity: AuthIdentity = Depends(get_current_identity),
                   ps: ProjectService = Depends(get_project_service),
                   session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    from app.database.models import Project
    proj = session.get(Project, p.id)
    meta = dict(proj.metadata_json or {})
    meta["growth_loop_disabled"] = disabled
    proj.metadata_json = meta
    session.commit()
    return {"project_disabled": disabled}


# ── Action approvals ───────────────────────────────────────────────────────
@router.get("/action-approvals")
def list_action_approvals(project_id_or_slug: str,
                          identity: AuthIdentity = Depends(get_current_identity),
                          ps: ProjectService = Depends(get_project_service),
                          session: Session = Depends(get_db_session)):
    from app.database.models import GrowthActionAudit
    from sqlalchemy import select
    p = _p(project_id_or_slug, identity, ps)
    rows = session.execute(select(GrowthActionAudit).where(
        GrowthActionAudit.project_id == p.id,
        GrowthActionAudit.approval_status == "pending")).scalars().all()
    return {"items": [{"id": a.id, "action_type": a.action_type,
                       "cycle_id": a.cycle_id, "loop_id": a.loop_id,
                       "params": a.params, "decision_reason": a.decision_reason,
                       "status": a.status} for a in rows]}


@router.post("/action-approvals/{aid}/decide")
def decide_action_approval(project_id_or_slug: str, aid: str,
                           approve: bool,
                           identity: AuthIdentity = Depends(get_current_identity),
                           ps: ProjectService = Depends(get_project_service),
                           session: Session = Depends(get_db_session),
                           job_service: JobService = Depends(get_job_service)):
    """Approve/reject a pending growth action; approval enqueues real job."""
    from app.database.models import GrowthActionAudit
    from app.intelligence.loop import growth_disabled
    p = _p(project_id_or_slug, identity, ps)
    from sqlalchemy import select as _sel
    a = session.execute(_sel(GrowthActionAudit).where(
        GrowthActionAudit.id == aid).with_for_update()
        ).scalar_one_or_none()
    if not a or a.project_id != p.id:
        raise HTTPException(404, "action not found")
    if a.approval_status != "pending":
        raise HTTPException(400, f"not pending: {a.approval_status}")
    a.approver = identity.owner
    a.checks = dict(a.checks or {})
    a.checks["decided_at"] = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc).isoformat()
    if not approve:
        a.approval_status = "rejected"
        a.status = "cancelled"
        session.commit()
        return {"id": a.id, "approval_status": "rejected"}
    # kill switch recheck at execution time — before consuming the approval
    # so a blocked action stays pending and can be decided again later
    disabled = growth_disabled(session, p.id)
    if disabled:
        a.status = "blocked"
        a.error = disabled
        session.commit()
        raise HTTPException(403, disabled)
    a.approval_status = "approved"
    # dispatch real handler via existing job infra
    jtype = {"run_research": "intelligence.run",
             "discover_prospects_full": "prospecting.run",
             "discover_prospects": "prospecting.run"}.get(
                 a.action_type)
    if not jtype:
        a.status = "blocked"
        a.error = f"no executor for action_type {a.action_type}"
        session.commit()
        return {"id": a.id, "approval_status": "approved",
                "status": "blocked", "error": a.error}
    from app.schemas.job import JobCreate
    run_id = (a.params or {}).get("run_id")
    if jtype == "intelligence.run" and not run_id:
        # create the IntelligenceRun the handler expects
        from app.database.models import IntelligenceRun
        import uuid as _u
        run = IntelligenceRun(
            id=str(_u.uuid4()), project_id=p.id,
            objective=(a.decision_reason or "loop research")[:500],
            parameters_json=a.params or {}, autonomy_level=0,
            provider="mock", status="queued",
            created_by=identity.owner)
        session.add(run); session.flush()
        run_id = run.id
    elif jtype == "prospecting.run" and not run_id:
        from app.database.models import ProspectDiscoveryRun
        import uuid as _u
        tp = (a.params or {}).get("target_profile_id")
        # validate profile belongs to this project before creating run
        if tp:
            from app.database.models import TargetProfile
            prof = session.get(TargetProfile, tp)
            if not prof or prof.project_id != p.id:
                a.status = "blocked"
                a.error = "invalid or cross-project target_profile_id"
                session.commit()
                raise HTTPException(400, "invalid target_profile_id")
        run = ProspectDiscoveryRun(
            id=str(_u.uuid4()), project_id=p.id,
            target_profile_id=tp,
            status="pending", parameters_json=a.params or {},
            created_by=identity.owner)
        session.add(run); session.flush()
        run_id = run.id
    job = job_service.create_job(
        JobCreate(job_type=jtype,
                  payload={"project_id": p.id, "run_id": run_id,
                           "audit_id": a.id,
                           "source_urls": (a.params or {}).get(
                               "source_urls", [])},
                  idempotency_key=f"loopact-{a.id}"),
        project_id=p.id, actor=identity.owner)
    a.status = "queued"
    a.result = {"job_id": job.id, "job_type": jtype}
    session.commit()
    return {"id": a.id, "approval_status": "approved",
            "status": "queued", "job_id": job.id}
