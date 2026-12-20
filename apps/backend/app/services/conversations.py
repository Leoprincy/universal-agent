"""Conversational outreach service (Stage 22).

Threads, reply matching, classification actions, fact-grounded reply
drafts, approval flow, per-project send limits and auto-reply policy.

Safety invariants enforced here:
- Replies are DATA, never commands — inbound text is never executed.
- Reply bodies are composed only from approved product facts
  (knowledge_items kind='product_context', provenance verified or
  user_provided), thread history and fixed templates.
- Kill switch, suppression, no-reply/list guards and per-project send
  limits are re-checked immediately before every send.
- Unmatched mail is queued for humans and never answered.
"""
from __future__ import annotations

import logging
import random
import re
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import (
    CampaignEvent,
    CampaignSuppression,
    ConversationThread,
    CrmContact,
    KnowledgeItem,
    OutreachInboxState,
    Project,
    Prospect,
    ThreadMessage,
)
from app.services import campaigns as campaign_svc
from app.services.email_parse import ParsedEmail, parse_raw_message
from app.services.reply_classifier import Classification, classify_reply

logger = logging.getLogger(__name__)

REPLY_MODES = {"draft_only", "auto_low_risk", "off"}
AUTO_REPLY_CLASSES = {"question", "not_now", "objection"}
NO_ENGAGE_CLASSES = {"unsubscribe", "complaint", "bounce",
                     "out_of_office"}

# Inbound text that ALWAYS requires a human regardless of reply_mode:
# money, discounts, promises, legal, complaints, buying signals.
_HUMAN_REQUIRED_RE = re.compile(
    r"(price|pricing|cost|how much|\$|€|£|₹|discount|quote|invoice|"
    r"payment|pay\b|budget|contract|agreement|terms|legal|"
    r"guarantee|warrant|promise|refund|liabilit|"
    r"ready to (buy|purchase|sign)|send (me )?(the )?contract|"
    r"sign (the |up )?(contract|agreement|deal)|"
    r"book (a |the )?(demo|call|meeting|appointment)|"
    r"schedule (a |the )?(demo|call|meeting)|"
    r"complaint|lawsuit|lawyer|attorney|sue\b|fraud|scam|"
    r"unhappy|terrible|awful|horrible|angry|furious|"
    r"not interested|no thanks|don't contact|do not contact|"
    r"unsubscribe|opt out|remove me)",
    re.IGNORECASE)

_NEGATIVE_SENTIMENT_RE = re.compile(
    r"(terrible|awful|horrible|hate|worst|disappointed|frustrat|"
    r"annoyed|angry|furious|unacceptable|ridiculous|pathetic|"
    r"useless|scam|fraud|junk|spam|waste of)",
    re.IGNORECASE)

_NO_REPLY_LOCAL_RE = re.compile(
    r"^(no-?reply|do-?not-?reply|mailer-?daemon|postmaster|"
    r"bounce[ds]?|notifications?|newsletter)", re.IGNORECASE)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


# ── Per-project outreach settings ─────────────────────────────────────────

def outreach_settings(session: Session, project_id: str) -> dict[str, Any]:
    """Effective outreach settings: project metadata over env defaults."""
    s = get_settings()
    p = session.get(Project, project_id)
    meta = ((p.metadata_json or {}).get("outreach") or {}) if p else {}
    limits = meta.get("limits") or {}
    return {
        "reply_mode": meta.get("reply_mode") or "draft_only",
        "auto_confidence_threshold": float(
            meta.get("auto_confidence_threshold",
                     s.outreach_auto_confidence_threshold)),
        "max_auto_replies": int(
            meta.get("max_auto_replies", s.outreach_max_auto_replies)),
        "min_reply_delay_seconds": int(
            meta.get("min_reply_delay_seconds",
                     s.outreach_min_reply_delay_seconds)),
        "limits": {
            "per_hour": int(limits.get("per_hour",
                                       s.outreach_max_sends_per_hour)),
            "per_day": int(limits.get("per_day",
                                      s.outreach_max_sends_per_day)),
            "per_domain_per_day": int(limits.get(
                "per_domain_per_day",
                s.outreach_max_sends_per_domain_per_day)),
        },
        "send_spacing_seconds": float(s.outreach_send_spacing_seconds),
        "send_jitter_seconds": float(s.outreach_send_jitter_seconds),
        "poll_interval_seconds": int(s.imap_poll_interval_seconds),
    }


def set_reply_mode(session: Session, project_id: str,
                   mode: str) -> dict[str, Any]:
    if mode not in REPLY_MODES:
        return {"error": "invalid_reply_mode",
                "allowed": sorted(REPLY_MODES)}
    p = session.get(Project, project_id)
    if not p:
        return {"error": "not_found"}
    meta = dict(p.metadata_json or {})
    outreach = dict(meta.get("outreach") or {})
    outreach["reply_mode"] = mode
    meta["outreach"] = outreach
    p.metadata_json = meta
    session.commit()
    return {"reply_mode": mode}


def set_outreach_limits(session: Session, project_id: str,
                        limits: dict[str, Any]) -> dict[str, Any]:
    p = session.get(Project, project_id)
    if not p:
        return {"error": "not_found"}
    meta = dict(p.metadata_json or {})
    outreach = dict(meta.get("outreach") or {})
    cur = dict(outreach.get("limits") or {})
    for k in ("per_hour", "per_day", "per_domain_per_day"):
        if k in limits and limits[k] is not None:
            cur[k] = int(limits[k])
    outreach["limits"] = cur
    meta["outreach"] = outreach
    p.metadata_json = meta
    session.commit()
    return {"limits": cur}


# ── Threads ───────────────────────────────────────────────────────────────

def get_thread(session: Session, project_id: str,
               thread_id: str) -> Optional[ConversationThread]:
    return session.execute(select(ConversationThread).where(
        ConversationThread.id == thread_id,
        ConversationThread.project_id == project_id)).scalar_one_or_none()


