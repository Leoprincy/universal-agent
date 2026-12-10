"""Stage 14.8 job handler — executes defensive workflows.

All enforcement lives inside ``workflow.execute_workflow`` — this
handler only supplies the job context and payload validation.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.security import workflow as wfmod
from app.workers.handlers import (
    JobContext,
    PermanentJobError,
    register_handler,
)


class WorkflowPayload(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=36)
    model_config = {"extra": "allow"}


async def security_workflow_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    data = WorkflowPayload.model_validate(payload)
    session = ctx.session
    wf = session.get(wfmod.SecurityWorkflow, data.workflow_id)
    if wf is None or wf.project_id != ctx.project_id:
        raise PermanentJobError("security workflow not found")
    if wf.job_id is None:
        wf.job_id = ctx.job_id
        session.flush()
    result = wfmod.execute_workflow(
        session, wf.id, job_id=ctx.job_id)
    session.commit()
    return result


register_handler(
    "security.workflow.run",
    security_workflow_handler,
    payload_model=WorkflowPayload,
)


class SuggestPayload(BaseModel):
    model_config = {"extra": "allow"}


SUGGEST_JOB_TYPE = "security.workflow.suggest"


async def security_workflow_suggest_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Autonomous trigger: evaluate the assisted suggestion and, when
    the project policy is ``pre_authorized``, materialize it as an
    unattended workflow + queue its run job. Safe to schedule through
    the generic job-schedule API — every gate is re-checked here."""
    from app.jobs.queue import UnavailableJobQueue
    from app.schemas.job import JobCreate
    from app.services.job import JobService

    w = wfmod.run_suggested_autonomous(
        ctx.session, ctx.project_id, actor="autonomy")
    if w is None:
        ctx.session.commit()
        return {"ran": False,
                "reason": "autonomy not permitted or nothing suggested"}
    svc = JobService(ctx.session, UnavailableJobQueue())
    job = svc.create_job(
        JobCreate(job_type=wfmod.WORKFLOW_JOB_TYPE,
                  payload={"workflow_id": w.id}, max_attempts=2),
        project_id=ctx.project_id, actor="autonomy")
    w.job_id = job.id
    await svc.enqueue_job(job.id, ctx.project_id, "autonomy")
    ctx.session.commit()
    return {"ran": True, "workflow_id": w.id, "job_id": job.id}


register_handler(
    SUGGEST_JOB_TYPE,
    security_workflow_suggest_handler,
    payload_model=SuggestPayload,
)
