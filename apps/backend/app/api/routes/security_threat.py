"""Stage 14.5 API routes — threat & attack-surface intelligence.

Endpoints expose feed status, sync runs, the indicator database,
correlation alerts (with acknowledgement/suppression), attack-surface
exposure analysis and export. All project resolution goes through
ProjectService (cross-project = 404).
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
    SecurityInventoryAsset,
    SecurityThreatAlert,
    SecurityThreatIndicator,
    SecurityThreatSyncRun,
)
from app.schemas.job import JobCreate
from app.security import threatintel as ti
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


def _indicator_resp(i: SecurityThreatIndicator) -> dict[str, Any]:
    return {
        "id": i.id, "project_id": i.project_id,
        "indicator_type": i.indicator_type, "value": i.value,
        "source": i.source, "source_ref": i.source_ref,
        "confidence": i.confidence, "context": i.context_json,
        "published_at": i.published_at.isoformat()
        if i.published_at else None,
        "first_seen_at": i.first_seen_at.isoformat()
        if i.first_seen_at else None,
        "last_seen_at": i.last_seen_at.isoformat()
        if i.last_seen_at else None,
        "expires_at": i.expires_at.isoformat()
        if i.expires_at else None,
        "status": i.status,
        "created_at": i.created_at.isoformat() if i.created_at else None,
    }


def _alert_resp(a: SecurityThreatAlert,
                assets: dict[str, Any]) -> dict[str, Any]:
    asset = assets.get(a.asset_id) if a.asset_id else None
    return {
        "id": a.id, "project_id": a.project_id,
        "indicator_id": a.indicator_id,
        "asset_id": a.asset_id,
        "asset_identifier": asset.identifier if asset else None,
        "asset_type": asset.asset_type if asset else None,
        "finding_id": a.finding_id,
        "component_id": a.component_id,
        "match_type": a.match_type, "severity": a.severity,
        "confidence": a.confidence, "status": a.status,
        "suppression_reason": a.suppression_reason,
        "title": a.title, "detail": a.detail,
        "evidence": a.evidence_json, "source": a.source,
        "run_id": a.run_id,
        "acknowledged_by": a.acknowledged_by,
        "acknowledged_at": a.acknowledged_at.isoformat()
        if a.acknowledged_at else None,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }


def _run_resp(r: SecurityThreatSyncRun) -> dict[str, Any]:
    return {
        "id": r.id, "project_id": r.project_id, "job_id": r.job_id,
        "feeds": r.feeds_json, "status": r.status,
        "stats": r.stats_json, "error": r.error,
        "requested_by": r.requested_by,
        "cancel_requested_at": r.cancel_requested_at.isoformat()
        if r.cancel_requested_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "started_at": r.started_at.isoformat()
        if r.started_at else None,
        "finished_at": r.finished_at.isoformat()
        if r.finished_at else None,
    }


# ── feeds ─────────────────────────────────────────────────────────────────


@router.get("/security/threat/feeds")
def list_threat_feeds(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Feed registry + per-source indicator counts and last sync."""
    project = _project(project_id_or_slug, identity, project_service)
    counts = dict(session.execute(
        select(SecurityThreatIndicator.source,
               func.count())
        .where(SecurityThreatIndicator.project_id == project.id)
        .group_by(SecurityThreatIndicator.source)).all())
    last_runs = session.scalars(
        select(SecurityThreatSyncRun).where(
            SecurityThreatSyncRun.project_id == project.id)
        .order_by(SecurityThreatSyncRun.created_at.desc()).limit(20)
    ).all()
    last_by_feed: dict[str, dict[str, Any]] = {}
    for r in last_runs:
        for fid, err in ((r.stats_json or {}).get(
                "feed_errors") or {}).items():
            last_by_feed.setdefault(fid, {})["last_error"] = err
        for fid in (r.stats_json or {}).get("feed_meta", {}):
            last_by_feed.setdefault(fid, {})["last_ok"] = (
                r.finished_at.isoformat() if r.finished_at else None)
    items = []
    for f in ti.list_feeds():
        items.append({**f,
                      "indicator_count": counts.get(f["id"], 0),
                      **last_by_feed.get(f["id"], {})})
    return {"items": items}


# ── sync runs ─────────────────────────────────────────────────────────────


class ThreatSyncIn(BaseModel):
    feeds: Optional[list[str]] = Field(default=None, max_length=10)


@router.post("/security/threat/syncs",
             status_code=status.HTTP_201_CREATED)
