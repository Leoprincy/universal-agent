"""Stage 23 Agent Workspace routes — chat, memory, files, conversations."""
from __future__ import annotations

import json
import logging
import uuid
from typing import Optional

from fastapi import (
    APIRouter, Depends, HTTPException, Query, UploadFile, File,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity, get_current_identity, get_db_session,
    get_project_service,
)
from app.services import workspace as ws
from app.services.project import ProjectService

logger = logging.getLogger(__name__)
router = APIRouter()


def _p(pid, ident, ps):
    p = ps.get_project(pid, owner=ident.owner)
    if p is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return p


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: Optional[str] = None


class RememberIn(BaseModel):
    note: str = Field(min_length=1, max_length=4000)


class ForgetIn(BaseModel):
    memory_id: Optional[str] = None
    match: Optional[str] = None


class MemoryEditIn(BaseModel):
    note: str = Field(min_length=1, max_length=4000)


def _conv_out(c):
    return {"id": c.id, "project_id": c.project_id, "title": c.title,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "updated_at": c.updated_at.isoformat() if c.updated_at else None}


def _msg_out(m):
    return {"id": m.id, "role": m.role, "content": m.content,
            "tool_calls": m.tool_calls, "results": m.results,
            "steps": m.steps,
            "created_at": m.created_at.isoformat() if m.created_at else None}


def _mem_out(m):
    return {"id": m.id, "note": m.note,
            "created_at": m.created_at.isoformat() if m.created_at else None}


@router.get("/workspace/conversations")
def list_conversations(
    project_id_or_slug: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    return {"conversations": [_conv_out(c) for c in
            ws.list_conversations(session, p.id)]}


@router.post("/workspace/conversations", status_code=201)
def new_conversation(
    project_id_or_slug: str, body: dict = {},
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    c = ws.create_conversation(session, p.id,
                               title=(body or {}).get("title"))
    return {"conversation": _conv_out(c)}


@router.get("/workspace/conversations/{conv_id}/messages")
def get_messages(
    project_id_or_slug: str, conv_id: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    conv = ws.get_conversation(session, p.id, conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"messages": [_msg_out(m) for m in
            ws.list_messages(session, conv.id)]}


@router.post("/workspace/chat")
def chat(
    project_id_or_slug: str, body: ChatIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    conv_id = body.conversation_id
    if conv_id:
        conv = ws.get_conversation(session, p.id, conv_id)
        if conv is None:
            raise HTTPException(status_code=404,
                                detail="Conversation not found")
    res = ws.chat(session, p.id, conv_id or "", body.message)
    return res


@router.post("/workspace/chat/stream")
def chat_stream(
    project_id_or_slug: str, body: ChatIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    """SSE stream: step events then the final payload."""
    p = _p(project_id_or_slug, ident, ps)

    def gen():
        def ev(name, data):
            return f"event: {name}\ndata: {json.dumps(data)}\n\n"
        try:
            res = ws.chat(session, p.id, body.conversation_id or "",
                          body.message)
            for st in res.get("steps", []):
                yield ev("step", st)
            yield ev("result", res)
            yield ev("done", {})
        except Exception as exc:
            logger.exception("workspace chat failed")
            yield ev("error", {"error": type(exc).__name__})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


# ── Memory ────────────────────────────────────────────────────────────────

@router.get("/workspace/memory")
def list_memory(
    project_id_or_slug: str,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    return {"memory": [_mem_out(m) for m in
            ws.list_memory(session, p.id)]}


@router.post("/workspace/memory", status_code=201)
def add_memory(
    project_id_or_slug: str, body: RememberIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    try:
        m = ws.remember(session, p.id, body.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"memory": _mem_out(m)}


@router.post("/workspace/memory/forget")
def forget_memory(
    project_id_or_slug: str, body: ForgetIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    n = ws.forget(session, p.id, memory_id=body.memory_id,
                  match=body.match)
    return {"forgotten": n}


@router.patch("/workspace/memory/{memory_id}")
def edit_memory(
    project_id_or_slug: str, memory_id: str, body: MemoryEditIn,
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    m = ws.update_memory(session, p.id, memory_id, body.note)
    if m is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"memory": _mem_out(m)}


# ── Files ─────────────────────────────────────────────────────────────────

@router.get("/workspace/files")
def files_list(
    project_id_or_slug: str, path: str = Query(""),
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    return ws.run_tool(session, p.id, "files_list", {"path": path})


@router.get("/workspace/files/read")
def files_read(
    project_id_or_slug: str, path: str = Query(...),
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    return ws.run_tool(session, p.id, "files_read", {"path": path})


@router.get("/workspace/files/search")
def files_search(
    project_id_or_slug: str, q: str = Query(...),
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    p = _p(project_id_or_slug, ident, ps)
    return ws.run_tool(session, p.id, "files_search", {"query": q})


@router.post("/workspace/files/upload")
async def files_upload(
    project_id_or_slug: str, file: UploadFile = File(...),
    session: Session = Depends(get_db_session),
    ident: AuthIdentity = Depends(get_current_identity),
    ps: ProjectService = Depends(get_project_service),
):
    """Upload into the project's uploads/ folder under the workspace."""
    import os
    from pathlib import Path
    p = _p(project_id_or_slug, ident, ps)
    root = ws._workspace_root()
    if root is None:
        raise HTTPException(status_code=400,
                            detail="workspace_not_configured")
    updir = (root / "uploads" / p.id).resolve()
    try:
        updir.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid_path")
    updir.mkdir(parents=True, exist_ok=True)
    name = Path(file.filename or "upload.bin").name
    if name.startswith(".") or name in ws.BLOCKED_NAMES:
        raise HTTPException(status_code=400, detail="blocked_filename")
    dest = updir / f"{uuid.uuid4().hex[:8]}_{name}"
    size = 0
    s = __import__("app.core.config", fromlist=["get_settings"]).get_settings()
    with open(dest, "wb") as fh:
        while True:
            chunk = await file.read(1 << 16)
            if not chunk:
                break
            size += len(chunk)
            if size > s.workspace_max_file_bytes:
                fh.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="file_too_large")
            fh.write(chunk)
    rel = str(dest.relative_to(root)).replace("\\", "/")
    return {"path": rel, "size": size}
