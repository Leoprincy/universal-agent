"""Stage 14.5 job handler — executes threat-intelligence syncs.

All enforcement lives inside ``threatintel.execute_threat_sync`` —
this handler only supplies the job context.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.security import threatintel
from app.workers.handlers import (
    JobContext,
    PermanentJobError,
    register_handler,
)


class ThreatSyncPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def security_threat_sync_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    data = ThreatSyncPayload.model_validate(payload)
    session = ctx.session
    run = session.get(threatintel.SecurityThreatSyncRun, data.run_id)
    if run is None or run.project_id != ctx.project_id:
        raise PermanentJobError("threat sync run not found")
    if run.job_id is None:
        run.job_id = ctx.job_id
        session.flush()
    result = threatintel.execute_threat_sync(
        session, run.id, job_id=ctx.job_id)
    session.commit()
    return result


register_handler(
    "security.threat.sync",
    security_threat_sync_handler,
    payload_model=ThreatSyncPayload,
)
