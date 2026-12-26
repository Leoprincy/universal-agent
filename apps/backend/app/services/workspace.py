"""Stage 23 Agent Workspace — chat front-end over existing UGA services.

Design rules (per spec):
- Read tools query project-scoped data directly; write tools NEVER execute
  — they return ``requires_approval`` payloads that the UI routes through
  the existing approval APIs.
- Routing is deterministic (slash commands + keyword rules). The model is
  used ONLY to phrase the final answer from tool results, never to pick
  tools. Every number/name in an answer must trace to a tool result.
- File access is sandboxed to UGA_WORKSPACE_DIR (read) + outputs/ (write).
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import (
    Campaign, CampaignApproval, Job, LearningRecord,
    Prospect, ProspectDiscoveryRun, Project, ResearchRecord,
    WorkspaceConversation, WorkspaceMemory, WorkspaceMessage,
)

logger = logging.getLogger(__name__)

MAX_TOOL_CALLS_PER_TURN = 6
MAX_MESSAGE_CHARS = 8000
HIDDEN_PREFIXES = (".",)
BLOCKED_NAMES = {".env", ".env.local", "id_rsa", "id_ed25519",
                 "credentials", "secrets", "config.json"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ── Conversations & memory ────────────────────────────────────────────────

def create_conversation(session: Session, project_id: str,
                        title: Optional[str] = None
                        ) -> WorkspaceConversation:
    conv = WorkspaceConversation(
        id=str(uuid.uuid4()), project_id=project_id,
        title=(title or "New chat")[:300])
    session.add(conv)
    session.commit()
    session.refresh(conv)
    return conv


def get_conversation(session: Session, project_id: str,
                     conv_id: str) -> Optional[WorkspaceConversation]:
    return session.scalar(select(WorkspaceConversation).where(
        WorkspaceConversation.id == conv_id,
        WorkspaceConversation.project_id == project_id))


def list_conversations(session: Session, project_id: str,
                       limit: int = 50
                       ) -> list[WorkspaceConversation]:
    return list(session.scalars(select(WorkspaceConversation).where(
        WorkspaceConversation.project_id == project_id)
        .order_by(WorkspaceConversation.updated_at.desc())
        .limit(limit)).all())


def add_message(session: Session, conv: WorkspaceConversation,
                role: str, content: str,
                tool_calls: Optional[list] = None,
                results: Optional[list] = None,
                steps: Optional[list] = None) -> WorkspaceMessage:
    msg = WorkspaceMessage(
        id=str(uuid.uuid4()), project_id=conv.project_id,
        conversation_id=conv.id, role=role, content=content[:MAX_MESSAGE_CHARS],
        tool_calls=tool_calls, results=results, steps=steps)
    session.add(msg)
    conv.updated_at = _utcnow()
    if role == "user" and (conv.title == "New chat"):
        conv.title = content[:80]
    session.commit()
    session.refresh(msg)
    return msg


def list_messages(session: Session, conv_id: str,
                  limit: int = 100) -> list[WorkspaceMessage]:
    return list(session.scalars(select(WorkspaceMessage).where(
        WorkspaceMessage.conversation_id == conv_id)
        .order_by(WorkspaceMessage.created_at)
        .limit(limit)).all())


def remember(session: Session, project_id: str, note: str
             ) -> WorkspaceMemory:
    note = note.strip()[:4000]
    if not note:
        raise ValueError("empty note")
    m = WorkspaceMemory(id=str(uuid.uuid4()), project_id=project_id,
                        note=note)
    session.add(m)
    session.commit()
    session.refresh(m)
    return m


def forget(session: Session, project_id: str,
           memory_id: Optional[str] = None,
           match: Optional[str] = None) -> int:
    q = select(WorkspaceMemory).where(
        WorkspaceMemory.project_id == project_id)
    rows = list(session.scalars(q).all())
    doomed = []
    for r in rows:
        if memory_id and r.id == memory_id:
            doomed.append(r)
        elif match and match.lower() in r.note.lower():
            doomed.append(r)
    for r in doomed:
        session.delete(r)
    session.commit()
    return len(doomed)


def list_memory(session: Session, project_id: str
                ) -> list[WorkspaceMemory]:
    return list(session.scalars(select(WorkspaceMemory).where(
        WorkspaceMemory.project_id == project_id)
        .order_by(WorkspaceMemory.created_at)).all())


def update_memory(session: Session, project_id: str, memory_id: str,
                  note: str) -> Optional[WorkspaceMemory]:
    m = session.scalar(select(WorkspaceMemory).where(
        WorkspaceMemory.id == memory_id,
        WorkspaceMemory.project_id == project_id))
    if not m:
        return None
    m.note = note.strip()[:4000]
    m.updated_at = _utcnow()
    session.commit()
    session.refresh(m)
    return m


# ── Read tools ────────────────────────────────────────────────────────────
# Each returns (result_dict, row_count). Handlers take (session, project_id,
# args). All queries are project-scoped — cross-project access impossible.

def _t_prospects(session, pid, a):
    q = select(Prospect).where(Prospect.project_id == pid)
    min_score = a.get("min_score")
    if min_score is not None:
        q = q.where(Prospect.qualification_score >= float(min_score))
    if a.get("q"):
        like = f"%{a['q']}%"
        q = q.where(Prospect.name.ilike(like)
                    | Prospect.industry.ilike(like))
    limit = min(int(a.get("limit", 20)), 100)
    rows = session.scalars(q.order_by(
        Prospect.qualification_score.desc().nulls_last())
        .limit(limit)).all()
    return {"prospects": [{
        "id": r.id, "name": r.name, "type": r.prospect_type,
        "industry": r.industry, "geography": r.geography,
        "score": float(r.qualification_score)
        if r.qualification_score is not None else None,
        "status": r.qualification_status,
        "website": r.website} for r in rows],
        "count": len(rows)}, len(rows)


def _t_prospect_runs(session, pid, a):
    rows = session.scalars(select(ProspectDiscoveryRun).where(
        ProspectDiscoveryRun.project_id == pid)
        .order_by(ProspectDiscoveryRun.created_at.desc())
        .limit(min(int(a.get("limit", 10)), 50))).all()
    return {"runs": [{
        "id": r.id, "status": getattr(r, "status", None),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "results": getattr(r, "results_count", None)} for r in rows],
        "count": len(rows)}, len(rows)


def _t_research(session, pid, a):
    rows = session.scalars(select(ResearchRecord).where(
        ResearchRecord.project_id == pid)
        .order_by(ResearchRecord.collected_at.desc())
        .limit(min(int(a.get("limit", 20)), 100))).all()
    return {"records": [{
        "id": r.id, "title": r.title, "source_type": r.source_type,
        "source_url": r.source_url, "source_name": r.source_name,
        "summary": (r.observation_summary or "")[:500],
        "collected_at": r.collected_at.isoformat()
        if r.collected_at else None} for r in rows],
        "count": len(rows)}, len(rows)


def _t_pipeline(session, pid, a):
    from app.database.models import CrmContact, CrmOrganization
    orgs = session.scalars(select(CrmOrganization).where(
        CrmOrganization.project_id == pid).limit(50)).all()
    contacts = session.scalars(select(CrmContact).where(
        CrmContact.project_id == pid).limit(50)).all()
    return {"organizations": [{
        "id": o.id, "name": getattr(o, "name", ""),
        "domain": getattr(o, "domain", None)} for o in orgs],
        "contacts": [{
            "id": c.id, "name": getattr(c, "name", ""),
            "email": getattr(c, "email", None),
            "stage": getattr(c, "stage", None)} for c in contacts],
        "counts": {"organizations": len(orgs), "contacts": len(contacts)}}, \
        len(orgs) + len(contacts)


def _t_campaigns(session, pid, a):
    rows = session.scalars(select(Campaign).where(
        Campaign.project_id == pid)
        .order_by(Campaign.created_at.desc()).limit(30)).all()
    return {"campaigns": [{
        "id": c.id, "name": c.name, "channel": c.channel,
        "status": c.status, "campaign_type": c.campaign_type}
        for c in rows], "count": len(rows)}, len(rows)


def _t_jobs(session, pid, a):
    q = select(Job).where(Job.project_id == pid)
    if a.get("status"):
        q = q.where(Job.status == a["status"])
    rows = session.scalars(q.order_by(Job.created_at.desc())
                            .limit(min(int(a.get("limit", 20)), 100))
                            ).all()
    return {"jobs": [{
        "id": j.id, "type": j.job_type, "status": j.status,
        "attempts": j.attempt_count, "error": j.last_error,
        "created_at": j.created_at.isoformat() if j.created_at else None}
        for j in rows], "count": len(rows)}, len(rows)


def _t_approvals(session, pid, a):
    rows = session.scalars(select(CampaignApproval).where(
        CampaignApproval.project_id == pid)
        .order_by(CampaignApproval.created_at.desc())
        .limit(50)).all()
    return {"approvals": [{
        "id": x.id, "campaign_id": x.campaign_id, "action": x.action,
        "status": getattr(x, "status", None),
        "expires_at": x.expires_at.isoformat() if x.expires_at else None}
        for x in rows], "count": len(rows)}, len(rows)


def _t_loops(session, pid, a):
    from app.database.models import GrowthLoop
    rows = session.scalars(select(GrowthLoop).where(
        GrowthLoop.project_id == pid)
        .order_by(GrowthLoop.created_at.desc()).limit(20)).all()
    return {"loops": [{
        "id": g.id, "name": getattr(g, "name", ""),
        "status": getattr(g, "status", None)} for g in rows],
        "count": len(rows)}, len(rows)


def _t_learnings(session, pid, a):
    rows = session.scalars(select(LearningRecord).where(
        LearningRecord.project_id == pid)
        .order_by(LearningRecord.created_at.desc())
        .limit(min(int(a.get("limit", 20)), 100))).all()
    return {"learnings": [{
        "id": l.id, "title": l.title, "insight": (l.insight or "")[:400],
        "category": l.category, "status": l.status} for l in rows],
        "count": len(rows)}, len(rows)


def _t_ops(session, pid, a):
    from sqlalchemy import text
    try:
        jobs_by_status = dict(session.execute(text(
            "SELECT status, count(*) FROM jobs WHERE project_id=:p "
            "GROUP BY status"), {"p": pid}).all())
    except Exception:
        jobs_by_status = {}
    return {"jobs_by_status": jobs_by_status}, 0


def _t_stats(session, pid, a):
    prospects = session.scalar(select(func.count()).select_from(
        Prospect).where(Prospect.project_id == pid)) or 0
    research = session.scalar(select(func.count()).select_from(
        ResearchRecord).where(ResearchRecord.project_id == pid)) or 0
    campaigns = session.scalar(select(func.count()).select_from(
        Campaign).where(Campaign.project_id == pid)) or 0
    return {"counts": {"prospects": prospects, "research_records":
                       research, "campaigns": campaigns}}, 0


# ── File tools (sandboxed) ────────────────────────────────────────────────

def _workspace_root() -> Optional[Path]:
    s = get_settings()
    if not s.workspace_dir:
        return None
    return Path(s.workspace_dir).resolve()


def _resolve_safe(root: Path, rel: str) -> Optional[Path]:
    """Resolve rel under root; reject escapes, hidden/secret files."""
    rel = (rel or "").replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        return None
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    name = candidate.name
    if name in BLOCKED_NAMES or name.startswith("."):
        return None
    return candidate


def _allowed_ext(path: Path, settings) -> bool:
    return path.suffix.lower() in {
        e.strip().lower() for e in
        settings.workspace_allowed_extensions.split(",") if e.strip()}


def _t_files_list(session, pid, a):
    root = _workspace_root()
    if root is None or not root.exists():
        return {"error": "workspace_not_configured",
                "hint": "set UGA_WORKSPACE_DIR"}, 0
    sub = a.get("path") or ""
    base = _resolve_safe(root, sub) if sub else root
    if base is None or not base.is_dir():
        return {"error": "invalid_path"}, 0
    s = get_settings()
    items = []
    try:
        for p in sorted(base.iterdir()):
            if p.name.startswith(".") or p.name in BLOCKED_NAMES:
                continue
            if p.is_file() and not _allowed_ext(p, s):
                continue
            items.append({"name": p.name, "type": "dir" if p.is_dir()
                          else "file", "size": p.stat().st_size
                          if p.is_file() else None})
            if len(items) >= 200:
                break
    except OSError as exc:
        return {"error": f"read_error:{exc}"}, 0
    return {"path": sub or "/", "items": items, "count": len(items)}, \
        len(items)


def _t_files_read(session, pid, a):
    root = _workspace_root()
    path = a.get("path") or ""
    if root is None or not path:
        return {"error": "workspace_not_configured_or_no_path"}, 0
    p = _resolve_safe(root, path)
    if p is None or not p.is_file():
        return {"error": "not_found_or_blocked"}, 0
    s = get_settings()
    if not _allowed_ext(p, s):
        return {"error": "extension_not_allowed"}, 0
    if p.stat().st_size > s.workspace_max_file_bytes:
        return {"error": "file_too_large"}, 0
    ext = p.suffix.lower()
    try:
        if ext in (".csv", ".json", ".txt", ".md", ".py", ".ts", ".tsx",
                   ".js", ".jsx", ".yaml", ".yml", ".html", ".css",
                   ".sql", ".log"):
            text = p.read_text(encoding="utf-8", errors="replace")
            return {"path": path, "type": ext.lstrip("."),
                    "content": text[:s.workspace_max_read_chars],
                    "truncated": len(text) > s.workspace_max_read_chars}, 1
        if ext == ".pdf":
            return {"path": path, "type": "pdf",
                    "note": "pdf preview not extracted — use file path"}, 1
        if ext == ".docx":
            try:
                import zipfile
                with zipfile.ZipFile(p) as z:
                    xml = z.read("word/document.xml").decode(
                        "utf-8", "replace")
                text = re.sub(r"<[^>]+>", " ", xml)
                return {"path": path, "type": "docx",
                        "content": text[:s.workspace_max_read_chars]}, 1
            except Exception:
                return {"path": path, "type": "docx",
                        "error": "docx_parse_failed"}, 0
    except OSError as exc:
        return {"error": f"read_error:{exc}"}, 0
    return {"error": "unsupported_type"}, 0


def _t_files_search(session, pid, a):
    root = _workspace_root()
    q = (a.get("query") or "").lower()
    if root is None or not q:
        return {"error": "workspace_not_configured_or_no_query"}, 0
    s = get_settings()
    hits = []
    try:
        for p in root.rglob("*"):
            if len(hits) >= 20:
                break
            if not p.is_file() or p.name.startswith(".") \
                    or p.name in BLOCKED_NAMES:
                continue
            rel = str(p.relative_to(root)).replace("\\", "/")
            if ".." in rel.split("/") or not _allowed_ext(p, s):
                continue
            if q in p.name.lower() or q in rel.lower():
                hits.append({"path": rel, "size": p.stat().st_size})
    except OSError:
        pass
    return {"query": a.get("query"), "matches": hits,
            "count": len(hits)}, len(hits)


# ── Write tools — NEVER execute; return approval payloads ─────────────────

def _w_start_research(session, pid, a):
    return {"requires_approval": True,
            "action": "start_research",
            "hint": "POST /projects/{id}/research/runs or use the "
                    "Research console",
            "params": {"query": a.get("query")}}, 0


def _w_start_prospecting(session, pid, a):
    return {"requires_approval": True,
            "action": "start_prospect_discovery",
            "hint": "Prospecting console → run discovery",
            "params": a}, 0


def _w_create_campaign(session, pid, a):
    return {"requires_approval": True,
            "action": "create_campaign",
            "hint": "Campaigns console → new campaign",
            "params": a}, 0


def _w_send_campaign(session, pid, a):
    return {"requires_approval": True,
            "action": "send_campaign",
            "hint": "Requires campaign approval via existing flow",
            "params": a}, 0


# ── Tool registry ─────────────────────────────────────────────────────────

READ_TOOLS: dict[str, dict[str, Any]] = {
    "list_prospects": {"fn": _t_prospects, "risk": "read",
        "desc": "List/search prospects (min_score, q, limit)"},
    "list_prospect_runs": {"fn": _t_prospect_runs, "risk": "read",
        "desc": "Recent prospect discovery runs"},
    "list_research": {"fn": _t_research, "risk": "read",
        "desc": "Recent research records/evidence"},
    "pipeline": {"fn": _t_pipeline, "risk": "read",
        "desc": "CRM organizations and contacts"},
    "list_campaigns": {"fn": _t_campaigns, "risk": "read",
        "desc": "Campaigns and their status"},
    "list_jobs": {"fn": _t_jobs, "risk": "read",
        "desc": "Background jobs (status filter)"},
    "list_approvals": {"fn": _t_approvals, "risk": "read",
        "desc": "Pending/decided campaign approvals"},
    "list_loops": {"fn": _t_loops, "risk": "read",
        "desc": "Growth loop status"},
    "list_learnings": {"fn": _t_learnings, "risk": "read",
        "desc": "Learning records"},
    "ops_status": {"fn": _t_ops, "risk": "read",
        "desc": "Job counts by status / ops health"},
    "project_stats": {"fn": _t_stats, "risk": "read",
        "desc": "Project totals (prospects, research, campaigns)"},
    "files_list": {"fn": _t_files_list, "risk": "read",
        "desc": "List workspace files"},
    "files_read": {"fn": _t_files_read, "risk": "read",
        "desc": "Read a workspace file (txt/csv/json/md/pdf/docx…)"},
    "files_search": {"fn": _t_files_search, "risk": "read",
        "desc": "Search workspace file names/paths"},
}

WRITE_TOOLS: dict[str, dict[str, Any]] = {
    "start_research": {"fn": _w_start_research, "risk": "write",
        "desc": "Start a research run (approval required)"},
    "start_prospecting": {"fn": _w_start_prospecting, "risk": "write",
        "desc": "Start prospect discovery (approval required)"},
    "create_campaign": {"fn": _w_create_campaign, "risk": "write",
        "desc": "Create a campaign (approval required)"},
    "send_campaign": {"fn": _w_send_campaign, "risk": "write",
        "desc": "Send/execute a campaign (approval required)"},
}

TOOLS = {**READ_TOOLS, **WRITE_TOOLS}


def run_tool(session: Session, project_id: str, name: str,
             args: Optional[dict] = None) -> dict[str, Any]:
    """Execute a tool. Write tools return requires_approval — never act."""
    spec = TOOLS.get(name)
    if spec is None:
        return {"error": "unknown_tool", "tool": name}
    args = args or {}
    try:
        result, _ = spec["fn"](session, project_id, args)
    except Exception as exc:
        logger.warning("workspace tool %s failed: %s", name, exc)
        return {"error": f"tool_error:{type(exc).__name__}"}
    return {"tool": name, "risk": spec["risk"], "result": result}


# ── Deterministic routing ─────────────────────────────────────────────────

_SLASH_MAP = {
    "/prospects": ("list_prospects", {}),
    "/research": ("list_research", {}),
    "/pipeline": ("pipeline", {}),
    "/jobs": ("list_jobs", {}),
    "/approvals": ("list_approvals", {}),
    "/files": ("files_list", {}),
    "/loops": ("list_loops", {}),
    "/learnings": ("list_learnings", {}),
    "/stats": ("project_stats", {}),
    "/ops": ("ops_status", {}),
}

_INTENT_RULES: list[tuple[re.Pattern, str, dict]] = [
    (re.compile(r"prospect", re.I), "list_prospects", {}),
    (re.compile(r"research|evidence|finding", re.I), "list_research", {}),
    (re.compile(r"pipeline|crm|contact|lead", re.I), "pipeline", {}),
    (re.compile(r"campaign", re.I), "list_campaigns", {}),
    (re.compile(r"\bjob|worker|background", re.I), "list_jobs", {}),
    (re.compile(r"approv|pending|waiting", re.I), "list_approvals", {}),
    (re.compile(r"loop|growth", re.I), "list_loops", {}),
    (re.compile(r"learn|insight", re.I), "list_learnings", {}),
    (re.compile(r"file|folder|csv|document", re.I), "files_list", {}),
    (re.compile(r"summar|overview|status|how many", re.I),
     "project_stats", {}),
]


def route(message: str) -> dict[str, Any]:
    """Deterministic intent routing → list of tool calls or clarify."""
    text = (message or "").strip()
    if not text:
        return {"type": "clarify", "question": "What would you like to do?"}

    # Slash commands.
    first = text.split()[0].lower()
    if first in _SLASH_MAP:
        tool, args = _SLASH_MAP[first]
        rest = text[len(first):].strip()
        if rest and tool == "list_prospects":
            args = {"q": rest}
        if rest and tool == "files_list":
            args = {"path": rest.lstrip("/")}
        return {"type": "tools", "calls": [{"tool": tool, "args": args}]}
    if first == "/remember":
        return {"type": "memory_add", "note": text[len(first):].strip()}
    if first == "/forget":
        return {"type": "memory_forget", "match": text[len(first):].strip()}
    if first == "/summary":
        return {"type": "summary"}
    if first == "/files":
        return {"type": "tools",
                "calls": [{"tool": "files_list", "args": {}}]}

    # Score-filter extraction: "above 70", ">70", "score 70+"
    m = re.search(r"(?:above|over|>|score\s*(?:of|>)?\s*)(\d{1,3})",
                  text, re.I)
    min_score = int(m.group(1)) if m and int(m.group(1)) <= 100 else None

    # Keyword intents.
    calls = []
    for pat, tool, _ in _INTENT_RULES:
        if pat.search(text):
            args = {}
            if tool == "list_prospects" and min_score is not None:
                args["min_score"] = min_score
            calls.append({"tool": tool, "args": args})
            break
    # "what is waiting for approval" style → approvals + pending jobs
    if re.search(r"waiting|pending|blocked|stuck", text, re.I):
        calls = [{"tool": "list_approvals", "args": {}},
                 {"tool": "list_jobs",
                  "args": {"status": "failed"}}]
    # file content questions → read the named file. Matches both
    # "read the file X" and bare "read X.csv" / "open notes.md".
    fm = re.search(
        r"(?:read|open|show|summari[sz]e|cat)\s+(?:the\s+)?"
        r"(?:file\s+|workspace\s+file\s+)?[`'\"]?"
        r"([^\s`'\"]+\.(?:csv|json|txt|md|py|ts|tsx|js|jsx|yaml|yml|"
        r"html|css|sql|log|pdf|docx))", text, re.I)
    if fm:
        calls = [{"tool": "files_read",
                  "args": {"path": fm.group(1).strip("./")}}]
    if calls:
        return {"type": "tools", "calls": calls[:MAX_TOOL_CALLS_PER_TURN]}

    # "remember ..." phrasing
    rm = re.match(r"remember(?:\s+that)?[:\s]+(.+)", text, re.I)
    if rm:
        return {"type": "memory_add", "note": rm.group(1)}

    return {"type": "clarify",
            "question": "I can look up prospects, research, pipeline, "
                        "campaigns, jobs, approvals, learnings, growth "
                        "loops, ops status, and workspace files. "
                        "What would you like?",
            "options": ["Show prospects", "What's waiting for approval?",
                        "Project summary", "List files"]}


# ── RAG integration (Stage 24) ────────────────────────────────────────────

_QUESTION_RE = re.compile(
    r"\?\s*$|^(what|which|why|how|did|do|does|are|is|was|were|can|could|"
    r"should|tell|explain|describe|summari[sz]e|analyz|compare|find|search|"
    r"show me|give me|list)\b", re.I)
_RAG_TOPIC_RE = re.compile(
    r"objection|notes?|research|learn|feedback|repl(?:y|ies)|response|said|"
    r"found|data|document|campaign copy|conversation|thread|customer|"
    r"interview|survey|review|happen", re.I)


def _looks_like_question(text: str) -> bool:
    return bool(_QUESTION_RE.search((text or "").strip()))


def _wants_rag(text: str) -> bool:
    """True when a tool-routed message also has an open research angle."""
    t = (text or "").strip()
    return bool(t) and _looks_like_question(t) and bool(
        _RAG_TOPIC_RE.search(t))


def _rag_lookup(session: Session, project_id: str,
                question: str) -> Optional[dict]:
    """Grounded RAG answer; None when disabled or on any failure."""
    try:
        from app.rag.ask import answer_question, rag_enabled_for_project
        settings = get_settings()
        if not question or not rag_enabled_for_project(
                session, project_id, settings):
            return None
        return answer_question(session, project_id, question, settings)
    except Exception:  # noqa: BLE001 — chat must never break on RAG
        logger.warning("rag lookup failed", exc_info=True)
        return None


# ── Answer composition (deterministic — model only rephrases) ─────────────

def compose_answer(session: Session, project_id: str,
                   conv: WorkspaceConversation,
                   user_text: str,
                   tool_results: list[dict],
                   memory_count: int) -> tuple[str, list[dict]]:
    """Build a cited answer from tool results. Returns (text, steps)."""
    steps = []
    parts = []
    cited = []
    for tr in tool_results:
        name = tr.get("tool")
        res = tr.get("result") or {}
        if tr.get("risk") == "write" and res.get("requires_approval"):
            steps.append({"tool": name, "status": "approval_required"})
            parts.append(
                f"**{name}** needs your approval before it can run "
                f"({res.get('hint', 'see approvals')}).")
            continue
        if res.get("error"):
            steps.append({"tool": name, "status": "error",
                          "error": res["error"]})
            parts.append(f"**{name}** failed: {res['error']}")
            continue
        cnt = res.get("count", res.get("counts", {}))
        steps.append({"tool": name, "status": "ok",
                      "count": cnt if isinstance(cnt, int) else None})
        cited.append(name)
        parts.append(_summarize_tool(name, res))

    header = ""
    if memory_count:
        header = "_Used memory: %d note(s)._\n\n" % memory_count
    if not parts:
        body = ("I couldn't find data for that. Try a slash command "
                "like /prospects or /stats.")
    else:
        body = "\n\n".join(parts)
    cite = ("\n\n_Answered from: " + ", ".join(sorted(set(cited))) + "_"
            if cited else "")
    return header + body + cite, steps


def _summarize_tool(name: str, res: dict) -> str:
    """Deterministic one-paragraph summary — every figure from `res`."""
    if name == "list_prospects":
        rows = res.get("prospects", [])
        if not rows:
            return "No prospects matched."
        top = rows[0]
        return (f"Found {len(rows)} prospect(s). Top: **{top['name']}** "
                f"(score {top.get('score')}, {top.get('industry') or 'n/a'}).")
    if name == "list_research":
        rows = res.get("records", [])
        if not rows:
            return "No research records yet."
        return (f"{len(rows)} research record(s). Latest: "
                f"**{rows[0]['title']}** ({rows[0].get('source_type')}).")
    if name == "pipeline":
        c = res.get("counts", {})
        return (f"CRM pipeline: {c.get('organizations', 0)} organizations, "
                f"{c.get('contacts', 0)} contacts.")
    if name == "list_campaigns":
        rows = res.get("campaigns", [])
        if not rows:
            return "No campaigns."
        st = {}
        for r in rows:
            st[r["status"]] = st.get(r["status"], 0) + 1
        return f"{len(rows)} campaign(s): " + ", ".join(
            f"{k}={v}" for k, v in st.items()) + "."
    if name == "list_jobs":
        rows = res.get("jobs", [])
        if not rows:
            return "No jobs."
        st = {}
        for r in rows:
            st[r["status"]] = st.get(r["status"], 0) + 1
        return f"{len(rows)} job(s): " + ", ".join(
            f"{k}={v}" for k, v in st.items()) + "."
    if name == "list_approvals":
        rows = res.get("approvals", [])
        pend = [r for r in rows if r.get("status") in
                (None, "pending", "requested")]
        return (f"{len(rows)} approval(s), {len(pend)} pending."
                if rows else "No approvals on record.")
    if name == "list_loops":
        rows = res.get("loops", [])
        return (f"{len(rows)} growth loop(s)." if rows
                else "No growth loops.")
    if name == "list_learnings":
        rows = res.get("learnings", [])
        return (f"{len(rows)} learning record(s)." if rows
                else "No learnings yet.")
    if name == "project_stats":
        c = res.get("counts", {})
        return (f"Project totals: {c.get('prospects', 0)} prospects, "
                f"{c.get('research_records', 0)} research records, "
                f"{c.get('campaigns', 0)} campaigns.")
    if name == "ops_status":
        j = res.get("jobs_by_status", {})
        return "Job queue: " + (", ".join(f"{k}={v}" for k, v in j.items())
                               if j else "empty") + "."
    if name == "files_list":
        items = res.get("items", [])
        if res.get("error"):
            return f"File listing failed: {res['error']}."
        names = ", ".join(i["name"] for i in items[:8])
        return (f"{len(items)} item(s) in workspace"
                + (f": {names}" if names else "") + ".")
    if name == "files_read":
        if res.get("error"):
            return f"File read failed: {res['error']}."
        return (f"Read `{res.get('path')}` ({res.get('type')}"
                + (", truncated" if res.get("truncated") else "") + ").")
    if name == "files_search":
        m = res.get("matches", [])
        return (f"{len(m)} file match(es)"
                + (f": {', '.join(x['path'] for x in m[:5])}" if m else "")
                + ".")
    return f"{name}: done."


# ── Chat orchestration ────────────────────────────────────────────────────

def chat(session: Session, project_id: str, conversation_id: str,
         message: str) -> dict[str, Any]:
    """One chat turn → {reply, steps, results, memory_count}.

    Deterministic routing only; the answer cites the tools used.
    """
    conv = get_conversation(session, project_id, conversation_id)
    if conv is None:
        conv = create_conversation(session, project_id)
    add_message(session, conv, "user", message)

    route_result = route(message)
    # "/ask ..." forces a grounded RAG answer regardless of intent rules.
    if message.strip().lower().startswith("/ask "):
        route_result = {"type": "rag",
                        "question": message.strip()[5:].strip()}
    memory = list_memory(session, project_id)
    memory_count = len(memory)

    # Memory commands short-circuit.
    if route_result["type"] == "memory_add":
        note = route_result.get("note") or ""
        if not note:
            reply = ("Tell me what to remember, e.g. "
                     "`/remember Frenvi targets mid-market retailers`.")
        else:
            remember(session, project_id, note)
            reply = f"Remembered: {note[:120]}"
            memory_count = len(list_memory(session, project_id))
        steps = [{"tool": "memory_add", "status": "ok"}]
        add_message(session, conv, "assistant", reply, steps=steps,
                    results=[{"memory_count": memory_count}])
        return {"reply": reply, "steps": steps,
                "results": [{"memory": memory_count}],
                "conversation_id": conv.id}
    if route_result["type"] == "memory_forget":
        n = forget(session, project_id,
                   match=route_result.get("match") or None)
        reply = f"Forgot {n} note(s)." if n else "No matching note found."
        add_message(session, conv, "assistant", reply,
                    steps=[{"tool": "memory_forget", "status": "ok"}])
        return {"reply": reply,
                "steps": [{"tool": "memory_forget", "status": "ok"}],
                "results": [], "conversation_id": conv.id}
    if route_result["type"] == "summary":
        msgs = list_messages(session, conv.id, limit=20)
        topics = [m.content[:60] for m in msgs if m.role == "user"]
        reply = ("Conversation so far: " + str(len(msgs)) + " messages. "
                 "Recent topics: " + "; ".join(topics[-3:])
                 if topics else "No messages yet.")
        add_message(session, conv, "assistant", reply)
        return {"reply": reply, "steps": [], "results": [],
                "conversation_id": conv.id}
    # Open questions → grounded RAG answer (Stage 24). Falls back to the
    # deterministic clarify prompt when RAG is off, weak, or errors.
    if route_result["type"] in ("clarify", "rag"):
        rag_q = (route_result.get("question")
                 if route_result["type"] == "rag" else message)
        if route_result["type"] == "clarify" and not _looks_like_question(
                message):
            rag_res = None
        else:
            rag_res = _rag_lookup(session, project_id, rag_q or message)
        if rag_res is not None:
            status = rag_res.get("status") or "error"
            reply = (rag_res.get("answer")
                     or "I don't have that in the data.")
            steps = [{"tool": "rag_ask", "status": status}]
            results = [{"rag": rag_res}]
            add_message(session, conv, "assistant", reply, steps=steps,
                        results=results)
            return {"reply": reply, "steps": steps, "results": results,
                    "memory_count": memory_count,
                    "conversation_id": conv.id}
        if route_result["type"] == "rag":
            reply = "I don't have that in the data."
            add_message(session, conv, "assistant", reply,
                        steps=[{"tool": "rag_ask", "status": "unavailable"}])
            return {"reply": reply,
                    "steps": [{"tool": "rag_ask", "status": "unavailable"}],
                    "results": [], "memory_count": memory_count,
                    "conversation_id": conv.id}

    if route_result["type"] == "clarify":
        reply = route_result["question"]
        opts = route_result.get("options")
        add_message(session, conv, "assistant", reply,
                    results=[{"options": opts}] if opts else None)
        return {"reply": reply, "steps": [],
                "results": [{"options": opts}] if opts else [],
                "conversation_id": conv.id}

    # Execute tool calls (read-only or approval-payload writes).
    tool_results = []
    steps = []
    for call in route_result["calls"][:MAX_TOOL_CALLS_PER_TURN]:
        steps.append({"tool": call["tool"], "status": "running"})
        tr = run_tool(session, project_id, call["tool"], call.get("args"))
        tr["args"] = call.get("args") or {}
        tool_results.append(tr)
        res = tr.get("result") or {}
        steps[-1]["status"] = ("approval_required"
                               if res.get("requires_approval")
                               else "error" if res.get("error") else "ok")

    reply, final_steps = compose_answer(
        session, project_id, conv, message, tool_results, memory_count)

    # Hybrid case: structured tool matched AND the question has an open
    # research/data angle — run RAG too and show both, with citations.
    if _wants_rag(message):
        rag_res = _rag_lookup(session, project_id, message)
        if rag_res is not None and rag_res.get("status") == "answered":
            reply += ("\n\n**From project data (RAG):**\n"
                      + rag_res["answer"])
            tool_results.append(
                {"tool": "rag_ask", "args": {},
                 "result": {"rag": rag_res,
                            "count": rag_res.get("chunks_used")}})
            final_steps.append({"tool": "rag_ask", "status": "ok"})

    add_message(session, conv, "assistant", reply, steps=final_steps,
                results=tool_results)
    return {"reply": reply, "steps": final_steps,
            "results": tool_results, "memory_count": memory_count,
            "conversation_id": conv.id}
