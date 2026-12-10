"""Stage 14.7 job handler — executes security monitoring runs.

Two payload shapes:
- ``{"run_id": ...}`` — a manually requested ``SecurityMonitorRun``.
- scheduled payload materialized by ``job_schedules``
  (``schedule_name`` + monitor config) — creates the run then executes.

All enforcement lives inside ``monitorintel``.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.security import monitorintel
from app.workers.handlers import (
    JobContext,
    PermanentJobError,
    register_handler,
)


class MonitorRunPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    run_id: Optional[str] = Field(default=None, max_length=36)
    schedule_name: Optional[str] = Field(default=None, max_length=100)


async def security_monitor_run_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    data = MonitorRunPayload.model_validate(payload)
    session = ctx.session

    if data.run_id:
        run = session.get(monitorintel.SecurityMonitorRun, data.run_id)
        if run is None or run.project_id != ctx.project_id:
            raise PermanentJobError("monitor run not found")
        if run.job_id is None:
            run.job_id = ctx.job_id
            session.flush()
        result = monitorintel.execute_monitor_run(
            session, run.id, job_id=ctx.job_id)
        session.commit()
        return result

    merged = dict(payload)
    merged.pop("run_id", None)
    result = monitorintel.execute_scheduled(
        session, ctx.project_id, merged, job_id=ctx.job_id)
    session.commit()
    return result


register_handler(
    "security.monitor.run",
    security_monitor_run_handler,
    payload_model=MonitorRunPayload,
)
