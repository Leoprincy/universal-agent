"""Stage 14.3 job handler — executes authorized vulnerability-intel scans.

Reuses the Stage 12 worker + Stage 14.1 kill-switch/cancel conventions.
All policy enforcement happens inside ``vulnintel.execute_vuln_scan`` —
this handler only supplies the job context.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.security import vulnintel
from app.workers.handlers import JobContext, PermanentJobError, register_handler


class VulnScanPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def security_vuln_scan_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    data = VulnScanPayload.model_validate(payload)
    session = ctx.session
    run = session.get(vulnintel.SecurityVulnScanRun, data.run_id)
    if run is None or run.project_id != ctx.project_id:
        raise PermanentJobError("vulnerability scan run not found")
    if run.job_id is None:
        run.job_id = ctx.job_id
        session.flush()
    result = vulnintel.execute_vuln_scan(
        session, run.id, job_id=ctx.job_id)
    session.commit()
    return result


register_handler(
    "security.vuln.scan",
    security_vuln_scan_handler,
    payload_model=VulnScanPayload,
)
