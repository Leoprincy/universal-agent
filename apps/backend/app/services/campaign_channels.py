"""Stage 10/22 channel adapters — provider-independent send interface.

Adapters implement a small interface::

    class ChannelAdapter:
        name: str
        def configured(self) -> bool: ...
        def send(self, *, to: str, subject: str, body: str,
                 extra_headers: dict | None = None) -> dict: ...
        def fetch_replies(self) -> list: ...   # optional; default []

``send(session, project_id, campaign, recipient)`` and
``channel_status(channel)`` keep their Stage 10 signatures so existing
campaign flows are unchanged. Email delivery is SMTP (env-configured);
``log`` records sends without external delivery; ``sms`` is a stub that
fails closed with ``not_configured`` until UGA_SMS_* settings exist.
Unconfigured providers return ok=False honestly — never fake delivery.

Extension point: WhatsApp (and any future channel) is added by
implementing ChannelAdapter, registering it in ADAPTERS, and adding the
channel name to the campaign ``channel`` vocabulary — no other changes
are required. WhatsApp is intentionally NOT implemented.
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Any, Optional, Protocol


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


class ChannelAdapter(Protocol):
    """Minimal channel contract. ``fetch_replies`` is optional — only
    channels that can read inbound traffic implement it."""

    name: str

    def configured(self) -> bool: ...

    def send(self, *, to: str, subject: str, body: str,
             extra_headers: Optional[dict[str, str]] = None) -> dict[str, Any]: ...

    def fetch_replies(self) -> list[Any]:
        return []


class EmailAdapter:
    """SMTP email adapter. Mirrors the historical send() behaviour."""

    name = "email"

    def configured(self) -> bool:
        return _smtp_config() is not None

    def send(self, *, to: str, subject: str, body: str,
             extra_headers: Optional[dict[str, str]] = None) -> dict[str, Any]:
        cfg = _smtp_config()
        if not cfg:
            return {"ok": False, "error": "smtp_not_configured"}
        if not to:
            return {"ok": False, "error": "no_address"}
        msg = EmailMessage()
        msg["From"] = cfg["from"]
        msg["To"] = to
        msg["Subject"] = subject
        # Unique RFC Message-ID so inbound replies can be thread-matched.
        import uuid
        msg["Message-ID"] = f"<uga-{uuid.uuid4().hex}@{cfg['host']}>"
        for key, value in (extra_headers or {}).items():
            msg[key] = value
        msg.set_content(body)
        try:
            with smtplib.SMTP(cfg["host"], cfg["port"], timeout=30) as s:
                if cfg["tls"]:
                    s.starttls()
                if cfg["user"]:
                    s.login(cfg["user"], cfg["password"] or "")
                s.send_message(msg)
            return {"ok": True, "provider_message_id": None,
                    "message_id": msg["Message-ID"]}
        except Exception as exc:
            return {"ok": False, "error": type(exc).__name__[:200]}


class LogAdapter:
    """Record-only channel for controlled validation — no delivery."""

    name = "log"

    def configured(self) -> bool:
        return True

    def send(self, *, to: str, subject: str, body: str,
             extra_headers: Optional[dict[str, str]] = None) -> dict[str, Any]:
        return {"ok": True, "provider_message_id": "log-recorded",
                "note": "recorded only — no external delivery"}


class SmsAdapter:
    """SMS stub — India DLT schema only, no provider implemented.

    Configuration schema (all optional, env-only):
      UGA_SMS_SENDER_ID    — DLT-registered sender/header ID
      UGA_SMS_TEMPLATE_ID  — DLT-registered template ID
      UGA_SMS_ENTITY_ID    — DLT principal entity ID
      UGA_SMS_API_URL      — provider endpoint (future)
      UGA_SMS_API_KEY      — provider credential (SecretStr, future)

    Until a provider is implemented every send fails closed with
    ``not_configured`` — never fakes delivery.
    """

    name = "sms"

    def configured(self) -> bool:
        """DLT fields present? Even then there is no provider, so sends
        still fail closed — this only reports schema completeness."""
        from app.core.config import get_settings
        s = get_settings()
        return bool(s.sms_sender_id and s.sms_template_id
                    and s.sms_entity_id and s.sms_api_url)

    def send(self, *, to: str, subject: str, body: str,
             extra_headers: Optional[dict[str, str]] = None) -> dict[str, Any]:
        return {"ok": False, "error": "not_configured",
                "note": "sms adapter is a stub — no provider implemented"}


# Channel registry. WhatsApp extension point: add a WhatsAppAdapter here
# and extend the campaign channel vocabulary — nothing else to change.
ADAPTERS: dict[str, ChannelAdapter] = {
    "email": EmailAdapter(),
    "log": LogAdapter(),
    "sms": SmsAdapter(),
}


def get_adapter(channel: str) -> Optional[ChannelAdapter]:
    return ADAPTERS.get(channel)


def channel_status(channel: str) -> dict[str, Any]:
    adapter = ADAPTERS.get(channel)
    if adapter is None:
        return {"channel": channel, "configured": False,
                "mode": "unavailable", "note": "no adapter"}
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
    if channel == "sms":
        return {"channel": "sms", "configured": adapter.configured(),
                "mode": "stub",
                "note": "DLT schema only — no provider implemented; "
                        "set UGA_SMS_* to configure"}
    return {"channel": channel, "configured": adapter.configured(),
            "mode": "unavailable", "note": "no adapter"}


def send(session, project_id: str, campaign, recipient,
         extra_headers: Optional[dict[str, str]] = None,
         body_suffix: str = "") -> dict[str, Any]:
    """Attempt delivery for one recipient. Never fabricates success."""
    if campaign.channel == "log":
        return {"ok": True, "provider_message_id":
                f"log-{recipient.id[:12]}",
                "message_id": None,
                "note": "recorded only — no external delivery"}
    adapter = ADAPTERS.get(campaign.channel)
    if adapter is None:
        return {"ok": False, "error": "no_adapter"}
    content = campaign.content or {}
    body = (content.get("body") or "") + body_suffix
    # Typography tidy — safe normalisation, never rewrites wording.
    from app.services import email_style
    body = email_style.tidy(body)
    return adapter.send(
        to=recipient.channel_address or "",
        subject=content.get("subject") or campaign.name,
        body=body,
        extra_headers=extra_headers,
    )
