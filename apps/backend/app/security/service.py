"""Stage 14.1: cybersecurity authorization, policy enforcement, audit.

This module is the single enforcement point for the authorized
cybersecurity domain. Nothing in the API layer, frontend or job payload
is trusted — every assessment request and every job execution re-runs
``evaluate_assessment`` against persisted scope/policy state.

Guarantees:

- No assessment runs without an ``active`` scope owned by the project.
- Targets are normalized and matched against the registered scope
  (domain suffix, exact IP, CIDR containment, or asset reference).
- Rate, concurrency, type allow/deny lists, validity window and
  permitted time windows are all enforced server-side.
- A global env kill switch (``UGA_SECURITY_DISABLED``) and a
  project-level switch (``project.metadata_json.security_disabled``)
  block new work; the job handler re-checks before executing.
- Every decision — permitted or rejected — is written to the
  append-only ``security_audit_events`` table.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import uuid
from datetime import datetime, time, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    Project,
    SecurityAssessment,
    SecurityAsset,
    SecurityAuditEvent,
    SecurityAuthorizationScope,
    SecurityPolicy,
    SecurityScanProfile,
)

logger = logging.getLogger(__name__)

SCOPE_STATUSES = ("pending", "active", "suspended", "expired", "revoked")
ASSESSMENT_STATUSES = (
    "requested", "authorized", "running", "completed",
    "blocked", "failed", "cancelled",
)
ACTIVE_ASSESSMENT_STATES = ("requested", "authorized", "running")

_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,63}$", re.IGNORECASE)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


# ── kill switches ─────────────────────────────────────────────────────────


def security_disabled(session: Session, project_id: str) -> Optional[str]:
    """Worker-safe kill-switch check. Returns reason or None."""
    if os.getenv("UGA_SECURITY_DISABLED", "").lower() in ("1", "true"):
        return "global_kill_switch"
    p = session.get(Project, project_id)
    meta = (p.metadata_json or {}) if p else {}
    if meta.get("security_disabled"):
        return "project_kill_switch"
    return None


# ── audit (append-only) ───────────────────────────────────────────────────


def record_audit(
    session: Session,
    project_id: str,
    event_type: str,
    actor: str,
    *,
    scope_id: Optional[str] = None,
    assessment_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> SecurityAuditEvent:
    """Insert an audit event. There is intentionally no update/delete."""
    ev = SecurityAuditEvent(
        id=str(uuid.uuid4()), project_id=project_id,
        scope_id=scope_id, assessment_id=assessment_id,
        event_type=event_type, actor=actor, details_json=details)
    session.add(ev)
    return ev


# ── scope lifecycle ───────────────────────────────────────────────────────


def effective_scope_status(
    scope: SecurityAuthorizationScope, now: Optional[datetime] = None,
) -> str:
    """Persisted status plus lazy expiry: an 'active' scope past
    ``expires_at`` reports 'expired' (and is persisted on write paths)."""
    now = now or _now()
    if scope.status == "active":
        exp = _aware(scope.expires_at)
        if exp is not None and exp <= now:
            return "expired"
        vf = _aware(scope.valid_from)
        if vf is not None and vf > now:
            return "pending"
    return scope.status


def refresh_scope_status(
    session: Session, scope: SecurityAuthorizationScope,
) -> str:
    """Persist lazy expiry so stored state matches reality."""
    eff = effective_scope_status(scope)
    if eff != scope.status:
        scope.status = eff
        scope.updated_at = _now()
    return eff


def create_scope(
    session: Session, project_id: str, *, name: str,
    authorized_targets: list[dict[str, Any]],
    permitted_types: list[str], prohibited_types: Optional[list[str]] = None,
    authorization_ref: Optional[str] = None,
    valid_from: Optional[datetime] = None,
    expires_at: Optional[datetime] = None,
    max_requests_per_minute: int = 30,
    max_concurrent_jobs: int = 2,
    allowed_windows: Optional[list[dict[str, Any]]] = None,
    notes: Optional[str] = None,
    actor: str = "default",
) -> SecurityAuthorizationScope:
    _validate_targets(authorized_targets)
    scope = SecurityAuthorizationScope(
        id=str(uuid.uuid4()), project_id=project_id, name=name.strip(),
        status="pending",
        authorized_targets_json=authorized_targets,
        permitted_types_json=list(permitted_types),
        prohibited_types_json=list(prohibited_types or []),
        authorization_ref=authorization_ref,
        valid_from=_aware(valid_from), expires_at=_aware(expires_at),
        max_requests_per_minute=max(1, int(max_requests_per_minute)),
        max_concurrent_jobs=max(1, int(max_concurrent_jobs)),
        allowed_windows_json=allowed_windows,
        notes=notes, created_by=actor)
    session.add(scope)
    session.flush()
    record_audit(session, project_id, "scope_created", actor,
                 scope_id=scope.id,
                 details={"name": scope.name,
                          "targets": authorized_targets,
                          "permitted_types": permitted_types,
                          "authorization_ref": authorization_ref})
    return scope


def transition_scope(
    session: Session, scope: SecurityAuthorizationScope, action: str,
    actor: str,
) -> SecurityAuthorizationScope:
    """pending->active (approve), active->suspended, suspended->active
    (resume), {pending,active,suspended}->revoked (terminal)."""
    eff = refresh_scope_status(session, scope)
    now = _now()
    if action == "approve":
        if eff != "pending":
            raise ConflictError(
                f"Cannot approve scope in status '{eff}'",
                code="invalid_scope_transition")
        scope.status = "active"
        scope.approved_by = actor
        scope.approved_at = now
        event = "scope_approved"
    elif action == "suspend":
        if eff != "active":
            raise ConflictError(
                f"Cannot suspend scope in status '{eff}'",
                code="invalid_scope_transition")
        scope.status = "suspended"
        scope.suspended_by = actor
        scope.suspended_at = now
        event = "scope_suspended"
    elif action == "resume":
        if eff != "suspended":
            raise ConflictError(
                f"Cannot resume scope in status '{eff}'",
                code="invalid_scope_transition")
        scope.status = "active"
        event = "scope_resumed"
    elif action == "revoke":
        if eff in ("revoked", "expired"):
            raise ConflictError(
                f"Cannot revoke scope in status '{eff}'",
                code="invalid_scope_transition")
        scope.status = "revoked"
        scope.revoked_by = actor
        scope.revoked_at = now
        event = "scope_revoked"
    else:
        raise ConflictError(f"Unknown scope action '{action}'",
                            code="invalid_scope_transition")
    scope.updated_at = now
    session.flush()
    record_audit(session, scope.project_id, event, actor, scope_id=scope.id,
                 details={"from": eff, "to": scope.status})
    return scope


def _validate_targets(targets: list[dict[str, Any]]) -> None:
    if not targets:
        raise ConflictError("At least one authorized target is required",
                            code="empty_targets")
    allowed = {"domain", "ip", "ip_range", "asset", "url"}
    for t in targets:
        ttype = str(t.get("type") or "").strip().lower()
        value = str(t.get("value") or "").strip()
        if ttype not in allowed or not value:
            raise ConflictError(
                f"Invalid authorized target {t!r}: type must be one of "
                f"{sorted(allowed)} with a non-empty value",
                code="invalid_target")


# ── target normalization & matching ───────────────────────────────────────


def normalize_target(raw: str) -> dict[str, Any]:
    """Classify a requested target: url -> host; ip; cidr; domain."""
    t = raw.strip()
    if "://" in t:
        host = (urlparse(t).hostname or "").lower().rstrip(".")
        if host:
            t = host
    try:
        ipaddress.ip_address(t)
        return {"kind": "ip", "value": t}
    except ValueError:
        pass
    if "/" in t:
        try:
            ipaddress.ip_network(t, strict=False)
            return {"kind": "ip_range", "value": t}
        except ValueError:
            pass
    host = t.lower().rstrip(".").rstrip("/")
    if _DOMAIN_RE.match(host):
        return {"kind": "domain", "value": host}
    # bare hostname / single label — treat as exact-match domain entry
    return {"kind": "hostname", "value": host}


def _target_matches(normalized: dict[str, Any], scope_target: dict[str, Any],
                    session: Session, project_id: str) -> bool:
    ttype = str(scope_target.get("type") or "").lower()
    value = str(scope_target.get("value") or "").strip()
    kind, tval = normalized["kind"], normalized["value"]

    if ttype == "asset":
        asset = session.get(SecurityAsset, value)
        if asset is None or asset.project_id != project_id:
            return False
        return _target_matches(
            normalized,
            {"type": _asset_scope_type(asset.asset_type),
             "value": asset.value},
            session, project_id)

    if ttype in ("domain", "hostname", "url"):
        # domain scope entries cover the exact host and any subdomain
        if kind in ("domain", "hostname", "ip"):
            return tval == value.lower().rstrip(".") or \
                tval.endswith("." + value.lower().rstrip("."))
        return False
    if ttype == "ip":
        if kind != "ip":
            return False
        try:
            return ipaddress.ip_address(tval) == ipaddress.ip_address(value)
        except ValueError:
            return tval == value
    if ttype == "ip_range":
        if kind not in ("ip", "ip_range"):
            return False
        try:
            net = ipaddress.ip_network(value, strict=False)
            addr = ipaddress.ip_address(tval.split("/")[0])
            return addr in net
        except ValueError:
            return False
    return False


def _asset_scope_type(asset_type: str) -> str:
    return {"ip_range": "ip_range", "ip": "ip", "url": "domain",
            "hostname": "hostname"}.get(asset_type, "domain")


# ── policy evaluation ─────────────────────────────────────────────────────


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"check": name, "ok": bool(ok), "detail": detail}


def _within_allowed_window(
    windows: Optional[list[dict[str, Any]]], now: datetime,
) -> tuple[bool, str]:
    """UTC windows: {"days": [0-6], "start": "HH:MM", "end": "HH:MM"}.
    Empty/None = always allowed. Overnight ranges (end < start) wrap."""
    if not windows:
        return True, "no time-window restriction"
    wd = now.weekday()
    hhmm = now.strftime("%H:%M")
    for w in windows:
        days = w.get("days")
        if days and wd not in days:
            continue
        start, end = str(w.get("start") or ""), str(w.get("end") or "")
        try:
            s = time.fromisoformat(start)
            e = time.fromisoformat(end)
        except ValueError:
            continue
        cur = now.timetz().replace(tzinfo=None)
        if s <= e:
            inside = s <= cur <= e
        else:  # overnight window e.g. 22:00-06:00
            inside = cur >= s or cur <= e
        if inside:
            return True, f"inside permitted window {start}-{end}"
    return False, "outside permitted assessment windows"


def evaluate_assessment(
    session: Session,
    project_id: str,
    *,
    scope_id: str,
    assessment_type: str,
    targets: list[str],
    actor: str = "system",
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Run every authorization/policy check for an assessment request.

    Returns a decision dict {allowed, reason, checks}. Pure evaluation —
    the caller decides whether to persist an assessment; audit recording
    is the caller's job so rejections are recorded too.
    """
    now = now or _now()
    checks: list[dict[str, Any]] = []

    # 1. kill switches
    dis = security_disabled(session, project_id)
    checks.append(_check("kill_switch", dis is None,
                         "enabled" if dis is None else f"disabled:{dis}"))

    # 2. scope exists, belongs to project
    scope = session.get(SecurityAuthorizationScope, scope_id)
    scope_ok = scope is not None and scope.project_id == project_id
    checks.append(_check(
        "scope_exists", scope_ok,
        "scope found" if scope_ok else "scope not found in project"))
    if not scope_ok or scope is None:
        return {"allowed": False, "reason": "scope not found",
                "checks": checks}

    # 3. scope status (with lazy expiry persisted)
    status = refresh_scope_status(session, scope)
    checks.append(_check(
        "scope_status", status == "active",
        f"status={status}" + (" (expired)" if status == "expired" else "")))

    # 4. validity window
    vf, exp = _aware(scope.valid_from), _aware(scope.expires_at)
    if vf is not None and now < vf:
        checks.append(_check("valid_from", False,
                             f"not valid before {vf.isoformat()}"))
    elif exp is not None and now > exp:
        checks.append(_check("expires_at", False,
                             f"expired at {exp.isoformat()}"))
    else:
        checks.append(_check("validity_window", True, "within validity"))

    # 5. permitted assessment windows
    wok, wdetail = _within_allowed_window(
        scope.allowed_windows_json, now)
    checks.append(_check("allowed_windows", wok, wdetail))

    # 6. assessment type allow/deny
    atype = assessment_type.strip().lower()
    prohibited = {str(t).lower() for t in scope.prohibited_types_json or []}
    permitted = {str(t).lower() for t in scope.permitted_types_json or []}
    if atype in prohibited:
        checks.append(_check("assessment_type", False,
                             f"'{assessment_type}' is prohibited"))
    elif permitted and atype not in permitted:
        checks.append(_check("assessment_type", False,
                             f"'{assessment_type}' not in permitted types"))
    else:
        checks.append(_check("assessment_type", True,
                             f"'{assessment_type}' permitted"))

    # 7. every target in scope
    norm_targets = [normalize_target(t) for t in targets]
    out_of_scope = [
        t for t, n in zip(targets, norm_targets)
        if not any(_target_matches(n, st, session, project_id)
                   for st in scope.authorized_targets_json or [])
    ]
    checks.append(_check(
        "targets_in_scope", not out_of_scope,
        "all targets authorized" if not out_of_scope
        else f"out-of-scope: {out_of_scope}"))

    # 8. rate limit (requests in the last 60s for this scope)
    window_start = now - timedelta(seconds=60)
    recent = session.scalar(
        select(func.count()).select_from(SecurityAssessment).where(
            SecurityAssessment.scope_id == scope.id,
            SecurityAssessment.created_at > window_start,
        )
    ) or 0
    rate_ok = recent < scope.max_requests_per_minute
    checks.append(_check(
        "rate_limit", rate_ok,
        f"{recent}/{scope.max_requests_per_minute} requests in last 60s"))

    # 9. concurrency limit
    inflight = session.scalar(
        select(func.count()).select_from(SecurityAssessment).where(
            SecurityAssessment.scope_id == scope.id,
            SecurityAssessment.status.in_(ACTIVE_ASSESSMENT_STATES),
        )
    ) or 0
    conc_ok = inflight < scope.max_concurrent_jobs
    checks.append(_check(
        "concurrency", conc_ok,
        f"{inflight}/{scope.max_concurrent_jobs} active assessments"))

    # 10. project-level policies (all enabled policies apply)
    policies = session.scalars(
        select(SecurityPolicy).where(
            SecurityPolicy.project_id == project_id,
            SecurityPolicy.enabled.is_(True))
    ).all()
    for pol in policies:
        rules = pol.rules_json or {}
        ptypes = {str(t).lower() for t in rules.get("prohibited_types") or []}
        atypes = {str(t).lower() for t in rules.get("allowed_types") or []}
        if atype in ptypes:
            checks.append(_check(
                f"policy:{pol.name}", False,
                f"policy prohibits '{assessment_type}'"))
        elif atypes and atype not in atypes:
            checks.append(_check(
                f"policy:{pol.name}", False,
                f"policy does not allow '{assessment_type}'"))
        else:
            checks.append(_check(f"policy:{pol.name}", True,
                                 "policy permits"))
        max_targets = rules.get("max_targets_per_request")
        if isinstance(max_targets, int) and len(targets) > max_targets:
            checks.append(_check(
                f"policy:{pol.name}", False,
                f"{len(targets)} targets exceeds policy max "
                f"{max_targets}"))

    allowed = all(c["ok"] for c in checks)
    reason = "authorized" if allowed else next(
        (c["detail"] for c in checks if not c["ok"]), "rejected")
    return {"allowed": allowed, "reason": reason, "checks": checks}


