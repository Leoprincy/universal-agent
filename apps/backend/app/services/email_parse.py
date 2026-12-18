"""Inbound email parsing for conversational outreach (Stage 22).

Pure functions over raw RFC 5322 bytes — no I/O, fully unit-testable.
Extracts headers needed for threading/matching, prefers the plain-text
body, strips quoted replies and signatures, ignores attachments, and
rejects oversized messages honestly.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from typing import Any, Optional

# Headers that mark machine-generated / auto-responding mail.
AUTO_SUBMITTED_RE = re.compile(r"auto[-_ ]?(replied|generated|notified)",
                               re.IGNORECASE)

_QUOTE_PREFIX_RE = re.compile(r"^\s*>")
_ON_WROTE_RE = re.compile(
    r"^On .{0,200}wrote:\s*$", re.IGNORECASE | re.DOTALL)
_SIGNATURE_RE = re.compile(r"^--\s*$")
# Lines that typically begin a quoted/forwarded block we drop.
_FORWARD_MARKERS = (
    "-----original message-----",
    "----- forwarded message -----",
    "begin forwarded message",
)


@dataclass
class ParsedEmail:
    """Normalized view of one inbound message."""

    from_address: Optional[str]
    from_name: Optional[str]
    to_address: Optional[str]
    subject: Optional[str]
    message_id: Optional[str]
    in_reply_to: Optional[str]
    references: str
    date: Optional[str]
    body_text: str
    raw_size: int
    auto_submitted: Optional[str]
    precedence: Optional[str]
    list_id: Optional[str]
    auto_reply_headers: dict[str, str] = field(default_factory=dict)
    has_attachments: bool = False
    oversized: bool = False
    parse_error: Optional[str] = None


def _header(msg: Any, name: str) -> Optional[str]:
    value = msg.get(name)
    if value is None:
        return None
    # Strip control chars (incl. NUL) — Postgres text rejects 0x00 and
    # malformed mail can smuggle them into headers.
    return "".join(ch for ch in str(value).strip()
                   if ch == "\t" or ch == "\n" or ch == "\r"
                   or ch.isprintable()) or None


def _clean_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    return "".join(ch for ch in value if ch == "\n" or ch == "\t"
                   or ch.isprintable())


def _decode_subject(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    from email.header import decode_header, make_header
    try:
        return str(make_header(decode_header(raw)))[:500]
    except Exception:
        return raw[:500]


def _extract_text_body(msg: Any) -> tuple[str, bool]:
    """Return (plain_text, has_attachments). Prefers text/plain; falls
    back to a naive text/html strip. Attachments are never read."""
    has_attachments = False
    plain: Optional[str] = None
    html: Optional[str] = None
    for part in msg.walk():
        ctype = part.get_content_type()
        disp = (part.get("Content-Disposition") or "").lower()
        if part.get_content_maintype() == "multipart":
            continue
        if "attachment" in disp or (part.get_filename() is not None):
            has_attachments = True
            continue
        if ctype == "text/plain" and plain is None:
            try:
                payload = part.get_content()
                plain = payload if isinstance(payload, str) else \
                    payload.decode("utf-8", "replace")
            except Exception:
                try:
                    plain = part.get_payload(decode=True).decode(
                        "utf-8", "replace")
                except Exception:
                    plain = None
        elif ctype == "text/html" and html is None:
            try:
                payload = part.get_content()
                html = payload if isinstance(payload, str) else \
                    payload.decode("utf-8", "replace")
            except Exception:
                try:
                    html = part.get_payload(decode=True).decode(
                        "utf-8", "replace")
                except Exception:
                    html = None
    if plain is not None:
        return plain, has_attachments
    if html is not None:
        # Naive tag strip — good enough for reply classification.
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
        text = re.sub(r"(?s)<[^>]+>", " ", text)
        import html as _html
        return _html.unescape(text), has_attachments
    return "", has_attachments


def strip_quoted_and_signature(text: str) -> str:
    """Remove quoted reply blocks and signatures, keep the newest text."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    kept: list[str] = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        low = stripped.lower()
        if _QUOTE_PREFIX_RE.match(line):
            continue
        if low in _FORWARD_MARKERS or _ON_WROTE_RE.match(stripped):
            break
        if _SIGNATURE_RE.match(stripped) and i > 0:
            break
        kept.append(line)
    return "\n".join(kept).strip()


def parse_raw_message(raw: bytes, *,
                      max_bytes: int = 512_000,
                      max_body_chars: int = 100_000) -> ParsedEmail:
    """Parse one raw RFC 5322 message. Never raises — errors are
    reported on the returned object."""
    if raw is None:
        return ParsedEmail(None, None, None, None, None, None, "", None,
                           "", 0, None, None, None, {}, False, False,
                           "empty message")
    size = len(raw)
    oversized = size > max_bytes
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
    except Exception as exc:
        return ParsedEmail(None, None, None, None, None, None, "", None,
                           "", size, None, None, None, {}, False, True,
                           f"parse_error:{type(exc).__name__}")

    from_raw = _header(msg, "From") or ""
    from_name, from_addr = parseaddr(from_raw)
    to_raw = _header(msg, "To") or ""
    _, to_addr = parseaddr(to_raw)
    references = _header(msg, "References") or ""
    auto_headers = {
        h: v for h, v in (
            ("Auto-Submitted", _header(msg, "Auto-Submitted")),
            ("X-Autoreply", _header(msg, "X-Autoreply")),
            ("X-Autorespond", _header(msg, "X-Autorespond")),
            ("X-Auto-Response-Suppress", _header(msg, "X-Auto-Response-Suppress")),
            ("Return-Path", _header(msg, "Return-Path")),
        ) if v
    }
    body, has_attach = _extract_text_body(msg)
    body = strip_quoted_and_signature(body)
    if len(body) > max_body_chars:
        body = body[:max_body_chars]
    body = _clean_text(body) or ""
    return ParsedEmail(
        from_address=_clean_text(from_addr or None),
        from_name=_clean_text(from_name or None),
        to_address=_clean_text(to_addr or None),
        subject=_clean_text(_decode_subject(_header(msg, "Subject"))),
        message_id=_clean_text(_header(msg, "Message-ID")),
        in_reply_to=_clean_text(_header(msg, "In-Reply-To")),
        references=_clean_text(references) or "",
        date=_clean_text(_header(msg, "Date")),
        body_text=body,
        raw_size=size,
        auto_submitted=_header(msg, "Auto-Submitted"),
        precedence=_header(msg, "Precedence"),
        list_id=_header(msg, "List-Id"),
        auto_reply_headers=auto_headers,
        has_attachments=has_attach,
        oversized=oversized,
    )
