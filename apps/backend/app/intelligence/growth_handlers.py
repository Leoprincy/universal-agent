"""Stage 11 growth intelligence job handlers."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from app.intelligence import growth
from app.workers.handlers import JobContext, register_handler


class OptimizePayload(BaseModel):
    project_id: str


async def growth_optimize_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict[str, Any]:
    data = OptimizePayload.model_validate(payload)
    if data.project_id != ctx.project_id:
        raise ValueError("project mismatch")
    return growth.optimization_cycle(ctx.session, ctx.project_id)


register_handler(
    "growth.optimize",
    growth_optimize_handler,
    payload_model=OptimizePayload,
)


class LoopCyclePayload(BaseModel):
    project_id: str
    loop_id: str
    source: str = "scheduled"


async def loop_cycle_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict[str, Any]:
    from app.intelligence import loop as lp_svc
    data = LoopCyclePayload.model_validate(payload)
    if data.project_id != ctx.project_id:
        raise ValueError("project mismatch")
    disabled = lp_svc.growth_disabled(ctx.session, ctx.project_id)
    if disabled:
        from app.workers.handlers import PermanentJobError
        raise PermanentJobError(f"growth_disabled:{disabled}")
    c = lp_svc.run_cycle(ctx.session, ctx.project_id, data.loop_id,
                         source=data.source)
    return {"cycle_id": c.id, "cycle_number": c.cycle_number,
            "status": c.status, "decision": c.decision}


register_handler(
    "loop.cycle",
    loop_cycle_handler,
    payload_model=LoopCyclePayload,
)
