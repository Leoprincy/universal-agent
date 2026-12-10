"""Stage 14.4 API routes — security configuration & exposure
assessment.

Endpoints expose the check registry, assessment runs, findings,
per-asset posture and exports. All project resolution goes through
ProjectService (cross-project = 404); authorization enforcement lives
in app/security/configassess.py.
"""

from __future__ import annotations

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
from app.database.models import (
    Project,
    SecurityConfigAssessmentRun,
    SecurityConfigFinding,
    SecurityInventoryAsset,
)
from app.schemas.job import JobCreate
from app.security import configassess as ca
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


def _asset_map(session: Session, ids: set[str]) -> dict[str, Any]:
    if not ids:
        return {}
    rows = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.id.in_(ids))).all()
    return {a.id: a for a in rows}


def _finding_resp(f: SecurityConfigFinding,
                  assets: dict[str, Any]) -> dict[str, Any]:
    a = assets.get(f.asset_id)
    return {
        "id": f.id, "project_id": f.project_id,
        "asset_id": f.asset_id,
        "asset_identifier": a.identifier if a else None,
        "asset_type": a.asset_type if a else None,
        "run_id": f.run_id, "check_id": f.check_id,
        "check_title": f.check_title,
        "result": f.result, "severity": f.severity,
        "confidence": f.confidence, "status": f.status,
        "suppression_reason": f.suppression_reason,
        "detail": f.detail, "evidence": f.evidence_json,
        "remediation": f.remediation, "method": f.method,
        "checked_at": f.checked_at.isoformat()
        if f.checked_at else None,
        "created_at": f.created_at.isoformat()
        if f.created_at else None,
        "updated_at": f.updated_at.isoformat()
        if f.updated_at else None,
    }


def _run_resp(r: SecurityConfigAssessmentRun) -> dict[str, Any]:
    return {
        "id": r.id, "project_id": r.project_id, "scope_id": r.scope_id,
        "job_id": r.job_id,
        "asset_count": len(r.asset_ids_json or []),
        "check_ids": r.check_ids_json,
        "status": r.status, "stats": r.stats_json, "error": r.error,
        "requested_by": r.requested_by,
        "cancel_requested_at": r.cancel_requested_at.isoformat()
        if r.cancel_requested_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "started_at": r.started_at.isoformat()
        if r.started_at else None,
        "finished_at": r.finished_at.isoformat()
        if r.finished_at else None,
    }


# ── check registry ────────────────────────────────────────────────────────


@router.get("/security/config-checks")
def list_config_checks(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
):
    _project(project_id_or_slug, identity, project_service)
    return {"items": ca.list_checks(), "total": len(ca.CHECKS)}


# ── assessment runs ───────────────────────────────────────────────────────


class ConfigAssessIn(BaseModel):
    scope_id: str = Field(min_length=1, max_length=36)
    asset_ids: Optional[list[str]] = Field(
        default=None, max_length=ca.MAX_ASSETS_PER_RUN)
    check_ids: Optional[list[str]] = Field(
        default=None, max_length=ca.MAX_CHECKS_PER_RUN)


@router.post("/security/config-assessments",
             status_code=status.HTTP_201_CREATED)
