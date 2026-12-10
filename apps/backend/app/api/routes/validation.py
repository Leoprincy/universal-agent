"""Stage 13.5 evidence validation + assessment API routes."""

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
from app.database.models import ValidationAssessment, ValidationRun
from app.intelligence.validation import (
    get_assessment,
    list_assessments,
    set_assessment_status,
)
from app.schemas.job import JobCreate
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()

ValidationOutcome = Literal[
    "validated", "partially_validated", "insufficient_evidence",
    "rejected", "needs_review",
]
AssessmentStatus = Literal["active", "superseded", "dismissed"]


class ValidationRunCreate(BaseModel):
    parameters: Optional[dict[str, Any]] = Field(default=None)


class ValidationRunResponse(BaseModel):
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


class AssumptionOut(BaseModel):
    text: str
    status: str
    reason: Optional[str] = None


class ValidationAssessmentOut(BaseModel):
    id: str
    project_id: str
    run_id: str
    opportunity_id: str
    outcome: str
    status: str
    evidence_count: int
    credible_count: int
    fresh_count: int
    independent_sources: int
    duplicate_sources: int
    contradictions: int
    evidence_quality: Optional[float]
    demand_assessment: Optional[str]
    pain_assessment: Optional[str]
    market_relevance: Optional[str]
    assumptions: Optional[list]
    reasoning: Optional[str]
    requires_review: bool
    assessed_by: Optional[str]
    metadata: Optional[dict[str, Any]]
    created_at: Any
    updated_at: Any

    model_config = {"from_attributes": True}


class AssessmentStatusUpdate(BaseModel):
    status: AssessmentStatus


def _run_resp(r: ValidationRun) -> ValidationRunResponse:
    return ValidationRunResponse(
        id=r.id, project_id=r.project_id, job_id=r.job_id, status=r.status,
        parameters=r.parameters_json, stats=r.stats_json, error=r.error,
        created_by=r.created_by, created_at=r.created_at,
        started_at=r.started_at, finished_at=r.finished_at)


def _assess_resp(a: ValidationAssessment) -> ValidationAssessmentOut:
    return ValidationAssessmentOut(
        id=a.id, project_id=a.project_id, run_id=a.run_id,
        opportunity_id=a.opportunity_id, outcome=a.outcome,
        status=a.status,
        evidence_count=a.evidence_count,
        credible_count=a.credible_count,
        fresh_count=a.fresh_count,
        independent_sources=a.independent_sources,
        duplicate_sources=a.duplicate_sources,
        contradictions=a.contradictions,
        evidence_quality=(float(a.evidence_quality)
                          if a.evidence_quality is not None else None),
        demand_assessment=a.demand_assessment,
        pain_assessment=a.pain_assessment,
        market_relevance=a.market_relevance,
        assumptions=a.assumptions,
        reasoning=a.reasoning,
        requires_review=a.requires_review,
        assessed_by=a.assessed_by,
        metadata=a.metadata_json,
        created_at=a.created_at, updated_at=a.updated_at)


def _get_run(session: Session, run_id: str,
             project_id: str) -> ValidationRun:
    run = session.scalar(
        select(ValidationRun).where(
            (ValidationRun.id == run_id)
            & (ValidationRun.project_id == project_id)))
    if not run:
        raise NotFoundError("validation run not found")
    return run


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService):
    return project_service.get_project(
        project_id_or_slug, owner=identity.owner)


# ── validation runs ───────────────────────────────────────────────────────

@router.post("/validation-runs",
             response_model=ValidationRunResponse,
             status_code=status.HTTP_201_CREATED)
def create_validation_run(
    project_id_or_slug: str,
    data: Optional[ValidationRunCreate] = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = ValidationRun(
        id=str(uuid.uuid4()), project_id=project.id, status="pending",
        parameters_json=(data.parameters if data else None),
        created_by=identity.owner)
    session.add(run)
    session.flush()
    job = JobService(session, queue).create_job(
        JobCreate(job_type="validation.run",
                  payload={"run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/validation-runs", response_model=dict)
def list_validation_runs(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    base = select(ValidationRun).where(
        ValidationRun.project_id == project.id)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(ValidationRun.created_at.desc())
        .offset(offset).limit(limit)).all()
    return {"items": [_run_resp(r).model_dump() for r in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/validation-runs/{run_id}",
            response_model=ValidationRunResponse)
def get_validation_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _run_resp(_get_run(session, run_id, project.id))


# ── assessments ───────────────────────────────────────────────────────────

@router.get("/validation-assessments", response_model=dict)
def list_assessments_route(
    project_id_or_slug: str,
    opportunity_id: Optional[str] = Query(default=None),
    outcome: Optional[ValidationOutcome] = Query(default=None),
    assessment_status: Optional[AssessmentStatus] = Query(
        default=None, alias="status"),
    run_id: Optional[str] = Query(default=None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = list_assessments(
        session, project.id,
        opportunity_id=opportunity_id, outcome=outcome,
        status=assessment_status, run_id=run_id,
        limit=limit, offset=offset)
    return {"items": [_assess_resp(a).model_dump() for a in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/validation-assessments/{assessment_id}",
            response_model=ValidationAssessmentOut)
def get_assessment_route(
    project_id_or_slug: str, assessment_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    a = get_assessment(session, assessment_id, project.id)
    if not a:
        raise NotFoundError("validation assessment not found")
    return _assess_resp(a)


@router.patch("/validation-assessments/{assessment_id}",
              response_model=ValidationAssessmentOut)
def update_assessment_status(
    project_id_or_slug: str, assessment_id: str,
    data: AssessmentStatusUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    a = get_assessment(session, assessment_id, project.id)
    if not a:
        raise NotFoundError("validation assessment not found")
    try:
        set_assessment_status(session, a, data.status)
    except ValueError as exc:
        raise NotFoundError(str(exc))
    session.commit()
    session.refresh(a)
    return _assess_resp(a)
