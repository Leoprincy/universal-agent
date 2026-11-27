"""Stage 13.1 opportunity discovery API routes."""

from __future__ import annotations

import uuid
from typing import Any, Optional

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
from app.database.models import OpportunityDiscoveryRun
from app.schemas.job import JobCreate
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()


class DiscoveryRunCreate(BaseModel):
    parameters: Optional[dict[str, Any]] = Field(default=None)


class DiscoveryRunResponse(BaseModel):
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


def _resp(r: OpportunityDiscoveryRun) -> DiscoveryRunResponse:
    return DiscoveryRunResponse(
        id=r.id, project_id=r.project_id, job_id=r.job_id, status=r.status,
        parameters=r.parameters_json, stats=r.stats_json, error=r.error,
        created_by=r.created_by, created_at=r.created_at,
        started_at=r.started_at, finished_at=r.finished_at)


def _get_run(session: Session, run_id: str,
             project_id: str) -> OpportunityDiscoveryRun:
    run = session.scalar(
        select(OpportunityDiscoveryRun).where(
            (OpportunityDiscoveryRun.id == run_id)
            & (OpportunityDiscoveryRun.project_id == project_id)))
    if not run:
        raise NotFoundError("discovery run not found")
    return run


@router.post("/opportunity-discovery-runs",
             response_model=DiscoveryRunResponse,
             status_code=status.HTTP_201_CREATED)
def create_discovery_run(
    project_id_or_slug: str,
    data: Optional[DiscoveryRunCreate] = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    run = OpportunityDiscoveryRun(
        id=str(uuid.uuid4()), project_id=project.id, status="pending",
        parameters_json=(data.parameters if data else None),
        created_by=identity.owner)
    session.add(run)
    session.flush()
    job = JobService(session, queue).create_job(
        JobCreate(job_type="opportunity_discovery.run",
                  payload={"run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _resp(run)


@router.get("/opportunity-discovery-runs",
            response_model=dict)
def list_discovery_runs(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    base = select(OpportunityDiscoveryRun).where(
        OpportunityDiscoveryRun.project_id == project.id)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(OpportunityDiscoveryRun.created_at.desc())
        .offset(offset).limit(limit)).all()
    return {"items": [_resp(r).model_dump() for r in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/opportunity-discovery-runs/{run_id}",
            response_model=DiscoveryRunResponse)
def get_discovery_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    return _resp(_get_run(session, run_id, project.id))
