"""Stage 14.6 API routes — security risk analysis & remediation.

Endpoints expose the risk overview, prioritized items, remediation
sync runs, per-asset risk rollups, the accepted-risk register,
remediation history and export. Status transitions (including
risk-acceptance decisions) go through ``riskintel.set_item_status``;
all project resolution goes through ProjectService.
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
    SecurityRiskItem,
    SecurityRiskItemEvent,
    SecurityRiskSyncRun,
)
from app.schemas.job import JobCreate
from app.security import riskintel as ri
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


def _run_resp(r: SecurityRiskSyncRun) -> dict[str, Any]:
    return {
        "id": r.id, "project_id": r.project_id, "status": r.status,
        "stats": r.stats_json, "error": r.error,
        "requested_by": r.requested_by,
        "cancel_requested_at": (r.cancel_requested_at.isoformat()
                                if r.cancel_requested_at else None),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "started_at": (r.started_at.isoformat()
                       if r.started_at else None),
        "finished_at": (r.finished_at.isoformat()
                        if r.finished_at else None),
    }


def _asset_map(session: Session, ids: set[str]) -> dict[str, Any]:
    if not ids:
        return {}
    rows = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.id.in_(ids))).all()
    return {a.id: a for a in rows}


def _item_resp(i: SecurityRiskItem,
               assets: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    a = (assets or {}).get(i.asset_id) if i.asset_id else None
    return {
        "id": i.id, "project_id": i.project_id,
        "source_type": i.source_type, "source_id": i.source_id,
        "asset_id": i.asset_id,
        "asset": ({"id": a.id, "identifier": a.identifier,
                   "asset_type": a.asset_type} if a else None),
        "title": i.title, "detail": i.detail,
        "severity": i.severity, "confidence": i.confidence,
        "business_impact": i.business_impact,
        "score": i.score, "band": i.band,
        "score_version": i.score_version,
        "factors": i.factors_json,
        "recommendation": i.recommendation_json,
        "status": i.status, "status_reason": i.status_reason,
        "resolution_ref": i.resolution_ref,
        "status_changed_by": i.status_changed_by,
        "status_changed_at": (i.status_changed_at.isoformat()
                              if i.status_changed_at else None),
        "first_seen_at": i.first_seen_at.isoformat()
        if i.first_seen_at else None,
        "last_seen_at": i.last_seen_at.isoformat()
        if i.last_seen_at else None,
        "created_at": i.created_at.isoformat() if i.created_at else None,
    }


def _event_resp(e: SecurityRiskItemEvent) -> dict[str, Any]:
    return {
        "id": e.id, "item_id": e.item_id,
        "from_status": e.from_status, "to_status": e.to_status,
        "actor": e.actor, "reason": e.reason,
        "evidence": e.evidence_json,
        "resolution_ref": e.resolution_ref,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def _get_item(session: Session, project_id: str,
              item_id: str) -> SecurityRiskItem:
    i = session.get(SecurityRiskItem, item_id)
    if i is None or i.project_id != project_id:
        raise NotFoundError("Risk item not found")
    return i


# ── sync runs ─────────────────────────────────────────────────────────────


@router.post("/security/risk/syncs",
             status_code=status.HTTP_201_CREATED)
def create_risk_sync(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = ri.request_risk_sync(session, project.id,
                               actor=identity.owner)
    job = JobService(session, queue).create_job(
        JobCreate(job_type=ri.SYNC_TYPE,
                  payload={"run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/security/risk/syncs")
def list_risk_syncs(
    project_id_or_slug: str,
    run_status: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    q = select(SecurityRiskSyncRun).where(
        SecurityRiskSyncRun.project_id == project.id)
    if run_status:
        q = q.where(SecurityRiskSyncRun.status == run_status)
    runs = session.scalars(q.order_by(
        SecurityRiskSyncRun.created_at.desc())).all()
    return {"items": [_run_resp(r) for r in runs],
            "total": len(runs)}


@router.get("/security/risk/syncs/{run_id}")
def get_risk_sync(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    r = session.get(SecurityRiskSyncRun, run_id)
    if r is None or r.project_id != project.id:
        raise NotFoundError("Risk sync run not found")
    return _run_resp(r)


@router.post("/security/risk/syncs/{run_id}/cancel")
def cancel_risk_sync(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    r = session.get(SecurityRiskSyncRun, run_id)
    if r is None or r.project_id != project.id:
        raise NotFoundError("Risk sync run not found")
    ri.cancel_risk_sync(session, r, actor=identity.owner)
    session.commit()
    return _run_resp(r)


# ── overview ──────────────────────────────────────────────────────────────


@router.get("/security/risk/overview")
def risk_overview(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    ov = ri.overview(session, project.id)
    ov["asset_risk"] = ri.asset_risk_rollup(session, project.id)[:25]
    return ov


@router.get("/security/risk/assets")
def risk_by_asset(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items = ri.asset_risk_rollup(session, project.id)
    return {"items": items, "total": len(items)}


@router.get("/security/risk/register")
def risk_register(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Accepted-risk register — items under explicit risk acceptance."""
    project = _project(project_id_or_slug, identity, project_service)
    rows = session.scalars(
        select(SecurityRiskItem).where(
            SecurityRiskItem.project_id == project.id,
            SecurityRiskItem.status == "risk_accepted")
        .order_by(SecurityRiskItem.score.desc())).all()
    assets = _asset_map(session, {i.asset_id for i in rows
                                  if i.asset_id})
    return {"items": [_item_resp(i, assets) for i in rows],
            "total": len(rows)}