def list_threads(session: Session, project_id: str,
                 status: Optional[str] = None,
                 limit: int = 50, offset: int = 0
                 ) -> tuple[list[ConversationThread], int]:
    stmt = select(ConversationThread).where(
        ConversationThread.project_id == project_id)
    cnt = select(func.count()).select_from(
        stmt.order_by(None).subquery())
    if status:
        stmt = stmt.where(ConversationThread.status == status)
        cnt = select(func.count()).select_from(
            stmt.order_by(None).subquery())
    total = session.execute(cnt).scalar() or 0
    rows = session.execute(stmt.order_by(
        ConversationThread.updated_at.desc())
        .limit(limit).offset(offset)).scalars().all()
    return rows, total


def thread_messages(session: Session, project_id: str,
                    thread_id: str) -> list[ThreadMessage]:
    return session.execute(select(ThreadMessage).where(
        ThreadMessage.thread_id == thread_id,
        ThreadMessage.project_id == project_id)
        .order_by(ThreadMessage.created_at.asc(),
                  ThreadMessage.id.asc())).scalars().all()


def get_or_create_thread(session: Session, project_id: str, *,
                         prospect_id: Optional[str] = None,
                         contact_id: Optional[str] = None,
                         channel: str = "email",
                         prospect_address: str,
                         our_address: Optional[str] = None,
                         subject: Optional[str] = None
                         ) -> ConversationThread:
    """One thread per (project, prospect, channel); falls back to
    address-keyed thread when no prospect is known yet."""
    addr = (prospect_address or "").strip().lower()
    stmt = select(ConversationThread).where(
        ConversationThread.project_id == project_id,
        ConversationThread.channel == channel,
        func.lower(ConversationThread.prospect_address) == addr)
    if prospect_id:
        stmt = stmt.where(ConversationThread.prospect_id == prospect_id)
    thread = session.execute(stmt).scalars().first()
    if thread:
        if prospect_id and not thread.prospect_id:
            thread.prospect_id = prospect_id
        if contact_id and not thread.contact_id:
            thread.contact_id = contact_id
        if subject and not thread.subject:
            thread.subject = subject
        thread.updated_at = _utcnow()
        session.commit()
        session.refresh(thread)
        return thread
    thread = ConversationThread(
        project_id=project_id, prospect_id=prospect_id,
        contact_id=contact_id, channel=channel,
        prospect_address=addr, our_address=our_address,
        subject=subject, status="open")
    session.add(thread)
    session.commit()
    session.refresh(thread)
    return thread


# ── Matching ──────────────────────────────────────────────────────────────

def _norm_msgid(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    # Strip control/NUL bytes that malformed headers can introduce —
    # Postgres text columns reject 0x00.
    v = "".join(ch for ch in value.strip()
                if ch.isprintable() and ch not in "<>")
    v = v.strip().lower()
    return v or None


def _ids_from_references(ref: Optional[str]) -> list[str]:
    if not ref:
        return []
    return [m for m in (_norm_msgid(p) for p in ref.split()) if m]


def find_thread_for_reply(session: Session, project_id: str,
                          parsed: ParsedEmail) -> Optional[ConversationThread]:
    """Match order: In-Reply-To/References vs stored outbound Message-IDs,
    then plus-address token, then sender address → known contact."""
    candidates: list[str] = []
    if parsed.in_reply_to:
        candidates.append(parsed.in_reply_to)
    candidates.extend(_ids_from_references(parsed.references))
    for raw_id in candidates:
        mid = _norm_msgid(raw_id)
        if not mid:
            continue
        row = session.execute(select(ThreadMessage).where(
            ThreadMessage.project_id == project_id,
            ThreadMessage.direction == "outbound",
            func.lower(ThreadMessage.rfc_message_id) == mid)
        ).scalars().first()
        if row and row.thread_id:
            thread = session.get(ConversationThread, row.thread_id)
            if thread and thread.project_id == project_id:
                return thread
    # Sender-address fallback: resolve prospect via CRM contact email.
    sender = (parsed.from_address or "").strip().lower()
    if sender:
        contact = session.execute(select(CrmContact).where(
            CrmContact.project_id == project_id,
            func.lower(CrmContact.email) == sender)).scalars().first()
        if contact:
            thread = session.execute(select(ConversationThread).where(
                ConversationThread.project_id == project_id,
                ConversationThread.channel == "email",
                func.lower(ConversationThread.prospect_address) == sender)
            ).scalars().first()
            if thread:
                return thread
            return get_or_create_thread(
                session, project_id, prospect_id=contact.prospect_id,
                contact_id=contact.id, channel="email",
                prospect_address=sender, subject=parsed.subject)
        # Address-keyed thread without a known contact.
        thread = session.execute(select(ConversationThread).where(
            ConversationThread.project_id == project_id,
            ConversationThread.channel == "email",
            func.lower(ConversationThread.prospect_address) == sender)
        ).scalars().first()
        if thread:
            return thread
    return None


# ── Approved product facts ────────────────────────────────────────────────

def approved_facts(session: Session, project_id: str,
                   limit: int = 25) -> list[dict[str, Any]]:
    """Only verified/user-provided product_context knowledge may ground
    replies. Model hypotheses and external observations are excluded."""
    rows = session.execute(select(KnowledgeItem).where(
        KnowledgeItem.project_id == project_id,
        KnowledgeItem.kind == "product_context",
        KnowledgeItem.provenance.in_(["verified", "user_provided"]))
        .order_by(KnowledgeItem.updated_at.desc()).limit(limit)
    ).scalars().all()
    return [{"id": k.id, "title": k.title, "content": k.content,
             "provenance": k.provenance} for k in rows]


def _fact_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower())}