# ── assessment request / lifecycle ────────────────────────────────────────


def request_assessment(
    session: Session, project_id: str, *,
    scope_id: str, assessment_type: str, targets: list[str],
    scan_profile_id: Optional[str] = None,
    notes: Optional[str] = None, actor: str = "default",
) -> tuple[SecurityAssessment, dict[str, Any]]:
    """Evaluate policy and persist the assessment + audit trail.

    Returns (assessment, decision). A rejected request still creates a
    ``blocked`` assessment row so the attempt is part of the audit
    record — never silently dropped.
    """
    if not targets:
        raise ConflictError("At least one target is required",
                            code="empty_targets")
    # A scope from another project is "not found" — never persisted as a
    # cross-project assessment row.
    scope = session.get(SecurityAuthorizationScope, scope_id)
    if scope is None or scope.project_id != project_id:
        raise NotFoundError("Authorization scope not found")
    decision = evaluate_assessment(
        session, project_id, scope_id=scope_id,
        assessment_type=assessment_type, targets=targets, actor=actor)

    profile = None
    if scan_profile_id:
        profile = session.get(SecurityScanProfile, scan_profile_id)
        if profile is None or profile.project_id != project_id:
            raise NotFoundError("Scan profile not found")
        if not profile.enabled:
            decision["allowed"] = False
            decision["reason"] = "scan profile disabled"
            decision["checks"].append(
                _check("scan_profile", False, "profile disabled"))

    assessment = SecurityAssessment(
        id=str(uuid.uuid4()), project_id=project_id, scope_id=scope_id,
        scan_profile_id=scan_profile_id,
        assessment_type=assessment_type.strip().lower(),
        target=";".join(t.strip() for t in targets),
        status="authorized" if decision["allowed"] else "blocked",
        policy_decision_json=decision,
        requested_by=actor, notes=notes)
    session.add(assessment)
    session.flush()
    record_audit(
        session, project_id,
        "assessment_authorized" if decision["allowed"]
        else "assessment_blocked",
        actor, scope_id=scope_id, assessment_id=assessment.id,
        details={"assessment_type": assessment.assessment_type,
                 "targets": targets, "reason": decision["reason"],
                 "checks": decision["checks"]})
    return assessment, decision


