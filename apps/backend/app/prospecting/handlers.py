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


class MapsScrapePayload(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=50)
    email: bool = False
    depth: int = Field(default=1, ge=1, le=10)
    target_profile_id: Optional[str] = Field(default=None, max_length=36)


async def maps_scrape_handler(payload: dict[str, Any],
                              ctx: JobContext) -> dict:
    """Google Maps scrape → prospect import (external CLI tool)."""
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        from app.workers.handlers import PermanentJobError
        raise PermanentJobError(f"growth_disabled:{dis}")
    data = MapsScrapePayload.model_validate(payload)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    result = await _run_maps_scrape(sf, data, ctx.project_id)
    return {"job": "maps_scrape", "result": result}


async def _run_maps_scrape(sf, data: "MapsScrapePayload",
                           project_id: str) -> dict:
    import asyncio
    from app.services import maps_scraper
    return await asyncio.to_thread(
        maps_scraper.scrape_and_import,
        sf, get_settings(),
        project_id=project_id,
        queries=data.queries,
        target_profile_id=data.target_profile_id,
        email=data.email,
        depth=data.depth)


register_handler(
    "prospecting.maps_scrape",
    maps_scrape_handler,
    payload_model=MapsScrapePayload,
)
