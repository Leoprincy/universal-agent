"""Stage 13.4 pathway analysis + pathway option API routes."""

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
from app.database.models import PathwayAnalysisRun, PathwayOption
from app.schemas.job import JobCreate
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()

PathwayType = Literal[
    "business_model", "distribution", "acquisition", "provider",
    "operations", "eligibility", "cost_saving",
]
PathwayStatus = Literal["proposed", "selected", "rejected", "archived"]


class PathwayRunCreate(BaseModel):
    parameters: Optional[dict[str, Any]] = Field(default=None)


class PathwayRunResponse(BaseModel):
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


class PathwayOptionOut(BaseModel):
    id: str
    project_id: str
    run_id: Optional[str]
    opportunity_id: Optional[str]
    title: str
    description: str
    pathway_type: str
    estimated_cost: Optional[str]
    complexity: Optional[str]
    time_to_value: Optional[str]
    scalability: Optional[str]
    risk: Optional[str]
    potential_value: Optional[str]
    prerequisites: Optional[list]
    missing_information: Optional[list]
    advantages: Optional[list]
    disadvantages: Optional[list]
    dependencies: Optional[list]
    is_recommended: bool
    recommendation_reasoning: Optional[str]
    confidence: Optional[float]
    status: str
    metadata: Optional[dict[str, Any]]
    created_at: Any
    updated_at: Any

    model_config = {"from_attributes": True}


class PathwayStatusUpdate(BaseModel):
    status: PathwayStatus


def _run_resp(r: PathwayAnalysisRun) -> PathwayRunResponse:
    return PathwayRunResponse(
        id=r.id, project_id=r.project_id, job_id=r.job_id, status=r.status,
        parameters=r.parameters_json, stats=r.stats_json, error=r.error,
        created_by=r.created_by, created_at=r.created_at,
        started_at=r.started_at, finished_at=r.finished_at)


def _opt_resp(o: PathwayOption) -> PathwayOptionOut:
    return PathwayOptionOut(
        id=o.id, project_id=o.project_id, run_id=o.run_id,
        opportunity_id=o.opportunity_id, title=o.title,
        description=o.description, pathway_type=o.pathway_type,
        estimated_cost=o.estimated_cost, complexity=o.complexity,
        time_to_value=o.time_to_value, scalability=o.scalability,
        risk=o.risk, potential_value=o.potential_value,
        prerequisites=o.prerequisites,
        missing_information=o.missing_information,
        advantages=o.advantages, disadvantages=o.disadvantages,
        dependencies=o.dependencies, is_recommended=o.is_recommended,
        recommendation_reasoning=o.recommendation_reasoning,
        confidence=(float(o.confidence)
                    if o.confidence is not None else None),
        status=o.status, metadata=o.metadata_json,
        created_at=o.created_at, updated_at=o.updated_at)


def _get_run(session: Session, run_id: str,
             project_id: str) -> PathwayAnalysisRun:
    run = session.scalar(
        select(PathwayAnalysisRun).where(
            (PathwayAnalysisRun.id == run_id)
            & (PathwayAnalysisRun.project_id == project_id)))
    if not run:
        raise NotFoundError("pathway analysis run not found")
    return run


def _get_option(session: Session, oid: str,
                project_id: str) -> PathwayOption:
    o = session.scalar(
        select(PathwayOption).where(
            (PathwayOption.id == oid)
            & (PathwayOption.project_id == project_id)))
    if not o:
        raise NotFoundError("pathway option not found")
    return o


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService):
    return project_service.get_project(
        project_id_or_slug, owner=identity.owner)


# ── analysis runs ─────────────────────────────────────────────────────────

@router.post("/pathway-analysis-runs",
             response_model=PathwayRunResponse,
             status_code=status.HTTP_201_CREATED)
def create_pathway_run(
    project_id_or_slug: str,
    data: Optional[PathwayRunCreate] = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = PathwayAnalysisRun(
        id=str(uuid.uuid4()), project_id=project.id, status="pending",
        parameters_json=(data.parameters if data else None),
        created_by=identity.owner)
    session.add(run)
    session.flush()
    job = JobService(session, queue).create_job(
        JobCreate(job_type="pathway_analysis.run",
                  payload={"run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/pathway-analysis-runs", response_model=dict)
def list_pathway_runs(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    base = select(PathwayAnalysisRun).where(
        PathwayAnalysisRun.project_id == project.id)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(PathwayAnalysisRun.created_at.desc())
        .offset(offset).limit(limit)).all()
    return {"items": [_run_resp(r).model_dump() for r in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/pathway-analysis-runs/{run_id}",
            response_model=PathwayRunResponse)
def get_pathway_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _run_resp(_get_run(session, run_id, project.id))


# ── pathway options ───────────────────────────────────────────────────────

@router.get("/pathway-options", response_model=dict)
def list_pathway_options(
    project_id_or_slug: str,
    run_id: Optional[str] = Query(default=None),
    opportunity_id: Optional[str] = Query(default=None),
    pathway_type: Optional[PathwayType] = Query(default=None),
    recommended_only: bool = Query(default=False),
    status_filter: Optional[PathwayStatus] = Query(
        default=None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    base = select(PathwayOption).where(
        PathwayOption.project_id == project.id)
    if run_id:
        base = base.where(PathwayOption.run_id == run_id)
    if opportunity_id:
        base = base.where(PathwayOption.opportunity_id == opportunity_id)
    if pathway_type:
        base = base.where(PathwayOption.pathway_type == pathway_type)
    if recommended_only:
        base = base.where(PathwayOption.is_recommended.is_(True))
    if status_filter:
        base = base.where(PathwayOption.status == status_filter)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(PathwayOption.created_at.desc())
        .offset(offset).limit(limit)).all()
    return {"items": [_opt_resp(o).model_dump() for o in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/pathway-options/{option_id}",
            response_model=PathwayOptionOut)
def get_pathway_option(
    project_id_or_slug: str, option_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _opt_resp(_get_option(session, option_id, project.id))


@router.patch("/pathway-options/{option_id}",
              response_model=PathwayOptionOut)
def update_pathway_status(
    project_id_or_slug: str, option_id: str,
    data: PathwayStatusUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    o = _get_option(session, option_id, project.id)
    o.status = data.status
    session.commit()
    session.refresh(o)
    return _opt_resp(o)