def cancel_assessment(
    session: Session, assessment: SecurityAssessment, actor: str,
) -> SecurityAssessment:
    """Cooperative cancel: flag the record and the linked job."""
    if assessment.status in ("completed", "failed", "cancelled",
                             "blocked"):
        raise ConflictError(
            f"Cannot cancel assessment in status '{assessment.status}'",
            code="invalid_assessment_transition")
    now = _now()
    assessment.cancel_requested_at = now
    assessment.cancel_requested_by = actor
    if assessment.status == "requested":
        assessment.status = "cancelled"
        assessment.finished_at = now
    session.flush()
    record_audit(session, assessment.project_id, "assessment_cancelled",
                 actor, scope_id=assessment.scope_id,
                 assessment_id=assessment.id,
                 details={"from_status": assessment.status})
    return assessment


def list_scopes(session: Session, project_id: str) -> list[SecurityAuthorizationScope]:
    return list(session.scalars(
        select(SecurityAuthorizationScope)
        .where(SecurityAuthorizationScope.project_id == project_id)
        .order_by(SecurityAuthorizationScope.created_at.desc())).all())


def list_assets(session: Session, project_id: str) -> list[SecurityAsset]:
    return list(session.scalars(
        select(SecurityAsset)
        .where(SecurityAsset.project_id == project_id)
        .order_by(SecurityAsset.created_at.desc())).all())


