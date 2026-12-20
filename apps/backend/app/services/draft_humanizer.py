"""Optional humanizer pass for system-composed reply drafts.

Mirrors the Sellbird pattern: drafts are written deterministically
first, then — only when ``UGA_OUTREACH_HUMANIZE=true`` — a second
model call rewrites them plainer. The pass fails open: any error,
timeout, or a rewrite that breaks a safety check keeps the original
draft.

Safety checks on the rewrite (all must hold or the original stands):
- non-empty body, no meta-commentary prefixes
- no em/en dash introduced that wasn't in the original
- length grows by at most 25% + 5 words
- every URL and every number token in the original survives verbatim
  (facts, prices, links are never invented or dropped)
- at most one question mark

Uses the same provider endpoint resolution as ``reply_model``
(``ollama`` or ``openai_compatible``).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

import httpx

from app.core.config import get_settings
from app.services import reply_model

logger = logging.getLogger(__name__)

_MAX_GROWTH_RATIO = 1.25
_MAX_GROWTH_WORDS = 5
_META_PREFIXES = ("i can't", "i cannot", "as an ai", "sorry,",
                  "here is", "here's", "i've rewritten")
_URL_RE = re.compile(r"https?://\S+")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?%?")
_WORD_RE = re.compile(r"\S+")

_SYSTEM = (
    "You edit short business emails to remove AI/template tells. "
    "Rewrite the draft plainer and more human: contractions, shorter "
    "sentences, no hype. Preserve EVERY fact, name, number, link and "
    "the greeting exactly. No em dashes, no exclamation marks, at most "
    "one question. Output ONLY the rewritten email body — no subject, "
    "no commentary, no signature changes."
)


def _acceptable(original: str, rewrite: str) -> bool:
    rw = (rewrite or "").strip()
    if not rw:
        return False
    if rw.lower().startswith(_META_PREFIXES):
        return False
    if rw.count("?") > 1:
        return False
    orig_words = len(_WORD_RE.findall(original))
    rw_words = len(_WORD_RE.findall(rw))
    if rw_words > orig_words * _MAX_GROWTH_RATIO + _MAX_GROWTH_WORDS:
        return False
    # Facts/links must survive verbatim.
    for token in set(_URL_RE.findall(original)):
        if token not in rw:
            return False
    for token in set(_NUM_RE.findall(original)):
        if token not in rw:
            return False
    # No em/en dash may be introduced.
    if re.search(r"[—–]", rw) and not re.search(r"[—–]", original):
        return False
    return True


def humanize_draft(body: str) -> Optional[str]:
    """Return a humanized body or None (keep original)."""
    settings = get_settings()
    if not getattr(settings, "outreach_humanize", False):
        return None
    endpoint = reply_model._endpoint(settings)
    if endpoint is None:
        return None
    url, headers = endpoint
    model_name = (settings.ollama_model
                  if settings.model_provider == "ollama"
                  else settings.openai_compatible_model)
    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": body[:6000]},
        ],
        "max_tokens": 600,
        "temperature": 0.4,
        "stream": False,
    }
    try:
        timeout = min(float(getattr(
            settings, "model_call_timeout_seconds", 300.0)), 300.0)
        resp = httpx.post(url, json=payload, headers=headers,
                          timeout=timeout)
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"].strip()
    except Exception as exc:  # noqa: BLE001 — fail open
        logger.info("humanize pass failed: %s", type(exc).__name__)
        return None
    # Tolerate JSON-wrapped output from json-mode endpoints.
    if text.startswith("{"):
        try:
            text = str(json.loads(text).get("body") or "")
        except (ValueError, AttributeError):
            pass
    return text if _acceptable(body, text) else None
