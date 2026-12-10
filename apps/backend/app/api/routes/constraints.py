"""Stage 13.3 constraint discovery + business-constraint API routes."""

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
from app.database.models import BusinessConstraint, ConstraintDiscoveryRun
from app.schemas.job import JobCreate
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()

ConstraintType = Literal[
    "regulatory", "licensing", "platform_policy", "contractual",
    "geographic", "operational", "commercial",
]
Severity = Literal["low", "medium", "high", "critical"]
ConstraintStatus = Literal["active", "needs_review", "verified", "dismissed"]


class ConstraintRunCreate(BaseModel):
    parameters: Optional[dict[str, Any]] = Field(default=None)


class ConstraintRunResponse(BaseModel):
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


class ConstraintOut(BaseModel):
    id: str
    project_id: str
    run_id: Optional[str]
    opportunity_id: Optional[str]
    title: str
    description: str
    constraint_type: str
    jurisdiction: Optional[str]
    source_name: Optional[str]
    source_url: Optional[str]
    severity: str
    confidence: Optional[float]
    validity: str
    exemption_type: str
    exemption_details: Optional[str]
    requires_professional_review: bool
    status: str
    metadata: Optional[dict[str, Any]]
    created_at: Any
    updated_at: Any

    model_config = {"from_attributes": True}


class ConstraintStatusUpdate(BaseModel):
    status: ConstraintStatus


def _run_resp(r: ConstraintDiscoveryRun) -> ConstraintRunResponse:
    return ConstraintRunResponse(
        id=r.id, project_id=r.project_id, job_id=r.job_id, status=r.status,
        parameters=r.parameters_json, stats=r.stats_json, error=r.error,
        created_by=r.created_by, created_at=r.created_at,
        started_at=r.started_at, finished_at=r.finished_at)


def _constraint_resp(c: BusinessConstraint) -> ConstraintOut:
    return ConstraintOut(
        id=c.id, project_id=c.project_id, run_id=c.run_id,
        opportunity_id=c.opportunity_id, title=c.title,
        description=c.description, constraint_type=c.constraint_type,
        jurisdiction=c.jurisdiction, source_name=c.source_name,
        source_url=c.source_url, severity=c.severity,
        confidence=float(c.confidence) if c.confidence is not None else None,
        validity=c.validity, exemption_type=c.exemption_type,
        exemption_details=c.exemption_details,
        requires_professional_review=c.requires_professional_review,
        status=c.status, metadata=c.metadata_json,
        created_at=c.created_at, updated_at=c.updated_at)


def _get_run(session: Session, run_id: str,
             project_id: str) -> ConstraintDiscoveryRun:
    run = session.scalar(
        select(ConstraintDiscoveryRun).where(
            (ConstraintDiscoveryRun.id == run_id)
            & (ConstraintDiscoveryRun.project_id == project_id)))
    if not run:
        raise NotFoundError("constraint discovery run not found")
    return run


def _get_constraint(session: Session, cid: str,
                    project_id: str) -> BusinessConstraint:
    c = session.scalar(
        select(BusinessConstraint).where(
            (BusinessConstraint.id == cid)
            & (BusinessConstraint.project_id == project_id)))
    if not c:
        raise NotFoundError("constraint not found")
    return c


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService):
    return project_service.get_project(
        project_id_or_slug, owner=identity.owner)


# ── discovery runs ────────────────────────────────────────────────────────

@router.post("/constraint-discovery-runs",
             response_model=ConstraintRunResponse,
             status_code=status.HTTP_201_CREATED)
def create_constraint_run(
    project_id_or_slug: str,
    data: Optional[ConstraintRunCreate] = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = ConstraintDiscoveryRun(
        id=str(uuid.uuid4()), project_id=project.id, status="pending",
        parameters_json=(data.parameters if data else None),
        created_by=identity.owner)
    session.add(run)
    session.flush()
    job = JobService(session, queue).create_job(
        JobCreate(job_type="constraint_discovery.run",
                  payload={"run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/constraint-discovery-runs", response_model=dict)
def list_constraint_runs(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    base = select(ConstraintDiscoveryRun).where(
        ConstraintDiscoveryRun.project_id == project.id)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(ConstraintDiscoveryRun.created_at.desc())
        .offset(offset).limit(limit)).all()
    return {"items": [_run_resp(r).model_dump() for r in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/constraint-discovery-runs/{run_id}",
            response_model=ConstraintRunResponse)
def get_constraint_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _run_resp(_get_run(session, run_id, project.id))


# ── constraints ───────────────────────────────────────────────────────────

@router.get("/constraints", response_model=dict)
def list_constraints(
    project_id_or_slug: str,
    constraint_type: Optional[ConstraintType] = Query(default=None),
    severity: Optional[Severity] = Query(default=None),
    status_filter: Optional[ConstraintStatus] = Query(
        default=None, alias="status"),
    jurisdiction: Optional[str] = Query(default=None),
    review_only: bool = Query(default=False),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    base = select(BusinessConstraint).where(
        BusinessConstraint.project_id == project.id)
    if constraint_type:
        base = base.where(
            BusinessConstraint.constraint_type == constraint_type)
    if severity:
        base = base.where(BusinessConstraint.severity == severity)
    if status_filter:
        base = base.where(BusinessConstraint.status == status_filter)
    if jurisdiction:
        base = base.where(
            BusinessConstraint.jurisdiction.ilike(f"%{jurisdiction}%"))
    if review_only:
        base = base.where(
            BusinessConstraint.requires_professional_review.is_(True))
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(BusinessConstraint.created_at.desc())
        .offset(offset).limit(limit)).all()
    return {"items": [_constraint_resp(c).model_dump() for c in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/constraints/{constraint_id}",
            response_model=ConstraintOut)
def get_constraint(
    project_id_or_slug: str, constraint_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _constraint_resp(_get_constraint(
        session, constraint_id, project.id))


@router.patch("/constraints/{constraint_id}",
              response_model=ConstraintOut)
def update_constraint_status(
    project_id_or_slug: str, constraint_id: str,
    data: ConstraintStatusUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    c = _get_constraint(session, constraint_id, project.id)
    c.status = data.status
    session.commit()
    session.refresh(c)
    return _constraint_resp(c)