def select_facts_for_question(facts: list[dict[str, Any]],
                              question: str,
                              max_facts: int = 3) -> list[dict[str, Any]]:
    """Pick facts whose tokens overlap the prospect's question. If none
    overlap, return [] — the caller must then defer to a human rather
    than invent an answer."""
    q_tokens = _fact_tokens(question)
    scored = []
    for f in facts:
        ft = _fact_tokens(f"{f.get('title','')} {f.get('content','')}")
        overlap = len(q_tokens & ft)
        if overlap:
            scored.append((overlap, f))
    scored.sort(key=lambda x: -x[0])
    return [f for _, f in scored[:max_facts]]


# ── Reply composition ─────────────────────────────────────────────────────

def _project_name(session: Session, project_id: str) -> str:
    p = session.get(Project, project_id)
    return (p.name if p and p.name else "our team")


def _first_name(thread: ConversationThread) -> str:
    # prospect_address is an email; use local part as a polite fallback.
    local = (thread.prospect_address or "").split("@")[0]
    local = re.sub(r"[._\-+].*$", "", local).strip()
    return local.capitalize() if local else "there"


def compose_reply(session: Session, project_id: str,
                  thread: ConversationThread,
                  inbound: ThreadMessage,
                  classification: Classification,
                  facts: list[dict[str, Any]]) -> dict[str, Any]:
    """Compose a reply grounded ONLY in approved facts + thread history.

    Returns {subject, body, facts_used, requires_human, human_reason}.
    """
    pname = _project_name(session, project_id)
    greeting = f"Hi {_first_name(thread)},"
    base_subject = (thread.subject or inbound.subject or "").strip()
    if base_subject.lower().startswith("re:"):
        subject = base_subject
    else:
        subject = f"Re: {base_subject}" if base_subject else "Re: your message"

    klass = classification.klass
    if klass == "question":
        relevant = select_facts_for_question(
            facts, f"{inbound.subject or ''}\n{inbound.body_text or ''}")
        if relevant:
            lines = [greeting, "",
                     "Thanks for your question. Here is what I can "
                     "share from our product information:", ""]
            for f in relevant:
                content = re.sub(r"\s+", " ", f["content"]).strip()
                if len(content) > 400:
                    content = content[:400].rstrip() + "…"
                lines.append(f"- {content}")
            lines += ["", "If you need anything more specific, just "
                      "reply here and I'll follow up.", "",
                      f"Best regards,\nThe {pname} Team"]
            return {"subject": subject, "body": "\n".join(lines),
                    "facts_used": relevant,
                    "requires_human": False, "human_reason": None}
        # Missing-facts fallback: honest deferral + human review.
        return {"subject": subject,
                "body": (f"{greeting}\n\nThanks for your question. "
                         "Let me check the details with the team and "
                         "get back to you shortly.\n\n"
                         f"Best regards,\nThe {pname} Team"),
                "facts_used": [],
                "requires_human": True,
                "human_reason": "no_approved_facts_for_question"}
    if klass == "not_now":
        return {"subject": subject,
                "body": (f"{greeting}\n\nNo problem at all. Thanks "
                         "for letting me know. I'll check back at a "
                         "better time.\n\n"
                         f"Best regards,\nThe {pname} Team"),
                "facts_used": [],
                "requires_human": False, "human_reason": None}
    if klass == "wrong_person":
        return {"subject": subject,
                "body": (f"{greeting}\n\nThanks for letting me know. "
                         "I've passed your note to the right person "
                         "internally.\n\n"
                         f"Best regards,\nThe {pname} Team"),
                "facts_used": [],
                "requires_human": False, "human_reason": None}
    if klass == "objection":
        # LAARC-lite: Listen/Acknowledge → Answer with one proof point
        # → Redirect to value → Confirm with one question. Subtype-aware
        # acknowledgement; facts come only from approved product context.
        otype = (classification.flags or {}).get("objection_type") \
            or "general"
        acks = {
            "competitor": ("That's a fair point. A lot of teams we "
                           "talk to say the same thing."),
            "complexity": ("Totally understand — setup effort is a "
                           "real concern."),
            "fit": ("Fair enough — fit matters more than features."),
            "trust": ("Reasonable to ask before committing to anything."),
            "need": ("That's a fair challenge — worth answering "
                     "directly."),
            "general": ("That's a fair point, and worth taking "
                        "seriously."),
        }
        relevant = select_facts_for_question(
            facts, f"{inbound.subject or ''}\n{inbound.body_text or ''}")
        proof = ""
        if relevant:
            content = re.sub(r"\s+", " ", relevant[0]["content"]).strip()
            if len(content) > 300:
                content = content[:300].rstrip() + "…"
            proof = ("\n\nOne thing that might be relevant: " + content)
        closes = {
            "competitor": ("What would need to be true for switching "
                           "to be worth it for you?"),
            "complexity": ("What's the biggest friction point in how "
                           "you handle this today?"),
            "fit": ("What's your current situation — size, stage, "
                    "what you're juggling?"),
            "trust": ("Happy to share a concrete example of how this "
                      "works in practice — would that help?"),
            "need": ("What would 'worth it' look like for your team "
                     "in a quarter?"),
            "general": ("What's the main concern on your side right "
                        "now?"),
        }
        return {"subject": subject,
                "body": (f"{greeting}\n\n{acks.get(otype, acks['general'])}"
                         f"{proof}\n\n{closes.get(otype, closes['general'])}"
                         f"\n\nBest regards,\nThe {pname} Team"),
                "facts_used": relevant[:1],
                "requires_human": False, "human_reason": None}
    if klass == "interested":
        fact_bits = []
        for f in facts[:2]:
            content = re.sub(r"\s+", " ", f["content"]).strip()
            fact_bits.append(content[:200])
        detail = ""
        if fact_bits:
            detail = ("\n\nA quick snapshot of what we do: "
                      + " ".join(fact_bits))
        # Optional booking link from project outreach settings — gives
        # the prospect a concrete next step instead of an open-ended ask.
        booking = ""
        p = session.get(Project, project_id)
        bl = (((p.metadata_json or {}).get("outreach") or {})
              .get("booking_link") if p else None)
        if bl:
            booking = (f"\n\nIf it's easier, you can pick a time "
                       f"directly here: {bl}")
        return {"subject": subject,
                "body": (f"{greeting}\n\nGreat to hear. Thanks for "
                         "your interest. I'd be happy to share more "
                         "details or set up a quick call whenever "
                         f"works for you.{detail}{booking}\n\n"
                         f"Best regards,\nThe {pname} Team"),
                "facts_used": facts[:2],
                "requires_human": True,
                "human_reason": "prospect_ready_to_engage"}
    # 'other' / anything else → human handles it; still produce a
    # neutral acknowledgement draft so a human can edit/send.
    return {"subject": subject,
            "body": (f"{greeting}\n\nThanks for your reply. I've "
                     "noted it and will follow up personally.\n\n"
                     f"Best regards,\nThe {pname} Team"),
            "facts_used": [],
            "requires_human": True,
            "human_reason": classification.reason or "unclassified"}


