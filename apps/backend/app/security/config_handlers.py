"""Stage 14.4 job handler — executes authorized configuration &
exposure assessments.

All policy enforcement lives inside
``configassess.execute_config_assessment`` — this handler only
supplies the job context.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.security import configassess
from app.workers.handlers import (
    JobContext,
    PermanentJobError,
    register_handler,
)


class ConfigAssessPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def security_config_assess_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    data = ConfigAssessPayload.model_validate(payload)
    session = ctx.session
    run = session.get(configassess.SecurityConfigAssessmentRun,
                      data.run_id)
    if run is None or run.project_id != ctx.project_id:
        raise PermanentJobError("config assessment run not found")
    if run.job_id is None:
        run.job_id = ctx.job_id
        session.flush()
    result = configassess.execute_config_assessment(
        session, run.id, job_id=ctx.job_id)
    session.commit()
    return result


register_handler(
    "security.config.assess",
    security_config_assess_handler,
    payload_model=ConfigAssessPayload,
)
