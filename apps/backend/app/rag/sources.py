"""RAG source collectors — turn project data into indexable documents.

Each collector yields SourceDocument objects. Ingestion is idempotent via
content_hash; unchanged documents are skipped, changed ones re-chunked,
deleted sources soft-deleted. Never indexes secrets: blocked file names
and secret-looking metadata keys are filtered here.
"""
from __future__ import annotations

import hashlib
import logging
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.models import (
    Campaign, LearningRecord, Prospect, ProspectEvidence,
    ResearchRecord, SecurityResearchCase, ThreadMessage,
)

logger = logging.getLogger(__name__)

# File extensions we index; anything else is skipped.
INDEXABLE_EXTS = {
    ".txt", ".md", ".csv", ".json", ".pdf", ".docx",
    ".py", ".ts", ".tsx", ".js", ".jsx", ".yaml", ".yml",
    ".html", ".css", ".sql", ".log",
}
# Never index these names or anything under hidden dirs.
BLOCKED_NAMES = {".env", ".env.local", ".env.production", "id_rsa",
                 "id_ed25519", "credentials", "secrets"}
BLOCKED_PARTS = {".git", "__pycache__", "node_modules", ".venv"}
# Metadata keys whose values look like secrets — dropped from chunk meta.
SECRET_KEY_RE = re.compile(
    r"secret|password|passwd|token|api[_-]?key|private[_-]?key|credential",
    re.I)
MAX_FILE_BYTES_DEFAULT = 2_000_000


@dataclass
class SourceDocument:
    project_id: str
    source_type: str
    source_id: str
    title: str
    text: str
    source_url: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: Optional[datetime] = None

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(
            (self.title + "\n" + self.text).encode("utf-8",
                                                 errors="replace")
        ).hexdigest()


def _jsonable(v: Any) -> Any:
    """Coerce a metadata value into something JSON-serializable."""
    import json
    from datetime import date, datetime
    from decimal import Decimal
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v][:50]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in list(v.items())[:50]}
    try:
        json.dumps(v)
        return v
    except (TypeError, ValueError):
        return str(v)[:500]


def _clean_meta(meta: Optional[dict]) -> dict[str, Any]:
    """Drop secret-looking keys + coerce to JSON-safe values."""
    if not meta:
        return {}
    return {k: _jsonable(v) for k, v in meta.items()
            if not SECRET_KEY_RE.search(str(k))}


def _j(obj: Any) -> str:
    import json
    try:
        return json.dumps(obj, default=str)[:4000]
    except Exception:
        return str(obj)[:4000]


# ── DB-backed collectors ──────────────────────────────────────────────────

def collect_research(session: Session, project_id: str,
                     limit: int) -> Iterator[SourceDocument]:
    rows = session.scalars(select(ResearchRecord).where(
        ResearchRecord.project_id == project_id)
        .order_by(ResearchRecord.collected_at.desc()).limit(limit)).all()
    for r in rows:
        parts = [r.title, r.observation_summary]
        if r.source_quote:
            parts.append(f"Quote: {r.source_quote}")
        if r.interpretation_notes:
            parts.append(f"Notes: {r.interpretation_notes}")
        text = "\n\n".join(p for p in parts if p)
        if not text.strip():
            continue
        yield SourceDocument(
            project_id=project_id, source_type="research_record",
            source_id=r.id, title=r.title or "Research record",
            text=text, source_url=r.source_url,
            metadata=_clean_meta({
                "source_type_detail": r.source_type,
                "source_name": r.source_name,
                "author": r.author,
                "observed_at": r.observed_at.isoformat()
                if r.observed_at else None,
                "collected_at": r.collected_at.isoformat()
                if r.collected_at else None,
                **(r.metadata_json or {})}),
            created_at=r.collected_at)


def collect_prospects(session: Session, project_id: str,
                      limit: int) -> Iterator[SourceDocument]:
    rows = session.scalars(select(Prospect).where(
        Prospect.project_id == project_id)
        .order_by(Prospect.created_at.desc()).limit(limit)).all()
    for p in rows:
        parts = [p.name]
        for label, val in (("Type", p.prospect_type),
                           ("Industry", p.industry),
                           ("Location", p.location or p.geography),
                           ("Website", p.website),
                           ("Description", p.description),
                           ("Review notes", p.review_notes)):
            if val:
                parts.append(f"{label}: {val}")
        text = "\n".join(parts)
        yield SourceDocument(
            project_id=project_id, source_type="prospect",
            source_id=p.id, title=p.name or "Prospect",
            text=text, source_url=p.website,
            metadata=_clean_meta({
                "prospect_type": p.prospect_type,
                "industry": p.industry,
                "geography": p.geography,
                "qualification_score": p.qualification_score,
                "lifecycle_status": p.lifecycle_status,
                "discovery_source": p.discovery_source}),
            created_at=p.created_at)