def create_config_assessment(
    project_id_or_slug: str, data: ConfigAssessIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = ca.request_config_assessment(
        session, project.id, scope_id=data.scope_id,
        asset_ids=data.asset_ids, check_ids=data.check_ids,
        actor=identity.owner)
    if run.status == "authorized":
        job = JobService(session, queue).create_job(
            JobCreate(job_type=ca.CONFIG_RUN_TYPE,
                      payload={"run_id": run.id}, max_attempts=2),
            project_id=project.id, actor=identity.owner)
        run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/security/config-assessments")
def list_config_assessments(
    project_id_or_slug: str,
    run_status: Optional[str] = Query(default=None),
    scope_id: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    q = select(SecurityConfigAssessmentRun).where(
        SecurityConfigAssessmentRun.project_id == project.id)
    if run_status:
        q = q.where(SecurityConfigAssessmentRun.status == run_status)
    if scope_id:
        q = q.where(SecurityConfigAssessmentRun.scope_id == scope_id)
    runs = session.scalars(q.order_by(
        SecurityConfigAssessmentRun.created_at.desc())).all()
    return {"items": [_run_resp(r) for r in runs],
            "total": len(runs)}


@router.get("/security/config-assessments/{run_id}")
def get_config_assessment(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = session.get(SecurityConfigAssessmentRun, run_id)
    if run is None or run.project_id != project.id:
        raise NotFoundError("Config assessment run not found")
    return _run_resp(run)


@router.post("/security/config-assessments/{run_id}/cancel")
def cancel_config_assessment(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = session.get(SecurityConfigAssessmentRun, run_id)
    if run is None or run.project_id != project.id:
        raise NotFoundError("Config assessment run not found")
    ca.cancel_config_assessment(session, run, identity.owner)
    session.commit()
    return _run_resp(run)


# ── findings ──────────────────────────────────────────────────────────────


@router.get("/security/config-findings")
def list_config_findings(
    project_id_or_slug: str,
    asset_id: Optional[str] = Query(default=None),
    check_id: Optional[str] = Query(default=None),
    result: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None,
                                       alias="status"),
    run_id: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None, max_length=200),
    limit: int = Query(default=200, ge=1, le=1000),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    qy = select(SecurityConfigFinding).where(
        SecurityConfigFinding.project_id == project.id)
    if asset_id:
        qy = qy.where(SecurityConfigFinding.asset_id == asset_id)
    if check_id:
        qy = qy.where(SecurityConfigFinding.check_id == check_id)
    if result:
        qy = qy.where(SecurityConfigFinding.result == result)
    if severity:
        qy = qy.where(SecurityConfigFinding.severity == severity)
    if status_filter:
        qy = qy.where(SecurityConfigFinding.status == status_filter)
    if run_id:
        qy = qy.where(SecurityConfigFinding.run_id == run_id)
    if q:
        like = f"%{q.strip()}%"
        qy = qy.where(
            SecurityConfigFinding.check_id.ilike(like)
            | SecurityConfigFinding.detail.ilike(like)
            | SecurityConfigFinding.check_title.ilike(like))
    total = session.scalar(
        select(func.count()).select_from(qy.subquery())) or 0
    rows = session.scalars(qy.order_by(
        SecurityConfigFinding.checked_at.desc().nullslast(),
        SecurityConfigFinding.created_at.desc()).limit(limit)).all()
    assets = _asset_map(session, {f.asset_id for f in rows})
    return {"items": [_finding_resp(f, assets) for f in rows],
            "total": total}


@router.get("/security/config-findings/export")
def export_config_findings(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    rows = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project.id)).all()
    assets = _asset_map(session, {f.asset_id for f in rows})
    return {
        "project_id": project.id,
        "exported_at": ca._now().isoformat(),
        "finding_count": len(rows),
        "findings": [_finding_resp(f, assets) for f in rows],
    }


@router.get("/security/config-findings/{finding_id}")
def get_config_finding(
    project_id_or_slug: str, finding_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    f = session.get(SecurityConfigFinding, finding_id)
    if f is None or f.project_id != project.id:
        raise NotFoundError("Config finding not found")
    return _finding_resp(f, _asset_map(session, {f.asset_id}))


class FindingStatusIn(BaseModel):
    status: str = Field(min_length=1, max_length=20)
    suppression_reason: Optional[str] = Field(
        default=None, max_length=2000)


@router.patch("/security/config-findings/{finding_id}")
def update_config_finding(
    project_id_or_slug: str, finding_id: str, data: FindingStatusIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    f = session.get(SecurityConfigFinding, finding_id)
    if f is None or f.project_id != project.id:
        raise NotFoundError("Config finding not found")
    ca.set_finding_status(
        session, f, status=data.status,
        suppression_reason=data.suppression_reason,
        actor=identity.owner)
    session.commit()
    return _finding_resp(f, _asset_map(session, {f.asset_id}))


# ── posture ───────────────────────────────────────────────────────────────


@router.get("/security/config-posture")
def config_posture(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Per-asset posture: latest result per check, aggregated."""
    project = _project(project_id_or_slug, identity, project_service)
    rows = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project.id)).all()
    assets = _asset_map(session, {f.asset_id for f in rows})
    by_asset: dict[str, dict[str, Any]] = {}
    for f in rows:
        a = by_asset.setdefault(f.asset_id, {
            "asset_id": f.asset_id,
            "asset_identifier": assets[f.asset_id].identifier
            if f.asset_id in assets else None,
            "asset_type": assets[f.asset_id].asset_type
            if f.asset_id in assets else None,
            "checks": {}, "failed": 0, "warning": 0,
            "unable": 0, "passed": 0, "not_applicable": 0,
            "last_checked_at": None,
        })
        a["checks"][f.check_id] = {
            "result": f.result, "severity": f.severity,
            "checked_at": f.checked_at.isoformat()
            if f.checked_at else None,
        }
        key = {"failed": "failed", "warning": "warning",
               "unable_to_verify": "unable",
               "passed": "passed",
               "not_applicable": "not_applicable"}.get(f.result)
        if key:
            a[key] += 1
        ts = f.checked_at.isoformat() if f.checked_at else None
        if ts and (a["last_checked_at"] is None
                   or ts > a["last_checked_at"]):
            a["last_checked_at"] = ts
    return {"items": list(by_asset.values()),
            "total": len(by_asset)}
