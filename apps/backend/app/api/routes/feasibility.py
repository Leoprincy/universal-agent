"""Stage 13.6 feasibility & risk assessment API routes."""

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
from app.database.models import FeasibilityAssessment, FeasibilityRun
from app.intelligence.feasibility import (
    list_assessments,
    set_assessment_status,
)
from app.schemas.job import JobCreate
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()

FeasibilityOutcome = Literal[
    "feasible", "feasible_with_conditions", "high_risk",
    "not_feasible", "insufficient_information",
]
AssessmentStatus = Literal["active", "superseded", "dismissed"]


class FeasibilityRunCreate(BaseModel):
    parameters: Optional[dict[str, Any]] = Field(default=None)


class FeasibilityRunResponse(BaseModel):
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


class FeasibilityAssessmentOut(BaseModel):
    id: str
    project_id: str
    run_id: str
    opportunity_id: str
    validation_assessment_id: Optional[str]
    outcome: str
    status: str
    feasibility_score: Optional[float]
    dimensions: Optional[dict[str, Any]]
    required_resources: Optional[list]
    dependencies: Optional[list]
    implementation_difficulties: Optional[list]
    risk_register: Optional[list]
    scenarios: Optional[dict[str, Any]]
    financial_data_note: Optional[str]
    conditions: Optional[list]
    reasoning: Optional[str]
    requires_review: bool
    assessed_by: Optional[str]
    metadata: Optional[dict[str, Any]]
    created_at: Any
    updated_at: Any

    model_config = {"from_attributes": True}


class AssessmentStatusUpdate(BaseModel):
    status: AssessmentStatus


def _run_resp(r: FeasibilityRun) -> FeasibilityRunResponse:
    return FeasibilityRunResponse(
        id=r.id, project_id=r.project_id, job_id=r.job_id, status=r.status,
        parameters=r.parameters_json, stats=r.stats_json, error=r.error,
        created_by=r.created_by, created_at=r.created_at,
        started_at=r.started_at, finished_at=r.finished_at)


def _assess_resp(a: FeasibilityAssessment) -> FeasibilityAssessmentOut:
    return FeasibilityAssessmentOut(
        id=a.id, project_id=a.project_id, run_id=a.run_id,
        opportunity_id=a.opportunity_id,
        validation_assessment_id=a.validation_assessment_id,
        outcome=a.outcome, status=a.status,
        feasibility_score=(float(a.feasibility_score)
                           if a.feasibility_score is not None else None),
        dimensions=a.dimensions,
        required_resources=a.required_resources,
        dependencies=a.dependencies,
        implementation_difficulties=a.implementation_difficulties,
        risk_register=a.risk_register,
        scenarios=a.scenarios,
        financial_data_note=a.financial_data_note,
        conditions=a.conditions,
        reasoning=a.reasoning,
        requires_review=a.requires_review,
        assessed_by=a.assessed_by,
        metadata=a.metadata_json,
        created_at=a.created_at, updated_at=a.updated_at)


def _get_run(session: Session, run_id: str,
             project_id: str) -> FeasibilityRun:
    run = session.scalar(
        select(FeasibilityRun).where(
            (FeasibilityRun.id == run_id)
            & (FeasibilityRun.project_id == project_id)))
    if not run:
        raise NotFoundError("feasibility run not found")
    return run


def _get_assessment(session: Session, aid: str,
                    project_id: str) -> FeasibilityAssessment:
    a = session.scalar(
        select(FeasibilityAssessment).where(
            (FeasibilityAssessment.id == aid)
            & (FeasibilityAssessment.project_id == project_id)))
    if not a:
        raise NotFoundError("feasibility assessment not found")
    return a


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService):
    return project_service.get_project(
        project_id_or_slug, owner=identity.owner)


# ── feasibility runs ──────────────────────────────────────────────────────

@router.post("/feasibility-runs",
             response_model=FeasibilityRunResponse,
             status_code=status.HTTP_201_CREATED)
def create_feasibility_run(
    project_id_or_slug: str,
    data: Optional[FeasibilityRunCreate] = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = FeasibilityRun(
        id=str(uuid.uuid4()), project_id=project.id, status="pending",
        parameters_json=(data.parameters if data else None),
        created_by=identity.owner)
    session.add(run)
    session.flush()
    job = JobService(session, queue).create_job(
        JobCreate(job_type="feasibility.run",
                  payload={"run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/feasibility-runs", response_model=dict)
def list_feasibility_runs(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    base = select(FeasibilityRun).where(
        FeasibilityRun.project_id == project.id)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(FeasibilityRun.created_at.desc())
        .offset(offset).limit(limit)).all()
    return {"items": [_run_resp(r).model_dump() for r in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/feasibility-runs/{run_id}",
            response_model=FeasibilityRunResponse)
def get_feasibility_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _run_resp(_get_run(session, run_id, project.id))


# ── feasibility assessments ───────────────────────────────────────────────

@router.get("/feasibility-assessments", response_model=dict)
def list_feasibility_assessments(
    project_id_or_slug: str,
    opportunity_id: Optional[str] = Query(default=None),
    outcome: Optional[FeasibilityOutcome] = Query(default=None),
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


@router.get("/feasibility-assessments/{assessment_id}",
            response_model=FeasibilityAssessmentOut)
def get_feasibility_assessment(
    project_id_or_slug: str, assessment_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _assess_resp(_get_assessment(session, assessment_id, project.id))


@router.patch("/feasibility-assessments/{assessment_id}",
              response_model=FeasibilityAssessmentOut)
def update_feasibility_status(
    project_id_or_slug: str, assessment_id: str,
    data: AssessmentStatusUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    a = _get_assessment(session, assessment_id, project.id)
    try:
        set_assessment_status(session, a, data.status)
    except ValueError as exc:
        raise NotFoundError(str(exc))
    session.commit()
    session.refresh(a)
    return _assess_resp(a)
