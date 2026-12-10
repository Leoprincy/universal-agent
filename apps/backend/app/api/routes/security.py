"""Stage 14.1 cybersecurity intelligence API routes.

Every endpoint resolves the project through ProjectService with the
caller's owner — cross-project access is a 404, never a leak. All
authorization decisions are enforced in app/security/service.py; these
routes only shape requests/responses.
"""

from __future__ import annotations

import uuid
from datetime import datetime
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
from app.core.errors import NotFoundError
from app.database.models import (
    Project,
    SecurityAssessment,
    SecurityAsset,
    SecurityAuditEvent,
    SecurityAuthorizationScope,
    SecurityPolicy,
    SecurityScanProfile,
)
from app.schemas.job import JobCreate
from app.security import service as sec
from app.services.job import JobService
from app.services.project import ProjectService

router = APIRouter()


# ── helpers ───────────────────────────────────────────────────────────────


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService) -> Project:
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    if not project:
        raise NotFoundError("Project not found")
    return project


def _scope(session: Session, scope_id: str, project_id: str
           ) -> SecurityAuthorizationScope:
    s = session.get(SecurityAuthorizationScope, scope_id)
    if s is None or s.project_id != project_id:
        raise NotFoundError("Authorization scope not found")
    return s


def _assessment(session: Session, assessment_id: str, project_id: str
                ) -> SecurityAssessment:
    a = session.get(SecurityAssessment, assessment_id)
    if a is None or a.project_id != project_id:
        raise NotFoundError("Assessment not found")
    return a


def _scope_resp(s: SecurityAuthorizationScope) -> dict[str, Any]:
    return {
        "id": s.id, "project_id": s.project_id, "name": s.name,
        "status": sec.effective_scope_status(s),
        "stored_status": s.status,
        "authorized_targets": s.authorized_targets_json,
        "permitted_types": s.permitted_types_json,
        "prohibited_types": s.prohibited_types_json,
        "authorization_ref": s.authorization_ref,
        "valid_from": s.valid_from, "expires_at": s.expires_at,
        "max_requests_per_minute": s.max_requests_per_minute,
        "max_concurrent_jobs": s.max_concurrent_jobs,
        "allowed_windows": s.allowed_windows_json,
        "notes": s.notes,
        "created_by": s.created_by, "approved_by": s.approved_by,
        "approved_at": s.approved_at, "revoked_by": s.revoked_by,
        "revoked_at": s.revoked_at,
        "created_at": s.created_at, "updated_at": s.updated_at,
    }


def _asset_resp(a: SecurityAsset) -> dict[str, Any]:
    return {
        "id": a.id, "project_id": a.project_id, "name": a.name,
        "asset_type": a.asset_type, "value": a.value,
        "owner_contact": a.owner_contact, "notes": a.notes,
        "metadata": a.metadata_json, "created_by": a.created_by,
        "created_at": a.created_at, "updated_at": a.updated_at,
    }


def _policy_resp(p: SecurityPolicy) -> dict[str, Any]:
    return {
        "id": p.id, "project_id": p.project_id, "name": p.name,
        "enabled": p.enabled, "rules": p.rules_json, "notes": p.notes,
        "created_by": p.created_by,
        "created_at": p.created_at, "updated_at": p.updated_at,
    }


def _profile_resp(p: SecurityScanProfile) -> dict[str, Any]:
    return {
        "id": p.id, "project_id": p.project_id, "scope_id": p.scope_id,
        "name": p.name, "assessment_type": p.assessment_type,
        "parameters": p.parameters_json, "timeout_seconds": p.timeout_seconds,
        "enabled": p.enabled, "created_by": p.created_by,
        "created_at": p.created_at, "updated_at": p.updated_at,
    }


