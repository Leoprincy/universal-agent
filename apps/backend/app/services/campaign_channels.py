"""Stage 10 channel adapters — provider-independent send interface.

Email via SMTP (env-configured). A 'log' channel records sends without
external delivery for controlled validation. Unconfigured providers
return ok=False honestly — never fake delivery.
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Any


def _smtp_config() -> dict[str, Any] | None:
    host = os.environ.get("UGA_SMTP_HOST")
    if not host:
        return None
    from_addr = os.environ.get("UGA_SMTP_FROM")
    if not from_addr:
        return None  # Fail safely — never send from localhost placeholder
    return {
        "host": host,
        "port": int(os.environ.get("UGA_SMTP_PORT", "587")),
        "user": os.environ.get("UGA_SMTP_USER"),
        "password": os.environ.get("UGA_SMTP_PASSWORD"),
        "from": from_addr,
        "tls": os.environ.get("UGA_SMTP_TLS", "1") != "0",
    }


def channel_status(channel: str) -> dict[str, Any]:
    if channel == "email":
        cfg = _smtp_config()
        return {"channel": "email",
                "configured": cfg is not None,
                "mode": "smtp" if cfg else "unavailable",
                "note": None if cfg else "UGA_SMTP_HOST not set"}
    if channel == "log":
        return {"channel": "log", "configured": True,
                "mode": "record_only",
                "note": "records sends without external delivery"}
    return {"channel": channel, "configured": False,
            "mode": "unavailable", "note": "no adapter"}


def send(session, project_id: str, campaign, recipient) -> dict[str, Any]:
    """Attempt delivery for one recipient. Never fabricates success."""
    if campaign.channel == "log":
        return {"ok": True, "provider_message_id":
                f"log-{recipient.id[:12]}",
                "note": "recorded only — no external delivery"}
    if campaign.channel != "email":
        return {"ok": False, "error": "no_adapter"}
    cfg = _smtp_config()
    if not cfg:
        return {"ok": False, "error": "smtp_not_configured"}
    content = campaign.content or {}
    subject = content.get("subject") or campaign.name
    body = content.get("body") or ""
    to = recipient.channel_address
    if not to:
        return {"ok": False, "error": "no_address"}
    msg = EmailMessage()
    msg["From"] = cfg["from"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=30) as s:
            if cfg["tls"]:
                s.starttls()
            if cfg["user"]:
                s.login(cfg["user"], cfg["password"] or "")
            s.send_message(msg)
        return {"ok": True, "provider_message_id": None}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__[:200]}