def create_threat_sync(
    project_id_or_slug: str, data: ThreatSyncIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = ti.request_threat_sync(
        session, project.id, feeds=data.feeds, actor=identity.owner)
    if run.status == "requested":
        job = JobService(session, queue).create_job(
            JobCreate(job_type=ti.SYNC_TYPE,
                      payload={"run_id": run.id}, max_attempts=2),
            project_id=project.id, actor=identity.owner)
        run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/security/threat/syncs")
def list_threat_syncs(
    project_id_or_slug: str,
    run_status: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    q = select(SecurityThreatSyncRun).where(
        SecurityThreatSyncRun.project_id == project.id)
    if run_status:
        q = q.where(SecurityThreatSyncRun.status == run_status)
    runs = session.scalars(q.order_by(
        SecurityThreatSyncRun.created_at.desc())).all()
    return {"items": [_run_resp(r) for r in runs],
            "total": len(runs)}


@router.get("/security/threat/syncs/{run_id}")
def get_threat_sync(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    r = session.get(SecurityThreatSyncRun, run_id)
    if r is None or r.project_id != project.id:
        raise NotFoundError("Threat sync run not found")
    return _run_resp(r)


@router.post("/security/threat/syncs/{run_id}/cancel")
def cancel_threat_sync(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    r = session.get(SecurityThreatSyncRun, run_id)
    if r is None or r.project_id != project.id:
        raise NotFoundError("Threat sync run not found")
    ti.cancel_threat_sync(session, r, actor=identity.owner)
    session.commit()
    return _run_resp(r)


# ── indicators ────────────────────────────────────────────────────────────


@router.get("/security/threat/indicators")
def list_threat_indicators(
    project_id_or_slug: str,
    indicator_type: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    ind_status: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    qy = select(SecurityThreatIndicator).where(
        SecurityThreatIndicator.project_id == project.id)
    if indicator_type:
        qy = qy.where(
            SecurityThreatIndicator.indicator_type == indicator_type)
    if source:
        qy = qy.where(SecurityThreatIndicator.source == source)
    if ind_status:
        qy = qy.where(SecurityThreatIndicator.status == ind_status)
    if q:
        like = f"%{q.strip()}%"
        qy = qy.where(
            SecurityThreatIndicator.value.ilike(like)
            | SecurityThreatIndicator.source_ref.ilike(like))
    total = session.scalar(
        select(func.count()).select_from(qy.subquery())) or 0
    rows = session.scalars(qy.order_by(
        SecurityThreatIndicator.last_seen_at.desc()).limit(limit)
    ).all()
    return {"items": [_indicator_resp(i) for i in rows],
            "total": total}


# ── alerts ────────────────────────────────────────────────────────────────


@router.get("/security/threat/alerts")
def list_threat_alerts(
    project_id_or_slug: str,
    alert_status: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    match_type: Optional[str] = Query(default=None),
    asset_id: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    qy = select(SecurityThreatAlert).where(
        SecurityThreatAlert.project_id == project.id)
    if alert_status:
        qy = qy.where(SecurityThreatAlert.status == alert_status)
    if severity:
        qy = qy.where(SecurityThreatAlert.severity == severity)
    if match_type:
        qy = qy.where(SecurityThreatAlert.match_type == match_type)
    if asset_id:
        qy = qy.where(SecurityThreatAlert.asset_id == asset_id)
    if q:
        like = f"%{q.strip()}%"
        qy = qy.where(
            SecurityThreatAlert.title.ilike(like)
            | SecurityThreatAlert.detail.ilike(like))
    total = session.scalar(
        select(func.count()).select_from(qy.subquery())) or 0
    rows = session.scalars(qy.order_by(
        SecurityThreatAlert.created_at.desc()).limit(limit)).all()
    assets = _asset_map(session, {a.asset_id for a in rows if a.asset_id})
    return {"items": [_alert_resp(a, assets) for a in rows],
            "total": total}


@router.get("/security/threat/alerts/{alert_id}")
def get_threat_alert(
    project_id_or_slug: str, alert_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    a = session.get(SecurityThreatAlert, alert_id)
    if a is None or a.project_id != project.id:
        raise NotFoundError("Threat alert not found")
    ind = session.get(SecurityThreatIndicator, a.indicator_id)
    resp = _alert_resp(a, _asset_map(session, {a.asset_id} if a.asset_id
                                    else set()))
    resp["indicator"] = _indicator_resp(ind) if ind else None
    return resp


class AlertStatusIn(BaseModel):
    status: str = Field(min_length=1, max_length=20)
    suppression_reason: Optional[str] = Field(
        default=None, max_length=2000)


@router.patch("/security/threat/alerts/{alert_id}")
def update_threat_alert(
    project_id_or_slug: str, alert_id: str, data: AlertStatusIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    a = session.get(SecurityThreatAlert, alert_id)
    if a is None or a.project_id != project.id:
        raise NotFoundError("Threat alert not found")
    ti.set_alert_status(
        session, a, status=data.status,
        suppression_reason=data.suppression_reason,
        actor=identity.owner)
    session.commit()
    return _alert_resp(a, _asset_map(session, {a.asset_id} if a.asset_id
                                    else set()))


# ── exposure + export ─────────────────────────────────────────────────────


@router.get("/security/threat/exposure")
def threat_exposure(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Defensive attack-surface analysis over authorized inventory."""
    project = _project(project_id_or_slug, identity, project_service)
    return ti.exposure_analysis(session, project.id)


@router.get("/security/threat/export")
def export_threat_data(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    inds = session.scalars(
        select(SecurityThreatIndicator).where(
            SecurityThreatIndicator.project_id == project.id)
        .order_by(SecurityThreatIndicator.last_seen_at.desc())
        .limit(5000)).all()
    alerts = session.scalars(
        select(SecurityThreatAlert).where(
            SecurityThreatAlert.project_id == project.id)
        .order_by(SecurityThreatAlert.created_at.desc())
        .limit(5000)).all()
    assets = _asset_map(session, {a.asset_id for a in alerts if a.asset_id})
    return {
        "project_id": project.id,
        "exported_at": ti._now().isoformat(),
        "indicator_count": len(inds),
        "alert_count": len(alerts),
        "indicators": [_indicator_resp(i) for i in inds],
        "alerts": [_alert_resp(a, assets) for a in alerts],
    }
