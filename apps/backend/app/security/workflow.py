"""Stage 14.8 — defensive workflow orchestration & bounded autonomy.

Chains the existing Stage 14.2–14.7 services into one auditable,
cancellable workflow. This module *reuses* the underlying
request/execute functions — it never duplicates discovery, scanning,
correlation, scoring or monitoring logic.

Autonomy levels:
  manual          — every workflow is human-initiated.
  assisted        — UGA may recommend the next operation
                    (``suggest_next_operation``); runs still need a
                    human request.
  pre_authorized  — unattended triggers (scheduler/assistance) may run
                    workflows, but only for steps listed in the
                    project autonomy policy and only inside the
                    authorized scope. Anything outside — new methods,
                    larger limits, scope expansion — requires an
                    explicit SecurityApproval.

Every step revalidates authorization at execution time through the
Stage 14.1 policy engine (inside the underlying request/execute
functions), respects the project kill switch, records audit events,
and supports cancellation between steps (and propagates cancellation
to the in-flight sub-run where supported).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    SecurityApproval,
    SecurityAutonomyPolicy,
    SecurityAuthorizationScope,
    SecurityInventoryAsset,
    SecurityWorkflow,
    SecurityWorkflowStep,
)
from app.security import service as sec

# canonical pipeline order — user-supplied step lists are reordered
STEPS = (
    "discovery",
    "vuln_scan",
    "config_assessment",
    "threat_sync",
    "risk_sync",
    "monitor",
    "report",
)
STEP_LABELS = {
    "discovery": "Asset discovery",
    "vuln_scan": "Vulnerability intelligence",
    "config_assessment": "Configuration & exposure assessment",
    "threat_sync": "Threat intelligence correlation",
    "risk_sync": "Risk scoring & remediation",
    "monitor": "Security monitoring pass",
    "report": "Final security report",
}

AUTONOMY_LEVELS = ("manual", "assisted", "pre_authorized")

WORKFLOW_JOB_TYPE = "security.workflow.run"

TERMINAL_WORKFLOW = (
    "completed", "partial", "failed", "blocked", "cancelled",
)
TERMINAL_STEP = (
    "completed", "partial", "blocked", "skipped", "failed",
    "cancelled",
)
# step statuses that let the workflow continue
OK_STEP = ("completed", "partial")

APPROVAL_TYPES = (
    "scope_expansion", "new_method", "limit_increase",
    "risk_acceptance", "intrusive_action", "external_change",
)

DEFAULT_LIMITS = {"max_targets": 10, "max_assets": 50}
MAX_LIMITS = {"max_targets": 100, "max_assets": 500}

# steps that require an authorization scope
SCOPE_BOUND_STEPS = {"discovery", "vuln_scan", "config_assessment",
                     "monitor"}

_STEP_RUN_MODELS = {
    "discovery": "SecurityDiscoveryRun",
    "vuln_scan": "SecurityVulnScanRun",
    "config_assessment": "SecurityConfigAssessmentRun",
    "threat_sync": "SecurityThreatSyncRun",
    "risk_sync": "SecurityRiskSyncRun",
    "monitor": "SecurityMonitorRun",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── autonomy policy ────────────────────────────────────────────────────────


def get_autonomy_policy(
    session: Session, project_id: str,
) -> Optional[SecurityAutonomyPolicy]:
    return session.scalar(
        select(SecurityAutonomyPolicy).where(
            SecurityAutonomyPolicy.project_id == project_id))


def effective_autonomy_level(
    session: Session, project_id: str,
) -> str:
    pol = get_autonomy_policy(session, project_id)
    return pol.level if pol else "manual"


def set_autonomy_policy(
    session: Session, project_id: str, *,
    level: str,
    allowed_steps: Optional[list[str]] = None,
    limits: Optional[dict[str, Any]] = None,
    actor: str = "default",
) -> SecurityAutonomyPolicy:
    """Create/update the project autonomy policy. ``pre_authorized``
    is the only level that permits unattended execution; allowed steps
    and limits are always bounded."""
    if level not in AUTONOMY_LEVELS:
        raise ConflictError(
            f"Invalid autonomy level '{level}'", code="invalid_level")
    if allowed_steps is not None:
        bad = [s for s in allowed_steps if s not in STEPS]
        if bad:
            raise ConflictError(
                f"Unknown workflow steps: {bad}", code="invalid_steps")
    if limits is not None:
        for k, v in limits.items():
            if k not in MAX_LIMITS:
                raise ConflictError(
                    f"Unknown limit '{k}'", code="invalid_limit")
            if not isinstance(v, int) or v < 1 or v > MAX_LIMITS[k]:
                raise ConflictError(
                    f"Limit '{k}' must be 1..{MAX_LIMITS[k]}",
                    code="invalid_limit")
    pol = get_autonomy_policy(session, project_id)
    if pol is None:
        pol = SecurityAutonomyPolicy(project_id=project_id)
        session.add(pol)
    pol.level = level
    pol.allowed_steps_json = allowed_steps
    pol.limits_json = limits
    pol.updated_by = actor
    sec.record_audit(
        session, project_id, "autonomy_policy_updated", actor,
        details={"level": level, "allowed_steps": allowed_steps,
                 "limits": limits})
    session.flush()
    return pol


# ── approvals ──────────────────────────────────────────────────────────────


def request_approval(
    session: Session, project_id: str, *,
    approval_type: str,
    summary: str,
    payload: Optional[dict[str, Any]] = None,
    requested_by: str = "system",
    ttl_hours: int = 72,
) -> SecurityApproval:
    if approval_type not in APPROVAL_TYPES:
        raise ConflictError(
            f"Unknown approval type '{approval_type}'",
            code="invalid_approval_type")
    # one live request per (type, payload fingerprint)
    fp = _payload_fingerprint(payload)
    existing = session.scalar(
        select(SecurityApproval).where(
            SecurityApproval.project_id == project_id,
            SecurityApproval.approval_type == approval_type,
            SecurityApproval.status == "pending"))
    if existing is not None and _payload_fingerprint(
            existing.payload_json) == fp:
        return existing
    ap = SecurityApproval(
        id=str(uuid.uuid4()), project_id=project_id,
        approval_type=approval_type, summary=summary[:500],
        payload_json=payload, requested_by=requested_by,
        expires_at=_now() + timedelta(hours=max(1, ttl_hours)))
    session.add(ap)
    sec.record_audit(
        session, project_id, "approval_requested", requested_by,
        details={"approval_id": ap.id, "type": approval_type,
                 "summary": summary[:200]})
    session.flush()
    return ap


def _payload_fingerprint(payload: Optional[dict[str, Any]]) -> str:
    import hashlib
    import json
    return hashlib.sha256(
        json.dumps(payload or {}, sort_keys=True,
                   default=str).encode()).hexdigest()[:24]


def decide_approval(
    session: Session, approval_id: str, project_id: str, *,
    decision: str, actor: str, reason: Optional[str] = None,
) -> SecurityApproval:
    """Approve or reject a pending approval. ``decision`` must be
    'approved' or 'rejected'; expired pendings cannot be decided."""
    ap = session.get(SecurityApproval, approval_id)
    if ap is None or ap.project_id != project_id:
        raise NotFoundError("Approval not found")
    if ap.status != "pending":
        raise ConflictError(
            f"Approval already '{ap.status}'", code="invalid_transition")
    if ap.expires_at is not None and ap.expires_at <= _now():
        ap.status = "expired"
        session.flush()
        raise ConflictError("Approval has expired", code="approval_expired")
    if decision not in ("approved", "rejected"):
        raise ConflictError("decision must be approved|rejected",
                            code="invalid_decision")
    ap.status = decision
    ap.decided_by = actor
    ap.decided_at = _now()
    ap.decision_reason = reason
    sec.record_audit(
        session, project_id, f"approval_{decision}", actor,
        details={"approval_id": ap.id, "type": ap.approval_type,
                 "reason": reason})
    session.flush()
    return ap


def has_valid_approval(
    session: Session, project_id: str, approval_type: str, *,
    payload: Optional[dict[str, Any]] = None,
) -> Optional[SecurityApproval]:
    """Return an approved, unexpired approval matching type (+payload
    fingerprint when given). Approvals are never inferred."""
    now = _now()
    rows = session.scalars(
        select(SecurityApproval).where(
            SecurityApproval.project_id == project_id,
            SecurityApproval.approval_type == approval_type,
            SecurityApproval.status == "approved")
        .order_by(SecurityApproval.decided_at.desc())).all()
    fp = _payload_fingerprint(payload) if payload is not None else None
    for ap in rows:
        if ap.expires_at is not None and ap.expires_at <= now:
            continue
        if fp is not None and _payload_fingerprint(
                ap.payload_json) != fp:
            continue
        return ap
    return None


# ── workflow request / cancel ──────────────────────────────────────────────


def _canonical_steps(steps: Optional[list[str]]) -> list[str]:
    wanted = set(steps) if steps else set(STEPS)
    bad = wanted - set(STEPS)
    if bad:
        raise ConflictError(
            f"Unknown workflow steps: {sorted(bad)}", code="invalid_steps")
    return [s for s in STEPS if s in wanted]


def request_workflow(
    session: Session, project_id: str, *,
    scope_id: Optional[str] = None,
    steps: Optional[list[str]] = None,
    params: Optional[dict[str, Any]] = None,
    name: str = "defensive-workflow",
    autonomy_level: Optional[str] = None,
    unattended: bool = False,
    actor: str = "default",
) -> SecurityWorkflow:
    """Create a defensive workflow + its step rows.

    ``unattended=True`` marks scheduler/assistance-triggered runs: it
    requires the project policy level ``pre_authorized`` and restricts
    steps to the policy's allowed set. Human requests (unattended=False)
    are always permitted at any level — the 14.1 engine still gates
    every underlying assessment.
    """
    dis = sec.security_disabled(session, project_id)
    if dis is not None:
        raise ConflictError(
            f"Security operations disabled: {dis}",
            code="security_disabled")

    pol = get_autonomy_policy(session, project_id)
    level = autonomy_level or (pol.level if pol else "manual")
    if level not in AUTONOMY_LEVELS:
        raise ConflictError(f"Invalid autonomy level '{level}'",
                            code="invalid_level")

    ordered = _canonical_steps(steps)
    if not ordered:
        raise ConflictError("Workflow has no steps", code="empty_steps")

    if unattended:
        if level != "pre_authorized":
            raise ConflictError(
                "Unattended execution requires autonomy level "
                "'pre_authorized'", code="autonomy_not_permitted")
        allowed = (pol.allowed_steps_json
                   if pol and pol.allowed_steps_json else list(STEPS))
        outside = [s for s in ordered if s not in allowed]
        if outside:
            raise ConflictError(
                f"Steps not permitted for autonomous runs: {outside}",
                code="steps_not_permitted")

    scope: Optional[SecurityAuthorizationScope] = None
    if scope_id:
        scope = session.get(SecurityAuthorizationScope, scope_id)
        if scope is None or scope.project_id != project_id:
            raise NotFoundError("Authorization scope not found")
        eff = sec.effective_scope_status(scope)
        if eff != "active":
            raise ConflictError(
                f"Scope is not active (status: {eff})",
                code="scope_not_active")

    # reject a second active workflow for the project (dedup)
    active = session.scalar(
        select(func.count()).select_from(SecurityWorkflow).where(
            SecurityWorkflow.project_id == project_id,
            SecurityWorkflow.status.in_(
                ("pending", "running", "awaiting_approval"))))
    if active:
        raise ConflictError(
            "A security workflow is already active for this project",
            code="workflow_active")

    wf = SecurityWorkflow(
        id=str(uuid.uuid4()), project_id=project_id,
        scope_id=scope_id, name=name[:200], autonomy_level=level,
        steps_json=ordered, params_json=params or {},
        status="pending", requested_by=actor)
    session.add(wf)
    session.flush()
    for i, step in enumerate(ordered):
        session.add(SecurityWorkflowStep(
            id=str(uuid.uuid4()), workflow_id=wf.id,
            project_id=project_id, seq=i, step=step))
    sec.record_audit(
        session, project_id, "workflow_requested", actor,
        details={"workflow_id": wf.id, "scope_id": scope_id,
                 "steps": ordered, "autonomy_level": level,
                 "unattended": unattended})
    session.flush()
    return wf


def get_workflow(
    session: Session, project_id: str, workflow_id: str,
) -> SecurityWorkflow:
    wf = session.get(SecurityWorkflow, workflow_id)
    if wf is None or wf.project_id != project_id:
        raise NotFoundError("Workflow not found")
    return wf


def list_workflows(
    session: Session, project_id: str, *,
    status: Optional[str] = None, limit: int = 50,
) -> list[SecurityWorkflow]:
    q = select(SecurityWorkflow).where(
        SecurityWorkflow.project_id == project_id)
    if status:
        q = q.where(SecurityWorkflow.status == status)
    return list(session.scalars(
        q.order_by(SecurityWorkflow.created_at.desc())
        .limit(min(limit, 200))).all())


def list_steps(
    session: Session, workflow_id: str,
) -> list[SecurityWorkflowStep]:
    return list(session.scalars(
        select(SecurityWorkflowStep).where(
            SecurityWorkflowStep.workflow_id == workflow_id)
        .order_by(SecurityWorkflowStep.seq)).all())


def cancel_workflow(
    session: Session, workflow: SecurityWorkflow, actor: str,
) -> SecurityWorkflow:
    if workflow.status in TERMINAL_WORKFLOW:
        raise ConflictError(
            f"Cannot cancel workflow in status '{workflow.status}'",
            code="invalid_workflow_transition")
    workflow.cancel_requested_at = _now()
    workflow.cancel_requested_by = actor
    # propagate to the in-flight sub-run when one exists
    running = session.scalar(
        select(SecurityWorkflowStep).where(
            SecurityWorkflowStep.workflow_id == workflow.id,
            SecurityWorkflowStep.status == "running"))
    if running is not None and running.run_id:
        _propagate_cancel(session, running.step, running.run_id,
                          actor)
    sec.record_audit(
        session, workflow.project_id, "workflow_cancel_requested",
        actor, details={"workflow_id": workflow.id})
    session.flush()
    return workflow


def _propagate_cancel(
    session: Session, step_name: str, run_id: str, actor: str,
) -> None:
    """Best-effort: set the sub-run's cancel flag so its execute loop
    observes cancellation between checks."""
    model_name = _STEP_RUN_MODELS.get(step_name or "")
    if not model_name:
        return
    from app.database import models as m
    model = getattr(m, model_name, None)
    if model is None:
        return
    run = session.get(model, run_id)
    if run is not None and hasattr(run, "cancel_requested_at"):
        run.cancel_requested_at = _now()
        if hasattr(run, "cancel_requested_by"):
            run.cancel_requested_by = actor
        session.flush()


def _wf_cancelled(session: Session, wf: SecurityWorkflow) -> bool:
    return session.scalar(
        select(SecurityWorkflow.cancel_requested_at)
        .where(SecurityWorkflow.id == wf.id)) is not None


# ── step execution ─────────────────────────────────────────────────────────


def _step_required_types(step: str, params: dict[str, Any],
                         scope) -> set[str]:
    """Assessment types a step will exercise — used for the approval
    gate. Empty set = public-data step needing no scope permission."""
    from app.security import discovery as disc
    p = params.get(step) or {}
    if step == "discovery":
        methods = p.get("methods") or list(disc.METHODS)
        types = {disc.METHOD_ASSESSMENT_TYPES[m] for m in methods
                 if m in disc.METHOD_ASSESSMENT_TYPES}
        types.add("security_discovery")
        return types
    if step == "vuln_scan":
        return {"security_vuln_scan"}
    if step == "config_assessment":
        return {"security_config_assessment"}
    # monitor is gated by scope status, not per-type assessment
    # permissions; threat_sync/risk_sync/report use public data only
    return set()


def _types_permitted(scope, types: set[str]) -> tuple[bool, list[str]]:
    """Mirror service.check_scope_authorization semantics: an empty
    permitted list means all types are allowed; prohibited types are
    always denied."""
    if not types:
        return True, []
    permitted = {str(t).lower() for t in scope.permitted_types_json or []}
    prohibited = {str(t).lower() for t in scope.prohibited_types_json or []}
    wanted = {str(t).lower() for t in types}
    if permitted:
        missing = sorted((wanted - permitted) | (wanted & prohibited))
    else:
        missing = sorted(wanted & prohibited)
    return (not missing), missing


def _check_step_gate(
    session: Session, wf: SecurityWorkflow, step: SecurityWorkflowStep,
    scope, params: dict[str, Any],
) -> Optional[str]:
    """Return an approval payload when the step needs human approval,
    else None. Creates the pending approval as a side effect."""
    step_name = step.step
    step_params = params.get(step_name) or {}

    # scope-bound steps need an active scope — a missing scope cannot
    # be fixed by approval, so the step blocks honestly
    if step_name in SCOPE_BOUND_STEPS and scope is None:
        return "__blocked_no_scope__"
    if step_name in SCOPE_BOUND_STEPS:
        eff = sec.effective_scope_status(scope)
        if eff != "active":
            return None  # handled as blocked at execution
        types = _step_required_types(step_name, params, scope)
        ok, missing = _types_permitted(scope, types)
        if not ok:
            request_approval(
                session, wf.project_id, approval_type="new_method",
                summary=f"Step '{step_name}' requires assessment types "
                        f"outside the authorized scope: {missing}",
                payload={"workflow_id": wf.id, "step": step_name,
                         "missing_types": missing},
                requested_by=wf.requested_by)
            return "new_method"

    # limit gate for pre-authorized runs
    if wf.autonomy_level == "pre_authorized":
        pol = get_autonomy_policy(session, wf.project_id)
        limits = dict(DEFAULT_LIMITS)
        if pol and pol.limits_json:
            limits.update(pol.limits_json)
        requested = {}
        if step_name == "discovery":
            methods = step_params.get("methods")
            targets = step_params.get("targets")
            if targets is not None:
                requested["max_targets"] = len(targets)
            elif methods:
                requested["max_targets"] = limits["max_targets"]
        if step_name in ("config_assessment", "monitor"):
            requested["max_assets"] = int(
                step_params.get("asset_limit")
                or step_params.get("asset_ids") and
                len(step_params["asset_ids"]) or limits["max_assets"])
        over = {k: v for k, v in requested.items()
                if k in limits and isinstance(v, int)
                and v > limits[k]}
        if over:
            request_approval(
                session, wf.project_id, approval_type="limit_increase",
                summary=f"Step '{step_name}' requests limits above the "
                        f"autonomy policy: {over}",
                payload={"workflow_id": wf.id, "step": step_name,
                         "requested": over, "limits": limits},
                requested_by=wf.requested_by)
            return "limit_increase"
    return None


def _find_step_approval(
    session: Session, project_id: str, approval_type: str,
    workflow_id: str, step_name: str,
) -> Optional[SecurityApproval]:
    """Approved, unexpired approval bound to this workflow+step."""
    now = _now()
    rows = session.scalars(
        select(SecurityApproval).where(
            SecurityApproval.project_id == project_id,
            SecurityApproval.approval_type == approval_type,
            SecurityApproval.status == "approved")
        .order_by(SecurityApproval.decided_at.desc())).all()
    for ap in rows:
        if ap.expires_at is not None and ap.expires_at <= now:
            continue
        p = ap.payload_json or {}
        if p.get("workflow_id") == workflow_id and \
                p.get("step") == step_name:
            return ap
    return None


def _approval_satisfied(
    session: Session, wf: SecurityWorkflow, approval_type: str,
    step: SecurityWorkflowStep, params: dict[str, Any],
) -> bool:
    return _find_step_approval(
        session, wf.project_id, approval_type, wf.id,
        step.step) is not None


def _load_scope(session: Session, wf: SecurityWorkflow
                ) -> Optional[SecurityAuthorizationScope]:
    if not wf.scope_id:
        return None
    scope = session.get(SecurityAuthorizationScope, wf.scope_id)
    if scope is None or scope.project_id != wf.project_id:
        return None
    return scope


# ── step runners ───────────────────────────────────────────────────────────


def _exec_discovery(session, wf, params):
    from app.security import discovery as disc
    p = params.get("discovery") or {}
    run = disc.request_discovery(
        session, wf.project_id, scope_id=wf.scope_id,
        methods=p.get("methods") or list(disc.METHODS),
        targets=p.get("targets"), actor=wf.requested_by)
    session.flush()
    res = disc.execute_discovery_run(session, run.id)
    return run.id, "discovery_run", res.get("status")


def _exec_vuln_scan(session, wf, params):
    from app.security import vulnintel as vi
    p = params.get("vuln_scan") or {}
    run = vi.request_vuln_scan(
        session, wf.project_id, scope_id=wf.scope_id,
        component_ids=p.get("component_ids"), actor=wf.requested_by)
    session.flush()
    res = vi.execute_vuln_scan(session, run.id)
    return run.id, "vuln_scan_run", res.get("status")


def _exec_config_assessment(session, wf, params):
    from app.security import configassess as ca
    p = params.get("config_assessment") or {}
    run = ca.request_config_assessment(
        session, wf.project_id, scope_id=wf.scope_id,
        asset_ids=p.get("asset_ids"), check_ids=p.get("check_ids"),
        actor=wf.requested_by)
    session.flush()
    res = ca.execute_config_assessment(session, run.id)
    return run.id, "config_assessment_run", res.get("status")


def _exec_threat_sync(session, wf, params):
    from app.security import threatintel as ti
    p = params.get("threat_sync") or {}
    run = ti.request_threat_sync(
        session, wf.project_id, feeds=p.get("feeds"),
        actor=wf.requested_by)
    session.flush()
    res = ti.execute_threat_sync(session, run.id)
    return run.id, "threat_sync_run", res.get("status")


def _exec_risk_sync(session, wf, params):
    from app.security import riskintel as ri
    run = ri.request_risk_sync(
        session, wf.project_id, actor=wf.requested_by)
    session.flush()
    res = ri.execute_risk_sync(session, run.id)
    return run.id, "risk_sync_run", res.get("status")


def _exec_monitor(session, wf, params):
    from app.security import monitorintel as mi
    p = params.get("monitor") or {}
    cfg = {"scope_id": wf.scope_id,
           "dimensions": p.get("dimensions"),
           "asset_limit": p.get("asset_limit")}
    cfg = {k: v for k, v in cfg.items() if v is not None}
    run = mi.request_monitor_run(
        session, wf.project_id, config=cfg, trigger="workflow",
        actor=wf.requested_by)
    session.flush()
    res = mi.execute_monitor_run(session, run.id)
    return run.id, "monitor_run", res.get("status")


def _exec_report(session, wf, params):
    from app.security import report as rep
    p = params.get("report") or {}
    r = rep.generate_report(
        session, wf.project_id, scope_id=wf.scope_id,
        workflow_id=wf.id, actor=wf.requested_by,
        title=p.get("title"))
    wf.report_id = r.id
    session.flush()
    return r.id, "security_report", "completed"


_STEP_EXECUTORS = {
    "discovery": _exec_discovery,
    "vuln_scan": _exec_vuln_scan,
    "config_assessment": _exec_config_assessment,
    "threat_sync": _exec_threat_sync,
    "risk_sync": _exec_risk_sync,
    "monitor": _exec_monitor,
    "report": _exec_report,
}

_RUN_TYPE_BY_STEP = {
    "discovery": "discovery_run",
    "vuln_scan": "vuln_scan_run",
    "config_assessment": "config_assessment_run",
    "threat_sync": "threat_sync_run",
    "risk_sync": "risk_sync_run",
    "monitor": "monitor_run",
    "report": "security_report",
}


def _map_step_status(run_status: Optional[str]) -> str:
    if run_status in ("completed",):
        return "completed"
    if run_status in ("partial",):
        return "partial"
    if run_status in ("blocked",):
        return "blocked"
    if run_status in ("cancelled",):
        return "cancelled"
    if run_status in ("failed",):
        return "failed"
    return "failed"


def execute_workflow(
    session: Session, workflow_id: str, *,
    job_id: Optional[str] = None,
) -> dict[str, Any]:
    """Run a workflow end-to-end. Idempotent: terminal workflows and
    already-finished steps are skipped, so retries/resumes are safe.
    Commits after each step for crash recovery."""
    wf = session.get(SecurityWorkflow, workflow_id)
    if wf is None:
        raise NotFoundError("Workflow not found")
    if wf.status in TERMINAL_WORKFLOW:
        return {"workflow_id": wf.id, "status": wf.status,
                "reason": "already terminal"}
    if job_id and wf.job_id is None:
        wf.job_id = job_id
    if wf.status == "pending":
        wf.status = "running"
        wf.started_at = _now()
        sec.record_audit(
            session, wf.project_id, "workflow_started",
            wf.requested_by,
            details={"workflow_id": wf.id, "job_id": job_id})
        session.flush()

    params = wf.params_json or {}
    scope = _load_scope(session, wf)
    steps = list(session.scalars(
        select(SecurityWorkflowStep).where(
            SecurityWorkflowStep.workflow_id == wf.id)
        .order_by(SecurityWorkflowStep.seq)).all())

    stats = dict(wf.stats_json or {})
    stats.setdefault("steps", {})

    halted = False
    for step in steps:
        if step.status in TERMINAL_STEP:
            continue
        if _wf_cancelled(session, wf):
            step.status = "cancelled"
            step.finished_at = _now()
            halted = "cancelled"
            break
        dis = sec.security_disabled(session, wf.project_id)
        if dis is not None:
            step.status = "skipped"
            step.error = f"security_disabled: {dis}"
            step.finished_at = _now()
            halted = "blocked"
            stats["halt_reason"] = f"security_disabled: {dis}"
            wf.stats_json = dict(stats)
            break

        # approval gate
        needed = _check_step_gate(session, wf, step, scope, params)
        if needed == "__blocked_no_scope__":
            step.status = "blocked"
            step.error = "no authorization scope"
            step.finished_at = _now()
            stats["steps"][step.step] = "blocked"
            session.commit()
            continue
        if needed is not None:
            if _approval_satisfied(session, wf, needed, step, params):
                sec.record_audit(
                    session, wf.project_id, "workflow_approval_used",
                    wf.requested_by,
                    details={"workflow_id": wf.id, "step": step.step,
                             "approval_type": needed})
                session.flush()
            else:
                step.status = "awaiting_approval"
                step.detail_json = {"approval_type": needed}
                step.finished_at = _now()
                wf.status = "awaiting_approval"
                wf.current_step = step.step
                stats["awaiting_approval"] = {
                    "step": step.step, "approval_type": needed}
                wf.stats_json = dict(stats)
                sec.record_audit(
                    session, wf.project_id, "workflow_awaiting_approval",
                    wf.requested_by,
                    details={"workflow_id": wf.id,
                             "step": step.step,
                             "approval_type": needed})
                session.commit()
                return {"workflow_id": wf.id,
                        "status": "awaiting_approval",
                        "step": step.step,
                        "approval_type": needed}

        # scope revalidation for scope-bound steps
        if step.step in SCOPE_BOUND_STEPS:
            if scope is None:
                step.status = "blocked"
                step.error = "no authorization scope"
                step.finished_at = _now()
                stats["steps"][step.step] = "blocked"
                continue
            eff = sec.effective_scope_status(scope)
            if eff != "active":
                step.status = "blocked"
                step.error = f"scope not active: {eff}"
                step.finished_at = _now()
                stats["steps"][step.step] = "blocked"
                sec.record_audit(
                    session, wf.project_id, "workflow_step_blocked",
                    wf.requested_by,
                    details={"workflow_id": wf.id, "step": step.step,
                             "reason": f"scope {eff}"})
                continue

        wf.current_step = step.step
        wf.status = "running"
        step.status = "running"
        step.started_at = _now()
        session.flush()
        # persist the running marker so dashboards/other workers see
        # progress during long steps and crash recovery has a durable
        # checkpoint
        session.commit()

        executor = _STEP_EXECUTORS[step.step]
        try:
            run_id, run_type, run_status = executor(
                session, wf, params)
        except ConflictError as exc:
            step.status = "blocked"
            step.error = f"{exc.code}: {exc}"[:500]
            run_id, run_type, run_status = None, None, "blocked"
        except NotFoundError as exc:
            step.status = "blocked"
            step.error = str(exc)[:500]
            run_id, run_type, run_status = None, None, "blocked"
        except Exception as exc:  # noqa: BLE001 — record, don't crash loop
            session.rollback()
            wf = session.get(SecurityWorkflow, workflow_id)
            step = session.get(SecurityWorkflowStep, step.id)
            step.status = "failed"
            step.error = f"{type(exc).__name__}: {exc}"[:500]
            run_id, run_type, run_status = None, None, "failed"

        step.run_id = run_id
        step.run_type = run_type or _RUN_TYPE_BY_STEP.get(step.step)
        step.detail_json = {"run_status": run_status}
        step.status = _map_step_status(run_status)
        if step.status == "cancelled":
            halted = "cancelled"
        elif step.status == "blocked" and step.step in (
                "discovery", "vuln_scan", "config_assessment"):
            # authorization-level block: remaining scope-bound work is
            # pointless, but public-data steps may still run — continue
            pass
        step.finished_at = _now()
        stats["steps"][step.step] = step.status
        wf.stats_json = dict(stats)
        sec.record_audit(
            session, wf.project_id, "workflow_step_finished",
            wf.requested_by,
            details={"workflow_id": wf.id, "step": step.step,
                     "status": step.status, "run_id": run_id,
                     "run_status": run_status})
        session.commit()
        if halted:
            break

    # mark any steps left pending/running as skipped on halt/cancel
    leftover = session.scalars(
        select(SecurityWorkflowStep).where(
            SecurityWorkflowStep.workflow_id == wf.id,
            SecurityWorkflowStep.status.in_(("pending", "running",
                                              "awaiting_approval")))).all()
    for s in leftover:
        s.status = ("cancelled" if halted == "cancelled"
                    or _wf_cancelled(session, wf) else "skipped")
        s.finished_at = _now()

    # final status
    wf = session.get(SecurityWorkflow, workflow_id)
    statuses = [s.status for s in session.scalars(
        select(SecurityWorkflowStep).where(
            SecurityWorkflowStep.workflow_id == wf.id)).all()]
    if _wf_cancelled(session, wf) or halted == "cancelled":
        wf.status = "cancelled"
    elif halted == "blocked":
        wf.status = "blocked"
    else:
        ok = [s for s in statuses if s in ("completed", "partial")]
        bad = [s for s in statuses
               if s in ("blocked", "failed", "skipped", "cancelled")]
        failed = [s for s in statuses if s == "failed"]
        if ok and bad:
            wf.status = "partial"
        elif ok and not bad:
            wf.status = ("completed" if all(s == "completed"
                                            for s in statuses)
                         else "partial")
        elif failed and not ok:
            wf.status = "failed"
        elif bad and not ok:
            wf.status = ("blocked" if any(s == "blocked"
                                          for s in statuses)
                         else "failed")
        else:
            wf.status = "failed"
    if wf.status in TERMINAL_WORKFLOW:
        wf.finished_at = _now()
        wf.current_step = None
        sec.record_audit(
            session, wf.project_id,
            f"workflow_{wf.status}", wf.requested_by,
            details={"workflow_id": wf.id, "stats": stats})
    session.commit()
    return {"workflow_id": wf.id, "status": wf.status,
            "steps": stats.get("steps", {}),
            "report_id": wf.report_id}


# ── assisted recommendation ────────────────────────────────────────────────


def suggest_next_operation(
    session: Session, project_id: str,
) -> dict[str, Any]:
    """Assisted-level recommendation: inspect freshness of each
    subsystem and propose the most valuable next defensive step.
    Read-only — never executes anything."""
    from app.database.models import (
        SecurityConfigAssessmentRun,
        SecurityDiscoveryRun,
        SecurityRiskItem,
        SecurityThreatSyncRun,
        SecurityVulnScanRun,
    )

    def _latest(model):
        return session.scalar(
            select(model.created_at).where(
                model.project_id == project_id)
            .order_by(model.created_at.desc()).limit(1))

    day_ago = _now() - timedelta(hours=24)
    suggestions: list[dict[str, Any]] = []

    assets = session.scalar(
        select(func.count()).select_from(SecurityInventoryAsset)
        .where(SecurityInventoryAsset.project_id == project_id))
    if not assets:
        suggestions.append({
            "operation": "workflow",
            "steps": ["discovery"],
            "reason": "no asset inventory — run discovery first",
            "priority": "high"})

    if _latest(SecurityDiscoveryRun) is None or (
            _latest(SecurityDiscoveryRun) < day_ago):
        suggestions.append({
            "operation": "workflow", "steps": ["discovery"],
            "reason": "asset inventory is stale (>24h)",
            "priority": "medium"})

    open_critical = session.scalar(
        select(func.count()).select_from(SecurityRiskItem).where(
            SecurityRiskItem.project_id == project_id,
            SecurityRiskItem.band == "critical",
            SecurityRiskItem.status.in_(
                ("open", "in_progress", "reopened"))))
    if open_critical:
        suggestions.append({
            "operation": "workflow",
            "steps": ["monitor"],
            "reason": f"{open_critical} critical-risk item(s) open — "
                      "increase monitoring",
            "priority": "high"})

    if _latest(SecurityThreatSyncRun) is None or (
            _latest(SecurityThreatSyncRun) < day_ago):
        suggestions.append({
            "operation": "workflow", "steps": ["threat_sync"],
            "reason": "threat intelligence is stale (>24h)",
            "priority": "medium"})

    if (_latest(SecurityVulnScanRun) is None
            or _latest(SecurityVulnScanRun) < day_ago):
        suggestions.append({
            "operation": "workflow", "steps": ["vuln_scan"],
            "reason": "vulnerability intelligence is stale (>24h)",
            "priority": "medium"})

    if (_latest(SecurityConfigAssessmentRun) is None
            or _latest(SecurityConfigAssessmentRun) < day_ago):
        suggestions.append({
            "operation": "workflow",
            "steps": ["config_assessment"],
            "reason": "configuration assessment is stale (>24h)",
            "priority": "medium"})

    order = {"high": 0, "medium": 1, "low": 2}
    suggestions.sort(key=lambda s: order.get(s["priority"], 3))
    top = suggestions[0] if suggestions else {
        "operation": "none", "steps": [],
        "reason": "all defensive subsystems are fresh",
        "priority": "low"}
    return {
        "project_id": project_id,
        "autonomy_level": effective_autonomy_level(session, project_id),
        "recommendation": top,
        "alternatives": suggestions[1:4],
    }


def run_suggested_autonomous(
    session: Session, project_id: str, *, actor: str = "autonomy",
) -> Optional[SecurityWorkflow]:
    """Pre-authorized autonomous trigger.

    Evaluates the assisted-level suggestion and, only when the project
    policy is ``pre_authorized``, materializes it as an ``unattended``
    workflow (which re-checks the allowed-step set). Returns ``None``
    when autonomy is not permitted or nothing is recommended. Scope
    binding uses the project's single active scope when exactly one
    exists; otherwise the workflow runs unbound and scope-bound steps
    block honestly at execution time.
    """
    pol = get_autonomy_policy(session, project_id)
    if not pol or pol.level != "pre_authorized":
        return None
    sugg = suggest_next_operation(session, project_id)
    rec = sugg.get("recommendation") or {}
    if rec.get("operation") != "workflow":
        return None
    steps = [s for s in (rec.get("steps") or []) if s in STEPS]
    if not steps:
        return None

    active_scopes = [
        s for s in session.scalars(
            select(SecurityAuthorizationScope).where(
                SecurityAuthorizationScope.project_id == project_id,
                SecurityAuthorizationScope.status == "active")).all()
        if sec.effective_scope_status(s) == "active"]
    # bind the first active scope whose permitted types cover the
    # suggested steps' requirements (empty permitted = all allowed);
    # unbound when none qualifies — scope-bound steps then block
    # honestly at execution time
    required: set[str] = set()
    for st in steps:
        required |= _step_required_types(st, {}, None)
    scope_id = None
    for s in active_scopes:
        ok, _missing = _types_permitted(s, required)
        if ok:
            scope_id = s.id
            break
    try:
        w = request_workflow(
            session, project_id, scope_id=scope_id, steps=steps,
            name=f"autonomous-{steps[0]}", unattended=True, actor=actor)
    except ConflictError as exc:
        if exc.code in ("workflow_active", "steps_not_permitted",
                        "security_disabled", "autonomy_not_permitted"):
            return None
        raise
    session.flush()
    return w
