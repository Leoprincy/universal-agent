"""Stage 14.6 — security risk analysis & remediation intelligence.

Normalizes open issues from vulnerability findings (14.3),
configuration findings (14.4) and threat-correlation alerts (14.5)
into unified, explainably-scored remediation items, and tracks their
remediation lifecycle.

Scoring is deterministic and versioned (``RISK_SCORE_VERSION``). Every
score exposes its factor breakdown; missing inputs contribute zero and
are listed under ``missing`` — scores are never inflated by absent
information. Severity, evidence confidence and business impact remain
separate axes; ``band`` is derived, not asserted.

This module never contacts targets, never alters customer systems, and
never auto-resolves risk acceptance — ``risk_accepted`` requires an
explicit authenticated human decision with a reason.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    SecurityConfigFinding,
    SecurityFinding,
    SecurityInventoryAsset,
    SecurityRiskItem,
    SecurityRiskItemEvent,
    SecurityRiskSyncRun,
    SecurityThreatAlert,
)
from app.security import configassess, service as sec

logger = logging.getLogger(__name__)

RISK_SCORE_VERSION = "risk-v1"
SYNC_TYPE = "security.risk.sync"

# ── scoring ───────────────────────────────────────────────────────────────

SEVERITY_POINTS = {
    "critical": 40.0, "high": 28.0, "medium": 16.0,
    "low": 6.0, "info": 2.0, "none": 0.0, "unknown": 0.0,
}
CONFIDENCE_FACTOR = {"high": 1.0, "medium": 0.7, "low": 0.4}
IMPACT_POINTS = {"critical": 12.0, "high": 8.0, "medium": 4.0,
                 "low": 1.0}
STATE_POINTS = {"confirmed": 6.0, "probable": 3.0, "potential": 1.0,
                "needs_verification": 0.0, "not_affected": 0.0}

# asset types that represent internet-reachable infrastructure
EXPOSED_ASSET_TYPES = {
    "domain", "subdomain", "hostname", "website", "web_application",
    "web_app", "api", "service", "ip", "url",
}

BAND_THRESHOLDS = ((70.0, "critical"), (50.0, "high"),
                   (30.0, "medium"), (12.0, "low"))

ITEM_STATUSES = ("open", "accepted", "in_progress", "resolved",
                 "risk_accepted", "false_positive", "reopened")
OPEN_STATUSES = ("open", "accepted", "in_progress", "reopened",
                 "risk_accepted")

# explicit transition map — 'reopened' always lands on 'open'
_TRANSITIONS: dict[str, set[str]] = {
    "open": {"accepted", "in_progress", "resolved", "risk_accepted",
             "false_positive"},
    "accepted": {"in_progress", "resolved", "risk_accepted",
                 "false_positive", "open"},
    "in_progress": {"resolved", "risk_accepted", "false_positive",
                    "accepted", "open"},
    "reopened": {"accepted", "in_progress", "resolved", "risk_accepted",
                 "false_positive"},
    "resolved": {"reopened"},
    "risk_accepted": {"reopened", "in_progress", "resolved"},
    "false_positive": {"reopened"},
}

REASON_REQUIRED = {"risk_accepted", "false_positive", "reopened"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _band_for(score: float) -> str:
    for threshold, band in BAND_THRESHOLDS:
        if score >= threshold:
            return band
    return "info"


def _asset_exposed(asset: Optional[SecurityInventoryAsset]) -> Optional[bool]:
    """True/False when exposure is known, None when unknown."""
    if asset is None:
        return None
    meta = asset.metadata_json or {}
    if meta.get("exposed") is True:
        return True
    if meta.get("exposed") is False:
        return False
    return asset.asset_type in EXPOSED_ASSET_TYPES


def compute_risk_score(
    *,
    severity: Optional[str],
    confidence: Optional[str],
    state: Optional[str] = None,
    cisa_kev: bool = False,
    cvss: Optional[float] = None,
    asset: Optional[SecurityInventoryAsset] = None,
    business_impact: Optional[str] = None,
    first_seen_at: Optional[datetime] = None,
    match_type: Optional[str] = None,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Deterministic, explainable risk score (0–100).

    Returns ``{score, band, factors, missing, version}``. Every factor
    records its point contribution; absent inputs contribute 0 and are
    named in ``missing``.
    """
    now = now or _now()
    missing: list[str] = []

    sev = (severity or "unknown").lower()
    sev_pts = SEVERITY_POINTS.get(sev, 0.0)
    if sev in ("unknown", "none", ""):
        missing.append("severity")

    conf = (confidence or "low").lower()
    conf_factor = CONFIDENCE_FACTOR.get(conf, 0.4)

    # exploitability evidence — KEV, finding state, CVSS
    exploit_pts = 0.0
    exploit_notes: list[str] = []
    if cisa_kev:
        exploit_pts += 15.0
        exploit_notes.append("cisa_kev")
    st = (state or "").lower()
    if st in STATE_POINTS and STATE_POINTS[st] > 0:
        exploit_pts += STATE_POINTS[st]
        exploit_notes.append(f"state:{st}")
    if cvss is not None:
        if cvss >= 9.0:
            exploit_pts += 6.0
        elif cvss >= 7.0:
            exploit_pts += 3.0
        elif cvss >= 4.0:
            exploit_pts += 1.0
        exploit_notes.append(f"cvss:{cvss}")
    exploit_pts = min(exploit_pts, 24.0)
    if not exploit_notes:
        missing.append("exploitability_evidence")

    # asset exposure
    exposed = _asset_exposed(asset)
    exposure_pts = 10.0 if exposed is True else 0.0
    if exposed is None:
        missing.append("asset_exposure")
    elif exposed is False:
        missing.append("not_externally_exposed")

    # importance — only explicit business impact counts
    impact = (business_impact or "").lower() or None
    if impact is None and asset is not None:
        meta_impact = ((asset.metadata_json or {})
                       .get("business_impact") or "").lower() or None
        if meta_impact in IMPACT_POINTS:
            impact = meta_impact
    importance_pts = IMPACT_POINTS.get(impact, 0.0) if impact else 0.0
    if not impact:
        missing.append("business_impact")

    # finding age — small nudge for long-open issues
    age_pts = 0.0
    anchor = first_seen_at
    if anchor is not None:
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=timezone.utc)
        days = (now - anchor).days
        if days > 180:
            age_pts = 4.0
        elif days > 90:
            age_pts = 3.0
        elif days > 30:
            age_pts = 2.0
        elif days > 7:
            age_pts = 1.0
    else:
        missing.append("finding_age")

    # threat-alert match quality slightly informs confidence of impact
    subtotal = (sev_pts + exploit_pts + exposure_pts + importance_pts
                + age_pts)
    score = round(subtotal * conf_factor, 1)
    score = max(0.0, min(100.0, score))

    return {
        "score": score,
        "band": _band_for(score),
        "version": RISK_SCORE_VERSION,
        "factors": {
            "severity": {"points": sev_pts, "value": sev},
            "exploitability": {"points": exploit_pts,
                               "evidence": exploit_notes},
            "exposure": {"points": exposure_pts,
                         "exposed": exposed},
            "importance": {"points": importance_pts,
                           "business_impact": impact},
            "age": {"points": age_pts},
            "subtotal": round(subtotal, 1),
            "confidence_factor": conf_factor,
            "confidence": conf,
        },
        "missing": missing,
    }