def list_policies(session: Session, project_id: str) -> list[SecurityPolicy]:
    return list(session.scalars(
        select(SecurityPolicy)
        .where(SecurityPolicy.project_id == project_id)
        .order_by(SecurityPolicy.created_at.desc())).all())


def list_profiles(session: Session, project_id: str) -> list[SecurityScanProfile]:
    return list(session.scalars(
        select(SecurityScanProfile)
        .where(SecurityScanProfile.project_id == project_id)
        .order_by(SecurityScanProfile.created_at.desc())).all())


def list_assessments(
    session: Session, project_id: str, *,
    status: Optional[str] = None, scope_id: Optional[str] = None,
    limit: int = 100, offset: int = 0,
) -> tuple[list[SecurityAssessment], int]:
    q = select(SecurityAssessment).where(
        SecurityAssessment.project_id == project_id)
    if status:
        q = q.where(SecurityAssessment.status == status)
    if scope_id:
        q = q.where(SecurityAssessment.scope_id == scope_id)
    total = session.scalar(
        select(func.count()).select_from(q.subquery())) or 0
    items = session.scalars(
        q.order_by(SecurityAssessment.created_at.desc())
        .offset(offset).limit(limit)).all()
    return list(items), total


def list_audit(
    session: Session, project_id: str, *,
    event_type: Optional[str] = None, scope_id: Optional[str] = None,
    assessment_id: Optional[str] = None, limit: int = 200,
) -> list[SecurityAuditEvent]:
    q = select(SecurityAuditEvent).where(
        SecurityAuditEvent.project_id == project_id)
    if event_type:
        q = q.where(SecurityAuditEvent.event_type == event_type)
    if scope_id:
        q = q.where(SecurityAuditEvent.scope_id == scope_id)
    if assessment_id:
        q = q.where(SecurityAuditEvent.assessment_id == assessment_id)
    return list(session.scalars(
        q.order_by(SecurityAuditEvent.created_at.desc())
        .limit(limit)).all())
