"""Stage 12 — Continuous autonomous growth loop engine.

Lifecycle: draft→ready→active→paused→completed/stopped.
Each cycle: observe→diagnose→decide→plan→permission-check→(execute-safe|
request-approval)→measure→learn. Deterministic; LLM optional.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database.models import (
    Campaign, CampaignRecipient, GrowthCycle, GrowthLoop, Prospect,
)

MODES = {"observe_only", "assisted", "bounded_autonomous",
         "approval_required"}
TRANSITIONS = {
    "draft": {"ready", "stopped"},
    "ready": {"active", "stopped"},
    "active": {"paused", "completed", "stopped"},
    "paused": {"active", "stopped"},
    "completed": set(), "stopped": set(),
}
# Actions each mode may execute without approval
MODE_ACTIONS = {
    "observe_only": set(),
    "assisted": {"analyze", "recommend"},
    "bounded_autonomous": {"analyze", "recommend", "create_experiment_draft",
                           "prepare_campaign"},
    "approval_required": set(),
}


def _now():
    return datetime.now(timezone.utc)


# ── Loop CRUD/lifecycle ────────────────────────────────────────────────────
def create_loop(session, project_id, name, objective,
                target_outcome=None, mode="observe_only",
                cycle_interval_hours=24, max_cycles=None) -> GrowthLoop:
    if mode not in MODES:
        raise ValueError(f"invalid mode {mode}")
    lp = GrowthLoop(id=str(uuid.uuid4()), project_id=project_id,
                    name=name, objective=objective,
                    target_outcome=target_outcome, mode=mode,
                    cycle_interval_hours=cycle_interval_hours,
                    max_cycles=max_cycles, status="draft")
    session.add(lp); session.commit(); session.refresh(lp)
    return lp


def _sync_schedule(session, lp: GrowthLoop):
    """Create/disable the recurring loop.cycle JobSchedule to match status."""
    from app.database.models import JobSchedule
    from sqlalchemy import select as _sel
    cands = session.execute(_sel(JobSchedule).where(
        JobSchedule.project_id == lp.project_id,
        JobSchedule.job_type == "loop.cycle")).scalars().all()
    sched = next((x for x in cands
                  if (x.payload_json or {}).get("loop_id") == lp.id),
                 None)
    active = lp.status == "active"
    if sched:
        sched.enabled = active
        if active and lp.next_cycle_at:
            sched.next_run_at = lp.next_cycle_at
        session.commit()
        return
    if not active:
        return
    sched = JobSchedule(
        id=str(uuid.uuid4()), project_id=lp.project_id,
        name=f"loop-{lp.id[:8]}-{lp.name[:40]}", job_type="loop.cycle",
        payload_json={"project_id": lp.project_id, "loop_id": lp.id},
        interval_seconds=lp.cycle_interval_hours * 3600,
        next_run_at=lp.next_cycle_at or _now(),
        enabled=True, created_by="growth-loop")
    session.add(sched); session.commit()


def transition_loop(session, project_id, lid, to, actor="user") -> tuple:
    lp = session.execute(select(GrowthLoop).where(
        GrowthLoop.id == lid,
        GrowthLoop.project_id == project_id)).scalar_one_or_none()
    if not lp:
        return None, "not_found"
    if to not in TRANSITIONS.get(lp.status, set()):
        return None, f"invalid:{lp.status}->{to}"
    lp.status = to
    lp.updated_at = _now()
    if to == "active":
        lp.next_cycle_at = _now() + timedelta(
            hours=lp.cycle_interval_hours)
    if to in ("completed", "stopped"):
        lp.next_cycle_at = None
        lp.stop_reason = actor
    session.commit()
    session.refresh(lp)
    _sync_schedule(session, lp)
    return lp, None


# ── Observation ────────────────────────────────────────────────────────────
def observe(session, project_id) -> dict:
    prospects = session.execute(select(Prospect).where(
        Prospect.project_id == project_id)).scalars().all()
    campaigns = session.execute(select(Campaign).where(
        Campaign.project_id == project_id)).scalars().all()
    recips = session.execute(select(CampaignRecipient).join(
        Campaign, Campaign.id == CampaignRecipient.campaign_id).where(
        Campaign.project_id == project_id)).scalars().all()
    by_lc: dict[str, int] = {}
    for p in prospects:
        k = p.lifecycle_status or "new"
        by_lc[k] = by_lc.get(k, 0) + 1
    camp_status: dict[str, int] = {}
    for c in campaigns:
        camp_status[c.status] = camp_status.get(c.status, 0) + 1
    rec_state: dict[str, int] = {}
    for r in recips:
        rec_state[r.state] = rec_state.get(r.state, 0) + 1
    return {
        "observed_at": _now().isoformat(),
        "prospects": {"total": len(prospects), "by_lifecycle": by_lc},
        "campaigns": {"total": len(campaigns), "by_status": camp_status},
        "recipients": {"total": len(recips), "by_state": rec_state},
        "missing": [k for k, v in {
            "conversions": False, "revenue": False,
            "delivery_evidence": rec_state.get("delivered", 0) > 0,
        }.items() if not v],
    }


# ── Diagnosis ──────────────────────────────────────────────────────────────
def diagnose(obs: dict) -> list[dict]:
    """Deterministic diagnoses from observation. Facts vs hypotheses."""
    out = []
    p = obs["prospects"]; c = obs["campaigns"]; r = obs["recipients"]
    if p["total"] == 0:
        out.append({"type": "no_prospects", "severity": "high",
                    "confidence": "fact",
                    "evidence": "prospects.total=0",
                    "direction": "run prospect discovery"})
    if c["total"] == 0:
        out.append({"type": "no_campaigns", "severity": "high",
                    "confidence": "fact",
                    "evidence": "campaigns.total=0",
                    "direction": "create first campaign"})
    if r["total"] > 10 and r["by_state"].get("suppressed", 0) > \
            r["total"] * 0.5:
        out.append({"type": "high_suppression", "severity": "medium",
                    "confidence": "fact",
                    "evidence": f"suppressed={r['by_state']['suppressed']}",
                    "direction": "review permission sources"})
    if c["by_status"].get("completed", 0) > 0 and \
            r["by_state"].get("sent", 0) == 0:
        out.append({"type": "no_sends", "severity": "medium",
                    "confidence": "fact",
                    "evidence": "completed campaigns, 0 sent",
                    "direction": "check execution/approval path"})
    if not out:
        out.append({"type": "healthy", "severity": "low",
                    "confidence": "fact",
                    "evidence": "no anomalies detected",
                    "direction": "continue monitoring"})
    return out


# ── Decision ───────────────────────────────────────────────────────────────
def decide(diagnoses: list[dict], mode: str) -> dict:
    """Pick highest-severity actionable diagnosis; respect mode."""
    sev_order = {"high": 0, "medium": 1, "low": 2}
    actionable = [d for d in diagnoses
                  if d["type"] not in ("healthy",)]
    if not actionable:
        return {"action": "none", "reason": "no actionable diagnosis",
                "requires_approval": False, "executable_now": False,
                "confidence": "low", "mode": mode,
                "alternatives": []}
    best = min(actionable, key=lambda d: sev_order.get(d["severity"], 3))
    action_map = {
        "no_prospects": "discover_prospects",
        "no_campaigns": "create_campaign",
        "high_suppression": "review_permissions",
        "no_sends": "check_execution",
    }
    action = action_map.get(best["type"], "analyze")
    # mode gates execution — only actions explicitly allowed by the mode
    # may run without approval; analyze/recommend are not universally safe
    exec_allowed = action in MODE_ACTIONS.get(mode, set())
    return {
        "action": action, "diagnosis": best["type"],
        "reason": best["direction"], "evidence": best["evidence"],
        "confidence": best["confidence"],
        "requires_approval": not exec_allowed,
        "executable_now": exec_allowed, "mode": mode,
        "alternatives": [d["type"] for d in actionable
                         if d is not best],
    }


# ── Cycle runner ───────────────────────────────────────────────────────────
def growth_disabled(session, project_id) -> Optional[str]:
    """Worker-safe kill-switch check. Returns reason or None."""
    """Returns reason if growth-loop execution is suspended."""
    import os
    if os.getenv("UGA_GROWTH_LOOP_DISABLED", "").lower() in ("1", "true"):
        return "global_kill_switch"
    from app.database.models import Project
    p = session.get(Project, project_id)
    meta = (p.metadata_json or {}) if p else {}
    if meta.get("growth_loop_disabled"):
        return "project_kill_switch"
    return None


def touch_jsonb(obj, field):
    """Mark a JSONB attribute dirty after in-place mutation."""
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(obj, field)


def audit_action(session, project_id, loop_id, cycle_id, action,
                 source="manual", status="planned", result=None,
                 error=None, approval_status="none", approver=None,
                 checks=None):
    from app.database.models import GrowthActionAudit
    a = GrowthActionAudit(
        id=str(uuid.uuid4()), project_id=project_id, loop_id=loop_id,
        cycle_id=cycle_id, action_type=action.get("type","unknown"),
        source=source, params=action.get("params"),
        decision_reason=action.get("reason"),
        approval_status=approval_status, approver=approver,
        checks=checks, status=status,
        started_at=_now() if status in ("running","completed","failed")
        else None,
        completed_at=_now() if status in ("completed","failed") else None,
        result=result, error=error)
    session.add(a); session.commit()
    return a


def dispatch_action(session, project_id, action: dict) -> dict:
    """Execute a permitted safe action via existing services."""
    atype = action.get("type")
    if atype == "analyze":
        from app.intelligence import growth as g11
        m = g11.growth_metrics(session, project_id)
        return {"status": "completed", "handler": "growth_metrics",
                "result": {"prospects": m["prospects"]["total"],
                           "campaigns": m["campaigns"]["total"]}}
    if atype in ("run_research", "discover_prospects_full"):
        # approval-gated: queue the real job type, do not run inline
        return {"status": "pending_approval",
                "reason": f"{atype} requires explicit approval"}
    if atype == "discover_prospects":
        from app.database.models import Prospect
        n = session.execute(select(func.count()).select_from(
            Prospect).where(Prospect.project_id == project_id)
            ).scalar() or 0
        return {"status": "completed", "handler": "prospect_count",
                "result": {"prospects": n,
                           "note": "analysis only — discovery requires "
                                   "separate authorization"}}
    if atype == "create_experiment_draft":
        from app.database.models import GrowthExperiment
        e = GrowthExperiment(
            id=str(uuid.uuid4()), project_id=project_id,
            name=f"loop-exp-{uuid.uuid4().hex[:6]}",
            hypothesis=action.get("hypothesis", "loop-generated"),
            variants=action.get("variants", []), status="draft")
        session.add(e); session.commit()
        return {"status": "completed", "handler": "GrowthExperiment",
                "result": {"experiment_id": e.id}}
    return {"status": "skipped",
            "reason": f"no safe handler for {atype}"}


def run_cycle(session, project_id, loop_id, source="manual") -> GrowthCycle:
    """One bounded cycle. Idempotent via unique (loop,cycle_number)."""
    lp = session.execute(select(GrowthLoop).where(
        GrowthLoop.id == loop_id,
        GrowthLoop.project_id == project_id)).scalar_one_or_none()
    if not lp:
        raise ValueError("loop not found")
    if lp.status != "active":
        raise ValueError(f"loop not active: {lp.status}")
    disabled = growth_disabled(session, project_id)
    if disabled:
        raise ValueError(f"growth_disabled:{disabled}")
    # PostgreSQL advisory xact lock: only one cycle per loop at a time
    try:
        session.execute(text(
            "SELECT pg_advisory_xact_lock(hashtext(:k))"),
            {"k": f"loop:{loop_id}"})
    except Exception:
        pass
    # stop conditions
    if lp.max_cycles and lp.cycles_run >= lp.max_cycles:
        transition_loop(session, project_id, loop_id, "completed",
                        actor="max_cycles")
        raise ValueError("max_cycles reached")
    # derive next number from persisted cycles — a failed cycle must not
    # wedge retries on the (loop_id, cycle_number) unique constraint
    from sqlalchemy import func as _f
    maxn = session.execute(select(_f.coalesce(_f.max(
        GrowthCycle.cycle_number), 0)).where(
        GrowthCycle.loop_id == loop_id)).scalar() or 0
    n = max(maxn, lp.cycles_run) + 1
    cyc = GrowthCycle(id=str(uuid.uuid4()), loop_id=loop_id,
                      project_id=project_id, cycle_number=n,
                      status="running")
    session.add(cyc); session.commit()
    try:
        collect_measurements(session, project_id)
        obs = observe(session, project_id)
        # reuse prior learnings: fetch last completed cycle's learnings
        prior = session.execute(select(GrowthCycle).where(
            GrowthCycle.loop_id == loop_id,
            GrowthCycle.status == "completed")
            .order_by(GrowthCycle.cycle_number.desc()).limit(1)
            ).scalar_one_or_none()
        prior_learnings = (prior.learnings or []) if prior else []
        obs["prior_learnings"] = [l.get("content") for l in
                                  prior_learnings if l.get("content")]
        diags = diagnose(obs)
        dec = decide(diags, lp.mode)
        if prior_learnings:
            dec["informed_by_prior_cycle"] = prior.cycle_number
        # permission check: observe_only never executes
        actions = []
        if dec.get("executable_now") and lp.mode != "observe_only":
            res = dispatch_action(session, project_id,
                                  {"type": dec["action"]})
            audit_action(session, project_id, loop_id, cyc.id,
                         {"type": dec["action"], "reason": dec.get("reason")},
                         source=source,
                         status=res["status"], result=res.get("result"),
                         error=res.get("reason") if res["status"]=="skipped" else None,
                         checks={"mode": lp.mode,
                                 "kill_switch": growth_disabled(session, project_id)})
            actions.append({"type": dec["action"],
                            "status": res["status"],
                            "handler": res.get("handler"),
                            "result": res.get("result"),
                            "note": res.get("note") or res.get("reason")})
        elif dec.get("requires_approval"):
            actions.append({"type": dec["action"], "status": "pending_approval",
                            "note": "requires human approval before execution"})
            audit_action(session, project_id, loop_id, cyc.id,
                         {"type": dec["action"], "reason": dec.get("reason")},
                         source=source, status="planned",
                         approval_status="pending",
                         checks={"mode": lp.mode,
                                 "kill_switch": growth_disabled(session, project_id)})
        # measurement: snapshot metrics for next-cycle comparison
        measurement = {"baseline": obs, "decision": dec["action"],
                       "measured_at": _now().isoformat(),
                       "outcome": "unmeasured",
                       "note": "outcome measurement requires follow-up cycle"}
        if prior is not None and prior.measurement:
            bp = ((prior.measurement or {}).get("baseline", {})
                  .get("prospects") or {}).get("total")
            cp = obs["prospects"]["total"]
            if bp is not None:
                measurement["delta_prospects"] = cp - bp
                measurement["measured"] = True
                measurement["outcome"] = ("improved" if cp > bp else
                                          "unchanged" if cp == bp else
                                          "declined")
        cyc.observation = obs
        cyc.diagnoses = diags
        cyc.decision = dec
        cyc.actions = actions
        cyc.measurement = measurement
        cyc.learnings = [{"type": "observation",
                          "content": f"cycle {n}: {dec['action']} "
                                     f"({dec['reason']})",
                          "confidence": dec["confidence"]}]
        cyc.status = "completed"
        cyc.completed_at = _now()
        lp.cycles_run = max(lp.cycles_run, n)
        lp.last_cycle_at = _now()
        lp.next_cycle_at = _now() + timedelta(
            hours=lp.cycle_interval_hours)
        session.commit()
        return cyc
    except Exception as e:
        cyc.status = "failed"
        cyc.error = str(e)[:500]
        cyc.completed_at = _now()
        session.commit()
        raise




# ── Per-action measurement windows ─────────────────────────────────────────
MEASURE_WINDOWS = {"run_research": 24, "discover_prospects_full": 24,
                   "analyze": 1, "create_experiment_draft": 1}

def _metric_snapshot(session, project_id) -> dict:
    """Real counts per category — missing stays missing, never fabricated."""
    from app.database.models import (Prospect, Campaign, GrowthExperiment,
                                     IntelligenceRun)
    out = {}
    out["prospects_total"] = session.execute(select(func.count()).select_from(
        Prospect).where(Prospect.project_id == project_id)).scalar() or 0
    out["campaigns_total"] = session.execute(select(func.count()).select_from(
        Campaign).where(Campaign.project_id == project_id)).scalar() or 0
    try:
        out["experiments_total"] = session.execute(
            select(func.count()).select_from(GrowthExperiment).where(
                GrowthExperiment.project_id == project_id)).scalar() or 0
    except Exception:
        out["experiments_total"] = None
    try:
        out["research_runs_completed"] = session.execute(
            select(func.count()).select_from(IntelligenceRun).where(
                IntelligenceRun.project_id == project_id,
                IntelligenceRun.status == "succeeded")).scalar() or 0
    except Exception:
        out["research_runs_completed"] = None
    return out


def arm_measurement(session, audit_id: str):
    """Capture execution-start baseline for an approved action.
    Idempotent — never replaces an existing baseline."""
    from app.database.models import GrowthActionAudit
    a = session.get(GrowthActionAudit, audit_id)
    if not a:
        return None
    if a.measurements:  # baseline already captured (approval or prior run)
        return a.measurements[-1]
    window_h = MEASURE_WINDOWS.get(a.action_type, 24)
    m = {"baseline": _metric_snapshot(session, a.project_id),
         "approved_at": _now().isoformat(),
         "executed_at": _now().isoformat(),
         "window_hours": window_h,
         "due_at": (_now() + timedelta(hours=window_h)).isoformat(),
         "status": "pending"}
    a.measurements = [m]
    touch_jsonb(a, "measurements")
    session.commit()
    return m


def open_measurement(session, audit) -> dict:
    """Create a pending measurement record on an executed action."""
    from app.database.models import GrowthActionAudit
    window_h = MEASURE_WINDOWS.get(audit.action_type, 24)
    m = {"baseline": _metric_snapshot(session, audit.project_id),
         "executed_at": _now().isoformat(),
         "window_hours": window_h,
         "due_at": (_now() + timedelta(hours=window_h)).isoformat(),
         "status": "pending"}
    audit.measurements = (audit.measurements or []) + [m]
    session.commit()
    return m


def collect_measurements(session, project_id) -> int:
    """Finalize due pending measurements; returns count finalized."""
    from app.database.models import GrowthActionAudit
    rows = session.execute(select(GrowthActionAudit).where(
        GrowthActionAudit.project_id == project_id,
        GrowthActionAudit.measurements.isnot(None))).scalars().all()
    now = _now(); done = 0
    for a in rows:
        ms = list(a.measurements or [])
        changed = False
        for m in ms:
            if m.get("status") != "pending":
                continue
            if _aware_dt(m["due_at"]) > now:
                continue
            cur = _metric_snapshot(session, project_id)
            base = m.get("baseline") or {}
            deltas = {k: (cur.get(k) - base[k]
                          if base.get(k) is not None
                          and cur.get(k) is not None else None)
                      for k in cur}
            m["final"] = cur
            m["deltas"] = deltas
            m["status"] = "measured"
            m["measured_at"] = now.isoformat()
            # outcome: any positive delta -> improved; all zero -> unchanged
            vals = [v for v in deltas.values() if v is not None]
            m["outcome"] = ("improved" if any(v > 0 for v in vals)
                            else "unchanged" if vals and all(v == 0 for v in vals)
                            else "inconclusive" if not vals else "declined")
            changed = True; done += 1
        if changed:
            a.measurements = ms
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(a, "measurements")
            session.commit()
    return done


def _aware_dt(iso: str) -> datetime:
    dt = datetime.fromisoformat(iso)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def list_cycles(session, project_id, loop_id, limit=50):
    return session.execute(select(GrowthCycle).where(
        GrowthCycle.loop_id == loop_id,
        GrowthCycle.project_id == project_id)
        .order_by(GrowthCycle.cycle_number.desc())
        .limit(limit)).scalars().all()


def list_loops(session, project_id):
    return session.execute(select(GrowthLoop).where(
        GrowthLoop.project_id == project_id)
        .order_by(GrowthLoop.created_at.desc())).scalars().all()
