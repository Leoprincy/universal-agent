"""Stage 14.2 API routes — authorized asset discovery & inventory.

All endpoints resolve the project through ProjectService with the
caller's owner (cross-project = 404). Authorization enforcement lives in
app/security/{service,discovery}.py — these routes only shape
requests/responses.
"""

from __future__ import annotations

from typing import Any, Optional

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
from app.database.models import (
    Project,
    SecurityAssetEvent,
    SecurityAssetRelationship,
    SecurityDiscoveryRun,
    SecurityInventoryAsset,
)
from app.schemas.job import JobCreate
from app.security import discovery as disc
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService) -> Project:
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    if not project:
        from app.core.errors import NotFoundError
        raise NotFoundError("Project not found")
    return project


def _asset_resp(a: SecurityInventoryAsset) -> dict[str, Any]:
    meta = a.metadata_json or {}
    return {
        "id": a.id, "project_id": a.project_id, "scope_id": a.scope_id,
        "asset_type": a.asset_type, "identifier": a.identifier,
        "parent_asset_id": a.parent_asset_id,
        "discovery_source": a.discovery_source,
        "verification_state": a.verification_state,
        "state": a.state, "miss_count": a.miss_count,
        "risk_state": a.risk_state,
        "in_scope": a.scope_id is not None
        and not meta.get("out_of_scope", False),
        "metadata": a.metadata_json,
        "first_seen_at": a.first_seen_at, "last_seen_at": a.last_seen_at,
        "created_by": a.created_by,
        "created_at": a.created_at, "updated_at": a.updated_at,
    }


def _rel_resp(r: SecurityAssetRelationship,
              assets: dict[str, SecurityInventoryAsset]) -> dict[str, Any]:
    def _side(aid: str) -> dict[str, Any]:
        a = assets.get(aid)
        return {"id": aid,
                "asset_type": a.asset_type if a else None,
                "identifier": a.identifier if a else None}
    return {
        "id": r.id, "project_id": r.project_id,
        "source": _side(r.source_asset_id),
        "target": _side(r.target_asset_id),
        "relationship_type": r.relationship_type,
        "evidence": r.evidence_json,
        "discovery_source": r.discovery_source,
        "first_seen_at": r.first_seen_at, "last_seen_at": r.last_seen_at,
    }


def _run_resp(r: SecurityDiscoveryRun) -> dict[str, Any]:
    return {
        "id": r.id, "project_id": r.project_id, "scope_id": r.scope_id,
        "job_id": r.job_id, "methods": r.methods_json,
        "targets": r.targets_json, "status": r.status,
        "stats": r.stats_json, "error": r.error,
        "requested_by": r.requested_by,
        "cancel_requested_at": r.cancel_requested_at,
        "created_at": r.created_at, "started_at": r.started_at,
        "finished_at": r.finished_at,
    }


def _event_resp(e: SecurityAssetEvent) -> dict[str, Any]:
    return {
        "id": e.id, "project_id": e.project_id, "asset_id": e.asset_id,
        "run_id": e.run_id, "event_type": e.event_type,
        "details": e.details_json, "created_at": e.created_at,
    }


# ── inventory ─────────────────────────────────────────────────────────────


