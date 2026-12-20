"""Optional model-based refinement for unclassified replies.

Deterministic rules in ``reply_classifier.py`` always run first and stay
authoritative for machine signals (bounces, auto-submitted mail, lists)
and unambiguous keyword matches. When they fall through to the honest
``other`` fallback, this module asks the configured model provider to
re-classify the message using a fixed few-shot prompt. Supported
providers: ``ollama`` (local) and ``openai_compatible`` (any
OpenAI-style endpoint, including the Devin CLI bridge in
``scripts/devin_bridge.py`` which makes Devin the brain).

"Training" is the labelled example set in ``_EXAMPLES`` below — when a
real reply is misclassified, the fix is adding/correcting an example
(or a deterministic pattern), then re-running the accuracy script.
True weight fine-tuning is intentionally out of scope: a 4B local model
cannot be safely fine-tuned for this in the loop, and few-shot
classification keeps every decision auditable.

Safety properties:
- Only invoked for ``other`` (confidence 0.40) — never overrides a
  deterministic classification.
- Output is validated against ``CLASSES``; malformed/invalid output is
  discarded.
- Model confidence is capped at ``_CONFIDENCE_CAP`` so a chat model can
  never push a borderline reply over the auto-send threshold by itself.
- Every failure path returns ``None`` — the deterministic result stands.
- Downstream guardrails are unchanged: ``_HUMAN_REQUIRED_RE`` sensitive
  content, negative sentiment, suppression classes and send limits all
  still apply to whatever class the model returns.
"""
from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import Optional

import httpx

from app.core.config import get_settings
from app.services.email_parse import ParsedEmail
from app.services.reply_classifier import CLASSES, Classification

logger = logging.getLogger(__name__)

# Per-call timeout: an agent-backed provider (Devin bridge) can take
# minutes; a local model should answer in seconds. Use the configured
# model-call timeout, capped so a stuck provider cannot hang a poll job
# forever.
_MAX_INPUT_CHARS = 4000
# Hard cap on model-reported confidence. The auto_low_risk threshold
# defaults to 0.80, so only a confident model verdict can auto-send —
# and only for classes the deterministic pipeline already considers
# low-risk (question/not_now), with all sensitive-content guardrails
# still applied downstream.
_CONFIDENCE_CAP = Decimal("0.85")

_SYSTEM = """You classify replies to cold outreach emails sent by a business.
Choose exactly one class:

- interested: wants to learn more, asks for a demo/call, positive commitment
- question: asks for information — "how does it work", "what does it cost",
  "can you tell me more", "know more about this"
- not_now: polite deferral — not interested right now, maybe later
- wrong_person: not the right contact, or redirects to someone else
- unsubscribe: asks to stop emails, opt out, be removed
- out_of_office: away/vacation/auto-responder text
- complaint: threats, legal action, fraud accusations, anger
- objection: raises a concern about fit, an incumbent/vendor, complexity,
  trust, or need — NOT a flat refusal and NOT a money question
- other: bare greeting, unclear, off-topic, or anything you cannot place

Reply ONLY with JSON: {"class": "<class>", "confidence": <0.0-1.0>}
Rules:
- Price/cost questions are still "question" — a human reviews them anyway.
- "tell me more", "know more about this", "how does it work" → question.
- A bare greeting with no real content → other.
- "We already use X" / "how are you different" / "why would we switch"
  → objection (not other, not interested).
- Price/cost/budget concerns → question (a human reviews them anyway).
- If unsure, answer "other" with confidence <= 0.5.
"""