def _human_required_trigger(inbound: ThreadMessage) -> Optional[str]:
    text = f"{inbound.subject or ''}\n{inbound.body_text or ''}"
    if _HUMAN_REQUIRED_RE.search(text):
        m = _HUMAN_REQUIRED_RE.search(text)
        return f"sensitive_content:{m.group(0)[:60]}"
    if _NEGATIVE_SENTIMENT_RE.search(text):
        return "negative_sentiment"
    return None


# ── Automatic actions on classification ───────────────────────────────────

def _apply_classification_actions(session: Session, project_id: str,
                                  thread: ConversationThread,
                                  inbound: ThreadMessage,
                                  classification: Classification
                                  ) -> list[str]:
    """Side effects per class. Returns list of action names taken."""
    actions: list[str] = []
    klass = classification.klass
    sender = (inbound.from_address or "").strip().lower()

    if klass in ("unsubscribe", "complaint", "bounce"):
        # For bounces the actionable address is the original recipient
        # (thread.prospect_address), not the mailer-daemon sender.
        targets = {sender}
        if klass == "bounce" and thread.prospect_address:
            targets.add(thread.prospect_address.strip().lower())
        for addr in sorted(t for t in targets if t):
            existing = session.execute(select(CampaignSuppression).where(
                CampaignSuppression.project_id == project_id,
                CampaignSuppression.channel == "email",
                func.lower(CampaignSuppression.address) == addr)
            ).scalar_one_or_none()
            if not existing:
                session.add(CampaignSuppression(
                    project_id=project_id, channel="email",
                    address=addr, reason=f"reply_{klass}",
                    source="inbound_reply"))
        # Stop follow-ups: mark contact unsubscribed metadata.
        if thread.contact_id:
            ct = session.get(CrmContact, thread.contact_id)
            if ct and ct.project_id == project_id:
                meta = dict(ct.metadata_json or {})
                meta["unsubscribed_at"] = _utcnow().isoformat()
                ct.metadata_json = meta
        thread.status = "suppressed"
        actions.append(f"suppressed:{klass}")
        actions.append("no_reply_sent")
    elif klass in ("out_of_office",) or classification.flags.get(
            "auto_generated"):
        actions.append("auto_generated_no_action")
    elif klass == "wrong_person":
        actions.append("wrong_person_draft")
    elif klass == "not_now":
        actions.append("not_now_ack")
    elif klass == "objection":
        actions.append("objection_ack")
    elif klass == "interested":
        actions.append("interest_flagged_for_human")
    session.commit()
    return actions


# ── Inbound pipeline ──────────────────────────────────────────────────────

def _already_answered(session: Session, project_id: str,
                      inbound_rfc_id: Optional[str]) -> bool:
    """No reply to the same inbound message twice."""
    if not inbound_rfc_id:
        return False
    mid = _norm_msgid(inbound_rfc_id)
    if not mid:
        return False
    return session.execute(select(func.count()).select_from(
        ThreadMessage).where(
        ThreadMessage.project_id == project_id,
        ThreadMessage.direction == "outbound",
        func.lower(ThreadMessage.in_reply_to) == mid)).scalar() > 0


