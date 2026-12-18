"""IMAP inbox reader for conversational outreach (Stage 22).

Connects to a dedicated folder, fetches only UNSEEN messages, marks
them \\Seen (processed), and NEVER deletes mail. All connection
parameters come from UGA_IMAP_* settings — no credentials in code.

The connection factory is injectable so tests can point at a local
mail server (GreenMail) without touching real infrastructure.
"""
from __future__ import annotations

import imaplib
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

# (host, port, user, password, use_ssl, timeout) -> connection-like obj
ImapFactory = Callable[..., Any]


@dataclass
class InboxMessage:
    """One fetched UNSEEN message: uid + raw RFC 5322 bytes."""

    uid: str
    raw: bytes


@dataclass
class InboxFetchResult:
    configured: bool
    folder: Optional[str] = None
    fetched: int = 0
    messages: list[InboxMessage] = field(default_factory=list)
    status: str = "ok"
    error: Optional[str] = None


def imap_configured(settings: Optional[Settings] = None) -> bool:
    s = settings or get_settings()
    return bool(s.imap_host and s.imap_user
                and s.imap_password
                and s.imap_password.get_secret_value())


def _default_factory(host: str, port: int, user: str,
                     password: str, use_ssl: bool,
                     timeout: float) -> Any:
    if use_ssl:
        conn = imaplib.IMAP4_SSL(host, port, timeout=timeout)
    else:
        conn = imaplib.IMAP4(host, port, timeout=timeout)
    conn.login(user, password)
    return conn


def _select_folder(conn: Any, folder: str) -> tuple[bool, str]:
    """Select the dedicated folder; fall back to INBOX if absent."""
    typ, _ = conn.select(folder, readonly=False)
    if typ == "OK":
        return True, folder
    typ, _ = conn.select("INBOX", readonly=False)
    return (typ == "OK"), ("INBOX" if typ == "OK" else folder)


def fetch_unseen(settings: Optional[Settings] = None,
                 *, factory: Optional[ImapFactory] = None
                 ) -> InboxFetchResult:
    """Fetch all UNSEEN messages from the configured folder.

    Marks each fetched message \\Seen so it is not re-fetched; mail is
    never deleted. Raises nothing — connection/parse problems are
    reported on the result for the caller to record/back off.
    """
    s = settings or get_settings()
    if not imap_configured(s):
        return InboxFetchResult(configured=False, status="not_configured")
    password = s.imap_password.get_secret_value()
    conn = None
    try:
        conn = (factory or _default_factory)(
            s.imap_host, s.imap_port, s.imap_user, password,
            s.imap_use_ssl, s.imap_timeout_seconds)
        ok, folder = _select_folder(conn, s.imap_folder)
        if not ok:
            return InboxFetchResult(
                configured=True, status="error",
                error=f"cannot select folder {s.imap_folder!r} or INBOX")
        typ, data = conn.search(None, "UNSEEN")
        if typ != "OK" or not data or not data[0]:
            return InboxFetchResult(configured=True, folder=folder,
                                    status="ok", fetched=0)
        uids = data[0].split()
        messages: list[InboxMessage] = []
        for uid in uids:
            # RFC822 fetch — full raw message for parsing.
            typ, msg_data = conn.fetch(uid, "(RFC822)")
            if typ != "OK" or not msg_data:
                continue
            raw = None
            for part in msg_data:
                if isinstance(part, tuple) and len(part) >= 2 \
                        and isinstance(part[1], bytes):
                    raw = part[1]
                    break
            if raw is None:
                continue
            messages.append(InboxMessage(uid=uid.decode(), raw=raw))
            # Mark processed — never expunge/delete.
            try:
                conn.store(uid, "+FLAGS", "\\Seen")
            except Exception:
                logger.debug("failed to mark uid %s seen", uid)
        return InboxFetchResult(configured=True, folder=folder,
                                status="ok", fetched=len(messages),
                                messages=messages)
    except Exception as exc:
        return InboxFetchResult(
            configured=True, status="error",
            error=f"{type(exc).__name__}: {exc}"[:500])
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:
                pass
