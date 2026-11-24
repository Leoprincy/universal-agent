"""Intelligence run service: creation, listing, detail, cancellation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, UnprocessableEntityError
from app.core.config import Settings
from app.database.models import (
    GrowthOpportunity,
    GrowthStrategy,
    IntelligenceRun,
    IntelligenceRunStep,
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


class IntelligenceService:
    def __init__(self, session: Session, queue: JobQueue,
                 settings: Settings) -> None:
        self._session = session
        self._queue = queue
        self._settings = settings

    # ── runs ─────────────────────────────────────────────────────────────

    def create_run(self, project_id: str, objective: str,
                   autonomy_level: int, actor: str,
                   source_urls: list[str] | None = None,
                   max_model_calls: int | None = None) -> IntelligenceRun:
        try:
            autonomy.validate_level(autonomy_level, self._settings.max_autonomy_level)
        except autonomy.AutonomyError as exc:
            raise UnprocessableEntityError(str(exc)) from exc
        try:
            provider = get_provider(self._settings)
        except ModelProviderError as exc:
            raise UnprocessableEntityError(str(exc)) from exc
        model = getattr(provider, "_model", None) or provider.name
        budget = max_model_calls or self._settings.intelligence_max_model_calls
        run = IntelligenceRun(
            id=str(uuid.uuid4()), project_id=project_id,
            objective=objective.strip(), autonomy_level=autonomy_level,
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
        return {
            "run": run,
            "steps": list(steps),
            "knowledge": list(knowledge),
            "opportunities": list(opps),
            "strategies": list(strats),
        }

    def cancel_run(self, project_id: str, run_id: str, actor: str) -> IntelligenceRun:
        run = self.get_run(project_id, run_id)
        if run.status in ("succeeded", "failed", "cancelled"):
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