# ── items ─────────────────────────────────────────────────────────────────


@router.get("/security/risk/items")
def list_risk_items(
    project_id_or_slug: str,
    item_status: Optional[str] = Query(default=None),
    band: Optional[str] = Query(default=None),
    source_type: Optional[str] = Query(default=None),
    asset_id: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    sort: str = Query(default="score"),
    limit: int = Query(default=200, ge=1, le=1000),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    qy = select(SecurityRiskItem).where(
        SecurityRiskItem.project_id == project.id)
    if item_status:
        qy = qy.where(SecurityRiskItem.status == item_status)
    if band:
        qy = qy.where(SecurityRiskItem.band == band)
    if source_type:
        qy = qy.where(SecurityRiskItem.source_type == source_type)
    if asset_id:
        qy = qy.where(SecurityRiskItem.asset_id == asset_id)
    if q:
        like = f"%{q.strip()}%"
        qy = qy.where(
            SecurityRiskItem.title.ilike(like)
            | SecurityRiskItem.detail.ilike(like))
    total = session.scalar(
        select(func.count()).select_from(qy.subquery())) or 0
    order = (SecurityRiskItem.score.desc()
             if sort != "newest"
             else SecurityRiskItem.first_seen_at.desc())
    rows = session.scalars(qy.order_by(order).limit(limit)).all()
    assets = _asset_map(session, {i.asset_id for i in rows
                                  if i.asset_id})
    return {"items": [_item_resp(i, assets) for i in rows],
            "total": total}


@router.get("/security/risk/items/{item_id}")
def get_risk_item(
    project_id_or_slug: str, item_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    i = _get_item(session, project.id, item_id)
    resp = _item_resp(i, _asset_map(session, {i.asset_id}
                                    if i.asset_id else set()))
    events = session.scalars(
        select(SecurityRiskItemEvent).where(
            SecurityRiskItemEvent.item_id == i.id)
        .order_by(SecurityRiskItemEvent.created_at)).all()
    resp["history"] = [_event_resp(e) for e in events]
    return resp


class RiskItemPatch(BaseModel):
    status: Optional[str] = Field(default=None, max_length=20)
    status_reason: Optional[str] = Field(default=None, max_length=2000)
    resolution_ref: Optional[str] = Field(default=None, max_length=300)
    business_impact: Optional[str] = Field(default=None,
                                            max_length=12)
    evidence: Optional[dict[str, Any]] = None


@router.patch("/security/risk/items/{item_id}")
def update_risk_item(
    project_id_or_slug: str, item_id: str, data: RiskItemPatch,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    i = _get_item(session, project.id, item_id)
    ri.set_item_status(
        session, i, status=data.status, actor=identity.owner,
        human=bool(identity.authenticated),
        reason=data.status_reason,
        resolution_ref=data.resolution_ref,
        evidence=data.evidence,
        business_impact=data.business_impact)
    session.commit()
    return _item_resp(i, _asset_map(session, {i.asset_id}
                                    if i.asset_id else set()))


# ── history + export ──────────────────────────────────────────────────────


@router.get("/security/risk/history")
def risk_history(
    project_id_or_slug: str,
    item_id: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    qy = select(SecurityRiskItemEvent).where(
        SecurityRiskItemEvent.project_id == project.id)
    if item_id:
        qy = qy.where(SecurityRiskItemEvent.item_id == item_id)
    rows = session.scalars(qy.order_by(
        SecurityRiskItemEvent.created_at.desc()).limit(limit)).all()
    return {"items": [_event_resp(e) for e in rows],
            "total": len(rows)}


@router.get("/security/risk/export")
def risk_export(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    rows = session.scalars(
        select(SecurityRiskItem).where(
            SecurityRiskItem.project_id == project.id)
        .order_by(SecurityRiskItem.score.desc())).all()
    assets = _asset_map(session, {i.asset_id for i in rows
                                  if i.asset_id})
    events = session.scalars(
        select(SecurityRiskItemEvent).where(
            SecurityRiskItemEvent.project_id == project.id)).all()
    by_item: dict[str, list] = {}
    for e in events:
        by_item.setdefault(e.item_id, []).append(_event_resp(e))
    return {
        "score_version": ri.RISK_SCORE_VERSION,
        "total": len(rows),
        "items": [{**_item_resp(i, assets),
                   "history": by_item.get(i.id, [])}
                  for i in rows],
    }
