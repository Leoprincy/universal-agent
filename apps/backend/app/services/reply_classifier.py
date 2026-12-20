"""Deterministic reply classification for conversational outreach.

Classes: interested, question, not_now, wrong_person, unsubscribe,
out_of_office, bounce, complaint, objection, other.

Rules run first and always win for unambiguous machine signals (DSN
bounces, Auto-Submitted headers, list mail). Keyword rules cover the
rest; anything ambiguous falls back to ``other`` with low confidence so
a human reviews it. A model may refine ``other``/low-confidence cases
elsewhere — this module never calls a model itself.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional

from app.services.email_parse import ParsedEmail

CLASSES = {
    "interested", "question", "not_now", "wrong_person", "unsubscribe",
    "out_of_office", "bounce", "complaint", "objection", "other",
}

# Confidence below this always routes to a human.
LOW_CONFIDENCE = Decimal("0.55")


@dataclass
class Classification:
    klass: str
    confidence: Decimal
    reason: str
    flags: dict[str, Any] = field(default_factory=dict)

    @property
    def requires_human(self) -> bool:
        return self.confidence < LOW_CONFIDENCE or self.klass == "other"


# ── Machine-signal detectors ──────────────────────────────────────────────

_BOUNCE_FROM_RE = re.compile(
    r"(mailer[-_]?daemon|postmaster|mail delivery|delivery status)",
    re.IGNORECASE)
_BOUNCE_SUBJECT_RE = re.compile(
    r"(delivery status notification|undeliverable|returned mail|"
    r"delivery failure|mail delivery failed|failure notice)",
    re.IGNORECASE)
_DSN_CONTENT_RE = re.compile(
    r"(report-type=delivery-status|final-recipient|action:\s*failed|"
    r"diagnostic-code)", re.IGNORECASE)
_OOO_SUBJECT_RE = re.compile(
    r"(out of (the )?office|automatic reply|auto[- ]?reply|away from|"
    r"on vacation|on leave|limited access to email|"
    r"currently away|out till|back on monday|back in office)",
    re.IGNORECASE)
_AUTO_LIST_RE = re.compile(
    r"(unsubscribe|opt[- ]?out|remove me|stop (emailing|sending|contacting)|"
    r"do not contact|don'?t contact|take me off|opt me out|"
    r"remove (my|this) (email|address)|never contact)",
    re.IGNORECASE)
_COMPLAINT_RE = re.compile(
    r"(lawyer|attorney|sue|legal action|fraud|scam|"
    r"report (you|this|it) to|reporting (you|this|it)|"
    r"this is (a )?(spam|scam|fraud)|marked? (this |it )?as spam|"
    r"you('re| are) spam|spam (email|mail|message)|"
    r"unsolicited (email|mail|message)|"
    r"better business bureau|\bbb\b|ftc\b|"
    r"cease and desist|harassment|"
    r"i will (report|sue|contact my lawyer)|"
    r"i'?m (going to |gonna )?report|"
    r"unacceptable|ridiculous|disgusting|appalling)",
    re.IGNORECASE)
_WRONG_PERSON_RE = re.compile(
    r"(wrong person|not the (right|correct) person|"
    r"you('ve| have) (the )?wrong|"
    r"(please )?(contact|reach|email|write) (to )?"
    r"[\w.\-]+@[\w.\-]+ instead|"
    r"i('m| am) not the (right|person|one)|"
    r"this (isn'?t|is not) (for|the) (me|person)|"
    r"forward(ed|ing)? (this|it) to|"
    r"you should (contact|reach out to|speak (with|to))|"
    r"i don'?t handle|not my (department|job|role|area)|"
    r"wrong (department|team|division))",
    re.IGNORECASE)
_NOT_NOW_RE = re.compile(
    r"(not (right )?now|not at this time|maybe later|"
    r"check back (in|later)|try again (in|later)|"
    r"next (quarter|month|year|week)|"
    r"in a few (weeks|months)|some other time|"
    r"not interested (right )?now|circle back|"
    r"touch base (in|later|again)|revisit (this|it) later|"
    r"call me (back )?(in|later)|call (us )?(back )?(in|later)|"
    r"get back to (me|us) (in|later)|"
    r"reach out (again )?(in|next|later)|"
    r"too busy|all set for now|swamped|heads? down|underwater|"
    r"not interested (right )?now|not right now|"
    r"we'?re? (all )?set (for now)?|pass for now)",
    re.IGNORECASE)
_INTERESTED_RE = re.compile(
    r"(\binterested\b|\byes\b|sounds good|let'?s talk|"
    r"tell me more|send (me )?more (info|information|details)|"
    r"please send|i'?d like to|we'?d like to|"
    r"happy to (chat|talk|learn)|sounds interesting|"
    r"book a (call|demo|meeting)|schedule a (call|demo|meeting)|"
    r"set up a (call|demo|meeting)|"
    r"go ahead and (send|share)|sounds great|"
    r"count me in|sign me up|i'?m in\b|"
    r"this is (exactly|precisely) what|"
    r"we (are|'re) (looking|interested)|"
    r"please (do )?(send|share|tell)|"
    r"can you tell me more|more information please|"
    r"can we talk|can we (chat|meet|connect)|"
    r"i'?d love (a |to )?(demo|see|hear|learn)|love a demo|"
    r"send (me )?pricing|send pricing|pricing (info|details)|"
    r"i'?ll decide|we'?re in\b|count us in|"
    r"sounds (great|good|useful|perfect)|"
    r"this (is|looks) (great|useful|interesting|exactly))",
    re.IGNORECASE)
_QUESTION_RE = re.compile(r"\?|^(what|how|when|where|which|who|why|can|could|"
                          r"does|do|is|are|will|would)\b", re.IGNORECASE)
_NEGATIVE_DECLINE_RE = re.compile(
    r"(not interested|no thanks|no thank you|we'?re? (all )?set|"
    r"pass on this|not a (good )?fit|doesn'?t fit|"
    r"already (have|use|work with)|we (use|have) [\w ]+ already|"
    r"no longer (need|looking)|stop (emailing|sending)|"
    r"remove me|do not contact|don'?t contact|"
    r"take me off|opt out|unsubscribe|"
    r"not for us|not something we)",
    re.IGNORECASE)
_SARCASTIC_POSITIVE_RE = re.compile(
    r"(yeah right|sure,? (because|jan)|oh great,? (another|just what)|"
    r"wow,? (great|amazing|awesome)|"
    r"can'?t wait (NOT|not)|"
    r"thanks? (but|for nothing)|"
    r"as if (i|we) (would|could)|"
    r"how delightful|how thoughtful|how kind|"
    r"how very (kind|thoughtful|generous)|"
    r"brilliant,? (sarcasm|not))",
    re.IGNORECASE)

# Objections — concerns about fit, incumbents, complexity, trust.
# Deliberately excludes money terms (price/budget/cost) and hard
# declines: those stay with the human-required path downstream.
_OBJECTION_RES: dict[str, re.Pattern] = {
    "competitor": re.compile(
        r"(already (use|have|work with|pay for)|we use [\w .&'-]+|"
        r"current (provider|vendor|tool|solution|agency)|"
        r"incumbent|switching (cost|is|would)|migration|"
        r"contract (with|until)|locked (in|into)|"
        r"happy with (our|the|what we have))",
        re.IGNORECASE),
    "complexity": re.compile(
        r"(too complicated|complicated|complex|difficult to (use|learn|set ?up)|"
        r"learning curve|no time to (learn|implement|set ?up)|"
        r"implementation (is |looks )?(hard|complex|long)|"
        r"won'?t have time|bandwidth|"
        r"does it integrate|integration (with|into)|"
        r"works with (our|we use))",
        re.IGNORECASE),
    "fit": re.compile(
        r"(not (a )?(good )?fit|doesn'?t fit|not for us|"
        r"not something we|wrong (industry|market|stage)|"
        r"too (small|big|early|early-stage)|we'?re too|"
        r"different (business|model|needs))",
        re.IGNORECASE),
    "trust": re.compile(
        r"(who are you|are you (legit|real|trusted)|scam\?|"
        r"how do i know|prove (it|yourself)|references|"
        r"case stud|testimonial|guarantee|"
        r"not sure (i|we) (trust|believe))",
        re.IGNORECASE),
    "need": re.compile(
        r"(don'?t see the (need|value|point)|"
        r"why would we|what'?s in it for|"
        r"not sure (it|this) (helps|works) for us|"
        r"convince me|make the case|"
        r"is this (really |actually )?(for|relevant to) us)",
        re.IGNORECASE),
}

# Hard declines must never be softened into an objection reply.
_OBJECTION_BLOCK_RE = re.compile(
    r"(not interested|no thanks|no thank you|we'?re? (all )?set|"
    r"pass on this|unsubscribe|opt out|remove me|"
    r"don'?t contact|do not contact|stop (emailing|sending))",
    re.IGNORECASE)

# Money-adjacent objections still route to a human (price is sensitive).
_OBJECTION_MONEY_RE = re.compile(
    r"(price|pricing|cost|expensive|cheap|afford|budget|"
    r"how much|\$|€|£|₹|discount|cheaper|free\b)",
    re.IGNORECASE)


def _objection_type(text: str) -> Optional[str]:
    """Sub-classify an objection for tailored handling."""
    for name, rx in _OBJECTION_RES.items():
        if rx.search(text):
            return name
    return "general"


def _is_objection(combined: str) -> Optional[str]:
    """Return objection subtype when the text is a genuine objection."""
    if _OBJECTION_BLOCK_RE.search(combined):
        return None
    if _OBJECTION_MONEY_RE.search(combined):
        return None  # money objections stay human-required downstream
    for rx in _OBJECTION_RES.values():
        if rx.search(combined):
            return _objection_type(combined)
    return None


# Auto-responders / bulk mail markers (loop guard + do-not-engage).
_BULK_PRECEDENCE_RE = re.compile(r"(bulk|list|junk)", re.IGNORECASE)


def _auto_generated_flags(email: ParsedEmail) -> dict[str, Any]:
    flags: dict[str, Any] = {}
    auto = (email.auto_submitted or "").strip().lower()
    if auto and auto != "no":
        flags["auto_submitted"] = auto
    for h in ("X-Autoreply", "X-Autorespond"):
        if h in email.auto_reply_headers:
            flags[h.lower()] = email.auto_reply_headers[h]
    if email.precedence and _BULK_PRECEDENCE_RE.search(email.precedence):
        flags["precedence_bulk"] = email.precedence
    if email.list_id:
        flags["mailing_list"] = email.list_id
    flags["auto_generated"] = bool(flags)
    return flags


def _is_bounce(email: ParsedEmail) -> Optional[str]:
    sender = (email.from_address or "").lower()
    subj = (email.subject or "")
    body_head = (email.body_text or "")[:2000]
    if _BOUNCE_FROM_RE.search(sender):
        return "bounce_sender"
    if email.auto_submitted and email.auto_submitted.strip().lower() != "no":
        if _BOUNCE_SUBJECT_RE.search(subj) or _DSN_CONTENT_RE.search(body_head):
            return "dsn_headers"
    if _BOUNCE_SUBJECT_RE.search(subj) and (
            _DSN_CONTENT_RE.search(body_head)
            or "mailer-daemon" in sender or "postmaster" in sender):
        return "bounce_subject_dsn"
    if _DSN_CONTENT_RE.search(body_head) and (
            "mailer-daemon" in sender or "postmaster" in sender
            or "delivery" in subj.lower()):
        return "dsn_body"
    return None


def classify_reply(email: ParsedEmail) -> Classification:
    """Classify one parsed inbound message. Deterministic only."""
    flags = _auto_generated_flags(email)
    text = email.body_text or ""
    subj = email.subject or ""
    combined = f"{subj}\n{text}"
    sender = (email.from_address or "").lower()

    # 1. Bounces — machine-generated delivery failures.
    bounce_why = _is_bounce(email)
    if bounce_why:
        return Classification("bounce", Decimal("0.98"),
                              f"bounce detected ({bounce_why})", flags)

    # 2. Out-of-office / auto-responders — do nothing, never engage.
    if flags.get("auto_submitted") or "x-autoreply" in flags \
            or "x-autorespond" in flags:
        if _OOO_SUBJECT_RE.search(combined) or \
                re.search(r"(out of office|automatic reply|away|"
                          r"vacation|limited access|auto-?reply)",
                          combined, re.IGNORECASE):
            return Classification("out_of_office", Decimal("0.95"),
                                  "auto-submitted out-of-office", flags)
        # Other auto-generated mail (vacation responders, ticket
        # systems): classify 'other' but flag so no reply is sent.
        return Classification("other", Decimal("0.90"),
                              "auto-generated message — no engagement",
                              flags)

    # 3. Mailing-list / bulk precedence — never reply to lists.
    if flags.get("mailing_list") or flags.get("precedence_bulk"):
        return Classification("other", Decimal("0.85"),
                              "mailing list / bulk precedence", flags)

    # 4. Unsubscribe / opt-out language.
    if _AUTO_LIST_RE.search(combined):
        return Classification("unsubscribe", Decimal("0.95"),
                              "unsubscribe/opt-out language", flags)

    # 5. Complaints — legal threats, fraud accusations, abuse.
    if _COMPLAINT_RE.search(combined):
        return Classification("complaint", Decimal("0.90"),
                              "complaint/legal-threat language", flags)

    # 6. Wrong person.
    if _WRONG_PERSON_RE.search(combined):
        return Classification("wrong_person", Decimal("0.85"),
                              "wrong-person redirect", flags)

    # 7. Not now — deferral, timing, "call me later". Strong interest
    #    language without decline words wins over a timing phrase
    #    ("I'd love a demo next week" is interest, not deferral).
    if _NOT_NOW_RE.search(combined):
        if _INTERESTED_RE.search(combined) and not \
                _NEGATIVE_DECLINE_RE.search(combined):
            pass  # fall through to the interested check below
        # A decline that also asks for later contact stays not_now.
        elif _NEGATIVE_DECLINE_RE.search(combined) and not re.search(
                r"(later|again|next|soon|quarter|month|call me|now|"
                r"currently|at the moment|this (week|month|quarter)|"
                r"for now|right now)",
                combined, re.IGNORECASE):
            pass  # hard decline without deferral → falls to 'other'
        else:
            return Classification("not_now", Decimal("0.80"),
                                  "deferral/timing language", flags)

    # 8. Objections — concerns about fit/incumbent/complexity/trust.
    #    Checked before the decline fallback because objection phrasing
    #    often overlaps decline vocabulary ("we already use X").
    obj = _is_objection(combined)
    if obj:
        return Classification("objection", Decimal("0.80"),
                              f"objection:{obj}",
                              {**flags, "objection_type": obj})

    # 9. Hard declines without deferral or opt-out words → other
    #    (negative sentiment is still routed to a human downstream).
    if _NEGATIVE_DECLINE_RE.search(combined):
        return Classification("other", Decimal("0.60"),
                              "decline language — human review", flags)

    # 10. Sarcasm guard — 'yeah right', 'oh great' must not read as
    #    positive interest even when they contain 'great'.
    if _SARCASTIC_POSITIVE_RE.search(combined):
        return Classification("other", Decimal("0.55"),
                              "possible sarcasm — human review", flags)

    # 11. Interested.
    if _INTERESTED_RE.search(combined):
        return Classification("interested", Decimal("0.85"),
                              "interest language", flags)

    # 12. Questions — explicit '?' or leading question words.
    if _QUESTION_RE.search(combined.strip()):
        return Classification("question", Decimal("0.75"),
                              "question form", flags)

    # 13. Fallback — honest 'other', low confidence → human.
    return Classification("other", Decimal("0.40"),
                          "no deterministic rule matched", flags)
