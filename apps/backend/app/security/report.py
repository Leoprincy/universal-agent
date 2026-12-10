"""Stage 14.8 — defensive security report generation.

Builds an evidence-backed report from the Stage 14.2–14.7 data
stores. Every section keeps three classes distinct:

  verified  — observed by a completed run with supporting evidence
  potential — warnings, weak/contextual correlations, unconfirmed
              indicators
  unknown   — could not be verified (unable_to_verify, missing data,
              stale or absent coverage)

Nothing is invented: counts and lists come straight from the
database; provenance (run ids, sources, timestamps) is preserved.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.database.models import (
    Project,
    SecurityApproval,
    SecurityAuthorizationScope,
    SecurityConfigAssessmentRun,
    SecurityConfigFinding,
    SecurityDiscoveryRun,
    SecurityFinding,
    SecurityInventoryAsset,
    SecurityReport,
    SecurityRiskItem,
    SecurityThreatAlert,
    SecurityThreatIndicator,
    SecurityThreatSyncRun,
    SecurityVulnScanRun,
    SecurityWorkflow,
    SecurityWorkflowStep,
)
from app.security import service as sec

MAX_LIST = 50
MAX_RISK = 25


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _latest_run(session: Session, model, project_id: str):
    return session.scalar(
        select(model).where(model.project_id == project_id)
        .order_by(model.created_at.desc()).limit(1))


def _count(session: Session, model, project_id: str, **filters) -> int:
    q = select(func.count()).select_from(model).where(
        model.project_id == project_id)
    for k, v in filters.items():
        q = q.where(getattr(model, k) == v)
    return int(session.scalar(q) or 0)


def _asset_label(a: SecurityInventoryAsset) -> dict[str, Any]:
    return {"id": a.id, "type": a.asset_type,
            "identifier": a.identifier,
            "verification_state": a.verification_state,
            "state": a.state}


def generate_report(
    session: Session, project_id: str, *,
    scope_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    title: Optional[str] = None,
    actor: str = "system",
) -> SecurityReport:
    """Generate and persist a security report. Read-only against all
    security data — it never mutates findings or runs."""
    project = session.get(Project, project_id)
    if project is None:
        raise NotFoundError("Project not found")

    scope: Optional[SecurityAuthorizationScope] = None
    if scope_id:
        scope = session.get(SecurityAuthorizationScope, scope_id)
        if scope is None or scope.project_id != project_id:
            raise NotFoundError("Authorization scope not found")

    wf: Optional[SecurityWorkflow] = None
    if workflow_id:
        wf = session.get(SecurityWorkflow, workflow_id)
        if wf is None or wf.project_id != project_id:
            raise NotFoundError("Workflow not found")

    # ── scope & authorization ──────────────────────────────────────────
    scope_block: dict[str, Any] = {"scope_id": None,
                                   "authorization_ref": None,
                                   "status": "none",
                                   "note": "no authorization scope "
                                           "bound to this report"}
    if scope is not None:
        scope_block = {
            "scope_id": scope.id,
            "name": scope.name,
            "status": sec.effective_scope_status(scope),
            "authorization_ref": scope.authorization_ref,
            "authorized_targets": scope.authorized_targets_json,
            "permitted_types": scope.permitted_types_json,
            "prohibited_types": scope.prohibited_types_json,
            "valid_from": _iso(scope.valid_from),
            "expires_at": _iso(scope.expires_at),
            "created_by": scope.created_by,
            "approved_by": scope.approved_by,
        }

    # ── assets ─────────────────────────────────────────────────────────
    assets = list(session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project_id,
            SecurityInventoryAsset.state == "active")
        .order_by(SecurityInventoryAsset.identifier)
        .limit(MAX_LIST)).all())
    asset_total = _count(session, SecurityInventoryAsset, project_id,
                         state="active")

    # ── methods actually exercised (from run records) ──────────────────
    methods = {
        "discovery": [],
        "vulnerability_intel": [],
        "config_assessment": [],
        "threat_intel": [],
        "risk_scoring": [],
        "monitoring": [],
    }
    run_provenance: dict[str, Any] = {}
    for key, model, field in (
            ("discovery", SecurityDiscoveryRun, "methods_json"),
            ("vulnerability_intel", SecurityVulnScanRun, None),
            ("config_assessment", SecurityConfigAssessmentRun, None),
            ("threat_intel", SecurityThreatSyncRun, "feeds_json"),
            ("risk_scoring", None, None),
            ("monitoring", None, None)):
        if model is None:
            continue
        latest = _latest_run(session, model, project_id)
        if latest is None:
            continue
        run_provenance[key] = {
            "run_id": latest.id, "status": latest.status,
            "created_at": _iso(latest.created_at),
            "finished_at": _iso(getattr(latest, "finished_at", None)),
        }
        if field:
            val = getattr(latest, field, None) or []
            methods[key] = list(val)[:MAX_LIST]

    # workflow step provenance
    if wf is not None:
        steps = list(session.scalars(
            select(SecurityWorkflowStep).where(
                SecurityWorkflowStep.workflow_id == wf.id)
            .order_by(SecurityWorkflowStep.seq)).all())
        run_provenance["workflow"] = {
            "workflow_id": wf.id, "status": wf.status,
            "autonomy_level": wf.autonomy_level,
            "steps": [{"seq": s.seq, "step": s.step,
                       "status": s.status, "run_id": s.run_id,
                       "run_type": s.run_type} for s in steps],
        }

    # ── findings: verified vs potential vs unknown ──────────────────────
    vuln_findings = list(session.scalars(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project_id,
            SecurityFinding.status == "open")
        .order_by(SecurityFinding.severity, SecurityFinding.cve_id)
        .limit(MAX_LIST)).all())
    vuln_total = _count(session, SecurityFinding, project_id,
                        status="open")
    config_findings = list(session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project_id,
            SecurityConfigFinding.status == "open")
        .order_by(SecurityConfigFinding.severity)
        .limit(MAX_LIST)).all())
    config_total = _count(session, SecurityConfigFinding, project_id,
                          status="open")

    asset_ids = {a.id for a in assets}

    def _vuln_row(f: SecurityFinding) -> dict[str, Any]:
        # verified: matched against intel with evidence; potential:
        # low confidence or no evidence captured
        verified = bool(f.evidence_json) and f.confidence == "high"
        return {
            "classification": "verified" if verified else "potential",
            "cve_id": f.cve_id, "vuln_id": f.vuln_id,
            "title": f.title, "severity": f.severity,
            "confidence": f.confidence, "cvss_score": f.cvss_score,
            "cisa_kev": f.cisa_kev, "state": f.state,
            "asset_id": f.asset_id,
            "in_inventory_scope": f.asset_id in asset_ids,
            "source": f.source, "source_url": f.source_url,
            "has_evidence": bool(f.evidence_json),
        }

    def _config_row(f: SecurityConfigFinding) -> dict[str, Any]:
        verified = f.result in ("failed", "warning") and bool(
            f.evidence_json)
        return {
            "classification": ("verified" if verified
                               else "potential"),
            "check_id": f.check_id, "check_title": f.check_title,
            "result": f.result, "severity": f.severity,
            "confidence": f.confidence, "asset_id": f.asset_id,
            "in_inventory_scope": f.asset_id in asset_ids,
            "remediation": f.remediation,
            "has_evidence": bool(f.evidence_json),
            "checked_at": _iso(f.checked_at),
        }

    # ── threat correlations ─────────────────────────────────────────────
    threat_alerts = list(session.scalars(
        select(SecurityThreatAlert).where(
            SecurityThreatAlert.project_id == project_id,
            SecurityThreatAlert.status.in_(
                ("open", "acknowledged")))
        .order_by(SecurityThreatAlert.severity)
        .limit(MAX_LIST)).all())
    threat_total = _count(session, SecurityThreatAlert, project_id,
                          status="open") + _count(
        session, SecurityThreatAlert, project_id,
        status="acknowledged")

    def _alert_row(a: SecurityThreatAlert) -> dict[str, Any]:
        # direct matches with evidence = verified correlation;
        # contextual/weak = potential; never claims compromise
        cls = ("verified" if a.match_type == "direct"
               and a.evidence_json else "potential")
        return {
            "classification": cls,
            "title": a.title, "match_type": a.match_type,
            "severity": a.severity, "confidence": a.confidence,
            "status": a.status, "asset_id": a.asset_id,
            "finding_id": a.finding_id, "source": a.source,
            "note": "intelligence correlation — not evidence of "
                    "compromise",
        }

    alert_rows = [_alert_row(a) for a in threat_alerts]
    alert_verified = [r for r in alert_rows
                      if r["classification"] == "verified"]
    alert_potential = [r for r in alert_rows
                       if r["classification"] == "potential"]

    vuln_rows = [_vuln_row(f) for f in vuln_findings]
    config_rows = [_config_row(f) for f in config_findings]
    vuln_verified = [r for r in vuln_rows
                     if r["classification"] == "verified"]
    vuln_potential = [r for r in vuln_rows
                      if r["classification"] == "potential"]
    config_verified = [r for r in config_rows
                       if r["classification"] == "verified"]
    config_potential = [r for r in config_rows
                        if r["classification"] == "potential"]

    # ── unknowns / coverage gaps ────────────────────────────────────────
    unable_verify = _count(session, SecurityConfigFinding, project_id,
                           result="unable_to_verify")
    indicators = _count(session, SecurityThreatIndicator, project_id,
                        status="active")
    unverified_assets = _count(
        session, SecurityInventoryAsset, project_id,
        state="active") - _count(
        session, SecurityInventoryAsset, project_id,
        state="active", verification_state="verified")

    # ── risk priorities & remediation ───────────────────────────────────
    risk_items = list(session.scalars(
        select(SecurityRiskItem).where(
            SecurityRiskItem.project_id == project_id,
            SecurityRiskItem.status.in_(
                ("open", "in_progress", "reopened")))
        .order_by(SecurityRiskItem.score.desc())
        .limit(MAX_RISK)).all())
    risk_total = _count(session, SecurityRiskItem, project_id,
                        status="open") + _count(
        session, SecurityRiskItem, project_id,
        status="in_progress") + _count(
        session, SecurityRiskItem, project_id, status="reopened")

    def _risk_row(i: SecurityRiskItem) -> dict[str, Any]:
        return {
            "id": i.id, "title": i.title, "severity": i.severity,
            "score": i.score, "band": i.band,
            "score_version": i.score_version,
            "source_type": i.source_type, "status": i.status,
            "asset_id": i.asset_id,
            "in_inventory_scope": (i.asset_id in asset_ids
                                   if i.asset_id else None),
            "recommendation": i.recommendation_json,
        }

    accepted_risks = _count(session, SecurityRiskItem, project_id,
                            status="risk_accepted")
    approvals = list(session.scalars(
        select(SecurityApproval).where(
            SecurityApproval.project_id == project_id)
        .order_by(SecurityApproval.created_at.desc())
        .limit(MAX_LIST)).all())

    # ── limitations ─────────────────────────────────────────────────────
    limitations = [
        "Findings reflect authorized, non-intrusive checks only — no "
        "exploitation, authentication bypass or destructive testing "
        "was performed.",
        "'unable_to_verify' results mean evidence could not be "
        "collected safely; they are unknowns, not vulnerabilities.",
        "Threat correlations indicate intelligence matches, not "
        "confirmed compromise.",
        "Risk scores are deterministic (score_version recorded per "
        "item) and only as fresh as the last scoring run.",
    ]
    if scope is not None and scope.expires_at is not None:
        limitations.append(
            f"Authorization scope expires at "
            f"{_iso(scope.expires_at)} — findings after that point "
            "require re-authorization.")

    # stale coverage warnings
    day_ago = _now().timestamp() - 86400
    for key, prov in run_provenance.items():
        if key == "workflow":
            continue
        ts = prov.get("finished_at") or prov.get("created_at")
        if ts and datetime.fromisoformat(ts).timestamp() < day_ago:
            limitations.append(
                f"{key.replace('_', ' ')} data is older than 24h "
                f"(last run {ts}).")

    report_json = {
        "report_version": "sec-report-v1",
        "generated_at": _now().isoformat(),
        "project": {"id": project.id, "name": project.name,
                    "slug": project.slug},
        "generated_by": actor,
        "authorization": scope_block,
        "assessment_scope": {
            "scope_id": scope.id if scope else None,
            "note": "All assessed assets derive from the authorized "
                    "scope and in-scope inventory.",
        },
        "assets": {
            "total_active": asset_total,
            "listed": len(assets),
            "items": [_asset_label(a) for a in assets],
        },
        "methods": methods,
        "provenance": run_provenance,
        "findings": {
            "verified": {
                "vulnerability": vuln_verified,
                "configuration": config_verified,
                "threat_correlations": alert_verified,
            },
            "potential": {
                "vulnerability": vuln_potential,
                "configuration": config_potential,
                "threat_correlations": alert_potential,
            },
            "unknown": {
                "unable_to_verify_config_checks": unable_verify,
                "unverified_assets": unverified_assets,
                "note": "Items that could not be verified are "
                        "reported as unknown — never as findings.",
            },
            "totals": {
                "open_vulnerability_findings": vuln_total,
                "open_config_findings": config_total,
                "open_threat_alerts": threat_total,
                "active_threat_indicators": indicators,
            },
        },
        "risk": {
            "open_items": risk_total,
            "top": [_risk_row(i) for i in risk_items],
            "accepted_risks": accepted_risks,
            "score_version": (risk_items[0].score_version
                              if risk_items else None),
        },
        "remediation": {
            "items_with_recommendations": sum(
                1 for i in risk_items
                if i.recommendation_json),
            "recommendations": [
                {"id": i.id, "title": i.title, "band": i.band,
                 "status": i.status,
                 "recommendation": i.recommendation_json}
                for i in risk_items if i.recommendation_json][:MAX_RISK],
        },
        "approvals": [{
            "id": a.id, "type": a.approval_type, "status": a.status,
            "summary": a.summary, "requested_by": a.requested_by,
            "decided_by": a.decided_by,
            "decided_at": _iso(a.decided_at),
        } for a in approvals],
        "limitations": limitations,
        "timestamps": {
            "generated_at": _now().isoformat(),
            "scope_expires_at": _iso(scope.expires_at)
            if scope else None,
        },
    }

    rep = SecurityReport(
        id=str(uuid.uuid4()), project_id=project_id,
        scope_id=scope_id, workflow_id=workflow_id,
        title=(title or "Security report")[:200],
        status="final", report_json=report_json,
        generated_by=actor)
    session.add(rep)
    sec.record_audit(
        session, project_id, "security_report_generated", actor,
        details={"report_id": rep.id, "workflow_id": workflow_id,
                 "scope_id": scope_id})
    session.flush()
    return rep


def report_markdown(rep: SecurityReport) -> str:
    """Render a stored report as Markdown for export."""
    r = rep.report_json or {}
    lines = [
        f"# {rep.title}",
        "",
        f"- Generated: {r.get('generated_at')}",
        f"- Project: {r.get('project', {}).get('name')}",
        f"- Generated by: {rep.generated_by}",
        "",
        "## Authorization",
        "",
    ]
    auth = r.get("authorization") or {}
    lines += [
        f"- Scope: {auth.get('name') or auth.get('scope_id') or 'none'}",
        f"- Status: {auth.get('status')}",
        f"- Authorization ref: {auth.get('authorization_ref') or 'n/a'}",
        f"- Expires: {auth.get('expires_at') or 'n/a'}",
        "",
        "## Assets",
        "",
        f"- Active in-scope assets: "
        f"{(r.get('assets') or {}).get('total_active', 0)}",
        "",
        "## Findings",
        "",
    ]
    totals = ((r.get("findings") or {}).get("totals")) or {}
    lines += [
        f"- Open vulnerability findings: "
        f"{totals.get('open_vulnerability_findings', 0)}",
        f"- Open configuration findings: "
        f"{totals.get('open_config_findings', 0)}",
        f"- Open threat alerts: {totals.get('open_threat_alerts', 0)}",
        f"- Active threat indicators: "
        f"{totals.get('active_threat_indicators', 0)}",
        "",
        "## Risk",
        "",
        f"- Open risk items: {(r.get('risk') or {}).get('open_items', 0)}",
        f"- Accepted risks: "
        f"{(r.get('risk') or {}).get('accepted_risks', 0)}",
        "",
        "## Limitations",
        "",
    ]
    for lim in r.get("limitations") or []:
        lines.append(f"- {lim}")
    lines.append("")
    lines.append(
        "_Verified = evidence-backed observation. Potential = "
        "correlation/warning requiring confirmation. Unknown = could "
        "not be verified._")
    return "\n".join(lines)