# ── recommendations ───────────────────────────────────────────────────────


def _vuln_recommendation(f: SecurityFinding) -> dict[str, Any]:
    refs = f.remediation_json or []
    vendor_ref = f.source_url or (refs[0] if refs else None)
    comp = ""
    ev = f.evidence_json or {}
    if isinstance(ev, dict):
        comp = ev.get("product") or ev.get("component") or ""
    target = comp or f.vuln_id
    fix = (f"Apply the vendor fix for {f.vuln_id}"
           + (f" on {target}" if target else "")
           + (f" (affected version {f.affected_version})"
              if f.affected_version else "")
           + ". Upgrade to a fixed release or apply the vendor patch.")
    reason_bits = [f"{f.severity} severity"]
    if f.cisa_kev:
        reason_bits.append("catalogued as known-exploited (CISA KEV)")
    reason_bits.append(f"finding state: {f.state}")
    rec = {
        "fix": fix,
        "reason": "; ".join(reason_bits) + ".",
        "evidence": {
            "cve": f.cve_id, "vuln_id": f.vuln_id,
            "state": f.state, "confidence": f.confidence,
            "cisa_kev": f.cisa_kev,
            "affected_version": f.affected_version,
            "source": f.source, "source_url": f.source_url,
        },
        "priority": None,  # filled by caller with band
        "vendor_ref": vendor_ref,
        "validation": ("Re-run a vulnerability scan "
                       "(security_vuln_scan) for the affected asset and "
                       "confirm the finding resolves or moves to "
                       "not_affected."),
        "dependencies": ([{"component": comp}] if comp else []),
    }
    # effort only when a version upgrade/patch is the documented path
    if f.affected_version or refs:
        rec["effort"] = "medium"
    return rec


