"""Stage 14.6 job handler — executes risk-prioritization syncs.

All enforcement lives inside ``riskintel.execute_risk_sync`` — this
handler only supplies the job context.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.security import riskintel
from app.workers.handlers import (
    JobContext,
    PermanentJobError,
    register_handler,
)


class RiskSyncPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def security_risk_sync_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    data = RiskSyncPayload.model_validate(payload)
    session = ctx.session
    run = session.get(riskintel.SecurityRiskSyncRun, data.run_id)
    if run is None or run.project_id != ctx.project_id:
        raise PermanentJobError("risk sync run not found")
    if run.job_id is None:
        run.job_id = ctx.job_id
        session.flush()
    result = riskintel.execute_risk_sync(
        session, run.id, job_id=ctx.job_id)
    session.commit()
    return result


register_handler(
    "security.risk.sync",
    security_risk_sync_handler,
    payload_model=RiskSyncPayload,
)
