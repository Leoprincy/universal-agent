"""Stage 13.8: unified opportunity-intelligence pipeline.

Coordinates the Stage 13.1–13.7 engines for one project inside a single
job, plus a learning step (real experiment outcomes only) and a
change-detection/monitoring step.

Design guarantees:

- Every step delegates to the SAME engine function the standalone route
  uses, so honesty guards, dedup, evidence gates, approvals and the kill
  switch all still apply. The pipeline adds orchestration, not new
  intelligence.
- Step-level records live in ``IntelligencePipelineRun.steps_json`` and
  are committed after every step — progress is visible while running and
  a failed step is reported, never silently swallowed.
- Retry-safe: steps already ``completed`` are skipped on re-entry, so a
  worker retry does not duplicate sub-runs. Sub-run engines additionally
  refuse to re-execute terminal runs.
- Cooperative cancellation: the run row is re-read between steps; a
  ``cancelled`` status stops remaining steps (marked ``skipped``).
- No fabricated learning: the learning step only reports counts of real
  experiment records and their statuses; unexecuted proposals are
  reported as drafts, never as results.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.models import (
    BusinessConstraint,
    ConstraintDiscoveryRun,
    DecisionRun,
    Experiment,
    FeasibilityAssessment,
    FeasibilityRun,
    GrowthOpportunity,
    IndirectOpportunityRun,
    IntelligencePipelineRun,
    OpportunityDecision,
    OpportunityDiscoveryRun,
    PathwayAnalysisRun,
    Project,
    ResearchRecord,
    ValidationAssessment,
    ValidationRun,
)

logger = logging.getLogger(__name__)


class PipelineRunNotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── step registry ─────────────────────────────────────────────────────────
# (key, label, run model, engine coroutine, engine module attr)

_STEP_DEFS: list[dict[str, Any]] = [
    {
        "key": "discovery",
        "label": "Opportunity discovery (direct)",
        "model": OpportunityDiscoveryRun,
        "engine": "run_opportunity_discovery",
        "module": "app.intelligence.opp_discovery",
    },
    {
        "key": "indirect_discovery",
        "label": "Indirect opportunity discovery",
        "model": IndirectOpportunityRun,
        "engine": "run_indirect_discovery",
        "module": "app.intelligence.indirect_discovery",
    },
    {
        "key": "constraints",
        "label": "Constraint & loophole discovery",
        "model": ConstraintDiscoveryRun,
        "engine": "run_constraint_discovery",
        "module": "app.intelligence.constraint_discovery",
    },
    {
        "key": "pathways",
        "label": "Alternative pathway analysis",
        "model": PathwayAnalysisRun,
        "engine": "run_pathway_analysis",
        "module": "app.intelligence.pathway_analysis",
    },
    {
        "key": "validation",
        "label": "Evidence & market validation",
        "model": ValidationRun,
        "engine": "run_validation",
        "module": "app.intelligence.validation",
    },
    {
        "key": "feasibility",
        "label": "Feasibility & risk assessment",
        "model": FeasibilityRun,
        "engine": "run_feasibility",
        "module": "app.intelligence.feasibility",
    },
    {
        "key": "decisions",
        "label": "Prioritization & decisions",
        "model": DecisionRun,
        "engine": "run_decisions",
        "module": "app.intelligence.decisions",
    },
]

# Pseudo-steps implemented inside the pipeline (no sub-run model).
_PSEUDO_STEPS = [
    {"key": "learning", "label": "Outcome learning"},
    {"key": "monitoring", "label": "Change detection & monitoring"},
]

ALL_STEP_KEYS = [s["key"] for s in _STEP_DEFS] + [
    s["key"] for s in _PSEUDO_STEPS]

TERMINAL_RUN = ("completed", "partially_completed", "failed", "cancelled")
SUBRUN_OK = ("completed", "partially_completed")


def _step_template() -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for s in _STEP_DEFS:
        steps.append({
            "key": s["key"], "label": s["label"],
            "kind": "engine", "status": "pending",
            "run_id": None, "sub_status": None, "stats": None,
            "error": None, "started_at": None, "finished_at": None,
        })
    for s in _PSEUDO_STEPS:
        steps.append({
            "key": s["key"], "label": s["label"],
            "kind": "internal", "status": "pending",
            "run_id": None, "sub_status": None, "stats": None,
            "error": None, "started_at": None, "finished_at": None,
        })
    return steps


def _load_run(session: Session, run_id: str) -> IntelligencePipelineRun:
    run = session.get(IntelligencePipelineRun, run_id)
    if not run:
        raise PipelineRunNotFound(f"pipeline run {run_id} not found")
    return run


def _get_engine(defn: dict[str, Any]):
    import importlib
    module = importlib.import_module(defn["module"])
    return getattr(module, defn["engine"])


async def _run_engine_step(
    sf: sessionmaker,
    settings: Settings,
    session: Session,
    run: IntelligencePipelineRun,
    step: dict[str, Any],
    defn: dict[str, Any],
) -> None:
    """Create (or resume) the sub-run record and execute the engine.

    Idempotent: a sub-run already ``completed``/``partially_completed``
    is adopted without re-executing; a ``pending``/``running`` sub-run
    (crashed attempt) is re-driven through the same engine, which has its
    own terminal-status guard. A ``failed`` sub-run is not silently
    retried — the step stays failed.
    """
    model = defn["model"]
    existing_id = step.get("run_id")
    if existing_id:
        sub = session.get(model, existing_id)
        if sub is not None and sub.status in SUBRUN_OK:
            step["status"] = "completed"
            step["sub_status"] = sub.status
            step["stats"] = sub.stats_json
            step["finished_at"] = _now().isoformat()
            return
        if sub is not None and sub.status in ("failed", "cancelled"):
            step["status"] = "failed" if sub.status == "failed" else "skipped"
            step["sub_status"] = sub.status
            step["error"] = sub.error or sub.status
            step["finished_at"] = _now().isoformat()
            return
        if sub is None:
            existing_id = None  # dangling reference — create fresh
    if not existing_id:
        sub = model(
            id=str(uuid.uuid4()), project_id=run.project_id,
            status="pending",
            parameters_json={"pipeline_run_id": run.id},
            created_by=run.created_by)
        session.add(sub)
        session.commit()
        step["run_id"] = sub.id
    step["status"] = "running"
    step["started_at"] = step.get("started_at") or _now().isoformat()
    session.commit()

    engine = _get_engine(defn)
    try:
        result = await engine(sf, settings, step["run_id"])
    except Exception as exc:  # engine-level failure → failed step
        step["status"] = "failed"
        step["error"] = f"{type(exc).__name__}: {exc}"[:2000]
        step["finished_at"] = _now().isoformat()
        logger.warning("pipeline %s step %s failed: %s",
                       run.id, step["key"], exc)
        return

    # Reload the sub-run for its authoritative status.
    fresh = session.get(model, step["run_id"])
    sub_status = fresh.status if fresh else "missing"
    step["sub_status"] = sub_status
    step["stats"] = (fresh.stats_json if fresh else None) or result
    if sub_status in SUBRUN_OK:
        step["status"] = "completed"
    elif sub_status == "cancelled":
        step["status"] = "skipped"
        step["error"] = "sub-run cancelled"
    else:
        step["status"] = "failed"
        step["error"] = (fresh.error if fresh else None) or sub_status
    step["finished_at"] = _now().isoformat()


def _learning_step(session: Session, project_id: str) -> dict[str, Any]:
    """Report real experiment outcomes linked to decisions.

    Only counts records that exist; drafts/proposals are reported as
    unexecuted — never treated as results.
    """
    decisions = session.scalars(
        select(OpportunityDecision)
        .where(OpportunityDecision.project_id == project_id,
               OpportunityDecision.status == "active",
               OpportunityDecision.experiment_id.isnot(None))
    ).all()
    exp_ids = [d.experiment_id for d in decisions if d.experiment_id]
    by_status: dict[str, int] = {}
    completed_with_results = 0
    if exp_ids:
        exps = session.scalars(
            select(Experiment).where(Experiment.id.in_(exp_ids))
        ).all()
        for e in exps:
            by_status[e.status] = by_status.get(e.status, 0) + 1
            if e.status == "completed":
                # completed experiment = real outcome record exists in
                # Stage 11 evaluation; count it, don't fabricate metrics.
                completed_with_results += 1
    return {
        "experiments_linked": len(exp_ids),
        "experiment_status_counts": by_status,
        "completed_experiments": completed_with_results,
        "note": ("No executed experiments — proposals remain drafts; "
                 "nothing learned yet" if completed_with_results == 0
                 else f"{completed_with_results} completed experiment(s) "
                      "available for outcome review in Stage 11"),
    }


def _monitoring_step(
    session: Session,
    run: IntelligencePipelineRun,
    project_id: str,
) -> dict[str, Any]:
    """Change detection vs the previous pipeline run.

    Counts records created since the previous run finished and lists
    opportunities whose newest linked evidence post-dates their latest
    validation — reassessment candidates. All counts are real DB rows.
    """
    prev = session.scalar(
        select(IntelligencePipelineRun)
        .where(IntelligencePipelineRun.project_id == project_id,
               IntelligencePipelineRun.id != run.id,
               IntelligencePipelineRun.status.in_(
                   ("completed", "partially_completed")),
               IntelligencePipelineRun.finished_at.isnot(None))
        .order_by(IntelligencePipelineRun.finished_at.desc())
        .limit(1)
    )
    since = prev.finished_at if prev else None

    def _count(model, ts_col="created_at"):
        q = select(func.count()).select_from(model).where(
            model.project_id == project_id)
        if since is not None:
            q = q.where(getattr(model, ts_col) > since)
        return session.scalar(q) or 0

    changes = {
        "since_pipeline_run": prev.id if prev else None,
        "since": since.isoformat() if since else None,
        "new_evidence": _count(ResearchRecord),
        "new_opportunities": _count(GrowthOpportunity),
        "new_constraints": _count(BusinessConstraint),
        "new_validations": _count(ValidationAssessment),
        "new_feasibility": _count(FeasibilityAssessment),
        "new_decisions": _count(OpportunityDecision),
    }

    # Reassessment candidates: opportunities with linked evidence newer
    # than their latest active validation assessment.
    candidates: list[str] = []
    opps = session.scalars(
        select(GrowthOpportunity)
        .where(GrowthOpportunity.project_id == project_id)
        .order_by(GrowthOpportunity.created_at.desc())
        .limit(50)
    ).all()
    for opp in opps:
        latest_val = session.scalar(
            select(func.max(ValidationAssessment.created_at))
            .where(ValidationAssessment.opportunity_id == opp.id,
                   ValidationAssessment.project_id == project_id,
                   ValidationAssessment.status == "active")
        )
        if latest_val is None:
            candidates.append(opp.id)
            continue
        # any validation/feasibility/decision is enough signal; evidence
        # freshness is approximated by validation recency vs opp update
        if opp.updated_at and opp.updated_at > latest_val:
            candidates.append(opp.id)
    changes["reassessment_candidates"] = candidates[:10]
    changes["reassessment_candidate_count"] = len(candidates)
    return changes


async def run_pipeline(
    sf: sessionmaker, settings: Settings, run_id: str,
    job_id: str | None = None,
) -> dict[str, Any]:
    """Execute (or resume) a pipeline run. Safe to call repeatedly.

    ``job_id`` links the run to its Stage 12 job so a cooperative job
    cancel (``Job.cancel_requested_at``) is honoured between steps even
    though engine work is synchronous.
    """
    with sf() as session:
        run = _load_run(session, run_id)
        if run.status in TERMINAL_RUN:
            return {"status": run.status, "run_id": run.id,
                    "steps": run.steps_json}
        project = session.get(Project, run.project_id)
        if project is None:
            run.status = "failed"
            run.error = "project not found"
            run.finished_at = _now()
            session.commit()
            return {"status": "failed", "error": "project not found"}

        run.status = "running"
        run.started_at = run.started_at or _now()
        run.error = None
        if not run.steps_json:
            run.steps_json = _step_template()
        session.commit()

    params = {}
    with sf() as session:
        run = _load_run(session, run_id)
        params = dict(run.parameters_json or {})

    requested = params.get("steps")
    requested = set(requested) if isinstance(requested, list) else None
    if requested is not None:
        unknown = requested - set(ALL_STEP_KEYS)
        if unknown:
            err = f"unknown steps: {sorted(unknown)}"
            with sf() as session:
                run = _load_run(session, run_id)
                run.status = "failed"
                run.error = err
                run.finished_at = _now()
                session.commit()
            return {"status": "failed", "error": err}

    steps: list[dict[str, Any]] = []
    with sf() as session:
        run = _load_run(session, run_id)
        steps = [dict(s) for s in (run.steps_json or _step_template())]

    def _save():
        with sf() as session:
            r = _load_run(session, run_id)
            r.steps_json = [dict(s) for s in steps]
            if r.status != "cancelled":
                r.status = "running"
            session.commit()

    def _cancelled() -> bool:
        with sf() as session:
            if _load_run(session, run_id).status == "cancelled":
                return True
            if job_id is not None:
                from app.database.models import Job
                flag = session.scalar(
                    select(Job.cancel_requested_at)
                    .where(Job.id == job_id))
                if flag is not None:
                    # Cooperative job cancel: persist the cancelled state
                    # (completed steps preserved, in-flight sub-run
                    # cancelled) so the run never reports success after
                    # cancellation was acknowledged.
                    mark_pipeline_cancelled(session, run_id)
                    return True
            return False

    step_defs = {s["key"]: s for s in _STEP_DEFS}

    for step in steps:
        # Yield to the event loop so a worker task.cancel() can deliver
        # CancelledError between steps — engine calls are mostly
        # synchronous and would otherwise run to completion first.
        await asyncio.sleep(0)
        key = step["key"]
        if requested is not None and key not in requested:
            if step["status"] == "pending":
                step["status"] = "skipped"
                step["error"] = "not requested"
            continue
        if step["status"] == "completed":
            continue  # idempotent resume
        if _cancelled():
            if step["status"] in ("pending", "running"):
                step["status"] = "skipped"
                step["error"] = "pipeline cancelled"
            continue

        if step["kind"] == "engine":
            defn = step_defs[key]
            with sf() as session:
                run = _load_run(session, run_id)
                await _run_engine_step(sf, settings, session, run, step,
                                       defn)
            _save()
        elif key == "learning":
            step["status"] = "running"
            step["started_at"] = _now().isoformat()
            _save()
            try:
                with sf() as session:
                    run = _load_run(session, run_id)
                    step["stats"] = _learning_step(session, run.project_id)
                step["status"] = "completed"
            except Exception as exc:
                step["status"] = "failed"
                step["error"] = f"{type(exc).__name__}: {exc}"[:2000]
            step["finished_at"] = _now().isoformat()
            _save()
        elif key == "monitoring":
            step["status"] = "running"
            step["started_at"] = _now().isoformat()
            _save()
            try:
                with sf() as session:
                    run = _load_run(session, run_id)
                    step["stats"] = _monitoring_step(
                        session, run, run.project_id)
                step["status"] = "completed"
            except Exception as exc:
                step["status"] = "failed"
                step["error"] = f"{type(exc).__name__}: {exc}"[:2000]
            step["finished_at"] = _now().isoformat()
            _save()

    # Final status.
    with sf() as session:
        run = _load_run(session, run_id)
        if run.status == "cancelled":
            final = "cancelled"
        else:
            statuses = [s["status"] for s in steps]
            failed = sum(1 for s in statuses if s == "failed")
            done = sum(1 for s in statuses if s == "completed")
            if failed == 0:
                final = "completed"
            elif done == 0 and failed == len(statuses):
                final = "failed"
            else:
                final = "partially_completed"
        run.steps_json = [dict(s) for s in steps]
        run.status = final
        run.finished_at = _now()
        run.stats_json = {
            "steps_total": len(steps),
            "steps_completed": sum(
                1 for s in steps if s["status"] == "completed"),
            "steps_failed": sum(
                1 for s in steps if s["status"] == "failed"),
            "steps_skipped": sum(
                1 for s in steps if s["status"] == "skipped"),
            "sub_runs": {
                s["key"]: s["run_id"] for s in steps if s.get("run_id")
            },
            "monitoring": next(
                (s["stats"] for s in steps if s["key"] == "monitoring"),
                None),
        }
        session.commit()
        return {"status": final, "run_id": run.id,
                "steps": run.steps_json, "stats": run.stats_json}


# ── cancellation helper ───────────────────────────────────────────────────

def mark_pipeline_cancelled(session: Session, run_id: str) -> bool:
    """Mark a pipeline run cancelled, preserving completed steps.

    Pending/running steps become ``skipped``; an in-flight engine
    sub-run is marked ``cancelled`` so it cannot look alive forever.
    Returns True when the run was non-terminal and got cancelled.
    """
    run = session.get(IntelligencePipelineRun, run_id)
    if run is None or run.status not in ("pending", "running"):
        return False
    run.status = "cancelled"
    run.finished_at = _now()
    run.error = run.error or "cancelled"
    model_by_key = {s["key"]: s["model"] for s in _STEP_DEFS}
    # Runs cancelled before the engine started have no step records —
    # materialize the template so the dashboard shows an honest skipped
    # plan rather than an empty timeline.
    if not run.steps_json:
        run.steps_json = _step_template()
    steps = []
    for s in (run.steps_json or []):
        s = dict(s)
        if s.get("status") in ("pending", "running"):
            s["status"] = "skipped"
            s["error"] = "pipeline cancelled"
            s["finished_at"] = _now().isoformat()
            # In-flight engine sub-run: mark it cancelled too.
            rid = s.get("run_id")
            model = model_by_key.get(s.get("key"))
            if rid and model is not None:
                sub = session.get(model, rid)
                if sub is not None and sub.status in (
                        "pending", "running"):
                    sub.status = "cancelled"
                    sub.error = "pipeline cancelled"
                    sub.finished_at = _now()
        steps.append(s)
    run.steps_json = steps
    session.commit()
    return True


# ── read helpers for routes ───────────────────────────────────────────────

def list_pipeline_runs(
    session: Session, project_id: str, *, limit: int = 50,
    offset: int = 0,
) -> tuple[list[IntelligencePipelineRun], int]:
    base = select(IntelligencePipelineRun).where(
        IntelligencePipelineRun.project_id == project_id)
    total = session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    items = session.scalars(
        base.order_by(IntelligencePipelineRun.created_at.desc())
        .offset(offset).limit(limit)).all()
    return list(items), total
