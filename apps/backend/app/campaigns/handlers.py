"""Stage 10 campaign job handlers — worker integration."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.services import campaigns as campaign_svc
from app.workers.handlers import JobContext, register_handler


class CampaignExecutePayload(BaseModel):
    campaign_id: str
    project_id: str


async def campaign_execute_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict[str, Any]:
    """Execute a campaign's pending recipients.

    Revalidates campaign status, approval, suppression and kill switch
    inside execute_campaign on every send.
    """
    data = CampaignExecutePayload.model_validate(payload)
    if data.project_id != ctx.project_id:
        raise ValueError("project mismatch")
    result = campaign_svc.execute_campaign(
        ctx.session, ctx.project_id, data.campaign_id, actor="worker")
    return result


register_handler(
    "campaign.execute",
    campaign_execute_handler,
    payload_model=CampaignExecutePayload,
)
