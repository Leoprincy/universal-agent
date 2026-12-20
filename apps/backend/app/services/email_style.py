"""Outbound email style gate — deterministic pre-send checks.

Cold outreach that reads like AI/template copy gets ignored or marked
as spam. These rules run in code so a model slip never reaches a
prospect: every outbound body passes ``tidy`` (safe typography fixes)
and callers can inspect ``check_style`` violations.

Rules (enforced as checks, not silent rewrites):
- no em/en dashes used as separators (the most-noticed AI tell)
- no exclamation marks
- no hype/AI-sounding phrases ("hope this finds you", "reaching out",
  "quick question", "I'd love to", ...) in body or subject
- cold emails: at most one question, within a word cap

``tidy`` only fixes typography (curly quotes, non-breaking spaces,
ellipsis character) — it never rewrites wording, so it is always safe
to apply. ``check_style`` is advisory metadata; nothing is blocked.
"""
from __future__ import annotations

import re
from typing import Optional

# Em/en dash characters between words (or standalone) — flag, don't fix.
_DASH_RE = re.compile(r"[—–]")
_EXCLAIM_RE = re.compile(r"!")

# Phrases that mark a message as template/AI/salesy. Matched
# case-insensitively as substrings.
_BANNED_PHRASES = (
    ("hope this finds you", "hope-this-finds-you"),
    ("hope you're doing well", "hope-youre-doing-well"),
    ("hope you are doing well", "hope-you-are-doing-well"),
    ("reaching out", "reaching-out"),
    ("just wanted to", "just-wanted-to"),
    ("just checking in", "just-checking-in"),
    ("quick question", "quick-question"),
    ("i'd love to", "id-love-to"),
    ("i would love to", "i-would-love-to"),
    ("great question", "great-question"),
    ("circle back", "circle-back"),
    ("touch base", "touch-base"),
    ("per my last", "per-my-last"),
    ("as per our", "as-per-our"),
    ("i completely understand", "i-completely-understand"),
    ("i hope this email", "i-hope-this-email"),
    ("don't hesitate", "dont-hesitate"),
    ("do not hesitate", "do-not-hesitate"),
    ("game changer", "game-changer"),
    ("cutting edge", "cutting-edge"),
    ("world-class", "world-class"),
    ("best-in-class", "best-in-class"),
)

_WORD_RE = re.compile(r"\S+")

# Typography normalisation — safe, meaning-preserving.
_TYPOGRAPHY = {
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u2026": "...", "\u00a0": " ", "\u2009": " ", "\u2007": " ",
    "\u200b": "", "\ufeff": "",
}
_TYPO_RE = re.compile("|".join(re.escape(k) for k in _TYPOGRAPHY))


def tidy(text: Optional[str]) -> str:
    """Normalise typography only. Never changes wording."""
    if not text:
        return text or ""
    return _TYPO_RE.sub(lambda m: _TYPOGRAPHY[m.group(0)], text)


def check_style(subject: str, body: str, *,
               cold: bool = False,
               max_words: Optional[int] = None) -> list[str]:
    """Return a list of style violation codes (empty = clean)."""
    violations: list[str] = []
    text = f"{subject or ''}\n{body or ''}"
    low = text.lower()

    if _DASH_RE.search(text):
        violations.append("em_or_en_dash")
    if _EXCLAIM_RE.search(text):
        violations.append("exclamation_mark")
    for phrase, code in _BANNED_PHRASES:
        if phrase in low:
            violations.append(f"banned_phrase:{code}")

    subj_low = (subject or "").lower()
    for phrase, code in _BANNED_PHRASES:
        if phrase in subj_low and f"subject_banned:{code}" not in violations:
            violations.append(f"subject_banned:{code}")

    if cold:
        questions = body.count("?")
        if questions > 1:
            violations.append("multiple_questions")
        cap = max_words if max_words is not None else 60
        words = len(_WORD_RE.findall(body or ""))
        if words > cap:
            violations.append(f"over_word_cap:{words}>{cap}")
    return violations