# Labelled few-shot examples — the "training set" for the prompt. Keep
# entries short; add real misclassified replies here over time.
_EXAMPLES = [
    ("Re: Partnership opportunity",
     "Can I know more about this?", "question", 0.8),
    ("Re: Partnership opportunity",
     "Hi, how much does it cost per month?", "question", 0.85),
    ("Re: Partnership opportunity",
     "We're not interested right now, check back next quarter.",
     "not_now", 0.85),
    ("Re: Partnership opportunity",
     "Please remove me from your mailing list.", "unsubscribe", 0.95),
    ("Re: Partnership opportunity",
     "You have the wrong person — please contact sales@other.com instead.",
     "wrong_person", 0.9),
    ("Re: Partnership opportunity",
     "I'm out of office until Monday with limited email access.",
     "out_of_office", 0.85),
    ("Re: Partnership opportunity",
     "This is a scam. I will report you to the FTC.", "complaint", 0.95),
    ("Re: Partnership opportunity",
     "This looks great, can we set up a call next week?",
     "interested", 0.9),
    ("Re: Partnership opportunity",
     "Thanks!", "other", 0.4),
    ("Re: Partnership opportunity",
     "Hello", "other", 0.4),
    ("Re: Partnership opportunity",
     "We already have a vendor for this, no need.", "objection", 0.7),
    ("Re: Partnership opportunity",
     "Interesting, but how is this different from what we already pay for?",
     "objection", 0.8),
    ("Re: Partnership opportunity",
     "Sounds complex — we don't have time to implement anything new.",
     "objection", 0.75),
    ("Re: Partnership opportunity",
     "What integrations do you support?", "question", 0.85),
]


def _few_shot_block() -> str:
    lines = ["Examples:"]
    for subject, body, klass, conf in _EXAMPLES:
        lines.append(
            f"Subject: {subject}\nBody: {body}\n"
            f'{{"class": "{klass}", "confidence": {conf}}}')
    return "\n\n".join(lines)


def _endpoint(settings) -> Optional[tuple[str, dict[str, str]]]:
    """(chat-completions URL, headers) for the configured provider.

    Supports ``ollama`` (local, /v1/chat/completions) and
    ``openai_compatible`` (any OpenAI-style endpoint — including the
    Devin CLI bridge in scripts/devin_bridge.py). ``mock`` and anything
    else returns None → deterministic classification only.
    """
    if settings.model_provider == "ollama":
        if not settings.ollama_url or not settings.ollama_model:
            return None
        return (f"{settings.ollama_url.rstrip('/')}/v1/chat/completions",
                {})
    if settings.model_provider == "openai_compatible":
        if not settings.openai_compatible_base_url or \
                not settings.openai_compatible_model:
            return None
        headers = {"Content-Type": "application/json"}
        key = settings.openai_compatible_api_key
        if key:
            headers["Authorization"] = \
                f"Bearer {key.get_secret_value()}"
        return (f"{settings.openai_compatible_base_url.rstrip('/')}"
                "/chat/completions", headers)
    return None


def refine_classification(parsed: ParsedEmail) -> Optional[Classification]:
    """Re-classify an ``other`` reply with the local model.

    Returns a Classification flagged ``model_refined`` or None when the
    model is unavailable, disabled, slow, or returns unusable output.
    """
    settings = get_settings()
    if not getattr(settings, "outreach_reply_model_enabled", True):
        return None
    endpoint = _endpoint(settings)
    if endpoint is None:
        return None
    url, headers = endpoint
    model_name = (settings.ollama_model
                  if settings.model_provider == "ollama"
                  else settings.openai_compatible_model)

    subject = (parsed.subject or "")[:500]
    body = (parsed.body_text or "")[:_MAX_INPUT_CHARS]
    if not body.strip():
        return None

    user = (f"Subject: {subject}\n\nBody: {body}\n\n"
            f"{_few_shot_block()}\n\n"
            "Now classify the message above. Reply with JSON only.")
    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": user},
        ],
        "max_tokens": 120,
        "temperature": 0.1,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    try:
        timeout = min(float(getattr(
            settings, "model_call_timeout_seconds", 300.0)), 300.0)
        resp = httpx.post(url, json=payload, headers=headers,
                          timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
    except Exception as exc:  # noqa: BLE001 — any failure keeps 'other'
        logger.info("reply model refine failed: %s", type(exc).__name__)
        return None

    try:
        parsed_out = json.loads(text)
        klass = str(parsed_out.get("class") or "").strip().lower()
        conf = float(parsed_out.get("confidence", 0.0))
    except (ValueError, TypeError, AttributeError):
        return None
    if klass not in CLASSES:
        return None
    conf = min(max(conf, 0.0), 1.0)
    capped = min(Decimal(str(conf)), _CONFIDENCE_CAP)
    flags = {"model_refined": True,
             "model": f"{settings.model_provider}:{model_name}"}
    # 'other' always requires human regardless of reported confidence.
    if klass == "other":
        capped = min(capped, Decimal("0.40"))
    return Classification(
        klass, capped,
        f"model-refined ({klass})", flags)
