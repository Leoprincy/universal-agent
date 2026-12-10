"""Stage 14.7 — security monitoring & incident intelligence.

Persistent defensive monitoring over the Stage 14.2–14.6 security
state. A monitor run collects an observation snapshot across
configurable dimensions (inventory assets, bounded DNS/TLS probes of
in-scope assets, software components, vulnerability findings,
configuration findings, threat alerts, risk items), diffs it against
the previous completed run, and emits deduplicated security events for
meaningful changes.

Guarantees:

- Reuses the existing ``Job`` queue and ``job_schedules`` recurring
  scheduler — no separate scheduler or queue is introduced.
- Every scheduled execution revalidates authorization: an expired,
  revoked or suspended scope blocks the run and disables the linked
  schedule; the project/global kill switches block all runs.
- Temporary source failures mark a dimension ``error`` and are never
  treated as asset disappearance or incidents.
- Event dedup is enforced by a partial unique index on live
  (open/acknowledged) events per ``dedup_key``.
- Incidents record investigation state only — creation never asserts
  confirmed compromise.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    JobSchedule,
    SecurityAuthorizationScope,
    SecurityConfigFinding,
    SecurityFinding,
    SecurityIncident,
    SecurityIncidentEvent,
    SecurityInventoryAsset,
    SecurityMonitorEvent,
    SecurityMonitorRun,
    SecurityRiskItem,
    SecuritySoftwareComponent,
    SecurityThreatAlert,
)
from app.security import configassess, discovery as disc
from app.security import service as sec
from app.security.riskintel import EXPOSED_ASSET_TYPES

logger = logging.getLogger(__name__)

MONITOR_VERSION = "monitor-v1"
JOB_TYPE = "security.monitor.run"

DIMENSIONS = (
    "assets", "network", "software", "vuln_findings",
    "config_findings", "threat_alerts", "risk_items",
)
DEFAULT_DIMENSIONS = (
    "assets", "software", "vuln_findings", "config_findings",
    "threat_alerts", "risk_items",
)

CERT_WARN_DAYS = 30
DEFAULT_ASSET_LIMIT = 50
MAX_ASSET_LIMIT = 200

# asset types worth a bounded DNS/TLS probe
PROBE_ASSET_TYPES = {"domain", "subdomain", "hostname", "url", "service"}

ACTIVE_RUN_STATUSES = ("requested", "authorized", "running")
TERMINAL_RUN_STATUSES = ("completed", "partial", "failed", "blocked",
                         "cancelled")

EVENT_TYPES = (
    "asset_exposed", "vuln_confirmed", "threat_match", "cert_expiry",
    "cert_change", "dns_change", "config_regression",
    "remediation_reopened",
)

INCIDENT_STATUSES = ("open", "investigating", "contained", "resolved",
                     "closed")
_INCIDENT_TRANSITIONS: dict[str, set[str]] = {
    "open": {"investigating", "contained", "resolved"},
    "investigating": {"contained", "resolved", "open"},
    "contained": {"investigating", "resolved"},
    "resolved": {"closed", "investigating"},
    "closed": {"investigating"},
}
_INCIDENT_ACTIONS = {
    "investigate": "investigating",
    "contain": "contained",
    "resolve": "resolved",
    "close": "closed",
    "reopen": "investigating",
}

_RESULT_RANK = {"passed": 0, "unable_to_verify": 1, "not_applicable": 1,
                "warning": 2, "failed": 3}
_SEV_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _asset_exposed(asset: SecurityInventoryAsset) -> bool:
    meta = asset.metadata_json or {}
    if meta.get("exposed") is True:
        return True
    if meta.get("exposed") is False:
        return False
    return asset.asset_type in EXPOSED_ASSET_TYPES


# ── run lifecycle ─────────────────────────────────────────────────────────


def request_monitor_run(
    session: Session, project_id: str, *,
    config: Optional[dict[str, Any]] = None,
    trigger: str = "manual",
    schedule_name: Optional[str] = None,
    actor: str = "system",
) -> SecurityMonitorRun:
    """Create a monitor run. Rejects when another run is active for the
    project (duplicate-run prevention — scheduled slots serialize
    naturally through the job idempotency key)."""
    active = session.scalar(
        select(func.count()).select_from(SecurityMonitorRun).where(
            SecurityMonitorRun.project_id == project_id,
            SecurityMonitorRun.status.in_(ACTIVE_RUN_STATUSES)))
    if active:
        raise ConflictError(
            "A monitoring run is already active for this project",
            code="monitor_run_active")
    cfg = dict(config or {})
    dims = cfg.get("dimensions") or list(DEFAULT_DIMENSIONS)
    cfg["dimensions"] = [d for d in dims if d in DIMENSIONS]
    if "network" in cfg["dimensions"] and not cfg.get("scope_id"):
        cfg["dimensions"].remove("network")
    limit = int(cfg.get("asset_limit") or DEFAULT_ASSET_LIMIT)
    cfg["asset_limit"] = max(1, min(MAX_ASSET_LIMIT, limit))
    run = SecurityMonitorRun(
        id=str(uuid.uuid4()), project_id=project_id,
        trigger=trigger, schedule_name=schedule_name,
        config_json=cfg, status="requested", requested_by=actor)
    session.add(run)
    sec.record_audit(
        session, project_id,
        "monitor_run_requested" if trigger == "manual"
        else "monitor_run_scheduled",
        actor, details={"run_id": run.id, "trigger": trigger,
                        "schedule": schedule_name, "config": cfg})
    session.flush()
    return run


def cancel_monitor_run(session: Session, run: SecurityMonitorRun,
                       actor: str) -> SecurityMonitorRun:
    if run.status in TERMINAL_RUN_STATUSES:
        raise ConflictError(
            f"Cannot cancel run in status '{run.status}'",
            code="invalid_run_transition")
    run.cancel_requested_at = _now()
    run.cancel_requested_by = actor
    if run.status == "requested":
        run.status = "cancelled"
        run.finished_at = _now()
    session.flush()
    return run


def _cancelled(session: Session, run: SecurityMonitorRun) -> bool:
    # Targeted column read — never expire the run row.
    return session.scalar(
        select(SecurityMonitorRun.cancel_requested_at)
        .where(SecurityMonitorRun.id == run.id)) is not None


def _disable_schedule(session: Session, project_id: str,
                      schedule_name: Optional[str], reason: str,
                      actor: str = "system") -> None:
    """Stop a linked recurring schedule (expired/revoked scope)."""
    if not schedule_name:
        return
    sched = session.scalar(
        select(JobSchedule).where(
            JobSchedule.project_id == project_id,
            JobSchedule.job_type == JOB_TYPE,
            JobSchedule.name == schedule_name))
    if sched is not None and sched.enabled:
        sched.enabled = False
        sched.updated_at = _now()
        sec.record_audit(
            session, project_id, "monitor_schedule_disabled", actor,
            details={"schedule": schedule_name, "reason": reason})


# ── observation collectors ────────────────────────────────────────────────


def _obs_assets(session: Session, project_id: str) -> dict[str, Any]:
    assets = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project_id)).all()
    entities = {}
    for a in assets:
        entities[f"{a.asset_type}:{a.identifier}"] = {
            "state": a.state,
            "verification": a.verification_state,
            "risk": a.risk_state,
            "exposed": _asset_exposed(a),
            "asset_id": a.id,
        }
    return {"status": "ok", "entities": entities}


def _obs_network(session: Session, project_id: str,
                 config: dict[str, Any],
                 scope: SecurityAuthorizationScope) -> dict[str, Any]:
    """Bounded DNS + TLS observation of in-scope web assets.

    Only assets whose identifier matches the scope's authorized targets
    are probed; at most ``asset_limit`` hosts, with the same timeout and
    throttling discipline as Stage 14.4 checks. Probe failures are
    recorded per-asset — they never raise."""
    limit = int(config.get("asset_limit") or DEFAULT_ASSET_LIMIT)
    assets = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project_id,
            SecurityInventoryAsset.state == "active",
            SecurityInventoryAsset.asset_type.in_(PROBE_ASSET_TYPES))
        .order_by(SecurityInventoryAsset.identifier)
        .limit(limit * 2)).all()
    entities: dict[str, Any] = {}
    probed = 0
    for a in assets:
        if probed >= limit:
            break
        host = configassess._asset_host(a)
        if not host:
            continue
        if a.scope_id != scope.id and not disc.identifier_in_scope(
                session, project_id, scope, a.identifier):
            continue
        probed += 1
        key = f"{a.asset_type}:{a.identifier}"
        try:
            dns = configassess._dns_query(host, "A")
            ips = sorted({
                str(x.get("data", "")).rstrip(".")
                for x in (dns.get("answers") or [])
                if x.get("type") in (1, 5) and x.get("data")})
        except Exception:  # noqa: BLE001 — per-asset failure is evidence
            ips = []
        try:
            tls = configassess._tls_probe(host, 443)
        except Exception:  # noqa: BLE001
            tls = {"ok": False, "cert": {}, "error": "probe_error"}
        cert = tls.get("cert") or {}
        na = cert.get("notAfter")
        entities[key] = {
            "asset_id": a.id,
            "ips": ips[:8],
            "tls_ok": bool(tls.get("ok")),
            "tls_verified": bool(tls.get("verified")),
            "tls_version": tls.get("tls_version"),
            "cert_not_after": na,
            "probe_error": tls.get("error"),
        }
    return {"status": "ok", "entities": entities,
            "meta": {"probed": probed, "limit": limit}}


def _obs_software(session: Session, project_id: str) -> dict[str, Any]:
    rows = session.scalars(
        select(SecuritySoftwareComponent).where(
            SecuritySoftwareComponent.project_id == project_id)).all()
    entities = {}
    for c in rows:
        key = f"{c.asset_id}|{c.vendor or ''}|{c.product}|{c.component or ''}"
        entities[key] = {
            "asset_id": c.asset_id,
            "version": c.version,
            "version_confidence": c.version_confidence,
        }
    return {"status": "ok", "entities": entities}


def _obs_vuln_findings(session: Session,
                       project_id: str) -> dict[str, Any]:
    rows = session.scalars(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project_id)).all()
    entities = {}
    for f in rows:
        entities[f.id] = {
            "asset_id": f.asset_id,
            "cve": f.cve_id,
            "state": f.state,
            "severity": f.severity,
            "status": f.status,
            "kev": bool(f.cisa_kev),
        }
    return {"status": "ok", "entities": entities}


def _obs_config_findings(session: Session,
                         project_id: str) -> dict[str, Any]:
    rows = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project_id)).all()
    entities = {}
    for f in rows:
        entities[f"{f.asset_id}|{f.check_id}"] = {
            "asset_id": f.asset_id,
            "check_id": f.check_id,
            "result": f.result,
            "severity": f.severity,
            "status": f.status,
        }
    return {"status": "ok", "entities": entities}


def _obs_threat_alerts(session: Session,
                       project_id: str) -> dict[str, Any]:
    rows = session.scalars(
        select(SecurityThreatAlert).where(
            SecurityThreatAlert.project_id == project_id)).all()
    entities = {}
    for a in rows:
        entities[a.id] = {
            "asset_id": a.asset_id,
            "status": a.status,
            "severity": a.severity,
            "match_type": a.match_type,
        }
    return {"status": "ok", "entities": entities}


def _obs_risk_items(session: Session,
                    project_id: str) -> dict[str, Any]:
    rows = session.scalars(
        select(SecurityRiskItem).where(
            SecurityRiskItem.project_id == project_id)).all()
    entities = {}
    for i in rows:
        entities[f"{i.source_type}|{i.source_id}"] = {
            "asset_id": i.asset_id,
            "status": i.status,
            "band": i.band,
            "score": i.score,
        }
    return {"status": "ok", "entities": entities}


_COLLECTORS = {
    "assets": lambda s, p, c, sc: _obs_assets(s, p),
    "network": lambda s, p, c, sc: _obs_network(s, p, c, sc),
    "software": lambda s, p, c, sc: _obs_software(s, p),
    "vuln_findings": lambda s, p, c, sc: _obs_vuln_findings(s, p),
    "config_findings": lambda s, p, c, sc: _obs_config_findings(s, p),
    "threat_alerts": lambda s, p, c, sc: _obs_threat_alerts(s, p),
    "risk_items": lambda s, p, c, sc: _obs_risk_items(s, p),
}


def collect_observations(
    session: Session, project_id: str, config: dict[str, Any],
    scope: Optional[SecurityAuthorizationScope],
) -> dict[str, Any]:
    """Collect all enabled dimensions. Per-dimension failures are
    captured as ``{"status": "error"}`` — one bad source never sinks
    the run and never fabricates disappearances."""
    out: dict[str, Any] = {}
    for dim in config.get("dimensions") or DEFAULT_DIMENSIONS:
        fn = _COLLECTORS.get(dim)
        if fn is None:
            continue
        if dim == "network" and scope is None:
            out[dim] = {"status": "skipped",
                        "reason": "no_active_scope"}
            continue
        try:
            out[dim] = fn(session, project_id, config, scope)
        except Exception as exc:  # noqa: BLE001
            logger.warning("monitor dimension %s failed: %s", dim, exc)
            out[dim] = {"status": "error",
                        "error": f"{type(exc).__name__}: {exc}"[:300],
                        "entities": {}}
    return out


# ── diffing ───────────────────────────────────────────────────────────────


def diff_observations(prev: dict[str, Any],
                      curr: dict[str, Any]) -> list[dict[str, Any]]:
    """Entity-level diff between two observation maps.

    Only dimensions that are ``ok`` in *both* snapshots are diffed —
    a failed/missing dimension can never produce removals."""
    changes: list[dict[str, Any]] = []
    for dim, cobs in curr.items():
        if cobs.get("status") != "ok":
            continue
        pobs = (prev or {}).get(dim) or {}
        if pobs.get("status") != "ok":
            continue
        pent, cent = pobs.get("entities") or {}, cobs.get("entities") or {}
        for key, fp in cent.items():
            if key not in pent:
                changes.append({"dimension": dim, "key": key,
                                "change": "added", "current": fp})
            elif pent[key] != fp:
                changes.append({"dimension": dim, "key": key,
                                "change": "changed",
                                "previous": pent[key],
                                "current": fp})
        for key in pent:
            if key not in cent:
                changes.append({"dimension": dim, "key": key,
                                "change": "removed",
                                "previous": pent[key]})
    return changes


# ── event emission ────────────────────────────────────────────────────────


def _emit_event(session: Session, project_id: str, *,
                event_type: str, severity: str, title: str,
                dedup_key: str, detail: Optional[str] = None,
                asset_id: Optional[str] = None,
                refs: Optional[dict[str, Any]] = None,
                run_id: Optional[str] = None) -> str:
    """Insert or refresh a deduplicated live event.

    Returns ``"created"`` or ``"deduped"``. The partial unique index on
    (project, dedup_key) for open/acknowledged events makes concurrent
    emission safe; on conflict we fall back to bumping the existing row.
    """
    live = session.scalar(
        select(SecurityMonitorEvent).where(
            SecurityMonitorEvent.project_id == project_id,
            SecurityMonitorEvent.dedup_key == dedup_key,
            SecurityMonitorEvent.status.in_(("open", "acknowledged"))))
    if live is not None:
        live.occurrences = (live.occurrences or 1) + 1
        live.last_seen_at = _now()
        if run_id:
            live.run_id = run_id
        return "deduped"
    ev = SecurityMonitorEvent(
        id=str(uuid.uuid4()), project_id=project_id, run_id=run_id,
        event_type=event_type, severity=severity, title=title[:300],
        detail=detail, asset_id=asset_id, refs_json=refs,
        dedup_key=dedup_key, status="open")
    try:
        with session.begin_nested():
            session.add(ev)
            session.flush()
        return "created"
    except IntegrityError:
        # concurrent insert won the race — bump the winner
        live = session.scalar(
            select(SecurityMonitorEvent).where(
                SecurityMonitorEvent.project_id == project_id,
                SecurityMonitorEvent.dedup_key == dedup_key,
                SecurityMonitorEvent.status.in_(
                    ("open", "acknowledged"))))
        if live is not None:
            live.occurrences = (live.occurrences or 1) + 1
            live.last_seen_at = _now()
        return "deduped"


def _sev_at_least(sev: Optional[str], floor: str) -> bool:
    return _SEV_RANK.get((sev or "info").lower(), 0) >= \
        _SEV_RANK.get(floor, 0)


def _cert_days_left(not_after: Optional[str]) -> Optional[float]:
    if not not_after:
        return None
    try:
        # cert notAfter is ASN.1 generalized/UTC time, e.g.
        # "Nov 20 12:00:00 2026 GMT" or "20261120120000Z"
        na = not_after.strip()
        if na.endswith("Z") and len(na) == 15:
            dt = datetime.strptime(na, "%Y%m%d%H%M%SZ")
        else:
            dt = datetime.strptime(na, "%b %d %H:%M:%S %Y %Z")
        dt = dt.replace(tzinfo=timezone.utc)
        return (dt - _now()).total_seconds() / 86400.0
    except (ValueError, TypeError):
        return None


def changes_to_events(
    session: Session, project_id: str, run_id: str,
    changes: list[dict[str, Any]],
    observations: dict[str, Any],
) -> dict[str, int]:
    """Map observation changes + current state onto security events.

    Only the Stage-14.7 event vocabulary is emitted; every other diff is
    recorded in run stats but does not page anyone."""
    counts = {"created": 0, "deduped": 0}

    def emit(**kw: Any) -> None:
        r = _emit_event(session, project_id, run_id=run_id, **kw)
        counts["created" if r == "created" else "deduped"] += 1

    for ch in changes:
        dim, key, kind = ch["dimension"], ch["key"], ch["change"]
        cur = ch.get("current") or {}
        prev = ch.get("previous") or {}
        asset_id = cur.get("asset_id") or prev.get("asset_id")

        if dim == "assets" and kind == "added" and cur.get("exposed"):
            risk = (cur.get("risk") or "unknown").lower()
            emit(event_type="asset_exposed",
                 severity=risk if risk in _SEV_RANK else "low",
                 title=f"New exposed asset observed: {key}",
                 detail="Asset appeared in inventory and is "
                        "internet-reachable by type/metadata.",
                 asset_id=asset_id,
                 refs={"asset_key": key},
                 dedup_key=f"asset_exposed:{key}")

        elif dim == "vuln_findings":
            confirmed = cur.get("state") == "confirmed" and \
                prev.get("state") != "confirmed"
            new_confirmed = kind == "added" and \
                cur.get("state") == "confirmed"
            if confirmed or new_confirmed:
                emit(event_type="vuln_confirmed",
                     severity=(cur.get("severity") or "medium"),
                     title=f"Confirmed vulnerability {cur.get('cve')}",
                     detail=f"Finding state is 'confirmed' "
                            f"(severity={cur.get('severity')}, "
                            f"kev={cur.get('kev')}).",
                     asset_id=asset_id,
                     refs={"finding_id": key, "cve": cur.get("cve")},
                     dedup_key=f"vuln_confirmed:{key}")

        elif dim == "threat_alerts" and kind == "added" and \
                cur.get("status") == "open":
            emit(event_type="threat_match",
                 severity=(cur.get("severity") or "medium"),
                 title="New threat-intelligence correlation",
                 detail=f"match_type={cur.get('match_type')}; "
                        "intelligence correlation, not evidence of "
                        "compromise.",
                 asset_id=asset_id,
                 refs={"alert_id": key},
                 dedup_key=f"threat_match:{key}")

        elif dim == "config_findings":
            new_rank = _RESULT_RANK.get(cur.get("result") or "", -1)
            old_rank = _RESULT_RANK.get(prev.get("result") or "", -1)
            regressed = new_rank >= 2 and (
                kind == "added" or new_rank > old_rank)
            if regressed and cur.get("status") == "open":
                emit(event_type="config_regression",
                     severity=(cur.get("severity") or "medium"),
                     title=f"Config check '{key.split('|')[-1]}' "
                           f"{cur.get('result')}",
                     detail=f"Result changed "
                            f"{prev.get('result') or '∅'} → "
                            f"{cur.get('result')} on {key}.",
                     asset_id=asset_id,
                     refs={"check_key": key},
                     dedup_key=f"config_regression:{key}")

        elif dim == "risk_items" and kind == "changed" and \
                cur.get("status") == "reopened":
            emit(event_type="remediation_reopened",
                 severity=(cur.get("band") or "medium"),
                 title="Remediation item reopened",
                 detail=f"Risk item returned to 'reopened' "
                        f"(band={cur.get('band')}, "
                        f"score={cur.get('score')}).",
                 asset_id=asset_id,
                 refs={"risk_key": key},
                 dedup_key=f"remediation_reopened:{key}")

        elif dim == "network" and kind == "changed":
            if prev.get("ips") != cur.get("ips") and cur.get("ips"):
                emit(event_type="dns_change",
                     severity="low",
                     title=f"DNS answers changed for {key}",
                     detail=f"{prev.get('ips')} → {cur.get('ips')}",
                     asset_id=asset_id,
                     refs={"asset_key": key},
                     dedup_key=f"dns_change:{key}:{','.join(cur.get('ips') or [])[:60]}")

    # cert expiry is state-based (fires even on the baseline run) and
    # deduped by asset+expiry date so a renewed cert re-alerts.
    net = (observations.get("network") or {})
    if net.get("status") == "ok":
        for key, fp in (net.get("entities") or {}).items():
            days = _cert_days_left(fp.get("cert_not_after"))
            if days is None or days > CERT_WARN_DAYS:
                continue
            sev = "high" if days <= 7 else (
                "medium" if days <= 14 else "low")
            emit(event_type="cert_expiry",
                 severity=sev,
                 title=f"Certificate expires in {int(days)}d: {key}",
                 detail=f"notAfter={fp.get('cert_not_after')}",
                 asset_id=fp.get("asset_id"),
                 refs={"asset_key": key,
                       "cert_not_after": fp.get("cert_not_after")},
                 dedup_key=f"cert_expiry:{key}:"
                           f"{fp.get('cert_not_after')}")

    # cert rotation is a change event too
    for ch in changes:
        if ch["dimension"] != "network" or ch["change"] != "changed":
            continue
        cur, prev = ch.get("current") or {}, ch.get("previous") or {}
        if cur.get("cert_not_after") and \
                cur.get("cert_not_after") != prev.get("cert_not_after"):
            emit(event_type="cert_change",
                 severity="info",
                 title=f"Certificate changed for {ch['key']}",
                 detail=f"notAfter {prev.get('cert_not_after')} → "
                        f"{cur.get('cert_not_after')}",
                 asset_id=cur.get("asset_id") or prev.get("asset_id"),
                 refs={"asset_key": ch["key"]},
                 dedup_key=f"cert_change:{ch['key']}:"
                           f"{cur.get('cert_not_after')}")
    return counts


# ── execution ─────────────────────────────────────────────────────────────


def _previous_snapshot(session: Session, project_id: str,
                       run_id: str) -> Optional[dict[str, Any]]:
    prev = session.scalar(
        select(SecurityMonitorRun).where(
            SecurityMonitorRun.project_id == project_id,
            SecurityMonitorRun.id != run_id,
            SecurityMonitorRun.status.in_(("completed", "partial")),
            SecurityMonitorRun.snapshot_json.isnot(None))
        .order_by(SecurityMonitorRun.created_at.desc())
        .limit(1))
    return prev.snapshot_json if prev else None


def execute_monitor_run(session: Session, run_id: str,
                        job_id: Optional[str] = None
                        ) -> dict[str, Any]:
    """Execute one monitoring pass. Revalidates authorization before any
    observation; blocked runs disable their linked schedule when the
    cause is scope expiry/revocation."""
    run = session.get(SecurityMonitorRun, run_id)
    if run is None:
        raise NotFoundError("Monitor run not found")
    if run.status in TERMINAL_RUN_STATUSES:
        return {"status": run.status, "reason": "already terminal"}

    dis = sec.security_disabled(session, run.project_id)
    if dis is not None:
        run.status = "blocked"
        run.error = f"security_disabled:{dis}"
        run.finished_at = _now()
        sec.record_audit(session, run.project_id,
                         "monitor_run_blocked", "system",
                         details={"run_id": run.id, "reason": run.error})
        return {"status": "blocked", "reason": run.error}

    config = dict(run.config_json or {})
    scope: Optional[SecurityAuthorizationScope] = None
    scope_id = config.get("scope_id")
    if scope_id:
        scope = session.get(SecurityAuthorizationScope, scope_id)
        if scope is None or scope.project_id != run.project_id:
            run.status = "blocked"
            run.error = "scope not found"
            run.finished_at = _now()
            return {"status": "blocked", "reason": "scope not found"}
        eff = sec.effective_scope_status(scope)
        if eff != "active":
            run.status = "blocked"
            run.error = f"scope not active: {eff}"
            run.finished_at = _now()
            sec.record_audit(
                session, run.project_id, "monitor_run_blocked",
                "system",
                details={"run_id": run.id, "reason": run.error,
                         "scope_id": scope_id})
            if eff in ("expired", "revoked", "suspended"):
                _disable_schedule(session, run.project_id,
                                  run.schedule_name, run.error)
            return {"status": "blocked", "reason": run.error}
    elif "network" in (config.get("dimensions") or []):
        config["dimensions"] = [
            d for d in config["dimensions"] if d != "network"]

    run.status = "running"
    run.started_at = _now()
    if job_id:
        run.job_id = job_id
    session.flush()

    stats: dict[str, Any] = {
        "version": MONITOR_VERSION, "current": None,
        "dimensions_ok": 0, "dimensions_error": 0,
        "entities": {}, "changes": 0, "changes_by_type": {},
        "events_created": 0, "events_deduped": 0,
        "baseline": False}

    try:
        observations = collect_observations(
            session, run.project_id, config, scope)
        prev = _previous_snapshot(session, run.project_id, run.id)
        stats["baseline"] = prev is None

        changes = diff_observations(prev or {}, observations)
        stats["changes"] = len(changes)
        for ch in changes:
            t = f"{ch['dimension']}:{ch['change']}"
            stats["changes_by_type"][t] = \
                stats["changes_by_type"].get(t, 0) + 1

        for dim, obs in observations.items():
            stats["current"] = f"emit:{dim}"
            run.stats_json = dict(stats)
            session.flush()
            if _cancelled(session, run):
                run.status = "cancelled"
                run.finished_at = _now()
                return {"status": "cancelled"}

        ev = changes_to_events(session, run.project_id, run.id,
                               changes, observations)
        stats["events_created"] = ev["created"]
        stats["events_deduped"] = ev["deduped"]

        for dim, obs in observations.items():
            stats["entities"][dim] = len(obs.get("entities") or {})
            if obs.get("status") == "ok":
                stats["dimensions_ok"] += 1
            elif obs.get("status") == "error":
                stats["dimensions_error"] += 1
        stats["current"] = None

        # bounded change sample for the UI/audit (full diff stays in
        # the snapshot diff on demand)
        stats["change_sample"] = [
            {"dimension": c["dimension"], "key": c["key"],
             "change": c["change"]} for c in changes[:50]]

        run.snapshot_json = observations
        if stats["dimensions_error"] and stats["dimensions_ok"]:
            run.status = "partial"
        elif stats["dimensions_error"] and not stats["dimensions_ok"]:
            run.status = "failed"
            run.error = "all observation dimensions failed"
        else:
            run.status = "completed"
        run.stats_json = stats
        run.finished_at = _now()
        session.flush()
        sec.record_audit(
            session, run.project_id, "monitor_run_completed",
            "system",
            details={"run_id": run.id, "status": run.status,
                     "changes": stats["changes"],
                     "events": stats["events_created"]})
        return {"status": run.status, "stats": stats}
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        run = session.get(SecurityMonitorRun, run_id)
        if run is not None and run.status not in TERMINAL_RUN_STATUSES:
            run.status = "failed"
            run.error = f"{type(exc).__name__}: {exc}"[:500]
            run.finished_at = _now()
            session.flush()
        raise


# ── scheduled entrypoint (worker payload without run_id) ──────────────────


def execute_scheduled(session: Session, project_id: str,
                      payload: dict[str, Any],
                      job_id: Optional[str] = None) -> dict[str, Any]:
    """Materialize + execute a scheduled monitoring run.

    The Phase-8 scheduler creates the Job directly from the
    ``job_schedules`` payload; this function turns it into a
    ``SecurityMonitorRun``. An already-active run is a skip, not a
    failure."""
    schedule_name = payload.get("schedule_name")
    config = {k: v for k, v in payload.items()
              if k not in ("schedule_name", "run_id")}
    try:
        run = request_monitor_run(
            session, project_id, config=config, trigger="scheduled",
            schedule_name=schedule_name, actor="scheduler")
    except ConflictError:
        session.rollback()
        return {"status": "skipped", "reason": "active_run_exists"}
    session.commit()
    result = execute_monitor_run(session, run.id, job_id=job_id)
    session.commit()
    return result


# ── events API helpers ────────────────────────────────────────────────────

EVENT_TRANSITIONS = {
    "open": {"acknowledged", "resolved"},
    "acknowledged": {"open", "resolved"},
    "resolved": set(),
}


def set_event_status(session: Session, event: SecurityMonitorEvent,
                     action: str, actor: str,
                     note: Optional[str] = None) -> SecurityMonitorEvent:
    if action == "acknowledge":
        target = "acknowledged"
    elif action == "resolve":
        target = "resolved"
    elif action == "reopen":
        target = "open"
    else:
        raise ConflictError(f"Unknown event action '{action}'",
                            code="invalid_event_action")
    allowed = EVENT_TRANSITIONS.get(event.status, set())
    # 'reopen' maps resolved -> not allowed; resolved is terminal for
    # the live-alert dedup slot (a recurring condition creates a new
    # event row instead).
    if target == "open" and event.status != "acknowledged":
        raise ConflictError(
            f"Cannot reopen event in status '{event.status}'",
            code="invalid_event_transition")
    if target != "open" and target not in allowed:
        raise ConflictError(
            f"Cannot '{action}' event in status '{event.status}'",
            code="invalid_event_transition")
    now = _now()
    if target == "acknowledged":
        event.acknowledged_by = actor
        event.acknowledged_at = now
    elif target == "resolved":
        event.resolved_by = actor
        event.resolved_at = now
        event.resolution_note = note
    else:
        event.acknowledged_by = None
        event.acknowledged_at = None
    event.status = target
    session.flush()
    return event


# ── incident management ───────────────────────────────────────────────────

_RELATION_KEYS = ("asset_ids", "finding_ids", "event_ids",
                  "risk_item_ids", "component_ids")


def _incident_event(session: Session, incident: SecurityIncident,
                    kind: str, actor: str,
                    detail: Optional[str] = None,
                    payload: Optional[dict[str, Any]] = None
                    ) -> SecurityIncidentEvent:
    ev = SecurityIncidentEvent(
        id=str(uuid.uuid4()), incident_id=incident.id,
        project_id=incident.project_id, kind=kind, actor=actor,
        detail=detail, payload_json=payload)
    session.add(ev)
    return ev


def _validate_related(session: Session, project_id: str,
                      related: Optional[dict[str, Any]]
                      ) -> dict[str, Any]:
    """Keep only references that resolve inside this project."""
    out: dict[str, Any] = {}
    rel = dict(related or {})
    for key in _RELATION_KEYS:
        ids = [str(x) for x in (rel.get(key) or [])][:100]
        if not ids:
            continue
        out[key] = ids
    # validate asset/event ids actually belong to the project
    if out.get("asset_ids"):
        valid = {r[0] for r in session.execute(
            select(SecurityInventoryAsset.id).where(
                SecurityInventoryAsset.project_id == project_id,
                SecurityInventoryAsset.id.in_(out["asset_ids"])))}
        out["asset_ids"] = [i for i in out["asset_ids"] if i in valid]
    if out.get("event_ids"):
        valid = {r[0] for r in session.execute(
            select(SecurityMonitorEvent.id).where(
                SecurityMonitorEvent.project_id == project_id,
                SecurityMonitorEvent.id.in_(out["event_ids"])))}
        out["event_ids"] = [i for i in out["event_ids"] if i in valid]
    return out


def create_incident(
    session: Session, project_id: str, *,
    title: str, severity: str = "medium",
    owner: Optional[str] = None,
    summary: Optional[str] = None,
    evidence: Optional[dict[str, Any]] = None,
    related: Optional[dict[str, Any]] = None,
    actor: str = "system",
) -> SecurityIncident:
    sev = (severity or "medium").lower()
    if sev not in ("critical", "high", "medium", "low", "info"):
        raise ConflictError(f"Invalid incident severity '{severity}'",
                            code="invalid_severity")
    inc = SecurityIncident(
        id=str(uuid.uuid4()), project_id=project_id,
        title=title.strip()[:300], severity=sev, status="open",
        owner=owner, summary=summary, evidence_json=evidence,
        related_json=_validate_related(session, project_id, related),
        created_by=actor)
    session.add(inc)
    session.flush()
    _incident_event(session, inc, "created", actor,
                    detail=summary,
                    payload={"severity": sev, "owner": owner,
                             "related": inc.related_json})
    sec.record_audit(session, project_id, "incident_created", actor,
                     details={"incident_id": inc.id, "title": inc.title,
                              "severity": sev})
    session.flush()
    return inc


def transition_incident(
    session: Session, incident: SecurityIncident, action: str,
    actor: str, *, note: Optional[str] = None,
    resolution_notes: Optional[str] = None,
    owner: Optional[str] = None,
) -> SecurityIncident:
    if action not in _INCIDENT_ACTIONS:
        raise ConflictError(f"Unknown incident action '{action}'",
                            code="invalid_incident_action")
    target = _INCIDENT_ACTIONS[action]
    if target not in _INCIDENT_TRANSITIONS.get(incident.status, set()):
        raise ConflictError(
            f"Cannot '{action}' incident in status "
            f"'{incident.status}'",
            code="invalid_incident_transition")
    now = _now()
    prev = incident.status
    incident.status = target
    if target == "resolved":
        incident.resolved_by = actor
        incident.resolved_at = now
        if resolution_notes:
            incident.resolution_notes = resolution_notes
    if target == "closed":
        incident.closed_by = actor
        incident.closed_at = now
    if target == "investigating" and prev in ("resolved", "closed"):
        # reopening clears resolution bookkeeping
        incident.resolved_by = None
        incident.resolved_at = None
        incident.closed_by = None
        incident.closed_at = None
    if owner is not None:
        incident.owner = owner
    incident.updated_at = now
    kind = "resolution" if target == "resolved" else (
        "status_change" if action != "reopen" else "status_change")
    _incident_event(
        session, incident, kind, actor,
        detail=note or (f"{prev} → {target}"),
        payload={"from": prev, "to": target,
                 "resolution_notes": resolution_notes,
                 "owner": owner})
    session.flush()
    return incident


def add_incident_note(session: Session, incident: SecurityIncident,
                      actor: str, note: str) -> SecurityIncidentEvent:
    if not note or not note.strip():
        raise ConflictError("Note text is required",
                            code="empty_note")
    ev = _incident_event(session, incident, "note", actor,
                         detail=note.strip())
    session.flush()
    return ev


def assign_incident(session: Session, incident: SecurityIncident,
                    owner: str, actor: str) -> SecurityIncident:
    if not owner or not owner.strip():
        raise ConflictError("Owner is required", code="empty_owner")
    incident.owner = owner.strip()[:120]
    incident.updated_at = _now()
    _incident_event(session, incident, "assignment", actor,
                    detail=f"assigned to {incident.owner}",
                    payload={"owner": incident.owner})
    session.flush()
    return incident


def link_incident(session: Session, incident: SecurityIncident,
                  actor: str,
                  related: dict[str, Any]) -> SecurityIncident:
    merged = dict(incident.related_json or {})
    new_rel = _validate_related(session, incident.project_id, related)
    for key, ids in new_rel.items():
        merged[key] = sorted(set(merged.get(key) or []) | set(ids))[:100]
    incident.related_json = merged
    incident.updated_at = _now()
    _incident_event(session, incident, "link", actor,
                    detail="linked references updated",
                    payload={"added": new_rel})
    session.flush()
    return incident