def _config_recommendation(cf: SecurityConfigFinding) -> dict[str, Any]:
    check = configassess.CHECKS.get(cf.check_id)
    fix = cf.remediation or (check.remediation if check else None) \
        or "Review the check guidance and remediate the configuration."
    reason = (f"{cf.check_title or cf.check_id} evaluated as "
              f"'{cf.result}'"
              + (f" — {cf.detail}" if cf.detail else "") + ".")
    rec = {
        "fix": fix,
        "reason": reason,
        "evidence": {
            "check_id": cf.check_id, "result": cf.result,
            "method": cf.method, "checked_at": (
                cf.checked_at.isoformat() if cf.checked_at else None),
            "evidence": cf.evidence_json,
        },
        "priority": None,
        "vendor_ref": None,
        "validation": (f"Re-run a configuration assessment and confirm "
                       f"check '{cf.check_id}' passes for this asset."),
        "dependencies": [],
    }
    # header/DNS record fixes are typically low effort; probes that
    # require architectural change stay unestimated
    if cf.check_id.startswith(("http.", "email.", "dns.")):
        rec["effort"] = "low"
    return rec


def _alert_recommendation(a: SecurityThreatAlert) -> dict[str, Any]:
    itype = ((a.evidence_json or {}).get("indicator_type")
             if isinstance(a.evidence_json, dict) else None)
    val = ((a.evidence_json or {}).get("indicator")
           if isinstance(a.evidence_json, dict) else None)
    if itype == "cve":
        fix = ("Treat as an exploited-vulnerability exposure: apply the "
               "vendor fix or compensating control for the matched CVE "
               "on the affected asset, and hunt for indicators of "
               "exploitation.")
    elif itype in ("ip", "domain", "url"):
        fix = ("Defensively contain the exposure: block/quarantine the "
               "reported indicator at the perimeter where policy allows, "
               "investigate the matched asset for compromise indicators, "
               "and revoke/rotate credentials if compromise is "
               "confirmed. Do not contact the indicator host.")
    else:
        fix = ("Review the indicator context with the asset owner; "
               "verify whether the associated software or exposure "
               "requires remediation.")
    rec = {
        "fix": fix,
        "reason": (f"{a.source} threat intelligence produced a "
                   f"{a.match_type} match against authorized "
                   f"infrastructure ({a.severity} severity). This is an "
                   "intelligence correlation, not proof of compromise."),
        "evidence": {
            "alert_id": a.id, "match_type": a.match_type,
            "indicator": val, "indicator_type": itype,
            "source": a.source,
        },
        "priority": None,
        "vendor_ref": None,
        "validation": ("Re-run a threat-intelligence sync; the alert "
                       "auto-resolves when the indicator expires or is "
                       "revoked by the source."),
        "dependencies": [],
    }
    return rec


# ── sync: unify sources into risk items ───────────────────────────────────