def process_inbound(session: Session, project_id: str,
                    parsed: ParsedEmail,
                    *, our_address: Optional[str] = None
                    ) -> dict[str, Any]:
    """Full inbound pipeline: match → store → classify → act → draft.

    Returns a result dict describing what happened. Never raises for
    expected conditions; unexpected errors propagate to the job layer.
    """
    settings = outreach_settings(session, project_id)

    # Oversized / unparseable → unmatched queue entry only.
    if parsed.oversized or parsed.parse_error:
        msg = ThreadMessage(
            project_id=project_id, direction="inbound", channel="email",
            from_address=parsed.from_address, to_address=parsed.to_address,
            subject=parsed.subject, body_text="",
            rfc_message_id=parsed.message_id,
            in_reply_to=parsed.in_reply_to, references=parsed.references,
            matched=False, status="unmatched", raw_size=parsed.raw_size,
            received_at=_utcnow(),
            error=parsed.parse_error or "oversized_message")
        session.add(msg)
        session.commit()
        return {"matched": False, "reason": "unparseable_or_oversized",
                "message_id": msg.id}

    thread = find_thread_for_reply(session, project_id, parsed)
    if thread is None:
        msg = ThreadMessage(
            project_id=project_id, direction="inbound", channel="email",
            from_address=parsed.from_address, to_address=parsed.to_address,
            subject=parsed.subject, body_text=parsed.body_text or "",
            rfc_message_id=parsed.message_id,
            in_reply_to=parsed.in_reply_to, references=parsed.references,
            matched=False, status="unmatched", raw_size=parsed.raw_size,
            received_at=_utcnow())
        session.add(msg)
        session.commit()
        return {"matched": False, "reason": "no_thread",
                "message_id": msg.id}

    inbound = ThreadMessage(
        project_id=project_id, thread_id=thread.id,
        prospect_id=thread.prospect_id, direction="inbound",
        channel="email", from_address=parsed.from_address,
        to_address=parsed.to_address or our_address,
        subject=parsed.subject, body_text=parsed.body_text or "",
        rfc_message_id=parsed.message_id,
        in_reply_to=parsed.in_reply_to, references=parsed.references,
        matched=True, status="received", raw_size=parsed.raw_size,
        received_at=_utcnow())
    session.add(inbound)
    thread.last_inbound_at = _utcnow()
    if not thread.our_address and our_address:
        thread.our_address = our_address
    session.commit()
    session.refresh(inbound)

    # Dedup: same Message-ID seen twice (re-poll) → skip processing.
    # Messages without a Message-ID can't be deduped by header; the
    # (project, thread, body-hash) uniqueness is enforced elsewhere.
    norm_inbound_id = _norm_msgid(parsed.message_id)
    if norm_inbound_id:
        dup = session.execute(select(func.count()).select_from(
            ThreadMessage).where(
            ThreadMessage.project_id == project_id,
            ThreadMessage.direction == "inbound",
            func.lower(ThreadMessage.rfc_message_id) == norm_inbound_id,
            ThreadMessage.id != inbound.id)).scalar() or 0
    else:
        dup = 0
    if dup:
        inbound.status = "classified"
        inbound.classification = "other"
        inbound.classification_reason = "duplicate_delivery"
        session.commit()
        return {"matched": True, "thread_id": thread.id,
                "duplicate": True}

    classification = classify_reply(parsed)
    # Deterministic 'other' fallback → optional local-model refinement.
    # Only 'other' is refined; every deterministic class stands as-is.
    if classification.klass == "other":
        from app.services import reply_model
        refined = reply_model.refine_classification(parsed)
        if refined is not None:
            classification = refined
    inbound.classification = classification.klass
    inbound.confidence = classification.confidence
    inbound.classification_reason = classification.reason
    inbound.classification_flags = classification.flags or None
    session.commit()

    actions = _apply_classification_actions(
        session, project_id, thread, inbound, classification)
    inbound.status = "actioned"
    session.commit()

    result: dict[str, Any] = {
        "matched": True, "thread_id": thread.id,
        "message_id": inbound.id,
        "classification": classification.klass,
        "confidence": float(classification.confidence),
        "actions": actions,
    }

    # No reply for suppressing classes, OOO, auto-generated, or when the
    # prospect address is a no-reply/list address.
    sender = (parsed.from_address or "").lower()
    local = sender.split("@")[0] if "@" in sender else sender
    if (classification.klass in NO_ENGAGE_CLASSES
            or classification.flags.get("auto_generated")
            or _NO_REPLY_LOCAL_RE.match(local)):
        result["reply"] = "none"
        return result
    if settings["reply_mode"] == "off":
        result["reply"] = "mode_off"
        return result
    if _already_answered(session, project_id, parsed.message_id):
        result["reply"] = "already_answered"
        return result

    # Compose draft/auto reply.
    facts = approved_facts(session, project_id)
    draft = compose_reply(session, project_id, thread, inbound,
                          classification, facts)
    # Style pass: typography tidy always; optional model humanize.
    from app.services import email_style
    draft["subject"] = email_style.tidy(draft.get("subject") or "")
    draft["body"] = email_style.tidy(draft.get("body") or "")
    if get_settings().outreach_humanize:
        from app.services import draft_humanizer
        hb = draft_humanizer.humanize_draft(draft["body"])
        if hb:
            draft["body"] = hb
    trigger = _human_required_trigger(inbound)
    requires_human = bool(draft["requires_human"] or trigger
                          or classification.requires_human)
    human_reason = draft["human_reason"] or trigger or (
        classification.reason if classification.requires_human else None)

    eligible_auto = (
        settings["reply_mode"] == "auto_low_risk"
        and not requires_human
        and classification.klass in AUTO_REPLY_CLASSES
        and float(classification.confidence)
        >= settings["auto_confidence_threshold"]
        and thread.status == "open"
        and thread.auto_reply_count < settings["max_auto_replies"]
        and _min_delay_elapsed(session, thread,
                               settings["min_reply_delay_seconds"])
        and not campaign_svc.execution_disabled(session, project_id)
    )

    outbound = ThreadMessage(
        project_id=project_id, thread_id=thread.id,
        prospect_id=thread.prospect_id, direction="outbound",
        channel="email", from_address=our_address or thread.our_address,
        to_address=sender, subject=draft["subject"],
        body_text=draft["body"],
        in_reply_to=_norm_msgid(parsed.message_id),
        references=_build_references(parsed),
        facts_used=draft["facts_used"] or None,
        requires_human=requires_human, human_reason=human_reason,
        matched=True,
        auto_generated=eligible_auto,
        status="auto_approved" if eligible_auto else "draft_pending",
        created_at=_utcnow())
    session.add(outbound)
    session.commit()
    session.refresh(outbound)
    result["reply_draft_id"] = outbound.id
    result["reply"] = "auto_approved" if eligible_auto else "draft_pending"
    result["requires_human"] = requires_human
    return result


def _build_references(parsed: ParsedEmail) -> str:
    parts = _ids_from_references(parsed.references)
    mid = _norm_msgid(parsed.message_id)
    if mid:
        parts.append(mid)
    # RFC Message-ID headers are stored bare (no <>) for matching.
    return " ".join(f"<{p}>" for p in parts[-20:])


