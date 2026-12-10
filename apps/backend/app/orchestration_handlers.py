"""Stage 15.7 job handler — executes orchestration steps.

Payload: {"step_id": ...}. Runs the step's action inside its own
project context via established services, then reports completion back
to OrchestrationService which dispatches dependent steps.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.database.models import OrchestrationStep
from app.services.orchestration import OrchestrationService
from app.workers.handlers import (
    JobContext,
    PermanentJobError,
    register_handler,
)


class OrchestrationStepPayload(BaseModel):
    step_id: str = Field(max_length=36)


async def orchestration_step_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    step_id = OrchestrationStepPayload.model_validate(payload).step_id
    session = ctx.session
    step = session.get(OrchestrationStep, step_id)
    if step is None:
        raise PermanentJobError(f"Orchestration step '{step_id}' not found")
    if step.project_id != ctx.project_id:
        raise PermanentJobError(
            "Step project does not match job project")
    if step.status not in ("running", "pending"):
        # already terminal (e.g. cancelled) — idempotent no-op
        return {"step_id": step_id, "status": step.status}

    svc = OrchestrationService(session)
    try:
        result = _execute_action(step, session)
        svc.complete_step(step_id, ok=True, result=result)
        return {"step_id": step_id, "status": "completed",
                "result": result}
    except Exception as exc:  # step failure must not corrupt others
        session.rollback()
        svc.complete_step(step_id, ok=False, error=str(exc)[:500])
        # do NOT re-raise — a failed step is a completed job outcome;
        # dependents are skipped by the orchestrator.
        return {"step_id": step_id, "status": "failed",
                "error": str(exc)[:200]}


def _execute_action(step: OrchestrationStep, session) -> dict:
    if step.action == "noop.verify":
        return {"verified": True, "action": "noop.verify"}
    if step.action == "knowledge.extract":
        from app.database.models import Project
        from app.services.knowledge import KnowledgeService

        project = session.get(Project, step.project_id)
        stats = KnowledgeService(session).extract_project(project)
        return {"action": "knowledge.extract", "stats": stats}
    if step.action == "portfolio.assess":
        from app.services.portfolio_intel import PortfolioIntelService

        # per-project snapshot only — never cross-project data
        svc = PortfolioIntelService(session)
        from app.database.models import Project

        project = session.get(Project, step.project_id)
        row = svc._project_stats(project)
        return {"action": "portfolio.assess",
                "attention_score": sum(
                    {"high": 3, "medium": 2, "low": 1}[f["severity"]]
                    for f in svc._attention_flags(row))}
    raise PermanentJobError(f"Unknown orchestration action '{step.action}'")


register_handler(
    "orchestration.step", orchestration_step_handler,
    payload_model=OrchestrationStepPayload,
)