def _vuln_candidates(session: Session, project_id: str
                     ) -> dict[tuple[str, str], dict[str, Any]]:
    rows = session.scalars(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project_id,
            SecurityFinding.status == "open",
            SecurityFinding.state != "not_affected")).all()
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for f in rows:
        out[("vuln_finding", f.id)] = {
            "asset_id": f.asset_id,
            "title": (f"{f.cve_id}: {f.title or f.vuln_id}"),
            "detail": (f"{f.state} vulnerability finding on "
                       f"{f.vuln_id}"
                       + (f" ({f.affected_version})"
                          if f.affected_version else "")),
            "severity": f.severity,
            "confidence": f.confidence,
            "state": f.state, "cisa_kev": f.cisa_kev,
            "cvss": f.cvss_score,
            "first_seen": f.discovered_at,
            "recommendation": _vuln_recommendation(f),
            "source_ref": {"type": "vuln_finding", "id": f.id,
                           "cve": f.cve_id},
        }
    return out


def _config_candidates(session: Session, project_id: str
                       ) -> dict[tuple[str, str], dict[str, Any]]:
    rows = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project_id,
            SecurityConfigFinding.status.in_(
                ("open", "acknowledged")),
            SecurityConfigFinding.result.in_(
                ("failed", "warning")))).all()
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for cf in rows:
        out[("config_finding", cf.id)] = {
            "asset_id": cf.asset_id,
            "title": (f"{cf.check_title or cf.check_id}: {cf.result}"),
            "detail": cf.detail,
            "severity": cf.severity, "confidence": cf.confidence,
            "first_seen": cf.created_at,
            "recommendation": _config_recommendation(cf),
            "source_ref": {"type": "config_finding", "id": cf.id,
                           "check_id": cf.check_id},
        }
    return out


def _alert_candidates(session: Session, project_id: str
                      ) -> dict[tuple[str, str], dict[str, Any]]:
    rows = session.scalars(
        select(SecurityThreatAlert).where(
            SecurityThreatAlert.project_id == project_id,
            SecurityThreatAlert.status.in_(
                ("open", "acknowledged")))).all()
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for a in rows:
        out[("threat_alert", a.id)] = {
            "asset_id": a.asset_id,
            "title": a.title,
            "detail": a.detail,
            "severity": a.severity, "confidence": a.confidence,
            "state": None, "cisa_kev": a.source == "cisa_kev",
            "cvss": None,
            "match_type": a.match_type,
            "first_seen": a.created_at,
            "recommendation": _alert_recommendation(a),
            "source_ref": {"type": "threat_alert", "id": a.id,
                           "source": a.source},
        }
    return out


def _gather_candidates(session: Session, project_id: str
                       ) -> dict[tuple[str, str], dict[str, Any]]:
    out = _vuln_candidates(session, project_id)
    out.update(_config_candidates(session, project_id))
    out.update(_alert_candidates(session, project_id))
    return out


def request_risk_sync(session: Session, project_id: str, *,
                      actor: str = "system"
                      ) -> SecurityRiskSyncRun:
    run = SecurityRiskSyncRun(
        id=str(uuid.uuid4()), project_id=project_id,
        status="requested", requested_by=actor)
    session.add(run)
    sec.record_audit(
        session, project_id, "risk_sync_requested", actor,
        details={"run_id": run.id})
    session.flush()
    return run


def cancel_risk_sync(session: Session, run: SecurityRiskSyncRun,
                     actor: str) -> SecurityRiskSyncRun:
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        raise ConflictError(
            f"Cannot cancel sync in status '{run.status}'",
            code="invalid_sync_transition")
    run.cancel_requested_at = _now()
    run.cancel_requested_by = actor
    if run.status == "requested":
        run.status = "cancelled"
        run.finished_at = _now()
    session.flush()
    return run


def _cancelled(session: Session, run: SecurityRiskSyncRun) -> bool:
    # Targeted column read — never expire the run row (would discard
    # pending stats_json writes).
    return session.scalar(
        select(SecurityRiskSyncRun.cancel_requested_at)
        .where(SecurityRiskSyncRun.id == run.id)) is not None


