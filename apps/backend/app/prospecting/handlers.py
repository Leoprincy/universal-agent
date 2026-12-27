"""Job handler registration for prospect discovery runs (Stage 8)."""

from __future__ import annotations

import logging
from typing import Any, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.prospecting.engine import run_discovery
from app.workers.handlers import JobContext, register_handler

logger = logging.getLogger(__name__)


class ProspectingRunPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def prospecting_run_handler(payload: dict[str, Any],
                                  ctx: JobContext) -> dict:
    data = ProspectingRunPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        from app.workers.handlers import PermanentJobError
        raise PermanentJobError(f"growth_disabled:{dis}")
    aid = payload.get("audit_id")
    if aid:
        from app.intelligence.loop import arm_measurement
        arm_measurement(ctx.session, aid)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    result = await run_discovery(sf, get_settings(), data.run_id)
    return {"run_id": data.run_id, "result": result}


register_handler(
    "prospecting.run",
    prospecting_run_handler,
    payload_model=ProspectingRunPayload,
)