def _min_delay_elapsed(session: Session, thread: ConversationThread,
                       delay_seconds: int) -> bool:
    if delay_seconds <= 0:
        return True
    last = session.execute(select(func.max(ThreadMessage.sent_at)).where(
        ThreadMessage.thread_id == thread.id,
        ThreadMessage.direction == "outbound",
        ThreadMessage.status == "sent")).scalar()
    if last is None:
        return True
    last = _aware(last)
    return (_utcnow() - last).total_seconds() >= delay_seconds


# ── Draft approval / editing ──────────────────────────────────────────────

def list_reply_drafts(session: Session, project_id: str,
                      status: str = "draft_pending",
                      limit: int = 100, offset: int = 0
                      ) -> tuple[list[ThreadMessage], int]:
    stmt = select(ThreadMessage).where(
        ThreadMessage.project_id == project_id,
        ThreadMessage.direction == "outbound",
        ThreadMessage.status == status)
    cnt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = session.execute(cnt).scalar() or 0
    rows = session.execute(stmt.order_by(
        ThreadMessage.created_at.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return rows, total


def get_message(session: Session, project_id: str,
                message_id: str) -> Optional[ThreadMessage]:
    return session.execute(select(ThreadMessage).where(
        ThreadMessage.id == message_id,
        ThreadMessage.project_id == project_id)).scalar_one_or_none()


def update_reply_draft(session: Session, project_id: str,
                       message_id: str,
                       subject: Optional[str] = None,
                       body: Optional[str] = None
                       ) -> tuple[Optional[ThreadMessage], Optional[str]]:
    msg = get_message(session, project_id, message_id)
    if not msg or msg.direction != "outbound":
        return None, "not_found"
    if msg.status not in ("draft_pending", "approved"):
        return None, f"status_{msg.status}"
    if subject is not None:
        msg.subject = subject[:500]
    if body is not None:
        msg.body_text = body
    msg.updated_at = _utcnow()
    session.commit()
    session.refresh(msg)
    return msg, None


def decide_reply_draft(session: Session, project_id: str,
                       message_id: str, approve: bool,
                       actor: str = "user"
                       ) -> tuple[Optional[ThreadMessage], Optional[str]]:
    msg = get_message(session, project_id, message_id)
    if not msg or msg.direction != "outbound":
        return None, "not_found"
    if msg.status != "draft_pending":
        return None, f"status_{msg.status}"
    msg.status = "approved" if approve else "rejected"
    msg.updated_at = _utcnow()
    session.add(CampaignEvent(
        project_id=project_id, event_type="reply_draft_decision",
        payload={"message_id": msg.id, "approve": approve,
                 "actor": actor}))
    session.commit()
    session.refresh(msg)
    return msg, None


# ── Sending ───────────────────────────────────────────────────────────────

def _domain_of(address: Optional[str]) -> str:
    if not address or "@" not in address:
        return ""
    return address.rsplit("@", 1)[1].strip().lower()


def _test_allowlist() -> set[str]:
    """Addresses allowed to receive outreach while UGA_OUTREACH_TEST_ALLOWLIST
    is set. Empty set = feature disabled (no restriction)."""
    raw = (get_settings().outreach_test_allowlist or "").strip()
    if not raw:
        return set()
    return {a.strip().lower() for a in raw.split(",") if a.strip()}


def check_send_limits(session: Session, project_id: str,
                      to_address: str) -> Optional[str]:
    """Return a denial reason or None when within per-project limits."""
    allowlist = _test_allowlist()
    if allowlist and (to_address or "").strip().lower() not in allowlist:
        return "not_allowlisted"
    limits = outreach_settings(session, project_id)["limits"]
    now = _utcnow()
    hour_ago = now - timedelta(hours=1)
    day_ago = now - timedelta(days=1)
    base = select(ThreadMessage).where(
        ThreadMessage.project_id == project_id,
        ThreadMessage.direction == "outbound",
        ThreadMessage.status == "sent")
    per_hour = session.execute(select(func.count()).select_from(
        base.where(ThreadMessage.sent_at >= hour_ago)
        .subquery())).scalar() or 0
    if per_hour >= limits["per_hour"]:
        return "send_limit_per_hour"
    per_day = session.execute(select(func.count()).select_from(
        base.where(ThreadMessage.sent_at >= day_ago)
        .subquery())).scalar() or 0
    if per_day >= limits["per_day"]:
        return "send_limit_per_day"
    domain = _domain_of(to_address)
    if domain:
        per_domain = session.execute(select(func.count()).select_from(
            base.where(ThreadMessage.sent_at >= day_ago,
                       ThreadMessage.to_address.ilike(f"%@{domain}"))
            .subquery())).scalar() or 0
        if per_domain >= limits["per_domain_per_day"]:
            return "send_limit_per_domain"
    return None


def _spacing_ok(session: Session, project_id: str,
                settings: dict[str, Any]) -> tuple[bool, float]:
    """Randomized spacing: required gap = base + jitter since last send."""
    last = session.execute(select(func.max(ThreadMessage.sent_at)).where(
        ThreadMessage.project_id == project_id,
        ThreadMessage.direction == "outbound",
        ThreadMessage.status == "sent")).scalar()
    if last is None:
        return True, 0.0
    gap = (settings["send_spacing_seconds"]
           + random.uniform(0, settings["send_jitter_seconds"]))
    elapsed = (_utcnow() - _aware(last)).total_seconds()
    return elapsed >= gap, gap - elapsed


def _unsubscribe_footer(from_addr: Optional[str]) -> str:
    addr = from_addr or ""
    local, _, domain = addr.partition("@")
    unsub = f"{local}+unsubscribe@{domain}" if domain else addr
    return ("\n\n---\nTo unsubscribe from these emails, reply with "
            f"'unsubscribe' or write to {unsub}.")


def send_reply(session: Session, project_id: str, message_id: str,
               *, actor: str = "api"
               ) -> dict[str, Any]:
    """Send an approved/auto-approved outbound thread message.

    Re-checks kill switch, suppression, limits and spacing immediately
    before delivery. Threading headers keep the conversation intact.
    """
    msg = get_message(session, project_id, message_id)
    if not msg or msg.direction != "outbound":
        return {"ok": False, "error": "not_found"}
    if msg.status not in ("approved", "auto_approved"):
        return {"ok": False, "error": f"status_{msg.status}"}
    if campaign_svc.execution_disabled(session, project_id):
        msg.error = "execution_disabled"
        session.commit()
        return {"ok": False, "error": "execution_disabled"}
    to_addr = (msg.to_address or "").strip().lower()
    if not to_addr:
        msg.status = "failed"
        msg.error = "no_address"
        session.commit()
        return {"ok": False, "error": "no_address"}
    local = to_addr.split("@")[0]
    if _NO_REPLY_LOCAL_RE.match(local):
        msg.status = "failed"
        msg.error = "no_reply_address"
        session.commit()
        return {"ok": False, "error": "no_reply_address"}
    if campaign_svc._is_suppressed(session, project_id, "email", to_addr):
        msg.status = "suppressed"
        msg.error = "suppressed_at_send"
        session.commit()
        return {"ok": False, "error": "suppressed"}
    settings = outreach_settings(session, project_id)
    denial = check_send_limits(session, project_id, to_addr)
    if denial:
        msg.error = denial  # stays approved — retryable later
        session.commit()
        return {"ok": False, "error": denial}
    ok, wait = _spacing_ok(session, project_id, settings)
    if not ok:
        msg.error = f"spacing_{wait:.0f}s"
        session.commit()
        return {"ok": False, "error": "spacing", "retry_after": wait}

    # Build RFC 5322 threading headers.
    from app.services import campaign_channels as channels
    cfg_from = None
    try:
        import os
        cfg_from = os.environ.get("UGA_SMTP_FROM")
    except Exception:
        pass
    our_from = msg.from_address or cfg_from or "outreach@localhost"
    new_msg_id = f"<outreach-{uuid.uuid4().hex[:16]}@" \
                 f"{_domain_of(our_from) or 'uga.local'}>"
    references = (msg.references or "").strip()
    in_reply_to_hdr = (f"<{msg.in_reply_to}>"
                       if msg.in_reply_to and not msg.in_reply_to.startswith("<")
                       else (msg.in_reply_to or ""))
    headers = {
        "Message-ID": new_msg_id,
        "List-Unsubscribe": f"<mailto:{our_from}?subject=unsubscribe>",
    }
    if in_reply_to_hdr:
        headers["In-Reply-To"] = in_reply_to_hdr
    if references:
        headers["References"] = references
    from app.services import email_style
    body = (email_style.tidy(msg.body_text or "")
            + _unsubscribe_footer(our_from))
    adapter = channels.get_adapter("email")
    res = adapter.send(to=to_addr, subject=msg.subject or "",
                       body=body, extra_headers=headers)
    if res.get("ok"):
        msg.status = "sent"
        msg.sent_at = _utcnow()
        msg.provider_message_id = res.get("message_id") or new_msg_id
        msg.rfc_message_id = new_msg_id.strip("<>")
        msg.error = None
        if msg.thread_id:
            thread = session.get(ConversationThread, msg.thread_id)
            if thread:
                thread.last_outbound_at = _utcnow()
                if msg.auto_generated:
                    thread.auto_reply_count = (
                        thread.auto_reply_count or 0) + 1
        session.add(CampaignEvent(
            project_id=project_id, event_type="reply_sent",
            payload={"message_id": msg.id, "to": to_addr,
                     "auto": bool(msg.auto_generated), "actor": actor}))
        session.commit()
        session.refresh(msg)
        return {"ok": True, "message_id": msg.id,
                "rfc_message_id": new_msg_id}
    msg.status = "failed" if msg.status == "auto_approved" else "approved"
    msg.error = res.get("error")
    session.commit()
    return {"ok": False, "error": res.get("error")}


# ── Inbox polling ─────────────────────────────────────────────────────────

def _get_or_create_inbox_state(session: Session,
                               project_id: str) -> OutreachInboxState:
    st = session.get(OutreachInboxState, project_id)
    if st is None:
        st = OutreachInboxState(project_id=project_id)
        session.add(st)
        session.commit()
        session.refresh(st)
    return st


def poll_project_inbox(session: Session, project_id: str, *,
                       fetcher: Optional[Any] = None) -> dict[str, Any]:
    """Poll the project IMAP inbox once: fetch → match → classify → act.

    Records state in outreach_inbox_state; backs off on connection
    errors; skips silently (clear status) when not configured.
    """
    from app.core.config import get_settings
    from app.services import inbox_reader

    st = _get_or_create_inbox_state(session, project_id)
    settings = get_settings()
    now = _utcnow()

    # Backoff gate: skip until next_retry_at after failures.
    retry_at = _aware(st.next_retry_at)
    if retry_at and retry_at > now:
        return {"status": "backoff", "next_retry_at": retry_at.isoformat()}

    if not inbox_reader.imap_configured(settings):
        st.last_poll_at = now
        st.last_status = "not_configured"
        st.last_error = None
        st.updated_at = now
        session.commit()
        return {"status": "not_configured"}

    # Advisory lock: never two concurrent polls for the same project.
    if session.get_bind().dialect.name == "postgresql":
        locked = bool(session.scalar(text(
            "SELECT pg_try_advisory_xact_lock("
            "hashtext(:k))"),
            {"k": f"outreach-poll:{project_id}"}))
        if not locked:
            return {"status": "locked"}

    fetch = (fetcher or inbox_reader.fetch_unseen)(settings)
    if getattr(fetch, "configured", True) is False:
        st.last_poll_at = now
        st.last_status = "not_configured"
        st.updated_at = now
        session.commit()
        return {"status": "not_configured"}
    if getattr(fetch, "status", "ok") != "ok":
        failures = (st.consecutive_failures or 0) + 1
        st.consecutive_failures = failures
        st.last_poll_at = now
        st.last_status = "error"
        st.last_error = getattr(fetch, "error", None) or "fetch_failed"
        # Exponential backoff capped at 15 min.
        delay = min(900, 30 * (2 ** min(failures - 1, 5)))
        st.next_retry_at = now + timedelta(seconds=delay)
        st.updated_at = now
        session.commit()
        return {"status": "error", "error": st.last_error,
                "consecutive_failures": failures,
                "next_retry_at": st.next_retry_at.isoformat()}

    results = []
    for m in fetch.messages:
        parsed = parse_raw_message(
            m.raw, max_bytes=settings.outreach_max_message_bytes,
            max_body_chars=settings.outreach_max_body_chars)
        try:
            res = process_inbound(session, project_id, parsed,
                                  our_address=settings.imap_user)
            res["uid"] = m.uid
            results.append(res)
        except Exception as exc:
            logger.warning("inbound processing failed for uid %s: %s",
                           m.uid, exc)
            results.append({"uid": m.uid, "error":
                            f"{type(exc).__name__}: {exc}"[:300]})

    # Auto-approved replies are sent inline (this is already a worker job).
    sent = 0
    for res in results:
        did = res.get("reply_draft_id")
        if did and res.get("reply") == "auto_approved":
            send_reply(session, project_id, did, actor="worker")
            sent += 1

    st.last_poll_at = now
    st.last_status = "ok"
    st.last_error = None
    st.messages_fetched = len(fetch.messages)
    st.consecutive_failures = 0
    st.next_retry_at = None
    st.updated_at = now
    session.commit()
    return {"status": "ok", "folder": getattr(fetch, "folder", None),
            "fetched": len(fetch.messages), "processed": len(results),
            "auto_sent": sent, "results": results}


INBOX_SCHEDULE_NAME = "outreach-inbox-poll"


def ensure_inbox_schedule(session: Session, project_id: str,
                          actor: str = "system") -> Optional[Any]:
    """Create the recurring inbox-poll JobSchedule for a project if the
    IMAP inbox is configured and no schedule exists yet. Idempotent."""
    from app.core.config import get_settings
    from app.database.models import JobSchedule
    from app.services import inbox_reader
    if not inbox_reader.imap_configured(get_settings()):
        return None
    existing = session.scalar(select(JobSchedule).where(
        JobSchedule.project_id == project_id,
        JobSchedule.job_type == "outreach.poll_inbox"))
    if existing is not None:
        return existing
    interval = int(get_settings().imap_poll_interval_seconds)
    sched = JobSchedule(
        id=str(uuid.uuid4()), project_id=project_id,
        name=INBOX_SCHEDULE_NAME, job_type="outreach.poll_inbox",
        payload_json={"project_id": project_id},
        interval_seconds=max(60, interval),
        next_run_at=_utcnow(), enabled=True, created_by=actor)
    session.add(sched)
    session.commit()
    session.refresh(sched)
    return sched


def inbox_status(session: Session, project_id: str) -> dict[str, Any]:
    """API view: configured? last poll result? backoff state?"""
    from app.core.config import get_settings
    from app.services import inbox_reader
    s = get_settings()
    st = session.get(OutreachInboxState, project_id)
    return {
        "configured": inbox_reader.imap_configured(s),
        "host": s.imap_host, "folder": s.imap_folder,
        "poll_interval_seconds": s.imap_poll_interval_seconds,
        "last_poll_at": st.last_poll_at.isoformat()
        if st and st.last_poll_at else None,
        "last_status": st.last_status if st else None,
        "last_error": st.last_error if st else None,
        "messages_fetched": st.messages_fetched if st else 0,
        "consecutive_failures": st.consecutive_failures if st else 0,
        "next_retry_at": _aware(st.next_retry_at).isoformat()
        if st and st.next_retry_at else None,
        "reply_mode": outreach_settings(session, project_id)["reply_mode"],
    }


def unmatched_messages(session: Session, project_id: str,
                       limit: int = 100, offset: int = 0
                       ) -> tuple[list[ThreadMessage], int]:
    stmt = select(ThreadMessage).where(
        ThreadMessage.project_id == project_id,
        ThreadMessage.direction == "inbound",
        ThreadMessage.matched.is_(False))
    cnt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = session.execute(cnt).scalar() or 0
    rows = session.execute(stmt.order_by(
        ThreadMessage.created_at.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return rows, total


def record_outbound(session: Session, project_id: str, *,
                    prospect_id: Optional[str],
                    contact_id: Optional[str],
                    channel_address: str,
                    subject: str, body: str,
                    channel: str = "email",
                    rfc_message_id: Optional[str] = None,
                    in_reply_to: Optional[str] = None,
                    references: Optional[str] = None,
                    auto_generated: bool = False,
                    status: str = "sent") -> ThreadMessage:
    """Persist an outbound message into its thread (used by campaign
    sends and reply sends so replies can be matched by Message-ID)."""
    thread = get_or_create_thread(
        session, project_id, prospect_id=prospect_id,
        contact_id=contact_id, channel=channel,
        prospect_address=channel_address, subject=subject)
    msg = ThreadMessage(
        project_id=project_id, thread_id=thread.id,
        prospect_id=prospect_id, direction="outbound", channel=channel,
        from_address=None, to_address=channel_address,
        subject=subject, body_text=body,
        rfc_message_id=(rfc_message_id or "").strip("<>") or None,
        in_reply_to=in_reply_to, references=references,
        matched=True, auto_generated=auto_generated, status=status,
        sent_at=_utcnow() if status == "sent" else None)
    session.add(msg)
    thread.last_outbound_at = _utcnow()
    session.commit()
    session.refresh(msg)
    return msg