def _record_event(session: Session, item: SecurityRiskItem, *,
                  from_status: Optional[str], to_status: str,
                  actor: str, reason: Optional[str] = None,
                  evidence: Optional[dict[str, Any]] = None,
                  resolution_ref: Optional[str] = None
                  ) -> SecurityRiskItemEvent:
    ev = SecurityRiskItemEvent(
        id=str(uuid.uuid4()), item_id=item.id,
        project_id=item.project_id, from_status=from_status,
        to_status=to_status, actor=actor, reason=reason,
        evidence_json=evidence, resolution_ref=resolution_ref)
    session.add(ev)
    return ev


def execute_risk_sync(session: Session, run_id: str,
                      job_id: Optional[str] = None
                      ) -> dict[str, Any]:
    """Rebuild/refresh unified risk items from open findings.

    Triage status set by operators is preserved across syncs; items
    whose source finding closed are auto-resolved (with an event).
    """
    run = session.get(SecurityRiskSyncRun, run_id)
    if run is None:
        raise NotFoundError("Risk sync run not found")
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        return {"status": run.status, "reason": "already terminal"}

    dis = sec.security_disabled(session, run.project_id)
    if dis is not None:
        run.status = "blocked"
        run.error = f"security_disabled:{dis}"
        run.finished_at = _now()
        sec.record_audit(
            session, run.project_id, "risk_sync_blocked", "system",
            details={"run_id": run.id, "reason": run.error})
        return {"status": "blocked", "reason": run.error}

    run.status = "running"
    run.started_at = _now()
    if job_id:
        run.job_id = job_id
    session.flush()

    stats: dict[str, Any] = {
        "items_new": 0, "items_updated": 0, "items_resolved": 0,
        "items_scored": 0, "current": None}

    candidates = _gather_candidates(session, run.project_id)
    existing = {
        (i.source_type, i.source_id): i
        for i in session.scalars(
            select(SecurityRiskItem).where(
                SecurityRiskItem.project_id == run.project_id)).all()}

    assets = {a.id: a for a in session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == run.project_id)).all()}

    seen: set[tuple[str, str]] = set()
    for (stype, sid), cand in candidates.items():
        if _cancelled(session, run):
            break
        stats["current"] = f"score:{stype}:{sid[:8]}"
        run.stats_json = dict(stats)
        session.flush()
        seen.add((stype, sid))
        item = existing.get((stype, sid))
        asset = assets.get(cand["asset_id"]) if cand["asset_id"] else None
        scored = compute_risk_score(
            severity=cand["severity"], confidence=cand["confidence"],
            state=cand.get("state"), cisa_kev=cand.get("cisa_kev", False),
            cvss=cand.get("cvss"), asset=asset,
            business_impact=item.business_impact if item else None,
            first_seen_at=(item.first_seen_at if item
                           else cand["first_seen"]),
            match_type=cand.get("match_type"))
        rec = dict(cand["recommendation"])
        rec["priority"] = scored["band"]
        if item is None:
            item = SecurityRiskItem(
                id=str(uuid.uuid4()), project_id=run.project_id,
                source_type=stype, source_id=sid,
                asset_id=cand["asset_id"], title=cand["title"][:300],
                detail=cand["detail"], severity=cand["severity"],
                confidence=cand["confidence"],
                score=scored["score"], band=scored["band"],
                score_version=scored["version"],
                factors_json={**scored["factors"],
                              "missing": scored["missing"],
                              "source_ref": cand["source_ref"]},
                recommendation_json=rec,
                status="open", first_seen_at=cand["first_seen"],
                last_seen_at=_now())
            session.add(item)
            _record_event(
                session, item, from_status=None, to_status="open",
                actor="system", reason="created from open finding",
                evidence=cand["source_ref"])
            stats["items_new"] += 1
        else:
            item.title = cand["title"][:300]
            item.detail = cand["detail"]
            item.severity = cand["severity"]
            item.confidence = cand["confidence"]
            item.asset_id = cand["asset_id"]
            item.score = scored["score"]
            item.band = scored["band"]
            item.score_version = scored["version"]
            item.factors_json = {**scored["factors"],
                                 "missing": scored["missing"],
                                 "source_ref": cand["source_ref"]}
            item.recommendation_json = rec
            item.last_seen_at = _now()
            stats["items_updated"] += 1
        stats["items_scored"] += 1
        session.flush()

    # auto-resolve items whose source finding is no longer open
    for (stype, sid), item in existing.items():
        if (stype, sid) in seen:
            continue
        if item.status in ("resolved", "false_positive"):
            continue
        prev = item.status
        item.status = "resolved"
        item.status_reason = "source finding no longer open"
        item.status_changed_by = "system"
        item.status_changed_at = _now()
        item.last_seen_at = _now()
        _record_event(
            session, item, from_status=prev, to_status="resolved",
            actor="system", reason="source finding closed")
        stats["items_resolved"] += 1
        session.flush()

    stats["current"] = None
    run.stats_json = dict(stats)
    if _cancelled(session, run):
        run.status = "cancelled"
    else:
        run.status = "completed"
    run.finished_at = _now()
    session.flush()
    sec.record_audit(
        session, run.project_id,
        "risk_sync_" + run.status, "system",
        details={"run_id": run.id,
                 "stats": {k: v for k, v in stats.items()
                           if k != "current"}})
    session.flush()
    return {"status": run.status, "stats": stats}


