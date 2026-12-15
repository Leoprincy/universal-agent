"""Intelligence run service: creation, listing, detail, cancellation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, UnprocessableEntityError
from app.core.config import Settings
from app.database.models import (
    GrowthOpportunity,
    GrowthStrategy,
    IntelligenceRun,
    IntelligenceRunStep,
    IntelligenceUsageRecord,
    KnowledgeItem,
    Job,
)
from app.intelligence import autonomy
from app.intelligence.providers import get_provider, ModelProviderError
from app.jobs.queue import JobQueue
from app.schemas.job import JobCreate
from app.services.job import JobService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sync_run_for_terminal_job(session: Session, job: Job) -> None:
    """Propagate a terminal job outcome to its linked intelligence run.

    Called by the job engine inside the same transaction that marks the
    job ``failed``/``cancelled`` — covering failures that happen before the
    intelligence handler or orchestrator ever runs (unregistered handler,
    payload validation, lease exhaustion). Idempotent and non-destructive:
    only non-terminal runs are touched, so terminal run states
    (``succeeded``/``failed``/``cancelled``/``timed_out``) and the
    orchestrator's own failure accounting are never overwritten, and
    duplicate terminal events cannot resurrect a run.
    """
    from app.database.models import (
        ConstraintDiscoveryRun,
        DecisionRun,
        FeasibilityRun,
        IndirectOpportunityRun,
        IntelligencePipelineRun,
        OpportunityDiscoveryRun,
        PathwayAnalysisRun,
        ValidationRun,
    )

    target = "cancelled" if job.status == "cancelled" else "failed"
    now = _utcnow()

    if job.job_type == "intelligence.run":
        run = session.scalar(
            select(IntelligenceRun)
            .where(IntelligenceRun.job_id == job.id)
            .where(IntelligenceRun.status.in_(["queued", "running"]))
            .with_for_update()
        )
        if run is None:
            return
        run.status = target
        run.error = (
            job.last_error or f"job reached terminal status '{job.status}'"
        )[:4000]
        if run.finished_at is None:
            run.finished_at = job.completed_at or now
        # Steps left 'running' by a dead worker must not look alive forever.
        session.execute(
            update(IntelligenceRunStep)
            .where(
                IntelligenceRunStep.run_id == run.id,
                IntelligenceRunStep.status == "running",
            )
            .values(
                status="failed",
                detail_json={"error": run.error},
                finished_at=now,
            )
        )
        return

    # Stage 13.x run records share the same job_id linkage and status
    # vocabulary. Without this, a job-level cancel/failure mid-run leaves
    # the run row orphaned in 'running' forever.
    stage13_models = (
        OpportunityDiscoveryRun, IndirectOpportunityRun,
        ConstraintDiscoveryRun, PathwayAnalysisRun, ValidationRun,
        FeasibilityRun, DecisionRun, IntelligencePipelineRun,
    )
    for model in stage13_models:
        run = session.scalar(
            select(model)
            .where(model.job_id == job.id)
            .where(model.status.in_(["pending", "running"]))
            .with_for_update()
        )
        if run is None:
            continue
        run.status = target
        run.error = (
            job.last_error or f"job reached terminal status '{job.status}'"
        )[:4000]
        if run.finished_at is None:
            run.finished_at = job.completed_at or now
        # Pipeline step records left 'running' must not look alive; a run
        # cancelled before it started gets the full template marked
        # skipped so the dashboard shows an honest plan.
        if model is IntelligencePipelineRun:
            if not run.steps_json:
                from app.intelligence.pipeline import _step_template
                run.steps_json = _step_template()
            steps = []
            for s in run.steps_json:
                s = dict(s)
                if s.get("status") in ("pending", "running"):
                    s["status"] = "skipped"
                    s["error"] = "job reached terminal status"
                    s["finished_at"] = now.isoformat()
                steps.append(s)
            run.steps_json = steps
        session.flush()


class IntelligenceService:
    def __init__(self, session: Session, queue: JobQueue,
                 settings: Settings) -> None:
        self._session = session
        self._queue = queue
        self._settings = settings

    # ── runs ─────────────────────────────────────────────────────────────

    async def create_run(self, project_id: str, objective: str,
                       autonomy_level: int, actor: str,
                       source_urls: list[str] | None = None,
                       max_model_calls: int | None = None,
                       parameters: dict[str, Any] | None = None
                       ) -> IntelligenceRun:
        try:
            autonomy.validate_level(autonomy_level, self._settings.max_autonomy_level)
        except autonomy.AutonomyError as exc:
            raise UnprocessableEntityError(str(exc)) from exc
        # Duplicate submission safety: an identical in-flight run for the
        # same project+objective is returned instead of spawning a second
        # job. Terminal runs never block a fresh submission.
        existing = self._session.scalar(
            select(IntelligenceRun).where(
                (IntelligenceRun.project_id == project_id)
                & (IntelligenceRun.objective == objective.strip())
                & (IntelligenceRun.status.in_(["queued", "running"]))
            ).order_by(IntelligenceRun.created_at.desc())
        )
        if existing is not None:
            return existing
        try:
            provider = get_provider(self._settings)
        except ModelProviderError as exc:
            raise UnprocessableEntityError(str(exc)) from exc
        model = getattr(provider, "_model", None) or provider.name
        budget = max_model_calls or self._settings.intelligence_max_model_calls
        run = IntelligenceRun(
            id=str(uuid.uuid4()), project_id=project_id,
            objective=objective.strip(),
            parameters_json=(
                dict(parameters) if parameters else None
            ),
            autonomy_level=autonomy_level,
            provider=provider.name, model=model, status="queued",
            max_model_calls=max(1, min(budget, 50)),
            created_by=actor,
        )
        self._session.add(run)
        self._session.flush()
        # Dispatch through the existing job infrastructure.
        job = JobService(self._session, self._queue).create_job(
            JobCreate(
                job_type="intelligence.run",
                payload={
                    "run_id": run.id,
                    "source_urls": source_urls or [],
                },
                max_attempts=2,
            ),
            project_id=project_id, actor=actor,
        )
        run.job_id = job.id
        # Enqueue the job so it can be processed by workers
        job = await JobService(self._session, self._queue).enqueue_job(
            job.id, project_id, actor
        )
        self._session.commit()
        self._session.refresh(run)
        return run

    def list_runs(self, project_id: str, limit: int = 50,
                  offset: int = 0) -> Sequence[IntelligenceRun]:
        return self._session.scalars(
            select(IntelligenceRun)
            .where(IntelligenceRun.project_id == project_id)
            .order_by(IntelligenceRun.created_at.desc())
            .limit(limit).offset(offset)
        ).all()

    def count_runs(self, project_id: str) -> int:
        return self._session.scalar(
            select(func.count(IntelligenceRun.id)).where(
                IntelligenceRun.project_id == project_id
            )
        ) or 0

    def get_run(self, project_id: str, run_id: str) -> IntelligenceRun:
        run = self._session.scalar(
            select(IntelligenceRun).where(
                (IntelligenceRun.id == run_id)
                & (IntelligenceRun.project_id == project_id)
            )
        )
        if run is None:
            raise NotFoundError(f"Intelligence run '{run_id}' not found")
        return run

    def run_detail(self, run: IntelligenceRun) -> dict[str, Any]:
        steps = self._session.scalars(
            select(IntelligenceRunStep)
            .where(IntelligenceRunStep.run_id == run.id)
            .order_by(IntelligenceRunStep.seq)
        ).all()
        knowledge = self._session.scalars(
            select(KnowledgeItem)
            .where(KnowledgeItem.run_id == run.id)
            .order_by(KnowledgeItem.created_at)
        ).all()
        # Portable filter: JSONB path queries are Postgres-only; filter in
        # Python instead (per-project result sets are small).
        opps = [
            o for o in self._session.scalars(
                select(GrowthOpportunity).where(
                    GrowthOpportunity.project_id == run.project_id
                )
            ).all()
            if (o.metadata_json or {}).get("intelligence_run_id") == run.id
        ]
        strats = [
            s for s in self._session.scalars(
                select(GrowthStrategy).where(
                    GrowthStrategy.project_id == run.project_id
                )
            ).all()
            if (s.metadata_json or {}).get("intelligence_run_id") == run.id
        ]
        usage = self._session.scalars(
            select(IntelligenceUsageRecord)
            .where(IntelligenceUsageRecord.run_id == run.id)
            .order_by(IntelligenceUsageRecord.created_at)
        ).all()
        return {
            "run": run,
            "steps": list(steps),
            "knowledge": list(knowledge),
            "opportunities": list(opps),
            "strategies": list(strats),
            "usage": list(usage),
        }

    # ── usage accounting ────────────────────────────────────────────────

    def usage_summary(self, project_id: str) -> dict[str, Any]:
        """Project-level aggregation. Token/cost fields are None where the
        provider did not report them — never invented."""
        rows = self._session.scalars(
            select(IntelligenceUsageRecord).where(
                IntelligenceUsageRecord.project_id == project_id
            )
        ).all()
        def _sum(field: str) -> int | None:
            vals = [getattr(r, field) for r in rows
                    if getattr(r, field) is not None]
            return sum(vals) if vals else None
        by_provider: dict[str, dict[str, Any]] = {}
        for r in rows:
            bucket = by_provider.setdefault(r.provider, {
                "calls": 0, "failed": 0, "simulated_calls": 0,
                "prompt_tokens": 0, "completion_tokens": 0,
                "tokens_reported": False,
            })
            bucket["calls"] += 1
            if r.status != "success":
                bucket["failed"] += 1
            if r.simulated:
                bucket["simulated_calls"] += 1
            if r.prompt_tokens is not None:
                bucket["prompt_tokens"] += r.prompt_tokens
                bucket["tokens_reported"] = True
            if r.completion_tokens is not None:
                bucket["completion_tokens"] += r.completion_tokens
                bucket["tokens_reported"] = True
        return {
            "project_id": project_id,
            "total_calls": len(rows),
            "successful_calls": sum(1 for r in rows if r.status == "success"),
            "failed_calls": sum(1 for r in rows if r.status == "failed"),
            "invalid_output_calls": sum(
                1 for r in rows if r.status == "invalid_output"),
            "simulated_calls": sum(1 for r in rows if r.simulated),
            "prompt_tokens": _sum("prompt_tokens"),
            "completion_tokens": _sum("completion_tokens"),
            "total_tokens": _sum("total_tokens"),
            "estimated_cost": None,   # no pricing configured — honest null
            "cost_source": "unknown",
            "by_provider": by_provider,
        }

    def cancel_run(self, project_id: str, run_id: str, actor: str) -> IntelligenceRun:
        # Row lock serializes cancel vs. worker finalization: a cancel that
        # commits first is honoured by the orchestrator's guarded transitions;
        # a cancel after a terminal state is an idempotent no-op for
        # 'cancelled' and a conflict for succeeded/failed.
        run = self._session.scalar(
            select(IntelligenceRun)
            .where(
                (IntelligenceRun.id == run_id)
                & (IntelligenceRun.project_id == project_id)
            )
            .with_for_update()
        )
        if run is None:
            raise NotFoundError(f"Intelligence run '{run_id}' not found")
        if run.status == "cancelled":
            return run  # duplicate cancel is idempotent
        if run.status in ("succeeded", "failed", "timed_out"):
            raise ConflictError(
                f"Run is already '{run.status}'", code="invalid_run_transition"
            )
        if run.job_id:
            job = self._session.scalar(
                select(Job).where(Job.id == run.job_id)
            )
            if job is not None and job.status in ("pending", "queued", "running"):
                JobService(self._session, self._queue).cancel_job(
                    job.id, project_id, actor
                )
        run.status = "cancelled"
        run.finished_at = _utcnow()
        run.error = "cancelled by user"
        self._session.commit()
        self._session.refresh(run)
        return run

    # ── knowledge ────────────────────────────────────────────────────────

    def list_knowledge(self, project_id: str, kind: str | None = None,
                       provenance: str | None = None,
                       limit: int = 100, offset: int = 0
                       ) -> Sequence[KnowledgeItem]:
        q = select(KnowledgeItem).where(KnowledgeItem.project_id == project_id)
        if kind:
            q = q.where(KnowledgeItem.kind == kind)
        if provenance:
            q = q.where(KnowledgeItem.provenance == provenance)
        return self._session.scalars(
            q.order_by(KnowledgeItem.created_at.desc())
            .limit(limit).offset(offset)
        ).all()

    def count_knowledge(self, project_id: str, kind: str | None = None,
                        provenance: str | None = None) -> int:
        q = select(func.count(KnowledgeItem.id)).where(
            KnowledgeItem.project_id == project_id
        )
        if kind:
            q = q.where(KnowledgeItem.kind == kind)
        if provenance:
            q = q.where(KnowledgeItem.provenance == provenance)
        return self._session.scalar(q) or 0
