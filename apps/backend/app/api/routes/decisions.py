"""Stage 13.7 decision intelligence API routes."""

from __future__ import annotations

import uuid
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity,
    get_current_identity,
    get_db_session,
    get_job_queue,
    get_project_service,
)
from app.core.errors import NotFoundError
from app.database.models import Experiment, OpportunityDecision, DecisionRun
from app.schemas.job import JobCreate
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()

DecisionKind = Literal[
    "pursue", "validate_further", "research_further", "run_experiment",
    "defer", "reject", "escalate_review",
]
ApprovalStatus = Literal["pending", "approved", "rejected", "dismissed"]
RecordStatus = Literal["active", "superseded", "dismissed"]


class DecisionRunCreate(BaseModel):
    parameters: Optional[dict[str, Any]] = Field(default=None)


class DecisionRunResponse(BaseModel):
    id: str
    project_id: str
    job_id: Optional[str] = None
    status: str
    parameters: Optional[dict[str, Any]] = None
    stats: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    created_by: str
    created_at: Any
    started_at: Optional[Any] = None
    finished_at: Optional[Any] = None

    model_config = {"from_attributes": True}


class DecisionOut(BaseModel):
    id: str
    project_id: str
    run_id: str
    opportunity_id: str
    opportunity_title: Optional[str] = None
    decision: str
    approval_status: str
    decided_by_user: Optional[str]
    user_note: Optional[str]
    score: Optional[float]
    score_breakdown: Optional[dict[str, Any]]
    reasoning: Optional[str]
    risk_factors: Optional[list]
    prerequisites: Optional[list]
    next_action: Optional[dict[str, Any]]
    confidence: Optional[float]
    requires_review: bool
    experiment_id: Optional[str]
    experiment_status: Optional[str]
    status: str
    metadata: Optional[dict[str, Any]]
    created_at: Any
    updated_at: Any

    model_config = {"from_attributes": True}


class ApprovalUpdate(BaseModel):
    approval_status: Literal["approved", "rejected", "dismissed"]
    note: Optional[str] = Field(default=None, max_length=2000)


def _run_resp(r: DecisionRun) -> DecisionRunResponse:
    return DecisionRunResponse(
        id=r.id, project_id=r.project_id, job_id=r.job_id, status=r.status,
        parameters=r.parameters_json, stats=r.stats_json, error=r.error,
        created_by=r.created_by, created_at=r.created_at,
        started_at=r.started_at, finished_at=r.finished_at)


def _decision_resp(
    session: Session, d: OpportunityDecision,
) -> DecisionOut:
    from app.database.models import GrowthOpportunity
    opp = session.get(GrowthOpportunity, d.opportunity_id)
    exp_status = None
    if d.experiment_id:
        exp = session.get(Experiment, d.experiment_id)
        exp_status = exp.status if exp else None
    return DecisionOut(
        id=d.id, project_id=d.project_id, run_id=d.run_id,
        opportunity_id=d.opportunity_id,
        opportunity_title=opp.title if opp else None,
        decision=d.decision, approval_status=d.approval_status,
        decided_by_user=d.decided_by_user, user_note=d.user_note,
        score=(float(d.score) if d.score is not None else None),
        score_breakdown=d.score_breakdown, reasoning=d.reasoning,
        risk_factors=d.risk_factors, prerequisites=d.prerequisites,
        next_action=d.next_action,
        confidence=(float(d.confidence)
                    if d.confidence is not None else None),
        requires_review=d.requires_review,
        experiment_id=d.experiment_id, experiment_status=exp_status,
        status=d.status, metadata=d.metadata_json,
        created_at=d.created_at, updated_at=d.updated_at)


def _get_run(session: Session, run_id: str,
             project_id: str) -> DecisionRun:
    run = session.scalar(
        select(DecisionRun).where(
            (DecisionRun.id == run_id)
            & (DecisionRun.project_id == project_id)))
    if not run:
        raise NotFoundError("decision run not found")
    return run


def _get_decision(session: Session, did: str,
                  project_id: str) -> OpportunityDecision:
    d = session.scalar(
        select(OpportunityDecision).where(
            (OpportunityDecision.id == did)
            & (OpportunityDecision.project_id == project_id)))
    if not d:
        raise NotFoundError("opportunity decision not found")
    return d


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService):
    return project_service.get_project(
        project_id_or_slug, owner=identity.owner)


# ── decision runs ─────────────────────────────────────────────────────────

@router.post("/decision-runs",
             response_model=DecisionRunResponse,
             status_code=status.HTTP_201_CREATED)
def create_decision_run(
    project_id_or_slug: str,
    data: Optional[DecisionRunCreate] = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = DecisionRun(
        id=str(uuid.uuid4()), project_id=project.id, status="pending",
        parameters_json=(data.parameters if data else None),
        created_by=identity.owner)
    session.add(run)
    session.flush()
    job = JobService(session, queue).create_job(
        JobCreate(job_type="decision.run",
                  payload={"run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/decision-runs", response_model=dict)
def list_decision_runs(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    base = select(DecisionRun).where(
        DecisionRun.project_id == project.id)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(DecisionRun.created_at.desc())
        .offset(offset).limit(limit)).all()
    return {"items": [_run_resp(r).model_dump() for r in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/decision-runs/{run_id}",
            response_model=DecisionRunResponse)
def get_decision_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _run_resp(_get_run(session, run_id, project.id))


# ── decisions ─────────────────────────────────────────────────────────────

@router.get("/opportunity-decisions", response_model=dict)
def list_opportunity_decisions(
    project_id_or_slug: str,
    opportunity_id: Optional[str] = Query(default=None),
    decision: Optional[DecisionKind] = Query(default=None),
    approval_status: Optional[ApprovalStatus] = Query(default=None),
    record_status: Optional[RecordStatus] = Query(
        default=None, alias="status"),
    run_id: Optional[str] = Query(default=None),
    min_score: Optional[float] = Query(default=None, ge=0, le=1),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    from app.intelligence.decisions import list_decisions
    project = _project(project_id_or_slug, identity, project_service)
    items, total = list_decisions(
        session, project.id,
        opportunity_id=opportunity_id, decision=decision,
        approval_status=approval_status, status=record_status,
        run_id=run_id, min_score=min_score,
        limit=limit, offset=offset)
    return {"items": [_decision_resp(session, d).model_dump()
                      for d in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/opportunity-decisions/{decision_id}",
            response_model=DecisionOut)
def get_opportunity_decision(
    project_id_or_slug: str, decision_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _decision_resp(
        session, _get_decision(session, decision_id, project.id))


@router.patch("/opportunity-decisions/{decision_id}",
              response_model=DecisionOut)
def update_decision_approval(
    project_id_or_slug: str, decision_id: str,
    data: ApprovalUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Record the USER approval decision — separate from the system
    recommendation. Never launches campaigns or spends money."""
    from app.intelligence.decisions import set_approval
    project = _project(project_id_or_slug, identity, project_service)
    d = _get_decision(session, decision_id, project.id)
    try:
        set_approval(session, d, data.approval_status,
                     actor=identity.owner, note=data.note)
    except ValueError as exc:
        raise NotFoundError(str(exc))
    session.commit()
    session.refresh(d)
    return _decision_resp(session, d)