# ── status management ─────────────────────────────────────────────────────


def set_item_status(
    session: Session, item: SecurityRiskItem, *,
    status: Optional[str] = None, actor: str = "system",
    human: bool = False,
    reason: Optional[str] = None,
    resolution_ref: Optional[str] = None,
    evidence: Optional[dict[str, Any]] = None,
    business_impact: Optional[str] = None,
) -> SecurityRiskItem:
    """Transition an item's remediation status (or update impact only
    when ``status`` is None).

    ``risk_accepted`` additionally requires an authenticated human
    actor and a documented reason — it is a risk decision, not a
    triage shortcut. Every transition appends an audit event.
    """
    if status is not None:
        if status not in ITEM_STATUSES:
            raise ConflictError(f"Invalid risk item status '{status}'",
                                code="invalid_status")
        if status == "risk_accepted" and not (human
                                              and actor != "system"):
            raise ConflictError(
                "risk_accepted requires an authenticated human "
                "decision", code="human_decision_required")
        if status in REASON_REQUIRED and not (reason or "").strip():
            raise ConflictError(
                f"reason is required for status '{status}'",
                code="reason_required")
        if status == "reopened":
            if item.status not in ("resolved", "risk_accepted",
                                   "false_positive"):
                raise ConflictError(
                    f"Cannot reopen item in status '{item.status}'",
                    code="invalid_transition")
        elif status != item.status and status not in _TRANSITIONS.get(
                item.status, set()):
            raise ConflictError(
                f"Cannot transition '{item.status}' → '{status}'",
                code="invalid_transition")

    if business_impact is not None:
        if business_impact not in IMPACT_POINTS:
            raise ConflictError(
                f"Invalid business_impact '{business_impact}'",
                code="invalid_impact")
        item.business_impact = business_impact
        _rescore_item(session, item)

    if status is None and business_impact is None:
        return item

    from_status = item.status
    if status is not None and status != item.status:
        item.status = status
        item.status_reason = (reason or "").strip() or None
        item.resolution_ref = (resolution_ref or "").strip() or None
        item.status_changed_by = actor
        item.status_changed_at = _now()
    elif business_impact is not None:
        item.status_changed_by = actor
        item.status_changed_at = _now()
    _record_event(
        session, item, from_status=from_status, to_status=item.status,
        actor=actor, reason=(reason or "").strip() or None,
        evidence=evidence, resolution_ref=item.resolution_ref)
    session.flush()
    return item