def collect_prospect_evidence(session: Session, project_id: str,
                              limit: int) -> Iterator[SourceDocument]:
    rows = session.scalars(select(ProspectEvidence).where(
        ProspectEvidence.project_id == project_id)
        .order_by(ProspectEvidence.created_at.desc()).limit(limit)).all()
    for e in rows:
        if not (e.evidence_text or e.source_title):
            continue
        parts = [e.source_title or "Evidence", e.evidence_text or ""]
        yield SourceDocument(
            project_id=project_id, source_type="prospect_evidence",
            source_id=e.id,
            title=e.source_title or f"Evidence {e.id[:8]}",
            text="\n\n".join(p for p in parts if p),
            source_url=e.source_url,
            metadata=_clean_meta({
                "evidence_type": e.evidence_type,
                "source_provider": e.source_provider,
                "verification_status": e.verification_status,
                "prospect_id": e.prospect_id}),
            created_at=e.created_at)


def collect_learnings(session: Session, project_id: str,
                      limit: int) -> Iterator[SourceDocument]:
    rows = session.scalars(select(LearningRecord).where(
        LearningRecord.project_id == project_id)
        .order_by(LearningRecord.created_at.desc()).limit(limit)).all()
    for r in rows:
        text = f"{r.title}\n\n{r.insight}"
        yield SourceDocument(
            project_id=project_id, source_type="learning",
            source_id=r.id, title=r.title or "Learning",
            text=text,
            metadata=_clean_meta({
                "category": r.category, "status": r.status}),
            created_at=r.created_at)


def collect_campaigns(session: Session, project_id: str,
                      limit: int) -> Iterator[SourceDocument]:
    rows = session.scalars(select(Campaign).where(
        Campaign.project_id == project_id)
        .order_by(Campaign.created_at.desc()).limit(limit)).all()
    for c in rows:
        content = c.content or {}
        parts = [c.name or "Campaign"]
        if c.description:
            parts.append(c.description)
        if c.objective:
            parts.append(f"Objective: {c.objective}")
        for key in ("subject", "body", "message", "text", "html"):
            val = content.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip())
        text = "\n\n".join(parts)
        if len(text) < 20:
            continue
        yield SourceDocument(
            project_id=project_id, source_type="campaign",
            source_id=c.id, title=c.name or "Campaign", text=text,
            metadata=_clean_meta({
                "campaign_type": c.campaign_type, "channel": c.channel,
                "status": c.status}),
            created_at=c.created_at)


def collect_thread_messages(session: Session, project_id: str,
                            limit: int) -> Iterator[SourceDocument]:
    """Inbound replies + drafts — classified conversation content."""
    rows = session.scalars(select(ThreadMessage).where(
        ThreadMessage.project_id == project_id)
        .order_by(ThreadMessage.created_at.desc()).limit(limit)).all()
    for m in rows:
        if not m.body_text or not m.body_text.strip():
            continue
        parts = [m.subject or "", m.body_text.strip()]
        text = "\n\n".join(p for p in parts if p)
        yield SourceDocument(
            project_id=project_id, source_type="thread_message",
            source_id=m.id,
            title=(m.subject or f"{m.direction} message")[:200],
            text=text[:20000],
            metadata=_clean_meta({
                "direction": m.direction, "channel": m.channel,
                "classification": m.classification,
                "thread_id": m.thread_id,
                "prospect_id": m.prospect_id}),
            created_at=m.created_at)


