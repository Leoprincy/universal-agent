"""Stage 14.2 job handler — executes authorized discovery runs.

Reuses the Stage 12 worker + Stage 14.1 kill-switch/cancel conventions.
All policy enforcement happens inside ``discovery.execute_discovery_run``
— this handler only supplies the job context.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.security import discovery
from app.workers.handlers import JobContext, PermanentJobError, register_handler


class DiscoveryRunPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)
    # user_list method carries its declarations here (bounded)
    assets: Optional[list[dict[str, Any]]] = Field(default=None, max_length=200)


async def security_discovery_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    data = DiscoveryRunPayload.model_validate(payload)
    session = ctx.session
    run = session.get(discovery.SecurityDiscoveryRun, data.run_id)
    if run is None or run.project_id != ctx.project_id:
        raise PermanentJobError("discovery run not found in project")
    if run.job_id is None:
        run.job_id = ctx.job_id
        session.flush()
    # Collectors are synchronous bounded httpx calls; cancellation is
    # observed between methods via the DB cancel flag inside
    # execute_discovery_run (same cooperative model as Stage 13 engines).
    result = discovery.execute_discovery_run(
        session, run.id, job_id=ctx.job_id, user_items=data.assets)
    session.commit()
    return result


register_handler(
    "security.discovery.run",
    security_discovery_handler,
    payload_model=DiscoveryRunPayload,
)
