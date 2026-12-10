"""Stage 14.8 API routes — defensive workflows, bounded autonomy,
human approvals and security reports.

Workflows orchestrate the Stage 14.2–14.7 services through the job
queue; every step revalidates authorization at execution time.
Autonomy policies and approvals are project-scoped and audited.
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity,
    get_current_identity,
    get_db_session,
    get_job_queue,
    get_project_service,
)
from app.core.errors import NotFoundError
from app.database.models import (
    Project,
    SecurityApproval,
    SecurityAutonomyPolicy,
    SecurityReport,
    SecurityWorkflow,
    SecurityWorkflowStep,
)
from app.schemas.job import JobCreate
from app.security import report as rep
from app.security import workflow as wf
from app.security.workflow_handlers import SUGGEST_JOB_TYPE
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService) -> Project:
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    if not project:
        raise NotFoundError("Project not found")
    return project


def _wf_resp(w: SecurityWorkflow) -> dict[str, Any]:
    return {
        "id": w.id, "project_id": w.project_id,
        "scope_id": w.scope_id, "name": w.name,
        "autonomy_level": w.autonomy_level,
        "steps": w.steps_json, "params": w.params_json,
        "status": w.status, "current_step": w.current_step,
        "stats": w.stats_json, "report_id": w.report_id,
        "job_id": w.job_id, "requested_by": w.requested_by,
        "cancel_requested_at": (w.cancel_requested_at.isoformat()
                                if w.cancel_requested_at else None),
        "started_at": (w.started_at.isoformat()
                       if w.started_at else None),
        "finished_at": (w.finished_at.isoformat()
                        if w.finished_at else None),
        "created_at": w.created_at.isoformat() if w.created_at else None,
    }


def _step_resp(s: SecurityWorkflowStep) -> dict[str, Any]:
    return {
        "id": s.id, "workflow_id": s.workflow_id, "seq": s.seq,
        "step": s.step, "status": s.status, "run_id": s.run_id,
        "run_type": s.run_type, "detail": s.detail_json,
        "error": s.error,
        "started_at": (s.started_at.isoformat()
                       if s.started_at else None),
        "finished_at": (s.finished_at.isoformat()
                        if s.finished_at else None),
    }


def _approval_resp(a: SecurityApproval) -> dict[str, Any]:
    return {
        "id": a.id, "project_id": a.project_id,
        "approval_type": a.approval_type, "status": a.status,
        "summary": a.summary, "payload": a.payload_json,
        "requested_by": a.requested_by, "decided_by": a.decided_by,
        "decided_at": (a.decided_at.isoformat()
                       if a.decided_at else None),
        "decision_reason": a.decision_reason,
        "expires_at": (a.expires_at.isoformat()
                       if a.expires_at else None),
        "created_at": a.created_at.isoformat()
        if a.created_at else None,
    }


def _report_resp(r: SecurityReport) -> dict[str, Any]:
    return {
        "id": r.id, "project_id": r.project_id,
        "scope_id": r.scope_id, "workflow_id": r.workflow_id,
        "title": r.title, "status": r.status,
        "generated_by": r.generated_by,
        "created_at": r.created_at.isoformat()
        if r.created_at else None,
    }


def _get_report(session: Session, project_id: str,
                report_id: str) -> SecurityReport:
    r = session.get(SecurityReport, report_id)
    if r is None or r.project_id != project_id:
        raise NotFoundError("Report not found")
    return r


# ── request/response models ────────────────────────────────────────────────


class WorkflowCreate(BaseModel):
    scope_id: Optional[str] = None
    steps: Optional[list[str]] = None
    params: Optional[dict[str, Any]] = None
    name: str = Field(default="defensive-workflow", max_length=200)
    autonomy_level: Optional[str] = None


class WorkflowCancel(BaseModel):
    pass


class AutonomyUpdate(BaseModel):
    level: str
    allowed_steps: Optional[list[str]] = None
    limits: Optional[dict[str, int]] = None


class ApprovalCreate(BaseModel):
    approval_type: str
    summary: str = Field(min_length=1, max_length=500)
    payload: Optional[dict[str, Any]] = None
    ttl_hours: int = Field(default=72, ge=1, le=24 * 30)


class ApprovalDecision(BaseModel):
    decision: str
    reason: Optional[str] = None


class ReportCreate(BaseModel):
    scope_id: Optional[str] = None
    workflow_id: Optional[str] = None
    title: Optional[str] = Field(default=None, max_length=200)


# ── autonomy policy ────────────────────────────────────────────────────────


@router.get("/security/autonomy")
def get_autonomy(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    pol = wf.get_autonomy_policy(session, project.id)
    return {
        "project_id": project.id,
        "level": pol.level if pol else "manual",
        "allowed_steps": (pol.allowed_steps_json
                          if pol else None),
        "limits": (pol.limits_json if pol else None),
        "updated_by": pol.updated_by if pol else None,
        "steps": list(wf.STEPS),
        "levels": list(wf.AUTONOMY_LEVELS),
    }


@router.put("/security/autonomy")
def put_autonomy(
    project_id_or_slug: str,
    body: AutonomyUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    pol = wf.set_autonomy_policy(
        session, project.id, level=body.level,
        allowed_steps=body.allowed_steps, limits=body.limits,
        actor=identity.owner)
    session.commit()
    return {
        "project_id": project.id, "level": pol.level,
        "allowed_steps": pol.allowed_steps_json,
        "limits": pol.limits_json,
    }


@router.get("/security/autonomy/suggest")
def autonomy_suggest(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Assisted-level recommendation for the next defensive operation."""
    project = _project(project_id_or_slug, identity, project_service)
    return wf.suggest_next_operation(session, project.id)


