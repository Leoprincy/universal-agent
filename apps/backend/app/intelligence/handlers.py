"""Job handler registration for intelligence runs (Stage 6)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.intelligence.orchestrator import (
    RunDeadlineExceeded,
    run_intelligence,
)
from app.workers.handlers import JobContext, PermanentJobError, register_handler

logger = logging.getLogger(__name__)


class IntelligenceRunPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)
    source_urls: list[str] = Field(default_factory=list, max_length=3)


async def intelligence_run_handler(payload: dict[str, Any], ctx: JobContext) -> dict:
    data = IntelligenceRunPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        from app.workers.handlers import PermanentJobError
        raise PermanentJobError(f"growth_disabled:{dis}")
    aid = payload.get("audit_id")
    if aid:
        from app.intelligence.loop import arm_measurement
        arm_measurement(ctx.session, aid)
    # The orchestrator manages many short-lived sessions; bind a factory to
    # the same database engine the worker's claim session uses.
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_intelligence(
            sf, get_settings(), data.run_id, data.source_urls
        )
    except RunDeadlineExceeded as exc:
        # Deadline expiry is terminal for this run — fail the job without
        # retry so a later attempt cannot revive or overwrite it.
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "intelligence.run",
    intelligence_run_handler,
    payload_model=IntelligenceRunPayload,
)


class OpportunityDiscoveryPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def opportunity_discovery_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.1: market & opportunity discovery run."""
    data = OpportunityDiscoveryPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.opp_discovery import (
        DiscoveryRunNotFound, run_opportunity_discovery)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_opportunity_discovery(
            sf, get_settings(), data.run_id)
    except DiscoveryRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "opportunity_discovery.run",
    opportunity_discovery_handler,
    payload_model=OpportunityDiscoveryPayload,
)