def collect_security_cases(session: Session, project_id: str,
                           limit: int) -> Iterator[SourceDocument]:
    rows = session.scalars(select(SecurityResearchCase).where(
        SecurityResearchCase.project_id == project_id)
        .order_by(SecurityResearchCase.created_at.desc()).limit(limit)).all()
    for c in rows:
        parts = [c.title or "Security case"]
        if c.description:
            parts.append(c.description)
        meta = c.metadata_json or {}
        notes = meta.get("notes") or meta.get("findings")
        if notes:
            parts.append(_j(notes))
        text = "\n\n".join(p for p in parts if p)
        if len(text) < 10:
            continue
        yield SourceDocument(
            project_id=project_id, source_type="security_case",
            source_id=c.id, title=c.title or "Security case", text=text,
            metadata=_clean_meta({
                "case_type": c.case_type, "status": c.status,
                "priority": c.priority}),
            created_at=c.created_at)


# ── Workspace file collector ──────────────────────────────────────────────

def _workspace_root(settings: Settings) -> Optional[Path]:
    if not settings.workspace_dir:
        return None
    return Path(settings.workspace_dir).resolve()


def _safe_rel(root: Path, p: Path) -> Optional[str]:
    try:
        rel = p.relative_to(root).as_posix()
    except ValueError:
        return None
    parts = rel.split("/")
    if any(part.startswith(".") or part in BLOCKED_PARTS for part in parts):
        return None
    if p.name.lower() in BLOCKED_NAMES:
        return None
    return rel


def _read_file_text(p: Path, max_bytes: int) -> Optional[str]:
    try:
        if p.stat().st_size > max_bytes:
            return None
        ext = p.suffix.lower()
        if ext == ".pdf":
            return _pdf_text(p, max_bytes)
        if ext == ".docx":
            return _docx_text(p)
        return p.read_text(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return None


def _docx_text(p: Path) -> Optional[str]:
    try:
        with zipfile.ZipFile(p) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        return re.sub(r"<[^>]+>", " ", xml)
    except Exception:  # noqa: BLE001
        return None


def _pdf_text(p: Path, max_bytes: int) -> Optional[str]:
    """Best-effort PDF text via pypdf; None when unavailable/failed."""
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(str(p))
        out = []
        for page in reader.pages[:50]:
            out.append(page.extract_text() or "")
            if sum(len(x) for x in out) > max_bytes:
                break
        return "\n".join(out) or None
    except Exception:  # noqa: BLE001
        return None


def collect_workspace_files(session: Session, project_id: str,
                            settings: Settings,
                            limit: int) -> Iterator[SourceDocument]:
    """Index sandboxed workspace files (uploads included). One doc per
    file; source_id is the workspace-relative path so edits re-hash."""
    root = _workspace_root(settings)
    if root is None or not root.is_dir():
        return
    max_bytes = settings.rag_max_file_bytes
    count = 0
    for p in sorted(root.rglob("*")):
        if count >= limit:
            break
        if not p.is_file():
            continue
        rel = _safe_rel(root, p)
        if rel is None or p.suffix.lower() not in INDEXABLE_EXTS:
            continue
        text = _read_file_text(p, max_bytes)
        if not text or not text.strip():
            continue
        count += 1
        yield SourceDocument(
            project_id=project_id, source_type="workspace_file",
            source_id=rel, title=rel,
            text=text[:200_000],
            metadata=_clean_meta({"path": rel,
                                  "extension": p.suffix.lower()}),
            created_at=datetime.fromtimestamp(
                p.stat().st_mtime, tz=timezone.utc))


# ── Registry ──────────────────────────────────────────────────────────────

DB_COLLECTORS = {
    "research_record": collect_research,
    "prospect": collect_prospects,
    "prospect_evidence": collect_prospect_evidence,
    "learning": collect_learnings,
    "campaign": collect_campaigns,
    "thread_message": collect_thread_messages,
    "security_case": collect_security_cases,
}
FILE_SOURCE_TYPE = "workspace_file"
ALL_SOURCE_TYPES = sorted(DB_COLLECTORS) + [FILE_SOURCE_TYPE]


def collect_sources(session: Session, project_id: str,
                    settings: Settings,
                    source_types: Optional[list[str]] = None,
                    limit: int = 500
                    ) -> Iterator[SourceDocument]:
    """Yield all documents for a project (or a subset of source types)."""
    wanted = set(source_types) if source_types else set(ALL_SOURCE_TYPES)
    for stype, fn in DB_COLLECTORS.items():
        if stype not in wanted:
            continue
        yield from fn(session, project_id, limit)
    if FILE_SOURCE_TYPE in wanted:
        yield from collect_workspace_files(session, project_id, settings,
                                           limit)