def _rescore_item(session: Session, item: SecurityRiskItem) -> None:
    """Recompute score after business_impact changes, reusing stored
    factor components (exploitability/exposure/age are unchanged)."""
    factors = item.factors_json or {}
    f = factors.get("factors", factors)
    sev_pts = float((f.get("severity") or {}).get("points", 0.0))
    exp_pts = float((f.get("exploitability") or {}).get("points", 0.0))
    expo_pts = float((f.get("exposure") or {}).get("points", 0.0))
    age_pts = float((f.get("age") or {}).get("points", 0.0))
    conf_factor = float(f.get("confidence_factor", 0.4))
    impact_pts = IMPACT_POINTS.get(
        (item.business_impact or "").lower(), 0.0)
    subtotal = sev_pts + exp_pts + expo_pts + impact_pts + age_pts
    score = round(max(0.0, min(100.0, subtotal * conf_factor)), 1)
    item.score = score
    item.band = _band_for(score)
    new_factors = dict(factors)
    new_factors["importance"] = {
        "points": impact_pts, "business_impact": item.business_impact}
    new_factors["subtotal"] = round(subtotal, 1)
    item.factors_json = new_factors


# ── read models ───────────────────────────────────────────────────────────


def asset_risk_rollup(session: Session, project_id: str
                      ) -> list[dict[str, Any]]:
    """Per-asset aggregation: counts by band + worst score."""
    rows = session.execute(
        select(SecurityRiskItem.asset_id,
               func.count().label("total"),
               func.max(SecurityRiskItem.score).label("max_score"),
               func.array_agg(SecurityRiskItem.band).label("bands"))
        .where(SecurityRiskItem.project_id == project_id,
               SecurityRiskItem.status.in_(OPEN_STATUSES))
        .group_by(SecurityRiskItem.asset_id)).all()
    assets = {a.id: a for a in session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project_id,
            SecurityInventoryAsset.id.in_(
                [r.asset_id for r in rows if r.asset_id]))).all()}
    out = []
    for r in rows:
        a = assets.get(r.asset_id)
        bands = r.bands or []
        worst = ("critical" if "critical" in bands else
                 "high" if "high" in bands else
                 "medium" if "medium" in bands else
                 "low" if "low" in bands else "info")
        out.append({
            "asset_id": r.asset_id,
            "asset": (a.identifier if a else None),
            "asset_type": a.asset_type if a else None,
            "open_items": r.total,
            "max_score": round(float(r.max_score or 0), 1),
            "worst_band": worst,
        })
    out.sort(key=lambda x: (-x["max_score"], -x["open_items"]))
    return out


def overview(session: Session, project_id: str) -> dict[str, Any]:
    base = select(SecurityRiskItem).where(
        SecurityRiskItem.project_id == project_id)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    open_q = base.where(SecurityRiskItem.status.in_(OPEN_STATUSES))
    open_total = session.scalar(
        select(func.count()).select_from(open_q.subquery())) or 0
    by_band = dict(session.execute(
        select(SecurityRiskItem.band, func.count())
        .where(SecurityRiskItem.project_id == project_id,
               SecurityRiskItem.status.in_(OPEN_STATUSES))
        .group_by(SecurityRiskItem.band)).all())
    by_status = dict(session.execute(
        select(SecurityRiskItem.status, func.count())
        .where(SecurityRiskItem.project_id == project_id)
        .group_by(SecurityRiskItem.status)).all())
    by_source = dict(session.execute(
        select(SecurityRiskItem.source_type, func.count())
        .where(SecurityRiskItem.project_id == project_id,
               SecurityRiskItem.status.in_(OPEN_STATUSES))
        .group_by(SecurityRiskItem.source_type)).all())
    top = session.scalars(
        open_q.order_by(SecurityRiskItem.score.desc())
        .limit(10)).all()
    return {
        "total_items": total, "open_items": open_total,
        "by_band": by_band, "by_status": by_status,
        "by_source": by_source,
        "top_items": [{"id": i.id, "title": i.title,
                       "score": i.score, "band": i.band,
                       "severity": i.severity,
                       "source_type": i.source_type,
                       "asset_id": i.asset_id}
                      for i in top],
        "score_version": RISK_SCORE_VERSION,
    }