def _assessment_resp(a: SecurityAssessment) -> dict[str, Any]:
    return {
        "id": a.id, "project_id": a.project_id, "scope_id": a.scope_id,
        "scan_profile_id": a.scan_profile_id,
        "assessment_type": a.assessment_type, "target": a.target,
        "status": a.status, "policy_decision": a.policy_decision_json,
        "job_id": a.job_id, "requested_by": a.requested_by,
        "notes": a.notes, "result": a.result_json, "error": a.error,
        "cancel_requested_at": a.cancel_requested_at,
        "cancel_requested_by": a.cancel_requested_by,
        "created_at": a.created_at, "started_at": a.started_at,
        "finished_at": a.finished_at,
    }


def _audit_resp(e: SecurityAuditEvent) -> dict[str, Any]:
    return {
        "id": e.id, "project_id": e.project_id, "scope_id": e.scope_id,
        "assessment_id": e.assessment_id, "event_type": e.event_type,
        "actor": e.actor, "details": e.details_json,
        "created_at": e.created_at,
    }


# ── kill switch ───────────────────────────────────────────────────────────


@router.get("/security/killswitch")
def get_killswitch(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    import os
    project = _project(project_id_or_slug, identity, project_service)
    proj = session.get(Project, project.id)
    meta = (proj.metadata_json or {}) if proj else {}
    return {
        "global_env_disabled": os.getenv(
            "UGA_SECURITY_DISABLED", "").lower() in ("1", "true"),
        "project_disabled": bool(meta.get("security_disabled")),
    }


class KillSwitchIn(BaseModel):
    disabled: bool


@router.post("/security/killswitch")
def set_killswitch(
    project_id_or_slug: str, data: KillSwitchIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    proj = session.get(Project, project.id)
    meta = dict(proj.metadata_json or {})
    meta["security_disabled"] = data.disabled
    proj.metadata_json = meta
    sec.record_audit(
        session, project.id,
        "killswitch_project_disabled" if data.disabled
        else "killswitch_project_enabled",
        identity.owner, details={"disabled": data.disabled})
    session.commit()
    return {"project_disabled": data.disabled}


# ── authorization scopes ──────────────────────────────────────────────────


class ScopeTargetIn(BaseModel):
    type: str = Field(min_length=1, max_length=20)
    value: str = Field(min_length=1, max_length=500)


class ScopeCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    authorized_targets: list[ScopeTargetIn] = Field(min_length=1)
    permitted_types: list[str] = Field(default_factory=list)
    prohibited_types: list[str] = Field(default_factory=list)
    authorization_ref: Optional[str] = Field(default=None, max_length=300)
    valid_from: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    max_requests_per_minute: int = Field(default=30, ge=1, le=10000)
    max_concurrent_jobs: int = Field(default=2, ge=1, le=100)
    allowed_windows: Optional[list[dict[str, Any]]] = None
    notes: Optional[str] = None


@router.post("/security/scopes", status_code=status.HTTP_201_CREATED)
def create_scope(
    project_id_or_slug: str, data: ScopeCreateIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    scope = sec.create_scope(
        session, project.id, name=data.name,
        authorized_targets=[t.model_dump() for t in data.authorized_targets],
        permitted_types=data.permitted_types,
        prohibited_types=data.prohibited_types,
        authorization_ref=data.authorization_ref,
        valid_from=data.valid_from, expires_at=data.expires_at,
        max_requests_per_minute=data.max_requests_per_minute,
        max_concurrent_jobs=data.max_concurrent_jobs,
        allowed_windows=data.allowed_windows, notes=data.notes,
        actor=identity.owner)
    session.commit()
    session.refresh(scope)
    return _scope_resp(scope)


@router.get("/security/scopes")
def list_scopes(
    project_id_or_slug: str,
    scope_status: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items = sec.list_scopes(session, project.id)
    # persist lazy expiry so listings reflect reality
    changed = False
    for s in items:
        eff = sec.refresh_scope_status(session, s)
        changed = changed or eff != s.status
    if changed:
        session.commit()
    if scope_status:
        items = [s for s in items
                 if sec.effective_scope_status(s) == scope_status]
    return {"items": [_scope_resp(s) for s in items], "total": len(items)}


@router.get("/security/scopes/{scope_id}")
def get_scope(
    project_id_or_slug: str, scope_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    s = _scope(session, scope_id, project.id)
    sec.refresh_scope_status(session, s)
    session.commit()
    return _scope_resp(s)


@router.post("/security/scopes/{scope_id}/{action}")
def scope_action(
    project_id_or_slug: str, scope_id: str, action: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    if action not in ("approve", "suspend", "resume", "revoke"):
        raise NotFoundError("Unknown scope action")
    project = _project(project_id_or_slug, identity, project_service)
    s = _scope(session, scope_id, project.id)
    sec.transition_scope(session, s, action, identity.owner)
    session.commit()
    session.refresh(s)
    return _scope_resp(s)


# ── assets ────────────────────────────────────────────────────────────────


class AssetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    asset_type: str = Field(min_length=1, max_length=30)
    value: str = Field(min_length=1, max_length=500)
    owner_contact: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None


@router.post("/security/assets", status_code=status.HTTP_201_CREATED)
def create_asset(
    project_id_or_slug: str, data: AssetIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    asset = SecurityAsset(
        id=str(uuid.uuid4()),
        project_id=project.id, name=data.name.strip(),
        asset_type=data.asset_type.strip().lower(), value=data.value.strip(),
        owner_contact=data.owner_contact, notes=data.notes,
        metadata_json=data.metadata, created_by=identity.owner)
    session.add(asset)
    sec.record_audit(session, project.id, "asset_registered",
                     identity.owner, details={
                         "asset_id": asset.id, "name": asset.name,
                         "asset_type": asset.asset_type,
                         "value": asset.value})
    session.commit()
    session.refresh(asset)
    return _asset_resp(asset)


@router.get("/security/assets")
def list_assets(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items = sec.list_assets(session, project.id)
    return {"items": [_asset_resp(a) for a in items], "total": len(items)}


# ── policies ──────────────────────────────────────────────────────────────


class PolicyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    enabled: bool = True
    rules: Optional[dict[str, Any]] = None
    notes: Optional[str] = None


@router.post("/security/policies", status_code=status.HTTP_201_CREATED)
def create_policy(
    project_id_or_slug: str, data: PolicyIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    pol = SecurityPolicy(
        id=str(uuid.uuid4()), project_id=project.id, name=data.name.strip(),
        enabled=data.enabled, rules_json=data.rules, notes=data.notes,
        created_by=identity.owner)
    session.add(pol)
    sec.record_audit(session, project.id, "policy_created",
                     identity.owner, details={"policy_id": pol.id,
                                              "name": pol.name,
                                              "rules": data.rules})
    session.commit()
    session.refresh(pol)
    return _policy_resp(pol)


@router.get("/security/policies")
def list_policies(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items = sec.list_policies(session, project.id)
    return {"items": [_policy_resp(p) for p in items], "total": len(items)}


class PolicyPatchIn(BaseModel):
    name: Optional[str] = None
    enabled: Optional[bool] = None
    rules: Optional[dict[str, Any]] = None
    notes: Optional[str] = None


@router.patch("/security/policies/{policy_id}")
def update_policy(
    project_id_or_slug: str, policy_id: str, data: PolicyPatchIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    pol = session.get(SecurityPolicy, policy_id)
    if pol is None or pol.project_id != project.id:
        raise NotFoundError("Policy not found")
    for f in ("name", "enabled", "rules", "notes"):
        v = getattr(data, f)
        if v is not None:
            if f == "rules":
                pol.rules_json = v
            else:
                setattr(pol, f, v)
    sec.record_audit(session, project.id, "policy_updated",
                     identity.owner, details={"policy_id": pol.id})
    session.commit()
    session.refresh(pol)
    return _policy_resp(pol)


# ── scan profiles ─────────────────────────────────────────────────────────


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    assessment_type: str = Field(min_length=1, max_length=60)
    scope_id: Optional[str] = None
    parameters: Optional[dict[str, Any]] = None
    timeout_seconds: int = Field(default=300, ge=5, le=86400)
    enabled: bool = True


@router.post("/security/scan-profiles", status_code=status.HTTP_201_CREATED)
def create_profile(
    project_id_or_slug: str, data: ProfileIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    if data.scope_id:
        _scope(session, data.scope_id, project.id)  # validates ownership
    prof = SecurityScanProfile(
        id=str(uuid.uuid4()), project_id=project.id, scope_id=data.scope_id,
        name=data.name.strip(),
        assessment_type=data.assessment_type.strip().lower(),
        parameters_json=data.parameters,
        timeout_seconds=data.timeout_seconds, enabled=data.enabled,
        created_by=identity.owner)
    session.add(prof)
    sec.record_audit(session, project.id, "scan_profile_created",
                     identity.owner, details={"profile_id": prof.id,
                                              "name": prof.name})
    session.commit()
    session.refresh(prof)
    return _profile_resp(prof)


@router.get("/security/scan-profiles")
def list_profiles(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items = sec.list_profiles(session, project.id)
    return {"items": [_profile_resp(p) for p in items], "total": len(items)}


# ── assessments ───────────────────────────────────────────────────────────


class AssessmentRequestIn(BaseModel):
    scope_id: str = Field(min_length=1, max_length=36)
    assessment_type: str = Field(min_length=1, max_length=60)
    targets: list[str] = Field(min_length=1, max_length=50)
    scan_profile_id: Optional[str] = None
    notes: Optional[str] = None


@router.post("/security/assessments",
             status_code=status.HTTP_201_CREATED)
def request_assessment(
    project_id_or_slug: str, data: AssessmentRequestIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    # scope must belong to this project — a foreign scope_id is a 404,
    # never a silently-blocked cross-project row
    _scope(session, data.scope_id, project.id)
    assessment, decision = sec.request_assessment(
        session, project.id, scope_id=data.scope_id,
        assessment_type=data.assessment_type, targets=data.targets,
        scan_profile_id=data.scan_profile_id, notes=data.notes,
        actor=identity.owner)
    if decision["allowed"]:
        job = JobService(session, queue).create_job(
            JobCreate(job_type="security.assessment.run",
                      payload={"assessment_id": assessment.id},
                      max_attempts=2),
            project_id=project.id, actor=identity.owner)
        assessment.job_id = job.id
    session.commit()
    session.refresh(assessment)
    return _assessment_resp(assessment)


@router.get("/security/assessments")
def list_assessments(
    project_id_or_slug: str,
    assessment_status: Optional[str] = Query(default=None),
    scope_id: Optional[str] = Query(default=None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = sec.list_assessments(
        session, project.id, status=assessment_status,
        scope_id=scope_id, limit=limit, offset=offset)
    return {"items": [_assessment_resp(a) for a in items],
            "total": total, "limit": limit, "offset": offset}


@router.get("/security/assessments/{assessment_id}")
def get_assessment(
    project_id_or_slug: str, assessment_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _assessment_resp(_assessment(session, assessment_id, project.id))


@router.post("/security/assessments/{assessment_id}/cancel")
def cancel_assessment(
    project_id_or_slug: str, assessment_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    a = _assessment(session, assessment_id, project.id)
    sec.cancel_assessment(session, a, identity.owner)
    if a.job_id:
        try:
            JobService(session, queue).cancel_job(
                a.job_id, project.id, identity.owner)
        except Exception:
            pass
    session.commit()
    session.refresh(a)
    return _assessment_resp(a)


# ── audit ─────────────────────────────────────────────────────────────────


@router.get("/security/audit")
def list_audit(
    project_id_or_slug: str,
    event_type: Optional[str] = Query(default=None),
    scope_id: Optional[str] = Query(default=None),
    assessment_id: Optional[str] = Query(default=None),
    limit: int = Query(200, ge=1, le=1000),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items = sec.list_audit(
        session, project.id, event_type=event_type, scope_id=scope_id,
        assessment_id=assessment_id, limit=limit)
    return {"items": [_audit_resp(e) for e in items], "total": len(items)}
