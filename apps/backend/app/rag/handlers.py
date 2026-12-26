"""Job handler for RAG indexing (Stage 24)."""
from __future__ import annotations

import logging
from typing import Any, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.rag import indexer
from app.workers.handlers import JobContext, register_handler

logger = logging.getLogger(__name__)


class RagIndexPayload(BaseModel):
    source_types: Optional[list[str]] = None
    trigger: str = Field(default="job", max_length=40)


async def rag_index_handler(payload: dict[str, Any],
                            ctx: JobContext) -> dict:
    data = RagIndexPayload.model_validate(payload)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    session = sf()
    try:
        run = indexer.run_index(
            session, ctx.project_id, get_settings(),
            source_types=data.source_types, trigger=data.trigger)
        return {"run_id": run.id, "status": run.status,
                "documents_written": run.documents_written,
                "chunks_written": run.chunks_written,
                "errors": run.errors}
    finally:
        session.close()


register_handler("rag.index", rag_index_handler,
                 payload_model=RagIndexPayload)
