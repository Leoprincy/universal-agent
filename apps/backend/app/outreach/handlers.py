"""Stage 22 conversational outreach job handlers — worker integration."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel

from app.services import conversations as convo
from app.workers.handlers import JobContext, register_handler


class OutreachPollPayload(BaseModel):
    project_id: str


class OutreachSendReplyPayload(BaseModel):
    project_id: str
    message_id: str


async def outreach_poll_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict[str, Any]:
    """Poll one project's IMAP inbox: fetch → match → classify → act.

    Single-run per job; the service-level advisory lock plus job
    idempotency prevent concurrent polls for the same project.
    """
    data = OutreachPollPayload.model_validate(payload)
    if data.project_id != ctx.project_id:
        raise ValueError("project mismatch")
    return convo.poll_project_inbox(ctx.session, ctx.project_id)


async def outreach_send_reply_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict[str, Any]:
    """Send one approved reply draft through the channel adapter."""
    data = OutreachSendReplyPayload.model_validate(payload)
    if data.project_id != ctx.project_id:
        raise ValueError("project mismatch")
    return convo.send_reply(ctx.session, ctx.project_id,
                            data.message_id, actor="worker")


register_handler(
    "outreach.poll_inbox",
    outreach_poll_handler,
    payload_model=OutreachPollPayload,
)
register_handler(
    "outreach.send_reply",
    outreach_send_reply_handler,
    payload_model=OutreachSendReplyPayload,
)
