"""Structure-aware text chunking for RAG ingestion.

Targets ~300-500 tokens per chunk (chars/4 heuristic, configurable via
settings.rag_chunk_chars) with configurable overlap. Splits on paragraph
and sentence boundaries first so chunks stay coherent; hard-splits only
when a single block exceeds the target size.
"""
from __future__ import annotations

import html
import re
from typing import Optional

from app.core.config import Settings, get_settings

CHUNKER_VERSION = "2"

_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")

# ── Boilerplate stripping ─────────────────────────────────────────────────
# Fetched pages arrive as "Title | Site nav | past | comments | ..." dumps.
# These patterns remove navigation, cookie/consent, login and footer junk
# before chunking so excerpts lead with real content.

_TAG = re.compile(r"<[^>]{1,200}>")
_NAV_SEG = re.compile(
    r"(?:\s*\|\s*(?:new|past|comments?|ask|show|jobs|submit|login|"
    r"sign(?:\s|-)?(?:up|in)|search|threads?|front|best|newcomments?|"
    r"watercooler|guidelines|faq|lists|api|security|legal|apply|more)"
    r"\b[^|]{0,40})+", re.I)
_NAV_LINE = re.compile(
    r"^\s*(?:hacker news|y combinator|login|log in|sign up|sign in|"
    r"submit|settings|logout|newsletter|subscribe|cookie|accept all|"
    r"we use cookies|all rights reserved|©|&copy;|follow us|"
    r"download our app|privacy policy|terms of (?:service|use))\b.*$",
    re.I)
_COOKIE_LINE = re.compile(
    r"cookie|consent|gdpr|we use (?:cookies|tracking)", re.I)
_FOOTER_LINE = re.compile(
    r"all rights reserved|privacy policy|terms of (?:service|use)|"
    r"cookie policy|do not sell", re.I)

# Words that only appear in site chrome — a pipe-segment made purely of
# these is navigation, not content.
_NAV_WORDS = {
    "new", "past", "comments", "comment", "ask", "show", "jobs", "job",
    "submit", "login", "log", "in", "up", "sign", "hacker", "news",
    "ycombinator", "y", "combinator", "hackernews", "hackernews",
    "the", "and", "of", "a", "an", "to", "for", "on", "at", "by",
    "with", "from", "search", "threads", "thread", "front", "best",
    "more", "menu", "home", "about", "contact", "guidelines", "faq",
    "lists", "api", "security", "legal", "apply", "watercooler",
    "newcomments", "hn", "rss", "json", "save", "hide", "past",
}


def _nav_segment(seg: str) -> bool:
    words = re.findall(r"[a-z0-9]+", seg.lower())
    return bool(words) and all(w in _NAV_WORDS for w in words)


def _clean_line(line: str) -> str:
    """Drop boilerplate pipe-segments; keep the leading title segment."""
    if "|" not in line:
        return line
    segs = line.split("|")
    kept = [segs[0].strip()]
    for seg in segs[1:]:
        seg = seg.strip()
        if seg and not _nav_segment(seg):
            kept.append(seg)
    return " | ".join(kept).strip(" |")


def clean_text(text: str) -> str:
    """Strip HTML entities/tags and navigation boilerplate lines."""
    if not text:
        return ""
    t = html.unescape(text)
    t = _TAG.sub(" ", t)
    out_lines = []
    for line in t.splitlines():
        line = _clean_line(_NAV_SEG.sub("", line).strip(" |\t-"))
        if not line:
            continue
        if _NAV_LINE.match(line):
            continue
        if _COOKIE_LINE.search(line) and len(line) < 400:
            continue
        if _FOOTER_LINE.search(line) and len(line) < 300:
            continue
        out_lines.append(line)
    cleaned = "\n".join(out_lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip()


def _hard_split(text: str, size: int) -> list[str]:
    return [text[i:i + size] for i in range(0, len(text), size)]


def chunk_text(text: str,
               settings: Optional[Settings] = None) -> list[str]:
    """Split text into overlapping chunks. Returns [] for empty input."""
    settings = settings or get_settings()
    size = settings.rag_chunk_chars
    overlap = min(settings.rag_chunk_overlap, size // 4)
    text = clean_text(text)
    if not text:
        return []
    if len(text) <= size:
        return [text]

    # 1) Paragraph blocks.
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    # 2) Sentences inside oversized paragraphs.
    blocks: list[str] = []
    for p in paragraphs:
        if len(p) <= size:
            blocks.append(p)
        else:
            blocks.extend(s.strip() for s in _SENTENCE.split(p) if s.strip())

    chunks: list[str] = []
    cur = ""
    for b in blocks:
        if len(b) > size:
            # Flush current, then hard-split the oversized block.
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.extend(_hard_split(b, size))
            continue
        candidate = f"{cur}\n\n{b}" if cur else b
        if len(candidate) <= size:
            cur = candidate
        else:
            if cur:
                chunks.append(cur)
            cur = b
    if cur:
        chunks.append(cur)

    if not chunks:
        return [text[:size]]

    # Apply overlap: prepend the tail of the previous chunk.
    if overlap <= 0 or len(chunks) == 1:
        return chunks
    merged: list[str] = [chunks[0]]
    for prev, cur in zip(chunks, chunks[1:]):
        tail = prev[-overlap:] if len(prev) > overlap else prev
        merged.append(tail + "\n" + cur)
    return merged