# ── approvals ──────────────────────────────────────────────────────────────


@router.get("/security/approvals")
def list_approvals(
    project_id_or_slug: str,
    approval_status: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    q = select(SecurityApproval).where(
        SecurityApproval.project_id == project.id)
    if approval_status:
        q = q.where(SecurityApproval.status == approval_status)
    rows = session.scalars(
        q.order_by(SecurityApproval.created_at.desc())
        .limit(200)).all()
    return {"items": [_approval_resp(a) for a in rows]}


@router.post("/security/approvals",
             status_code=status.HTTP_201_CREATED)
def create_approval(
    project_id_or_slug: str,
    body: ApprovalCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    ap = wf.request_approval(
        session, project.id, approval_type=body.approval_type,
        summary=body.summary, payload=body.payload,
        requested_by=identity.owner, ttl_hours=body.ttl_hours)
    session.commit()
    return _approval_resp(ap)


@router.post("/security/approvals/{approval_id}/decide")
def decide_approval(
    project_id_or_slug: str,
    approval_id: str,
    body: ApprovalDecision,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    ap = wf.decide_approval(
        session, approval_id, project.id, decision=body.decision,
        actor=identity.owner, reason=body.reason)
    session.commit()
    return _approval_resp(ap)


# ── workflows ──────────────────────────────────────────────────────────────


@router.post("/security/workflows",
             status_code=status.HTTP_201_CREATED)
def create_workflow(
    project_id_or_slug: str,
    body: WorkflowCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    w = wf.request_workflow(
        session, project.id, scope_id=body.scope_id,
        steps=body.steps, params=body.params, name=body.name,
        autonomy_level=body.autonomy_level,
        unattended=False, actor=identity.owner)
    job = JobService(session, queue).create_job(
        JobCreate(job_type=wf.WORKFLOW_JOB_TYPE,
                  payload={"workflow_id": w.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    w.job_id = job.id
    session.commit()
    return {"workflow": _wf_resp(w), "job_id": job.id}


@router.get("/security/workflows")
def list_workflows(
    project_id_or_slug: str,
    workflow_status: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    rows = wf.list_workflows(session, project.id,
                             status=workflow_status)
    return {"items": [_wf_resp(w) for w in rows]}


@router.get("/security/workflows/{workflow_id}")
def get_workflow(
    project_id_or_slug: str,
    workflow_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    w = wf.get_workflow(session, project.id, workflow_id)
    return {"workflow": _wf_resp(w),
            "steps": [_step_resp(s)
                      for s in wf.list_steps(session, w.id)]}


@router.post("/security/workflows/{workflow_id}/cancel")
def cancel_workflow(
    project_id_or_slug: str,
    workflow_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    w = wf.get_workflow(session, project.id, workflow_id)
    wf.cancel_workflow(session, w, identity.owner)
    session.commit()
    return _wf_resp(w)


@router.post("/security/workflows/{workflow_id}/resume")
def resume_workflow(
    project_id_or_slug: str,
    workflow_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    """Resume a workflow paused at awaiting_approval (or retry a
    failed/pending one). Execution is idempotent — finished steps are
    skipped."""
    project = _project(project_id_or_slug, identity, project_service)
    w = wf.get_workflow(session, project.id, workflow_id)
    if w.status not in ("awaiting_approval", "pending", "failed",
                        "partial"):
        from app.core.errors import ConflictError
        raise ConflictError(
            f"Cannot resume workflow in status '{w.status}'",
            code="invalid_workflow_transition")
    if w.status == "awaiting_approval":
        w.status = "pending"
    job = JobService(session, queue).create_job(
        JobCreate(job_type=wf.WORKFLOW_JOB_TYPE,
                  payload={"workflow_id": w.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    w.job_id = job.id
    session.commit()
    return {"workflow": _wf_resp(w), "job_id": job.id}


@router.post("/security/workflows/run-suggested",
             status_code=status.HTTP_202_ACCEPTED)
def run_suggested_workflow(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    """Queue the autonomous suggestion evaluator. It only materializes
    a workflow when the project autonomy policy is ``pre_authorized``;
    the same job type can be scheduled via the generic schedules API."""
    project = _project(project_id_or_slug, identity, project_service)
    pol = wf.get_autonomy_policy(session, project.id)
    if not pol or pol.level != "pre_authorized":
        from app.core.errors import ConflictError
        raise ConflictError(
            "Autonomous runs require autonomy level 'pre_authorized'",
            code="autonomy_not_permitted")
    job = JobService(session, queue).create_job(
        JobCreate(job_type=SUGGEST_JOB_TYPE, payload={},
                  max_attempts=1),
        project_id=project.id, actor=identity.owner)
    session.commit()
    return {"job_id": job.id,
            "note": "worker evaluates the suggestion; a workflow is "
                    "created only if policy and scope checks pass"}


# ── reports ────────────────────────────────────────────────────────────────


@router.post("/security/reports",
             status_code=status.HTTP_201_CREATED)
def create_report(
    project_id_or_slug: str,
    body: ReportCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    r = rep.generate_report(
        session, project.id, scope_id=body.scope_id,
        workflow_id=body.workflow_id, title=body.title,
        actor=identity.owner)
    session.commit()
    return {"report": _report_resp(r), "report_json": r.report_json}


@router.get("/security/reports")
def list_reports(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    rows = session.scalars(
        select(SecurityReport).where(
            SecurityReport.project_id == project.id)
        .order_by(SecurityReport.created_at.desc())
        .limit(100)).all()
    return {"items": [_report_resp(r) for r in rows]}


@router.get("/security/reports/{report_id}")
def get_report(
    project_id_or_slug: str,
    report_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    r = _get_report(session, project.id, report_id)
    return {"report": _report_resp(r), "report_json": r.report_json}


@router.get("/security/reports/{report_id}/export")
def export_report(
    project_id_or_slug: str,
    report_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    r = _get_report(session, project.id, report_id)
    return Response(
        content=rep.report_markdown(r),
        media_type="text/markdown",
        headers={"Content-Disposition":
                 f'attachment; filename="security-report-{r.id}.md"'})
