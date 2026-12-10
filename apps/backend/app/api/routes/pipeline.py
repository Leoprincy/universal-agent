"""Stage 13.8 unified opportunity-intelligence pipeline API routes."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity,
    get_current_identity,
    get_db_session,
    get_job_queue,
    get_project_service,
)
from app.core.errors import NotFoundError
from app.database.models import IntelligencePipelineRun
from app.intelligence.pipeline import list_pipeline_runs
from app.schemas.job import JobCreate
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()

PipelineStatus = Literal[
    "pending", "running", "completed", "partially_completed",
    "failed", "cancelled",
]


class PipelineRunCreate(BaseModel):
    parameters: Optional[dict[str, Any]] = Field(default=None)


class PipelineRunResponse(BaseModel):
    id: str
    project_id: str
    job_id: Optional[str] = None
    status: str
    parameters: Optional[dict[str, Any]] = None
    steps: Optional[list[dict[str, Any]]] = None
    stats: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    created_by: str
    created_at: Any
    started_at: Optional[Any] = None
    finished_at: Optional[Any] = None

    model_config = {"from_attributes": True}


def _resp(r: IntelligencePipelineRun) -> PipelineRunResponse:
    return PipelineRunResponse(
        id=r.id, project_id=r.project_id, job_id=r.job_id,
        status=r.status, parameters=r.parameters_json,
        steps=r.steps_json, stats=r.stats_json, error=r.error,
        created_by=r.created_by, created_at=r.created_at,
        started_at=r.started_at, finished_at=r.finished_at)


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    if not project:
        raise NotFoundError("Project not found")
    return project


def _get_run(session: Session, run_id: str,
             project_id: str) -> IntelligencePipelineRun:
    run = session.get(IntelligencePipelineRun, run_id)
    if not run or run.project_id != project_id:
        raise NotFoundError("Pipeline run not found")
    return run


@router.post("/intelligence-pipeline-runs",
             response_model=PipelineRunResponse,
             status_code=status.HTTP_201_CREATED)
def create_pipeline_run(
    project_id_or_slug: str,
    data: Optional[PipelineRunCreate] = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    import uuid
    project = _project(project_id_or_slug, identity, project_service)
    run = IntelligencePipelineRun(
        id=str(uuid.uuid4()), project_id=project.id, status="pending",
        parameters_json=(data.parameters if data else None),
        created_by=identity.owner)
    session.add(run)
    session.flush()
    job = JobService(session, queue).create_job(
        JobCreate(job_type="intelligence_pipeline.run",
                  payload={"pipeline_run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _resp(run)


@router.get("/intelligence-pipeline-runs", response_model=dict)
def get_pipeline_runs(
    project_id_or_slug: str,
    run_status: Optional[PipelineStatus] = Query(default=None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = list_pipeline_runs(
        session, project.id, limit=limit, offset=offset)
    if run_status:
        items = [r for r in items if r.status == run_status]
        total = len(items)
    return {"items": [_resp(r).model_dump() for r in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/intelligence-pipeline-runs/{run_id}",
            response_model=PipelineRunResponse)
def get_pipeline_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _resp(_get_run(session, run_id, project.id))


@router.post("/intelligence-pipeline-runs/{run_id}/cancel",
             response_model=PipelineRunResponse)
def cancel_pipeline_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    """Cancel a pending/running pipeline run.

    Cancels the underlying job (Stage 12 controls) and marks the run
    ``cancelled``; the engine checks the flag between steps and skips
    remaining work. Completed steps are preserved.
    """
    project = _project(project_id_or_slug, identity, project_service)
    run = _get_run(session, run_id, project.id)
    if run.status in ("completed", "partially_completed", "failed",
                      "cancelled"):
        return _resp(run)
    if run.job_id:
        try:
            JobService(session, queue).cancel_job(
                run.job_id, project.id, identity.owner)
        except Exception:
            pass  # job may already be terminal — run flag still applies
    from app.intelligence.pipeline import mark_pipeline_cancelled
    mark_pipeline_cancelled(session, run.id)
    session.refresh(run)
    return _resp(run)