@router.get("/security/inventory")
def list_inventory(
    project_id_or_slug: str,
    asset_type: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    verification_state: Optional[str] = Query(default=None),
    scope_id: Optional[str] = Query(default=None),
    in_scope: Optional[bool] = Query(default=None),
    q: Optional[str] = Query(default=None),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = disc.list_inventory(
        session, project.id, asset_type=asset_type, state=state,
        verification_state=verification_state, scope_id=scope_id,
        in_scope=in_scope, q=q, limit=limit, offset=offset)
    return {"items": [_asset_resp(a) for a in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/security/inventory/export")
def export_inventory(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return disc.export_inventory(session, project.id)


@router.post("/security/inventory/assets",
             status_code=status.HTTP_201_CREATED)
def import_asset(
    project_id_or_slug: str,
    data: dict[str, Any],
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Manual inventory import — a single asset or {"assets": [...]}."""
    project = _project(project_id_or_slug, identity, project_service)
    items = data.get("assets") if isinstance(data.get("assets"), list) else [data]
    created = []
    for item in items[:200]:
        atype = str(item.get("type") or item.get("asset_type") or "")
        ident = str(item.get("identifier") or item.get("value") or "")
        scope_id = item.get("scope_id")
        scope = None
        if scope_id:
            from app.database.models import SecurityAuthorizationScope
            scope = session.get(SecurityAuthorizationScope, scope_id)
            if scope is None or scope.project_id != project.id:
                from app.core.errors import NotFoundError
                raise NotFoundError("Authorization scope not found")
        in_scope = bool(scope) or (
            scope is None and not item.get("out_of_scope", False))
        asset, is_new = disc.upsert_asset(
            session, project.id, asset_type=atype, identifier=ident,
            scope_id=scope.id if scope else None,
            source="user_provided",
            verification_state=str(item.get("verification_state")
                                   or "unverified"),
            risk_state=item.get("risk_state"),
            metadata=item.get("metadata"),
            in_scope=in_scope, actor=identity.owner)
        created.append((asset, is_new))
    session.commit()
    return {"items": [_asset_resp(a) for a, _ in created],
            "created": sum(1 for _, c in created if c),
            "duplicates": sum(1 for _, c in created if not c)}


@router.get("/security/inventory/assets/{asset_id}")
def get_asset(
    project_id_or_slug: str, asset_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    asset = disc.get_asset(session, project.id, asset_id)
    rels = disc.asset_relationships(session, project.id, asset_id)
    # resolve rel endpoints to asset summaries
    ids = {r.source_asset_id for r in rels} | {r.target_asset_id for r in rels}
    assets = {a.id: a for a in session.query(SecurityInventoryAsset)
              .filter(SecurityInventoryAsset.id.in_(ids)).all()} \
        if ids else {}
    return {
        "asset": _asset_resp(asset),
        "relationships": [_rel_resp(r, assets) for r in rels],
        "events": [_event_resp(e) for e in
                   disc.asset_events(session, project.id, asset_id)],
    }


@router.get("/security/inventory/assets/{asset_id}/events")
def asset_events(
    project_id_or_slug: str, asset_id: str,
    limit: int = Query(100, ge=1, le=500),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    disc.get_asset(session, project.id, asset_id)
    items = disc.asset_events(session, project.id, asset_id, limit=limit)
    return {"items": [_event_resp(e) for e in items],
            "total": len(items)}


@router.get("/security/inventory/graph")
def inventory_graph(
    project_id_or_slug: str,
    scope_id: Optional[str] = Query(default=None),
    limit: int = Query(200, ge=1, le=1000),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Relationship graph — nodes + edges for the dashboard."""
    project = _project(project_id_or_slug, identity, project_service)
    assets, total = disc.list_inventory(
        session, project.id, scope_id=scope_id, limit=limit)
    ids = {a.id for a in assets}
    rels = [r for r in session.query(SecurityAssetRelationship).filter(
        SecurityAssetRelationship.project_id == project.id).all()
        if r.source_asset_id in ids or r.target_asset_id in ids]
    amap = {a.id: a for a in assets}
    # include endpoint assets even if outside the page window
    missing = (ids | {r.source_asset_id for r in rels}
               | {r.target_asset_id for r in rels}) - set(amap)
    if missing:
        for a in session.query(SecurityInventoryAsset).filter(
                SecurityInventoryAsset.id.in_(missing)).all():
            amap[a.id] = a
    return {
        "nodes": [{
            "id": a.id, "asset_type": a.asset_type,
            "identifier": a.identifier, "state": a.state,
            "verification_state": a.verification_state,
            "scope_id": a.scope_id,
        } for a in amap.values()],
        "edges": [{
            "id": r.id, "source": r.source_asset_id,
            "target": r.target_asset_id,
            "type": r.relationship_type,
            "evidence": r.evidence_json,
        } for r in rels],
        "total_assets": total,
    }


# ── discovery runs ────────────────────────────────────────────────────────


class DiscoveryRequestIn(BaseModel):
    scope_id: str = Field(min_length=1, max_length=36)
    methods: list[str] = Field(min_length=1, max_length=10)
    targets: Optional[list[str]] = Field(default=None, max_length=10)
    assets: Optional[list[dict[str, Any]]] = Field(
        default=None, max_length=200)


@router.post("/security/discovery-runs",
             status_code=status.HTTP_201_CREATED)
def create_discovery_run(
    project_id_or_slug: str, data: DiscoveryRequestIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = disc.request_discovery(
        session, project.id, scope_id=data.scope_id,
        methods=data.methods, targets=data.targets, actor=identity.owner)
    if run.status == "authorized":
        payload: dict[str, Any] = {"run_id": run.id}
        if data.assets:
            payload["assets"] = data.assets
        job = JobService(session, queue).create_job(
            JobCreate(job_type="security.discovery.run",
                      payload=payload, max_attempts=2),
            project_id=project.id, actor=identity.owner)
        run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/security/discovery-runs")
def list_discovery_runs(
    project_id_or_slug: str,
    run_status: Optional[str] = Query(default=None),
    scope_id: Optional[str] = Query(default=None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = disc.list_runs(
        session, project.id, status=run_status, scope_id=scope_id,
        limit=limit, offset=offset)
    return {"items": [_run_resp(r) for r in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/security/discovery-runs/{run_id}")
def get_discovery_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _run_resp(disc.get_run(session, project.id, run_id))


@router.post("/security/discovery-runs/{run_id}/cancel")
def cancel_discovery_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = disc.get_run(session, project.id, run_id)
    disc.cancel_discovery(session, run, identity.owner)
    if run.job_id:
        try:
            JobService(session, queue).cancel_job(
                run.job_id, project.id, identity.owner)
        except Exception:
            pass
    session.commit()
    session.refresh(run)
    return _run_resp(run)
