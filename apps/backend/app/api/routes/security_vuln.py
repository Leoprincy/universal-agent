"""Stage 14.3 API routes — vulnerability intelligence.

Endpoints expose the software-component registry, correlated findings,
scan runs and exports. All project resolution goes through
ProjectService (cross-project = 404); authorization enforcement lives
in app/security/vulnintel.py.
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
from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    Project,
    SecurityFinding,
    SecurityInventoryAsset,
    SecuritySoftwareComponent,
    SecurityVulnScanRun,
)
from app.schemas.job import JobCreate
from app.security import vulnintel as vi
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


def _component_resp(c: SecuritySoftwareComponent,
                    assets: dict[str, Any]) -> dict[str, Any]:
    a = assets.get(c.asset_id)
    return {
        "id": c.id, "project_id": c.project_id, "asset_id": c.asset_id,
        "asset_identifier": a.identifier if a else None,
        "asset_type": a.asset_type if a else None,
        "vendor": c.vendor, "product": c.product,
        "component": c.component, "version": c.version,
        "ecosystem": c.ecosystem,
        "version_confidence": c.version_confidence,
        "detection_source": c.detection_source,
        "evidence": c.evidence_json,
        "created_by": c.created_by,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def _finding_resp(f: SecurityFinding,
                  assets: dict[str, Any],
                  comps: dict[str, Any]) -> dict[str, Any]:
    a = assets.get(f.asset_id)
    c = comps.get(f.component_id) if f.component_id else None
    return {
        "id": f.id, "project_id": f.project_id,
        "asset_id": f.asset_id,
        "asset_identifier": a.identifier if a else None,
        "asset_type": a.asset_type if a else None,
        "component_id": f.component_id,
        "component": (_component_resp(c, assets)
                      if c else None),
        "cve_id": f.cve_id, "vuln_id": f.vuln_id, "title": f.title,
        "state": f.state, "confidence": f.confidence,
        "status": f.status,
        "suppression_reason": f.suppression_reason,
        "severity": f.severity, "cvss_score": f.cvss_score,
        "cisa_kev": f.cisa_kev,
        "affected_version": f.affected_version,
        "remediation": f.remediation_json,
        "evidence": f.evidence_json, "source": f.source,
        "source_url": f.source_url,
        "published_at": f.published_at.isoformat()
        if f.published_at else None,
        "modified_at": f.modified_at.isoformat()
        if f.modified_at else None,
        "discovered_at": f.discovered_at.isoformat()
        if f.discovered_at else None,
        "last_checked_at": f.last_checked_at.isoformat()
        if f.last_checked_at else None,
    }


def _run_resp(r: SecurityVulnScanRun) -> dict[str, Any]:
    return {
        "id": r.id, "project_id": r.project_id, "scope_id": r.scope_id,
        "job_id": r.job_id,
        "component_count": len(r.component_ids_json or []),
        "status": r.status, "stats": r.stats_json, "error": r.error,
        "requested_by": r.requested_by,
        "cancel_requested_at": r.cancel_requested_at.isoformat()
        if r.cancel_requested_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "finished_at": r.finished_at.isoformat()
        if r.finished_at else None,
    }


# ── software component registry ───────────────────────────────────────────


class ComponentIn(BaseModel):
    asset_id: str = Field(min_length=1, max_length=36)
    product: str = Field(min_length=1, max_length=200)
    vendor: Optional[str] = Field(default=None, max_length=200)
    component: Optional[str] = Field(default=None, max_length=200)
    version: Optional[str] = Field(default=None, max_length=100)
    ecosystem: Optional[str] = Field(default=None, max_length=50)
    version_confidence: str = Field(default="unknown", max_length=20)
    detection_source: str = Field(default="manual", max_length=60)
    evidence: Optional[dict[str, Any]] = None


@router.get("/security/software")
def list_components(
    project_id_or_slug: str,
    asset_id: Optional[str] = Query(default=None),
    product: Optional[str] = Query(default=None),
    has_version: Optional[bool] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    q = select(SecuritySoftwareComponent).where(
        SecuritySoftwareComponent.project_id == project.id)
    if asset_id:
        q = q.where(SecuritySoftwareComponent.asset_id == asset_id)
    if product:
        q = q.where(
            SecuritySoftwareComponent.product.ilike(f"%{product}%"))
    if has_version is True:
        q = q.where(SecuritySoftwareComponent.version.isnot(None))
    elif has_version is False:
        q = q.where(SecuritySoftwareComponent.version.is_(None))
    comps = session.scalars(q.order_by(
        SecuritySoftwareComponent.product)).all()
    assets = _asset_map(session, {c.asset_id for c in comps})
    return {"items": [_component_resp(c, assets) for c in comps],
            "total": len(comps)}


@router.post("/security/software",
             status_code=status.HTTP_201_CREATED)
def add_component(
    project_id_or_slug: str, data: ComponentIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    asset = session.get(SecurityInventoryAsset, data.asset_id)
    if asset is None or asset.project_id != project.id:
        raise NotFoundError("Asset not found")
    comp = vi.add_component(
        session, project.id, asset=asset, product=data.product,
        vendor=data.vendor, component=data.component,
        version=data.version, ecosystem=data.ecosystem,
        version_confidence=data.version_confidence,
        detection_source=data.detection_source,
        evidence=data.evidence, actor=identity.owner)
    session.commit()
    assets = _asset_map(session, {asset.id})
    return _component_resp(comp, assets)


# ── vulnerability overview / findings ─────────────────────────────────────


@router.get("/security/vulnerabilities/overview")
def vuln_overview(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    rows = session.execute(
        select(SecurityFinding.severity, SecurityFinding.state,
               SecurityFinding.status, func.count())
        .where(SecurityFinding.project_id == project.id)
        .group_by(SecurityFinding.severity, SecurityFinding.state,
                  SecurityFinding.status)).all()
    by_severity: dict[str, int] = {}
    by_state: dict[str, int] = {}
    kev = 0
    open_count = 0
    for sev, state, st, n in rows:
        by_severity[sev] = by_severity.get(sev, 0) + n
        by_state[state] = by_state.get(state, 0) + n
        if st == "open":
            open_count += n
    kev_count = session.scalar(
        select(func.count()).select_from(SecurityFinding).where(
            SecurityFinding.project_id == project.id,
            SecurityFinding.cisa_kev.is_(True))) or 0
    comp_count = session.scalar(
        select(func.count()).select_from(SecuritySoftwareComponent)
        .where(SecuritySoftwareComponent.project_id == project.id)) or 0
    with_version = session.scalar(
        select(func.count()).select_from(SecuritySoftwareComponent)
        .where(SecuritySoftwareComponent.project_id == project.id,
               SecuritySoftwareComponent.version.isnot(None))) or 0
    return {
        "project_id": project.id,
        "components": {"total": comp_count, "with_version": with_version},
        "findings": {
            "total": sum(by_severity.values()),
            "open": open_count,
            "cisa_kev": kev_count,
            "by_severity": by_severity,
            "by_state": by_state,
        },
    }


@router.get("/security/vulnerabilities/findings")
def list_findings(
    project_id_or_slug: str,
    asset_id: Optional[str] = Query(default=None),
    component_id: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    status_: Optional[str] = Query(default=None, alias="status"),
    cve_id: Optional[str] = Query(default=None),
    kev: Optional[bool] = Query(default=None),
    q: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    qy = select(SecurityFinding).where(
        SecurityFinding.project_id == project.id)
    if asset_id:
        qy = qy.where(SecurityFinding.asset_id == asset_id)
    if component_id:
        qy = qy.where(SecurityFinding.component_id == component_id)
    if severity:
        qy = qy.where(SecurityFinding.severity == severity.lower())
    if state:
        qy = qy.where(SecurityFinding.state == state.lower())
    if status_:
        qy = qy.where(SecurityFinding.status == status_.lower())
    if cve_id:
        qy = qy.where(SecurityFinding.cve_id.ilike(f"%{cve_id}%"))
    if kev is not None:
        qy = qy.where(SecurityFinding.cisa_kev.is_(kev))
    if q:
        qy = qy.where(
            (SecurityFinding.vuln_id.ilike(f"%{q}%"))
            | (SecurityFinding.title.ilike(f"%{q}%")))
    findings = session.scalars(qy.order_by(
        SecurityFinding.discovered_at.desc())).all()
    assets = _asset_map(session, {f.asset_id for f in findings})
    comp_ids = {f.component_id for f in findings if f.component_id}
    comps = {c.id: c for c in session.scalars(
        select(SecuritySoftwareComponent).where(
            SecuritySoftwareComponent.id.in_(comp_ids))).all()} \
        if comp_ids else {}
    return {"items": [_finding_resp(f, assets, comps)
                      for f in findings],
            "total": len(findings)}


@router.get("/security/vulnerabilities/findings/{finding_id}")
def get_finding(
    project_id_or_slug: str, finding_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    f = session.get(SecurityFinding, finding_id)
    if f is None or f.project_id != project.id:
        raise NotFoundError("Finding not found")
    assets = _asset_map(session, {f.asset_id})
    comps = {}
    if f.component_id:
        c = session.get(SecuritySoftwareComponent, f.component_id)
        if c:
            comps[c.id] = c
    return _finding_resp(f, assets, comps)


class FindingStatusIn(BaseModel):
    status: str = Field(min_length=1, max_length=20)
    suppression_reason: Optional[str] = Field(default=None,
                                              max_length=2000)


@router.patch("/security/vulnerabilities/findings/{finding_id}")
def set_finding_status(
    project_id_or_slug: str, finding_id: str, data: FindingStatusIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    f = session.get(SecurityFinding, finding_id)
    if f is None or f.project_id != project.id:
        raise NotFoundError("Finding not found")
    new_status = data.status.strip().lower()
    if new_status not in vi.FINDING_STATUSES:
        raise ConflictError(
            f"Invalid status '{data.status}'. "
            f"Allowed: {vi.FINDING_STATUSES}", code="invalid_status")
    if new_status == "suppressed" and not (data.suppression_reason
                                           or "").strip():
        raise ConflictError(
            "suppression_reason is required when suppressing a finding",
            code="suppression_reason_required")
    f.status = new_status
    f.suppression_reason = (
        data.suppression_reason.strip()
        if new_status == "suppressed" and data.suppression_reason
        else (None if new_status != "suppressed" else f.suppression_reason))
    vi.sec.record_audit(
        session, project.id, "finding_status_changed", identity.owner,
        details={"finding_id": f.id, "vuln_id": f.vuln_id,
                 "status": new_status})
    session.commit()
    assets = _asset_map(session, {f.asset_id})
    comps = {}
    if f.component_id:
        c = session.get(SecuritySoftwareComponent, f.component_id)
        if c:
            comps[c.id] = c
    return _finding_resp(f, assets, comps)


@router.get("/security/vulnerabilities/cves/{cve_id}")
def cve_detail(
    project_id_or_slug: str, cve_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """CVE detail: project findings + public feed records (NVD, KEV,
    OSV) — feed fetches are cached and failures degrade gracefully."""
    project = _project(project_id_or_slug, identity, project_service)
    findings = session.scalars(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project.id,
            SecurityFinding.cve_id == cve_id.upper())).all()
    assets = _asset_map(session, {f.asset_id for f in findings})
    comp_ids = {f.component_id for f in findings if f.component_id}
    comps = {c.id: c for c in session.scalars(
        select(SecuritySoftwareComponent).where(
            SecuritySoftwareComponent.id.in_(comp_ids))).all()} \
        if comp_ids else {}

    feed: dict[str, Any] = {"nvd": None, "kev": None, "osv": None,
                            "errors": {}}
    try:
        feed["nvd"] = vi.fetch_nvd_cve(session, cve_id)
    except Exception as exc:  # noqa: BLE001
        feed["errors"]["nvd"] = str(exc)[:200]
    try:
        kev = vi.fetch_cisa_kev(session)
        feed["kev"] = kev.get(cve_id.upper())
    except Exception as exc:  # noqa: BLE001
        feed["errors"]["cisa_kev"] = str(exc)[:200]
    try:
        osv_id = None
        for f in findings:
            if f.vuln_id and not f.vuln_id.upper().startswith("CVE-"):
                osv_id = f.vuln_id
        feed["osv"] = (vi.fetch_osv_vuln_detail(session, osv_id)
                       if osv_id else None)
    except Exception as exc:  # noqa: BLE001
        feed["errors"]["osv"] = str(exc)[:200]

    return {
        "cve_id": cve_id.upper(),
        "findings": [_finding_resp(f, assets, comps) for f in findings],
        "finding_count": len(findings),
        "feed": feed,
    }


@router.get("/security/vulnerabilities/export")
def export_findings(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    findings = session.scalars(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project.id)).all()
    comps = session.scalars(
        select(SecuritySoftwareComponent).where(
            SecuritySoftwareComponent.project_id == project.id)).all()
    return {
        "project_id": project.id,
        "exported_at": vi._now().isoformat(),
        "components": [{
            "id": c.id, "asset_id": c.asset_id, "vendor": c.vendor,
            "product": c.product, "component": c.component,
            "version": c.version, "ecosystem": c.ecosystem,
            "version_confidence": c.version_confidence,
            "detection_source": c.detection_source,
        } for c in comps],
        "findings": [{
            "id": f.id, "asset_id": f.asset_id,
            "component_id": f.component_id, "cve_id": f.cve_id,
            "vuln_id": f.vuln_id, "state": f.state,
            "confidence": f.confidence, "status": f.status,
            "severity": f.severity, "cvss_score": f.cvss_score,
            "cisa_kev": f.cisa_kev,
            "affected_version": f.affected_version,
            "remediation": f.remediation_json,
            "source": f.source, "discovered_at":
                f.discovered_at.isoformat() if f.discovered_at else None,
        } for f in findings],
    }


# ── vulnerability scan runs ───────────────────────────────────────────────


class VulnScanIn(BaseModel):
    scope_id: str = Field(min_length=1, max_length=36)
    component_ids: Optional[list[str]] = Field(default=None,
                                                max_length=200)


@router.post("/security/vuln-scans",
             status_code=status.HTTP_201_CREATED)
def create_vuln_scan(
    project_id_or_slug: str, data: VulnScanIn,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = vi.request_vuln_scan(
        session, project.id, scope_id=data.scope_id,
        component_ids=data.component_ids, actor=identity.owner)
    if run.status == "authorized":
        job = JobService(session, queue).create_job(
            JobCreate(job_type="security.vuln.scan",
                      payload={"run_id": run.id}, max_attempts=2),
            project_id=project.id, actor=identity.owner)
        run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/security/vuln-scans")
def list_vuln_scans(
    project_id_or_slug: str,
    run_status: Optional[str] = Query(default=None),
    scope_id: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    q = select(SecurityVulnScanRun).where(
        SecurityVulnScanRun.project_id == project.id)
    if run_status:
        q = q.where(SecurityVulnScanRun.status == run_status)
    if scope_id:
        q = q.where(SecurityVulnScanRun.scope_id == scope_id)
    runs = session.scalars(q.order_by(
        SecurityVulnScanRun.created_at.desc())).all()
    return {"items": [_run_resp(r) for r in runs], "total": len(runs)}


@router.get("/security/vuln-scans/{run_id}")
def get_vuln_scan(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = session.get(SecurityVulnScanRun, run_id)
    if run is None or run.project_id != project.id:
        raise NotFoundError("Vulnerability scan run not found")
    return _run_resp(run)


@router.post("/security/vuln-scans/{run_id}/cancel")
def cancel_vuln_scan(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = session.get(SecurityVulnScanRun, run_id)
    if run is None or run.project_id != project.id:
        raise NotFoundError("Vulnerability scan run not found")
    vi.cancel_vuln_scan(session, run, identity.owner)
    session.commit()
    return _run_resp(run)
