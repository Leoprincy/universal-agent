"""Stage 15.7 — multi-product planning & orchestration.

Coordinates project-scoped steps across the portfolio through the
existing Job queue (job_type='orchestration.step'). Steps persist in
PostgreSQL, so pause/resume/cancel/recovery survive restarts. Each step
executes inside its own project's context — failures are isolated.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    BudgetReservation,
    Job,
    OrchestrationApproval,
    OrchestrationControl,
    OrchestrationRun,
    OrchestrationStep,
    PortfolioAccessAudit,
    Project,
)
from app.jobs.queue import UnavailableJobQueue
from app.services.job import JobCreate, JobService
from app.services.portfolio import PortfolioService
from app.services.portfolio_governance import PortfolioGovernanceError

TERMINAL_STEP = ("completed", "failed", "skipped", "cancelled")
STEP_JOB_TYPE = "orchestration.step"


class OrchestrationService:
    def __init__(self, session: Session, queue=None):
        self._s = session
        self._queue = queue if queue is not None else UnavailableJobQueue()

    # ── planning ─────────────────────────────────────────────────────────

    def create_run(
        self,
        owner: str,
        objective: str,
        steps_spec: list[dict[str, Any]],
        *,
        idempotency_key: Optional[str] = None,
        actor: str,
    ) -> dict[str, Any]:
        if not steps_spec:
            raise PortfolioGovernanceError("invalid", "At least one step required")
        if idempotency_key:
            existing = self._s.scalar(
                select(OrchestrationRun).where(
                    OrchestrationRun.owner == owner,
                    OrchestrationRun.idempotency_key == idempotency_key,
                )
            )
            if existing:
                return {"run": self._run_resp(existing), "deduplicated": True}

        # resolve + validate all projects up front (owner-scoped)
        project_ids = []
        for spec in steps_spec:
            pid = spec.get("project_id")
            proj = self._s.scalar(
                select(Project).where(
                    (Project.id == pid) | (Project.slug == pid),
                    Project.owner == owner,
                )
            )
            if proj is None:
                raise PortfolioGovernanceError(
                    "not_found", f"Project '{pid}' not found")
            project_ids.append(proj.id)
            action = spec.get("action", "")
            if action not in OrchestrationStep.ACTIONS:
                raise PortfolioGovernanceError(
                    "invalid_action", f"Unknown action '{action}'")

        run = OrchestrationRun(
            owner=owner, objective=objective,
            status="planned", idempotency_key=idempotency_key,
            created_by=actor,
        )
        self._s.add(run)
        self._s.flush()

        # capability check + step creation
        pf = PortfolioService(self._s)
        for i, spec in enumerate(steps_spec):
            proj = self._s.get(Project, project_ids[i])
            profile = pf.project_profile(proj)
            required = spec.get("required_capability")
            capability_ok = True
            capability_note = None
            if required == "growth_loop":
                capability_ok = bool(
                    profile["autonomous_capabilities"]["loops"])
                capability_note = "no active growth loop" if not capability_ok else None
            elif required == "experiments":
                capability_ok = True  # advisory only
            step = OrchestrationStep(
                run_id=run.id, seq=i, project_id=proj.id,
                action=spec["action"],
                depends_on=spec.get("depends_on", []),
                priority=spec.get("priority", 0),
                deadline=(
                    datetime.fromisoformat(str(spec["deadline"]).replace("Z", "+00:00"))
                    if spec.get("deadline") else None
                ),
                required_capability=required,
                requires_approval=bool(spec.get("requires_approval")),
                expected_outcome=spec.get("expected_outcome"),
                risk=spec.get("risk"),
                payload_json=spec.get("payload") or {},
                status="pending" if capability_ok else "skipped",
                error=capability_note,
            )
            self._s.add(step)
        self._s.flush()
        self._audit(owner, run.id, "plan_created", {"steps": len(steps_spec)})
        return {"run": self._run_resp(run, with_steps=True),
                "deduplicated": False}

    # ── execution ────────────────────────────────────────────────────────

    def start(self, run_id: str, owner: str) -> dict[str, Any]:
        run = self._get_run(run_id, owner)
        if run.status not in ("planned", "paused"):
            raise PortfolioGovernanceError(
                "invalid_state", f"Cannot start run in '{run.status}'")
        run.status = "running"
        run.started_at = run.started_at or datetime.now(timezone.utc)
        self._s.flush()
        self._dispatch_ready(run)
        self._maybe_finish(run)
        self._s.flush()
        return self.get_run(run_id, owner)

    def pause(self, run_id: str, owner: str) -> dict[str, Any]:
        run = self._get_run(run_id, owner)
        if run.status != "running":
            raise PortfolioGovernanceError(
                "invalid_state", f"Cannot pause run in '{run.status}'")
        run.status = "paused"
        self._s.flush()
        self._audit(owner, run.id, "paused", {})
        return self.get_run(run_id, owner)

    def resume(self, run_id: str, owner: str) -> dict[str, Any]:
        run = self._get_run(run_id, owner)
        if run.status not in ("paused", "running"):
            raise PortfolioGovernanceError(
                "invalid_state", f"Cannot resume run in '{run.status}'")
        run.status = "running"
        self._s.flush()
        self._dispatch_ready(run)   # recovery path: re-enqueue pending
        self._maybe_finish(run)
        self._s.flush()
        self._audit(owner, run.id, "resumed", {})
        return self.get_run(run_id, owner)

    def cancel(self, run_id: str, owner: str) -> dict[str, Any]:
        run = self._get_run(run_id, owner)
        if run.status in ("completed", "failed", "cancelled", "partial"):
            raise PortfolioGovernanceError(
                "invalid_state", f"Run already '{run.status}'")
        run.status = "cancelled"
        run.finished_at = datetime.now(timezone.utc)
        # pending steps -> cancelled; running steps finish but their
        # handler sees run cancelled and marks itself cancelled
        for st in self._steps(run.id):
            if st.status == "pending":
                st.status = "cancelled"
                st.finished_at = datetime.now(timezone.utc)
        self._s.flush()
        self._audit(owner, run.id, "cancelled", {})
        return self.get_run(run_id, owner)

    # ── step completion (called by worker handler) ───────────────────────

    def complete_step(
        self, step_id: str, *, ok: bool,
        result: Optional[dict] = None, error: Optional[str] = None,
    ) -> None:
        step = self._s.get(OrchestrationStep, step_id)
        if step is None:
            return
        run = self._s.get(OrchestrationRun, step.run_id)
        if run is None or run.status == "cancelled":
            step.status = "cancelled"
            step.finished_at = datetime.now(timezone.utc)
            self._s.flush()
            return
        step.status = "completed" if ok else "failed"
        step.result_json = result
        step.error = error
        step.finished_at = datetime.now(timezone.utc)
        self._s.flush()
        self._dispatch_ready(run)
        self._maybe_finish(run)
        self._s.flush()

    # ── internals ────────────────────────────────────────────────────────

    def _steps(self, run_id: str) -> list[OrchestrationStep]:
        return list(
            self._s.scalars(
                select(OrchestrationStep)
                .where(OrchestrationStep.run_id == run_id)
                .order_by(OrchestrationStep.seq)).all())

    def _dispatch_ready(self, run: OrchestrationRun) -> None:
        if run.status != "running":
            return
        if self._global_blocked():
            return  # global pause/kill — steps stay pending, no dispatch
        steps = self._steps(run.id)
        by_seq = {s.seq: s for s in steps}
        for st in steps:
            if st.status != "pending" or st.job_id:
                continue
            deps = st.depends_on or []
            dep_steps = [by_seq.get(d) for d in deps]
            # any dependency failed/skipped/cancelled -> skip this step
            if any(
                d is not None and d.status in ("failed", "skipped", "cancelled")
                for d in dep_steps
            ):
                st.status = "skipped"
                st.error = "dependency did not complete"
                st.finished_at = datetime.now(timezone.utc)
                self._s.flush()
                continue
            # dependencies must all be completed
            if not all(
                d is not None and d.status == "completed"
                for d in dep_steps
            ):
                continue
            # governed steps need an approved OrchestrationApproval
            if st.requires_approval and not self._has_approval(st.id):
                continue
            # budget gate: expected_cost must fit project budget
            cost = self._step_cost(st)
            if cost and not self._budget_ok(st.project_id, cost):
                st.status = "skipped"
                st.error = "budget_exhausted"
                st.finished_at = datetime.now(timezone.utc)
                self._s.flush()
                continue
            job = JobService(self._s, queue=self._queue).create_job(
                JobCreate(
                    job_type=STEP_JOB_TYPE,
                    payload={"step_id": st.id},
                    priority=st.priority,
                    idempotency_key=f"orch-step-{st.id}",
                ),
                project_id=st.project_id,
                actor=run.created_by,
            )
            st.job_id = job.id
            st.status = "running"
            st.started_at = datetime.now(timezone.utc)
            self._s.flush()

    # ── Stage 15.8: governance ───────────────────────────────────────────

    def _global_blocked(self) -> bool:
        ctl = self._s.get(OrchestrationControl, "global")
        return bool(ctl and (ctl.paused or ctl.execution_disabled))

    def _has_approval(self, step_id: str) -> bool:
        return self._s.scalar(
            select(OrchestrationApproval.id).where(
                OrchestrationApproval.step_id == step_id,
                OrchestrationApproval.status == "approved",
            ).limit(1)
        ) is not None

    def _step_cost(self, step: OrchestrationStep) -> Optional[float]:
        payload = step.payload_json or {}
        for k in ("expected_cost", "cost", "estimated_cost"):
            if payload.get(k) is not None:
                try:
                    return float(payload[k])
                except (TypeError, ValueError):
                    return None
        return None

    def _budget_ok(self, project_id: str, cost: float) -> bool:
        project = self._s.get(Project, project_id)
        daily = float((project.metadata_json or {}).get(
            "daily_budget_usd") or 0) if project else 0
        if daily <= 0:
            return True  # no configured budget -> no artificial block
        open_spend = float(self._s.scalar(
            select(func.coalesce(func.sum(BudgetReservation.amount), 0))
            .where(BudgetReservation.project_id == project_id,
                   BudgetReservation.status.in_(("reserved", "committed")))
        ) or 0)
        return open_spend + cost <= daily

    def set_global_control(self, *, paused=None, execution_disabled=None,
                           reason=None, actor: str):
        ctl = self._s.get(OrchestrationControl, "global")
        if ctl is None:
            ctl = OrchestrationControl(key="global")
            self._s.add(ctl)
        if paused is not None:
            ctl.paused = paused
        if execution_disabled is not None:
            ctl.execution_disabled = execution_disabled
        ctl.reason = reason
        ctl.updated_by = actor
        from datetime import datetime as _dt, timezone as _tz
        ctl.updated_at = _dt.now(_tz.utc)
        self._s.flush()
        self._audit(actor, "global", "control_updated",
                    {"paused": ctl.paused,
                     "execution_disabled": ctl.execution_disabled})
        return {"paused": ctl.paused,
                "execution_disabled": ctl.execution_disabled,
                "reason": ctl.reason}

    def get_global_control(self):
        ctl = self._s.get(OrchestrationControl, "global")
        return {
            "paused": bool(ctl and ctl.paused),
            "execution_disabled": bool(ctl and ctl.execution_disabled),
            "reason": ctl.reason if ctl else None,
        }

    def request_approval(self, step_id: str, owner: str,
                         evidence=None, expected_cost=None,
                         risks=None, scope=None) -> dict[str, Any]:
        step = self._s.get(OrchestrationStep, step_id)
        if step is None:
            raise PortfolioGovernanceError("not_found", "Step not found")
        run = self._get_run(step.run_id, owner)
        existing = self._s.scalar(
            select(OrchestrationApproval).where(
                OrchestrationApproval.step_id == step_id,
                OrchestrationApproval.status.in_(
                    ("pending", "approved"))
            ).limit(1)
        )
        if existing:
            return {"approval": self._approval_resp(existing),
                    "deduplicated": True}
        approval = OrchestrationApproval(
            step_id=step_id, run_id=run.id, project_id=step.project_id,
            action=step.action, objective=run.objective,
            evidence_json=evidence, expected_cost=expected_cost,
            risks_json=risks, scope_json=scope,
        )
        self._s.add(approval)
        self._s.flush()
        self._audit(owner, run.id, "approval_requested",
                    {"step_id": step_id, "action": step.action})
        return {"approval": self._approval_resp(approval),
                "deduplicated": False}

    def decide_approval(self, approval_id: str, owner: str, *,
                        approve: bool, actor: str,
                        reason: Optional[str] = None) -> dict[str, Any]:
        ap = self._s.get(OrchestrationApproval, approval_id)
        if ap is None:
            raise PortfolioGovernanceError("not_found", "Approval not found")
        run = self._get_run(ap.run_id, owner)
        if ap.status != "pending":
            raise PortfolioGovernanceError(
                "invalid_state", f"Approval already '{ap.status}'")
        # budget re-check at decision time
        if approve and ap.expected_cost is not None and not self._budget_ok(
            ap.project_id, float(ap.expected_cost)
        ):
            ap.status = "denied"
            ap.decision_reason = "budget_exhausted"
            ap.decided_by = actor
            from datetime import datetime, timezone
            ap.decided_at = datetime.now(timezone.utc)
            self._s.flush()
            self._audit(owner, run.id, "approval_denied_budget",
                        {"approval_id": ap.id})
            return {"approval": self._approval_resp(ap)}
        ap.status = "approved" if approve else "denied"
        ap.decision_reason = reason
        ap.decided_by = actor
        from datetime import datetime, timezone
        ap.decided_at = datetime.now(timezone.utc)
        self._s.flush()
        self._audit(owner, run.id,
                    "approval_approved" if approve else "approval_denied",
                    {"approval_id": ap.id, "reason": reason})
        # if denied -> skip the step so dependents unblock
        if not approve:
            step = self._s.get(OrchestrationStep, ap.step_id)
            if step and step.status == "pending":
                step.status = "skipped"
                step.error = f"approval_denied: {reason or ''}"
                step.finished_at = datetime.now(timezone.utc)
                self._s.flush()
                self._dispatch_ready(run)
                self._maybe_finish(run)
                self._s.flush()
        else:
            # approved -> try dispatching now
            self._dispatch_ready(run)
            self._maybe_finish(run)
            self._s.flush()
        return {"approval": self._approval_resp(ap)}

    def _approval_resp(self, ap: OrchestrationApproval) -> dict[str, Any]:
        return {
            "id": ap.id, "step_id": ap.step_id, "run_id": ap.run_id,
            "project_id": ap.project_id, "action": ap.action,
            "objective": ap.objective, "status": ap.status,
            "expected_cost": float(ap.expected_cost)
            if ap.expected_cost is not None else None,
            "risks": ap.risks_json, "scope": ap.scope_json,
            "evidence": ap.evidence_json,
            "decided_by": ap.decided_by,
            "decision_reason": ap.decision_reason,
            "created_at": ap.created_at.isoformat()
            if ap.created_at else None,
        }

    def _maybe_finish(self, run: OrchestrationRun) -> None:
        steps = self._steps(run.id)
        statuses = {s.status for s in steps}
        if statuses & {"pending", "running"}:
            return
        run.finished_at = datetime.now(timezone.utc)
        if statuses <= {"completed"}:
            run.status = "completed"
        elif (
            {"failed", "cancelled", "skipped"} & statuses
        ):
            run.status = (
                "partial" if "completed" in statuses else "failed"
            )
        else:
            run.status = "completed"
        self._s.flush()

    def _get_run(self, run_id: str, owner: str) -> OrchestrationRun:
        run = self._s.get(OrchestrationRun, run_id)
        if run is None or run.owner != owner:
            raise PortfolioGovernanceError("not_found", "Run not found")
        return run

    def _audit(self, owner, run_id, action, details):
        self._s.add(PortfolioAccessAudit(
            actor_owner=owner, actor_project_id=None,
            target_project_id=None, action=f"orchestration_{action}",
            resource=f"orchestration_run:{run_id}",
            details_json=details))
        self._s.flush()

    # ── reads ────────────────────────────────────────────────────────────

    def get_run(self, run_id: str, owner: str,
                with_steps: bool = True) -> dict[str, Any]:
        run = self._get_run(run_id, owner)
        return self._run_resp(run, with_steps=with_steps)

    def list_runs(self, owner: str) -> dict[str, Any]:
        rows = self._s.scalars(
            select(OrchestrationRun)
            .where(OrchestrationRun.owner == owner)
            .order_by(OrchestrationRun.created_at.desc())
            .limit(100)).all()
        return {"items": [self._run_resp(r, with_steps=False)
                          for r in rows], "total": len(rows)}

    def _run_resp(self, run: OrchestrationRun,
                  with_steps: bool = False) -> dict[str, Any]:
        resp = {
            "id": run.id, "objective": run.objective,
            "status": run.status, "owner": run.owner,
            "created_by": run.created_by,
            "started_at": run.started_at.isoformat()
            if run.started_at else None,
            "finished_at": run.finished_at.isoformat()
            if run.finished_at else None,
            "created_at": run.created_at.isoformat()
            if run.created_at else None,
        }
        if with_steps:
            steps = self._steps(run.id)
            resp["steps"] = [
                {
                    "id": s.id, "seq": s.seq,
                    "project_id": s.project_id, "action": s.action,
                    "depends_on": s.depends_on, "status": s.status,
                    "job_id": s.job_id, "error": s.error,
                    "expected_outcome": s.expected_outcome,
                    "result": s.result_json,
                } for s in steps
            ]
            resp["step_counts"] = {
                st: sum(1 for s in steps if s.status == st)
                for st in ("pending", "running", "completed",
                           "failed", "skipped", "cancelled")
            }
        return resp
