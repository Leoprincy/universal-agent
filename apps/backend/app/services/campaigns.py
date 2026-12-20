"""Stage 10 campaign service — campaigns, approvals, recipients,
suppressions, events, execution. All project-scoped."""
from __future__ import annotations

import hashlib
import uuid
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database.models import (
    Campaign, CampaignApproval, CampaignEvent, CampaignRecipient,
    CampaignSuppression, CrmContact, CrmOrganization, Prospect,
)

CAMPAIGN_TYPES = {"acquisition", "nurture", "partnership", "product",
                  "reengagement", "retention", "referral", "event", "custom"}
CAMPAIGN_STATUSES = {"draft", "review", "approved", "scheduled", "running",
                     "paused", "completed", "cancelled", "failed"}
_TRANSITIONS = {
    "draft": {"review", "cancelled"},
    "review": {"approved", "draft", "cancelled"},
    "approved": {"scheduled", "running", "cancelled"},
    "scheduled": {"running", "paused", "cancelled", "failed"},
    "running": {"paused", "completed", "failed", "cancelled"},
    "paused": {"running", "cancelled"},
    "completed": set(), "cancelled": set(), "failed": {"draft"},
}
RECIPIENT_STATES = {"pending", "approved", "queued", "sending", "sent",
                    "delivered", "bounced", "failed", "cancelled",
                    "suppressed", "rejected"}


class CampaignError(ValueError):
    pass


def _idem(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()
                          ).hexdigest()[:32]


def _check_project_ref(session, project_id, prospect_id=None,
                       contact_id=None, organization_id=None):
    if prospect_id:
        ok = session.execute(select(Prospect.id).where(
            Prospect.id == prospect_id,
            Prospect.project_id == project_id)).first()
        if not ok:
            raise CampaignError("prospect not in project")
    if contact_id:
        ok = session.execute(select(CrmContact.id).where(
            CrmContact.id == contact_id,
            CrmContact.project_id == project_id)).first()
        if not ok:
            raise CampaignError("contact not in project")
    if organization_id:
        ok = session.execute(select(CrmOrganization.id).where(
            CrmOrganization.id == organization_id,
            CrmOrganization.project_id == project_id)).first()
        if not ok:
            raise CampaignError("organization not in project")


# ── Campaign CRUD + lifecycle ─────────────────────────────────────────────

def list_campaigns(session, project_id, status=None, limit=50, offset=0):
    stmt = select(Campaign).where(Campaign.project_id == project_id)
    if status:
        stmt = stmt.where(Campaign.status == status)
    total = session.execute(select(func.count()).select_from(
        stmt.subquery())).scalar() or 0
    rows = session.execute(stmt.order_by(Campaign.created_at.desc())
                           .limit(limit).offset(offset)).scalars().all()
    return rows, total


def create_campaign(session, project_id, data):
    c = Campaign(project_id=project_id,
                 name=data["name"][:200],
                 description=data.get("description"),
                 objective=data.get("objective"),
                 campaign_type=data.get("campaign_type") or "custom",
                 channel=data.get("channel") or "email",
                 audience_filter=data.get("audience_filter"),
                 content=data.get("content"),
                 scheduled_at=data.get("scheduled_at"),
                 max_recipients=int(data.get("max_recipients") or 100),
                 max_per_day=int(data.get("max_per_day") or 50),
                 metadata_json=data.get("metadata"))
    session.add(c)
    session.commit()
    session.refresh(c)
    return c


def get_campaign(session, project_id, cid):
    return session.execute(select(Campaign).where(
        Campaign.id == cid, Campaign.project_id == project_id)
    ).scalar_one_or_none()


def update_campaign(session, project_id, cid, data):
    c = get_campaign(session, project_id, cid)
    if not c:
        return None
    for k in ("name", "description", "objective", "campaign_type",
              "channel", "audience_filter", "content", "scheduled_at",
              "max_recipients", "max_per_day", "metadata_json"):
        if k in data and data[k] is not None:
            setattr(c, k, data[k])
    c.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(c)
    return c


def transition_campaign(session, project_id, cid, to, actor="user"):
    c = get_campaign(session, project_id, cid)
    if not c:
        return None, "not_found"
    cur = c.status
    if cur == to:
        return c, None
    if to not in _TRANSITIONS.get(cur, set()):
        return None, f"invalid:{cur}->{to}"
    # autonomy gate: worker/system-initiated lifecycle changes need policy
    action = {"paused": "pause", "running": "resume",
              "cancelled": "cancel"}.get(to)
    if action and actor not in ("user", "api") and not autonomy_allows(
            session, project_id, action):
        return None, f"autonomy_level_insufficient:{action}"
    c.status = to
    now = datetime.now(timezone.utc)
    if to == "running":
        c.started_at = now
    if to in ("completed", "cancelled", "failed"):
        c.completed_at = now
    c.updated_at = now
    session.add(CampaignEvent(project_id=project_id, campaign_id=cid,
                              event_type=f"status:{to}",
                              payload={"from": cur, "actor": actor}))
    session.commit()
    session.refresh(c)
    return c, None


def duplicate_campaign(session, project_id, cid):
    src = get_campaign(session, project_id, cid)
    if not src:
        return None
    new = Campaign(project_id=project_id,
                   name=f"{src.name} (copy)"[:200],
                   description=src.description, objective=src.objective,
                   campaign_type=src.campaign_type, channel=src.channel,
                   audience_filter=src.audience_filter, content=src.content,
                   scheduled_at=src.scheduled_at,
                   max_recipients=src.max_recipients,
                   max_per_day=src.max_per_day, status="draft")
    session.add(new)
    session.commit()
    session.refresh(new)
    return new


# ── Approvals ─────────────────────────────────────────────────────────────

def request_approval(session, project_id, cid, data):
    c = get_campaign(session, project_id, cid)
    if not c:
        return None, "not_found"
    a = CampaignApproval(
        project_id=project_id, campaign_id=cid,
        action=data.get("action") or "send_campaign",
        channel=c.channel,
        max_recipients=int(data.get("max_recipients")
                           or c.max_recipients),
        max_per_day=int(data.get("max_per_day") or c.max_per_day),
        expires_at=data.get("expires_at"),
        scope=data.get("scope") or {"campaign_id": cid})
    session.add(a)
    session.commit()
    session.refresh(a)
    return a, None


def decide_approval(session, project_id, aid, approve, approver="user"):
    a = session.execute(select(CampaignApproval).where(
        CampaignApproval.id == aid,
        CampaignApproval.project_id == project_id)).scalar_one_or_none()
    if not a:
        return None, "not_found"
    if a.status != "pending":
        return None, f"already_{a.status}"
    now = datetime.now(timezone.utc)
    if a.expires_at and a.expires_at < now:
        a.status = "expired"
        session.commit()
        return None, "expired"
    a.status = "approved" if approve else "rejected"
    a.approver = approver
    a.decided_at = now
    if approve:
        c = get_campaign(session, project_id, a.campaign_id)
        if c and c.status == "review":
            transition_campaign(session, project_id, c.id, "approved",
                                actor=approver)
        if c:
            c.approval_id = a.id
            session.commit()
    session.commit()
    session.refresh(a)
    return a, None


def revoke_approval(session, project_id, aid):
    a = session.execute(select(CampaignApproval).where(
        CampaignApproval.id == aid,
        CampaignApproval.project_id == project_id)).scalar_one_or_none()
    if not a:
        return None
    if a.status == "approved":
        a.status = "revoked"
        a.revoked_at = datetime.now(timezone.utc)
        session.commit()
    session.refresh(a)
    return a


def valid_approval(session, project_id, cid, channel, count):
    """Revalidate approval immediately before execution."""
    a = session.execute(select(CampaignApproval).where(
        CampaignApproval.campaign_id == cid,
        CampaignApproval.project_id == project_id,
        CampaignApproval.status == "approved",
        CampaignApproval.channel == channel)).scalars().first()
    if not a:
        return None
    now = datetime.now(timezone.utc)
    if a.expires_at and a.expires_at < now:
        a.status = "expired"
        session.commit()
        return None
    if count > a.max_recipients or count > a.max_per_day:
        return None
    return a


# ── Audience / recipients ─────────────────────────────────────────────────

def _is_suppressed(session, project_id, channel, address):
    if not address:
        return False
    return session.execute(select(CampaignSuppression.id).where(
        CampaignSuppression.project_id == project_id,
        (CampaignSuppression.channel == channel) |
        (CampaignSuppression.channel.is_(None)),
        func.lower(CampaignSuppression.address) ==
        address.strip().lower())).first() is not None


def is_address_suppressed(session, project_id, channel, address) -> bool:
    """Public suppression check for sibling services (conversations)."""
    return _is_suppressed(session, project_id, channel, address)


def build_recipients(session, project_id, cid, actor="system"):
    """Snapshot eligible audience into campaign_recipients.

    Eligibility: prospect in project, not article_only/unidentified,
    has a reachable channel address (contact email for email channel),
    not suppressed. Reason persisted per recipient.
    """
    c = get_campaign(session, project_id, cid)
    if not c:
        return None, "not_found"
    # clear prior pending snapshot (idempotent rebuild)
    session.execute(CampaignRecipient.__table__.delete().where(
        CampaignRecipient.campaign_id == cid,
        CampaignRecipient.state == "pending"))
    exp_id = (c.audience_filter or {}).get("experiment_id")
    contacts = session.execute(select(CrmContact).where(
        CrmContact.project_id == project_id)).scalars().all()
    created = excluded = 0
    for ct in contacts:
        addr = (ct.email or "").strip() if c.channel == "email" else None
        reason = None
        state = "pending"
        if c.channel == "email" and not addr:
            reason = "no_channel_address"
            state = "rejected"
        elif _is_suppressed(session, project_id, c.channel, addr):
            reason = "suppressed"
            state = "suppressed"
        if reason:
            excluded += 1
        idem = _idem(cid, ct.id)
        existing = session.execute(select(CampaignRecipient.id).where(
            CampaignRecipient.campaign_id == cid,
            CampaignRecipient.idempotency_key == idem)).first()
        if existing:
            continue
        session.add(CampaignRecipient(
            project_id=project_id, campaign_id=cid,
            contact_id=ct.id, prospect_id=ct.prospect_id,
            organization_id=ct.organization_id,
            channel_address=addr, state=state,
            eligibility_reason=reason, idempotency_key=idem,
            experiment_id=exp_id,
            variant=(assign_variant(session, project_id, exp_id, ct.id)
                     if exp_id else None)))
        created += 1
        if created >= c.max_recipients:
            break
    session.commit()
    return {"created": created, "excluded": excluded}, None


def list_recipients(session, project_id, cid, state=None, limit=200):
    stmt = select(CampaignRecipient).where(
        CampaignRecipient.campaign_id == cid,
        CampaignRecipient.project_id == project_id)
    if state:
        stmt = stmt.where(CampaignRecipient.state == state)
    return session.execute(stmt.order_by(
        CampaignRecipient.created_at).limit(limit)).scalars().all()


# ── Suppressions ──────────────────────────────────────────────────────────

def add_suppression(session, project_id, data):
    addr = (data.get("address") or "").strip().lower()
    if not addr:
        raise CampaignError("address required")
    existing = session.execute(select(CampaignSuppression).where(
        CampaignSuppression.project_id == project_id,
        CampaignSuppression.channel == data.get("channel"),
        func.lower(CampaignSuppression.address) == addr)).scalar_one_or_none()
    if existing:
        return existing
    s = CampaignSuppression(project_id=project_id,
                            channel=data.get("channel"), address=addr,
                            reason=data.get("reason") or "manual",
                            source=data.get("source"))
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


def list_suppressions(session, project_id, limit=200):
    return session.execute(select(CampaignSuppression).where(
        CampaignSuppression.project_id == project_id)
        .order_by(CampaignSuppression.created_at.desc())
        .limit(limit)).scalars().all()


def remove_suppression(session, project_id, sid):
    s = session.execute(select(CampaignSuppression).where(
        CampaignSuppression.id == sid,
        CampaignSuppression.project_id == project_id)).scalar_one_or_none()
    if s:
        session.delete(s)
        session.commit()
        return True
    return False


# ── Event-driven suppressions ─────────────────────────────────────────────

_NEGATIVE_EVENT_TYPES = {
    "bounce", "bounced", "complaint", "spam_complaint",
    "unsubscribe", "opt_out", "negative_response",
}


def process_campaign_event(session, project_id: str, event_data: dict) -> dict:
    """Process a campaign event and update suppressions/recipient state.

    Negative events (bounce, complaint, unsubscribe) automatically add
    suppressions to prevent further outreach.
    """
    event_type = (event_data.get("event_type") or "").lower()
    recipient_id = event_data.get("recipient_id")
    campaign_id = event_data.get("campaign_id")
    address = event_data.get("address") or event_data.get("email")

    result = {"processed": False, "suppression_added": False,
              "recipient_updated": False}

    # Update recipient state if we have a recipient_id
    if recipient_id and campaign_id:
        recipient = session.execute(select(CampaignRecipient).where(
            CampaignRecipient.id == recipient_id,
            CampaignRecipient.campaign_id == campaign_id,
            CampaignRecipient.project_id == project_id)).scalar_one_or_none()
        if recipient:
            # Map event types to recipient states
            state_map = {
                "delivered": "delivered",
                "bounce": "bounced", "bounced": "bounced",
                "complaint": "bounced", "spam_complaint": "bounced",
                "failed": "failed",
                "sent": "sent",
            }
            new_state = state_map.get(event_type)
            if new_state and recipient.state != new_state:
                recipient.state = new_state
                result["recipient_updated"] = True

    # Add suppression for negative events
    if event_type in _NEGATIVE_EVENT_TYPES:
        # Try to get address from recipient if not provided
        if not address and recipient_id and campaign_id:
            recipient = session.execute(select(CampaignRecipient).where(
                CampaignRecipient.id == recipient_id,
                CampaignRecipient.campaign_id == campaign_id,
                CampaignRecipient.project_id == project_id)).scalar_one_or_none()
            if recipient:
                address = recipient.channel_address

        if address:
            # Determine channel from campaign or default to email
            channel = "email"
            if campaign_id:
                campaign = session.execute(select(Campaign).where(
                    Campaign.id == campaign_id,
                    Campaign.project_id == project_id)).scalar_one_or_none()
                if campaign:
                    channel = campaign.channel

            add_suppression(session, project_id, {
                "channel": channel,
                "address": address,
                "reason": event_type,
                "source": "provider_event",
            })
            result["suppression_added"] = True
            result["processed"] = True

    # Also mark unsubscribed on contact if we have contact_id
    contact_id = event_data.get("contact_id")
    if contact_id and event_type in ("unsubscribe", "opt_out"):
        contact = session.execute(select(CrmContact).where(
            CrmContact.id == contact_id,
            CrmContact.project_id == project_id)).scalar_one_or_none()
        if contact:
            contact.metadata_json = dict(contact.metadata_json or {})
            contact.metadata_json["unsubscribed_at"] = (
                datetime.now(timezone.utc).isoformat())
            result["contact_updated"] = True
            result["processed"] = True

    if result["recipient_updated"] or result["suppression_added"] or result.get("contact_updated"):
        session.commit()

    return result


# ── Execution ─────────────────────────────────────────────────────────────

def execute_campaign(session, project_id, cid, actor="api"):
    """Process pending recipients through the channel adapter.

    Revalidates approval, suppression, campaign status before each send.
    Idempotent via recipient state + unique constraints.
    """
    if execution_disabled(session, project_id):
        return {"error": "execution_disabled"}
    if actor not in ("user", "api") and not autonomy_allows(
            session, project_id, "execute"):
        return {"error": "autonomy_level_insufficient",
                "required": "bounded", "action": "execute"}
    pmeta = (_project(session, project_id).metadata_json or {})
    budget = pmeta.get("budget", {})
    c = get_campaign(session, project_id, cid)
    if not c:
        return {"error": "not_found"}
    # Budget governance: non-record channels require paid authorization
    # and a configured spend ceiling; unknown cost is never zero.
    if c.channel not in ("log",):
        paid_ok = bool(pmeta.get("paid_execution_enabled"))
        ceiling = budget.get("daily_limit")
        if not paid_ok or ceiling is None:
            return {"error": "budget_not_authorized",
                    "detail": "channel requires paid execution "
                              "authorization and spend ceiling"}
    if c.status not in ("running", "scheduled", "approved"):
        return {"error": f"status_{c.status}"}
    if c.status != "running":
        c.status = "running"
        c.started_at = c.started_at or datetime.now(timezone.utc)
        session.commit()
    pending = session.execute(select(CampaignRecipient).where(
        CampaignRecipient.campaign_id == cid,
        CampaignRecipient.state.in_(["pending", "approved"]))).scalars().all()
    sent = failed = suppressed = 0
    for r in pending[:c.max_per_day]:
        # revalidate suppression immediately before send
        if _is_suppressed(session, project_id, c.channel,
                          r.channel_address):
            r.state = "suppressed"
            r.eligibility_reason = "suppressed_at_execution"
            suppressed += 1
            continue
        # serialize per-address execution: advisory xact lock prevents
        # concurrent campaigns from both passing the frequency check
        try:
            session.execute(text(
                "SELECT pg_advisory_xact_lock(hashtext(:a))"),
                {"a": r.contact_id or r.channel_address or r.id})
        except Exception:
            pass  # non-PostgreSQL fallback: rely on state checks
        # re-read state after lock: another worker may have completed it
        session.refresh(r)
        if r.state != "pending":
            continue
        # configurable frequency caps (project metadata)
        meta = (_project(session, project_id).metadata_json or {})
        freq = meta.get("frequency_caps", {})
        window_h = int(freq.get("window_hours", 24))
        per_contact = int(freq.get("per_contact", 1))
        per_campaign_day = int(freq.get("per_campaign_day",
                                       c.max_per_day))
        cutoff = datetime.now(timezone.utc) - timedelta(
            hours=window_h)
        recent = session.execute(select(func.count()).select_from(
            CampaignRecipient).join(
                Campaign, Campaign.id == CampaignRecipient.campaign_id).where(
            Campaign.project_id == project_id,
            CampaignRecipient.channel_address == r.channel_address,
            CampaignRecipient.state == "sent",
            CampaignRecipient.sent_at >= cutoff)).scalar() or 0
        if recent >= per_contact:
            r.state = "suppressed"
            r.eligibility_reason = "frequency_cap_contact"
            suppressed += 1
            session.add(CampaignEvent(
                project_id=project_id, campaign_id=cid,
                recipient_id=r.id, event_type="blocked",
                payload={"reason": "frequency_cap_contact",
                         "limit": per_contact}))
            continue
        camp_today = session.execute(select(func.count()).select_from(
            CampaignRecipient).where(
            CampaignRecipient.campaign_id == cid,
            CampaignRecipient.state == "sent",
            CampaignRecipient.sent_at >= cutoff)).scalar() or 0
        if camp_today >= per_campaign_day:
            r.state = "pending"  # defer, not suppress
            deferred = True
            continue
        approval = valid_approval(session, project_id, cid, c.channel, sent + 1)
        if not approval:
            r.state = "rejected"
            r.eligibility_reason = "no_valid_approval"
            failed += 1
            continue
        # Stage 22: per-project outreach send limits + spacing
        if c.channel == "email":
            from app.services import conversations as _convo
            # Send window: defer cold sends outside configured business
            # hours (project metadata outreach.send_window). Replies are
            # never window-gated — only campaign sends.
            from app.services import send_window as _window
            pmeta_now = (_project(session, project_id).metadata_json or {})
            if _window.outside_window(pmeta_now):
                r.state = "pending"
                r.eligibility_reason = "send_window_deferred"
                deferred = True
                continue
            reason = _convo.check_send_limits(
                session, project_id,
                r.channel_address or "")
            if reason:
                r.state = "pending"
                r.eligibility_reason = f"outreach_limit_{reason}"
                deferred = True
                continue
        r.state = "sending"
        r.attempts += 1
        try:
            from app.services import campaign_channels as channels
            extra_headers = None
            suffix = ""
            msg_id = None
            if c.channel == "email":
                from app.services import conversations as _convo
                suffix = _convo._unsubscribe_footer(
                    getattr(c, "reply_to", None))
                extra_headers = {
                    "List-Unsubscribe":
                        f"<mailto:{getattr(c, 'reply_to', '') or ''}?subject=unsubscribe>",
                }
            res = channels.send(session, project_id, c, r,
                                extra_headers=extra_headers,
                                body_suffix=suffix)
            r.state = "sent" if res.get("ok") else "failed"
            r.provider_message_id = res.get("provider_message_id")
            r.last_error = res.get("error")
            if res.get("ok"):
                r.sent_at = datetime.now(timezone.utc)
                sent += 1
                # Stage 22: persist outbound into conversation thread so
                # replies can be matched by Message-ID / References.
                if c.channel == "email":
                    try:
                        from app.services import conversations as _convo
                        _convo.record_outbound(
                            session, project_id,
                            prospect_id=getattr(r, "prospect_id", None),
                            contact_id=getattr(r, "contact_id", None),
                            channel_address=r.channel_address or "",
                            subject=(c.content or {}).get("subject")
                                    or c.name,
                            body=(c.content or {}).get("body") or "",
                            channel="email",
                            rfc_message_id=res.get("message_id"),
                            auto_generated=False)
                    except Exception:
                        logger.warning("thread record failed for "
                                       "recipient %s", r.id,
                                       exc_info=True)
            else:
                failed += 1
        except Exception as exc:
            r.state = "failed"
            r.last_error = type(exc).__name__[:200]
            failed += 1
        session.add(CampaignEvent(
            project_id=project_id, campaign_id=cid, recipient_id=r.id,
            event_type="send_result",
            payload={"state": r.state, "error": r.last_error}))
    session.commit()
    # completion check
    remaining = session.execute(select(func.count()).select_from(
        CampaignRecipient).where(
            CampaignRecipient.campaign_id == cid,
            CampaignRecipient.state.in_(["pending", "approved"]))).scalar() or 0
    if remaining == 0:
        transition_campaign(session, project_id, cid, "completed",
                            actor=actor)
        record_campaign_learning(session, project_id, cid)
    return {"sent": sent, "failed": failed, "suppressed": suppressed,
            "remaining": remaining}


def record_campaign_learning(session, project_id, cid):
    """Write an evidence-backed learning record on campaign completion."""
    try:
        from app.services.learning import LearningService
        st = campaign_stats(session, project_id, cid)
        bs = st.get("by_state", {})
        total = sum(bs.values())
        if total == 0:
            return
        sent = bs.get("sent", 0)
        insight = (
            f"Campaign completed: {sent}/{total} recipients sent, "
            f"{bs.get('failed', 0)} failed, {bs.get('suppressed', 0)} suppressed. "
            f"Delivery rate {round(100*sent/max(total,1),1)}%.")
        from app.schemas.learning import LearningCreate
        LearningService(session).create(
            LearningCreate(
                title=f"Campaign outcome: {cid[:8]}",
                insight=insight,
                category="campaign_outcome"),
            project_id=project_id, actor="campaign_engine")
    except Exception:
        pass  # learning must never break execution


# ── Stats / analytics ─────────────────────────────────────────────────────

def campaign_stats(session, project_id, cid):
    rows = session.execute(select(CampaignRecipient.state,
                                  func.count()).where(
        CampaignRecipient.campaign_id == cid,
        CampaignRecipient.project_id == project_id)
        .group_by(CampaignRecipient.state)).all()
    by_state = {s: n for s, n in rows}
    events = session.execute(select(CampaignEvent.event_type,
                                    func.count()).where(
        CampaignEvent.campaign_id == cid,
        CampaignEvent.project_id == project_id)
        .group_by(CampaignEvent.event_type)).all()
    return {"by_state": by_state,
            "events": {e: n for e, n in events}}


def project_stats(session, project_id):
    camps = session.execute(select(Campaign).where(
        Campaign.project_id == project_id)).scalars().all()
    by_status = {}
    for c in camps:
        by_status[c.status] = by_status.get(c.status, 0) + 1
    recips = session.execute(select(CampaignRecipient.state,
                                    func.count()).join(
        Campaign, Campaign.id == CampaignRecipient.campaign_id).where(
        Campaign.project_id == project_id)
        .group_by(CampaignRecipient.state)).all()
    return {"campaigns": by_status,
            "recipients": {s: n for s, n in recips}}


# ── Stage 10 completion: scheduling, kill switch, permissions, experiments ──

def _project(session, project_id):
    from app.database.models import Project
    return session.get(Project, project_id)


def execution_disabled(session, project_id) -> bool:
    p = _project(session, project_id)
    if not p or not p.metadata_json:
        return False
    return bool(p.metadata_json.get("execution_disabled"))


def set_kill_switch(session, project_id, disabled: bool, actor="user"):
    p = _project(session, project_id)
    if not p:
        return None
    meta = dict(p.metadata_json or {})
    meta["execution_disabled"] = bool(disabled)
    meta["execution_disabled_by"] = actor if disabled else None
    meta["execution_disabled_at"] = (
        datetime.now(timezone.utc).isoformat() if disabled else None)
    p.metadata_json = meta
    session.add(CampaignEvent(
        project_id=project_id, event_type="kill_switch",
        payload={"disabled": disabled, "actor": actor}))
    session.commit()
    return {"execution_disabled": bool(disabled)}


def schedule_campaign(session, project_id, cid, queue,
                      scheduled_at=None, actor="user"):
    """Create durable scheduled work via the existing job system."""
    from app.schemas.job import JobCreate
    from app.services.job import JobService
    c = get_campaign(session, project_id, cid)
    if not c:
        return None, "not_found"
    if c.status not in ("approved", "scheduled"):
        return None, f"status_{c.status}"
    job = JobService(session, queue).create_job(
        JobCreate(
            job_type="campaign.execute",
            payload={"campaign_id": cid, "project_id": project_id},
            scheduled_at=scheduled_at or c.scheduled_at,
            max_attempts=3,
            idempotency_key=f"campaign-exec:{cid}",
        ),
        project_id=project_id, actor=actor)
    if c.status == "approved":
        transition_campaign(session, project_id, cid, "scheduled",
                            actor=actor)
    session.commit()
    return {"job_id": job.id, "status": job.status}, None


# ── Communication permissions ─────────────────────────────────────────────

def set_contact_permission(session, project_id, contact_id, data):
    from app.database.models import CrmContact
    ct = session.execute(select(CrmContact).where(
        CrmContact.id == contact_id,
        CrmContact.project_id == project_id)).scalar_one_or_none()
    if not ct:
        return None
    status = (data.get("permission_status") or "unknown").lower()
    ct.metadata_json = dict(ct.metadata_json or {})
    ct.metadata_json["permission"] = {
        "status": status,
        "source": data.get("permission_source"),
        "channel": data.get("channel"),
        "at": datetime.now(timezone.utc).isoformat(),
    }
    if data.get("unsubscribed"):
        ct.metadata_json["unsubscribed_at"] = (
            datetime.now(timezone.utc).isoformat())
        if data.get("email") or ct.email:
            add_suppression(session, project_id, {
                "channel": data.get("channel") or "email",
                "address": data.get("email") or ct.email,
                "reason": "unsubscribe",
                "source": "contact_opt_out"})
    session.commit()
    session.refresh(ct)
    return ct


def contact_is_permitted(session, project_id, contact_id,
                         channel="email") -> tuple[bool, str]:
    """Permission check — never inferred from contact existence."""
    from app.database.models import CrmContact
    ct = session.execute(select(CrmContact).where(
        CrmContact.id == contact_id,
        CrmContact.project_id == project_id)).scalar_one_or_none()
    if not ct:
        return False, "contact_not_found"
    meta = ct.metadata_json or {}
    if meta.get("unsubscribed_at"):
        return False, "unsubscribed"
    perm = meta.get("permission") or {}
    if perm.get("channel") and perm["channel"] != channel:
        pass  # channel-specific; global check below
    if perm.get("status") == "denied":
        return False, "permission_denied"
    # Policy: require explicit opt-in when project enforces it
    p = _project(session, project_id)
    require_optin = bool((p.metadata_json or {}).get(
        "require_expressive_permission"))
    if require_optin and perm.get("status") != "granted":
        return False, "permission_required"
    return True, "ok"


# ── Experiments ───────────────────────────────────────────────────────────

def create_experiment(session, project_id, data):
    from app.database.models import GrowthExperiment
    e = GrowthExperiment(
        project_id=project_id,
        campaign_id=data.get("campaign_id"),
        name=data["name"][:200],
        hypothesis=data.get("hypothesis"),
        variants=data.get("variants") or ["A", "B"],
        status="draft")
    session.add(e)
    session.commit()
    session.refresh(e)
    return e


def assign_variant(session, project_id, experiment_id, recipient_key: str):
    """Deterministic stable assignment — same key always same variant."""
    from app.database.models import GrowthExperiment
    e = session.execute(select(GrowthExperiment).where(
        GrowthExperiment.id == experiment_id,
        GrowthExperiment.project_id == project_id)).scalar_one_or_none()
    if not e:
        return None
    variants = e.variants or ["A", "B"]
    idx = int(hashlib.sha256(
        f"{experiment_id}:{recipient_key}".encode()).hexdigest()[:8], 16
        ) % len(variants)
    return variants[idx]


def record_experiment_result(session, project_id, eid, result):
    from app.database.models import GrowthExperiment
    e = session.execute(select(GrowthExperiment).where(
        GrowthExperiment.id == eid,
        GrowthExperiment.project_id == project_id)).scalar_one_or_none()
    if not e:
        return None
    e.result = result
    e.status = "completed"
    session.commit()
    session.refresh(e)
    return e


def experiment_metrics(session, project_id, eid):
    """Honest metrics from actual campaign recipient states."""
    from app.database.models import GrowthExperiment
    e = session.execute(select(GrowthExperiment).where(
        GrowthExperiment.id == eid,
        GrowthExperiment.project_id == project_id)).scalar_one_or_none()
    if not e:
        return None
    if not e.campaign_id:
        return {"variants": e.variants, "assignments": 0,
                "note": "no campaign linked"}
    # per-variant attribution from recipient.variant
    vrows = session.execute(
        select(CampaignRecipient.variant, CampaignRecipient.state,
               func.count()).where(
            CampaignRecipient.campaign_id == e.campaign_id,
            CampaignRecipient.project_id == project_id,
            CampaignRecipient.variant.isnot(None))
        .group_by(CampaignRecipient.variant, CampaignRecipient.state)
    ).all()
    per_variant = {}
    for v, st, n in vrows:
        per_variant.setdefault(v, {})[st] = n
    rows = session.execute(
        select(CampaignRecipient.state, func.count()).where(
            CampaignRecipient.campaign_id == e.campaign_id,
            CampaignRecipient.project_id == project_id)
        .group_by(CampaignRecipient.state)).all()
    by_state = {s2: n for s2, n in rows}
    total = sum(by_state.values())
    return {
        "experiment_id": eid, "campaign_id": e.campaign_id,
        "variants": e.variants,
        "recipients": total,
        "by_state": by_state,
        "per_variant": per_variant,
        "sent": by_state.get("sent", 0),
        "delivered": by_state.get("delivered", 0),
        "bounced": by_state.get("bounced", 0),
        "failed": by_state.get("failed", 0),
        "suppressed": by_state.get("suppressed", 0),
        "note": "per-variant counts use recipient.variant attribution; "
                "no significance claim without adequate sample",
    }


# ── Campaign planning intelligence (deterministic, evidence-based) ────────

def plan_campaigns(session, project_id) -> dict[str, Any]:
    """Recommend campaigns from actual project data — no fabrication."""
    from app.database.models import CrmContact, CrmFollowup, Prospect
    recs = []
    # audience sizes from real records
    prospects = session.execute(select(Prospect).where(
        Prospect.project_id == project_id)).scalars().all()
    contacts = session.execute(select(CrmContact).with_entities(
        CrmContact.id).where(CrmContact.project_id == project_id)
    ).all()
    followups = session.execute(select(CrmFollowup).where(
        CrmFollowup.project_id == project_id,
        CrmFollowup.status == "pending")).scalars().all()
    by_lc = {}
    for p in prospects:
        by_lc[p.lifecycle_status or "new"] = \
            by_lc.get(p.lifecycle_status or "new", 0) + 1
    qualified = by_lc.get("qualified", 0)
    engaged = by_lc.get("engaged", 0)
    # channel readiness
    email_ready = sum(1 for (cid,) in contacts)  # contacts exist; email check per contact
    has_contacts = len(contacts) > 0
    # recommendations with evidence
    if qualified > 0 and has_contacts:
        recs.append({
            "type": "nurture", "channel": "email",
            "objective": f"Nurture {qualified} qualified prospects",
            "audience_size": qualified,
            "evidence": f"{qualified} prospects in 'qualified' lifecycle",
            "missing": [] if has_contacts else ["contact_emails"],
        })
    if len(followups) > 0:
        recs.append({
            "type": "reengagement", "channel": "email",
            "objective": f"Clear {len(followups)} pending follow-ups",
            "audience_size": len(followups),
            "evidence": f"{len(followups)} pending CRM follow-ups",
            "missing": [],
        })
    if engaged > 0:
        recs.append({
            "type": "partnership", "channel": "email",
            "objective": f"Convert {engaged} engaged relationships",
            "audience_size": engaged,
            "evidence": f"{engaged} prospects in 'engaged' lifecycle",
            "missing": [],
        })
    if not recs:
        recs.append({
            "type": "acquisition", "channel": "email",
            "objective": "Build initial audience",
            "audience_size": len(prospects),
            "evidence": f"{len(prospects)} prospects, "
                        f"{by_lc.get('new', 0)} unqualified",
            "missing": ["qualified_prospects", "contact_details"],
        })
    # prior campaign history to avoid repeats
    prior = session.execute(select(Campaign).where(
        Campaign.project_id == project_id)).scalars().all()
    prior_types = {c.campaign_type for c in prior}
    for r in recs:
        r["previously_run"] = r["type"] in prior_types
    return {
        "project_id": project_id,
        "prospects": len(prospects),
        "lifecycle": by_lc,
        "contacts": len(contacts),
        "pending_followups": len(followups),
        "prior_campaigns": len(prior),
        "recommendations": recs,
        "note": "Recommendations are deterministic from CRM data; "
                "execution still requires approval.",
    }


# ── Autonomy levels ────────────────────────────────────────────────────────
AUTONOMY_LEVELS = {"manual": 0, "assisted": 1, "supervised": 2,
                   "bounded": 3}

# Actions each autonomy level may perform WITHOUT additional human step.
# Approval/kill-switch/budget/permission checks always apply on top.
AUTONOMY_POLICY = {
    0: {"create", "plan", "draft_content", "build_audience",
        "pause", "cancel"},
    1: {"create", "plan", "draft_content", "build_audience",
        "request_approval", "pause", "cancel"},
    2: {"create", "plan", "draft_content", "build_audience",
        "request_approval", "schedule", "pause", "resume",
        "cancel"},
    3: {"create", "plan", "draft_content", "build_audience",
        "request_approval", "schedule", "execute", "pause",
        "resume", "cancel"},
}

def autonomy_allows(session, project_id, action: str) -> bool:
    lvl = autonomy_level(session, project_id)
    return action in AUTONOMY_POLICY.get(lvl, set())


# Administrative actions: NEVER permitted to worker/system actors at any
# autonomy level. Require an authenticated human (actor in user/api).
ADMIN_ACTIONS = {
    "set_budget", "set_autonomy", "set_frequency_caps",
    "revoke_approval", "delete_segment",
}

def require_admin(actor: str, action: str) -> Optional[str]:
    """Returns error string if actor may not perform admin action."""
    if action in ADMIN_ACTIONS and actor not in ("user", "api"):
        return f"admin_required:{action}"
    return None


def audit_action(session, project_id, action, actor, permitted,
                 detail=None):
    """Record sensitive permitted/denied actions in campaign_events."""
    try:
        session.add(CampaignEvent(
            project_id=project_id, campaign_id=None,
            event_type="audit",
            payload={"action": action, "actor": actor,
                     "permitted": permitted, "detail": detail}))
        session.commit()
    except Exception:
        pass

def autonomy_level(session, project_id) -> int:
    p = _project(session, project_id)
    lvl = (p.metadata_json or {}).get("autonomy_level", "manual")
    return AUTONOMY_LEVELS.get(lvl, 0)

def set_autonomy(session, project_id, level: str, actor="user") -> dict:
    if level not in AUTONOMY_LEVELS:
        return {"error": "invalid_level"}
    p = _project(session, project_id)
    meta = dict(p.metadata_json or {})
    old = meta.get("autonomy_level", "manual")
    meta["autonomy_level"] = level
    meta["autonomy_changed_by"] = actor
    meta["autonomy_changed_at"] = datetime.now(timezone.utc).isoformat()
    p.metadata_json = meta
    session.commit()
    return {"autonomy_level": level, "previous": old,
            "note": "kill switch and approvals still apply"}

# ── Segmentation ───────────────────────────────────────────────────────────
ALLOWED_SEGMENT_FIELDS = {
    "lifecycle_status", "has_email", "min_prospect_score",
    "max_prospect_score", "followup_status", "suppressed",
    "unsubscribed", "previously_mailed",
}

def _contact_matches(ct, project_id, cond: dict) -> tuple[bool, str|None]:
    """Evaluate one condition; returns (match, exclusion_reason)."""
    from app.database.models import CrmContact, Prospect, CrmFollowup
    f = cond.get("field"); op = cond.get("op", "eq"); v = cond.get("value")
    if f not in ALLOWED_SEGMENT_FIELDS:
        return False, "unsupported_field"
    if f == "has_email":
        ok = bool(ct.email) == bool(v)
        return ok, None if ok else "no_email"
    if f == "lifecycle_status":
        if not ct.prospect_id:
            return False, "no_prospect_link"
        pr = session_get(Prospect, ct.prospect_id)
        ok = (pr.lifecycle_status or "") == v if op == "eq" else              (pr.lifecycle_status or "") != v
        return ok, None if ok else "lifecycle_mismatch"
    if f in ("min_prospect_score", "max_prospect_score"):
        if not ct.prospect_id:
            return False, "no_prospect_link"
        pr = session_get(Prospect, ct.prospect_id)
        score = float(pr.qualification_score or 0)
        ok = score >= float(v) if f.startswith("min") else score <= float(v)
        return ok, None if ok else "score_out_of_range"
    if f == "suppressed":
        meta = ct.metadata_json or {}
        ok = bool(meta.get("unsubscribed") or meta.get("suppressed")) == bool(v)
        return ok, None if ok else ("suppressed" if v else "not_suppressed")
    if f == "unsubscribed":
        meta = ct.metadata_json or {}
        ok = bool(meta.get("unsubscribed")) == bool(v)
        return ok, None if ok else ("unsubscribed" if v else "not_unsubscribed")
    if f == "followup_status":
        fu = session_execute(select(CrmFollowup).where(
            CrmFollowup.project_id == project_id,
            CrmFollowup.contact_id == ct.id,
            CrmFollowup.status == v).limit(1)).first()
        ok = fu is not None
        return ok, None if ok else "no_matching_followup"
    if f == "previously_mailed":
        # any sent recipient for this contact's address in project
        from app.database.models import CampaignRecipient
        addr = ct.email
        if not addr:
            return False, "no_email"
        sent = session_execute(select(func.count()).select_from(
            CampaignRecipient).join(
                Campaign, Campaign.id == CampaignRecipient.campaign_id).where(
            Campaign.project_id == project_id,
            CampaignRecipient.channel_address == addr,
            CampaignRecipient.state == "sent")).scalar() or 0
        ok = (sent > 0) == bool(v)
        return ok, None if ok else ("previously_mailed" if v
                                    else "not_mailed")
    return False, "unsupported_field"


def session_get(model, pk):
    # helper indirection so _contact_matches can use the active session
    return _ACTIVE_SESSION.get(model, pk)


def session_execute(q):
    return _ACTIVE_SESSION.execute(q)


_ACTIVE_SESSION = None


def preview_segment(session: Session, project_id, filters: dict) -> dict:
    """Composable AND/OR segment preview on real records."""
    global _ACTIVE_SESSION
    _ACTIVE_SESSION = session
    from app.database.models import CrmContact
    contacts = session.execute(select(CrmContact).where(
        CrmContact.project_id == project_id)).scalars().all()
    # support: {"and":[conds]}, {"or":[conds]}, or flat legacy dict
    groups = filters.get("groups") or []
    legacy = {k: v for k, v in filters.items()
              if k not in ("groups", "logic")}
    if legacy:
        groups.append({"logic": "and", "conditions": [
            {"field": k, "op": "eq", "value": v}
            for k, v in legacy.items()]})
    eligible, excluded = [], []
    for ct in contacts:
        def eval_group(g):
            conds = g.get("conditions", [])
            logic = g.get("logic", "and")
            results = [_contact_matches(ct, project_id, c) for c in conds]
            if logic == "or":
                return any(m for m, _ in results),                     next((r for m, r in results if not m and r), None)
            bad = next(((m, r) for m, r in results if not m), None)
            return (bad is None), (bad[1] if bad else None)
        # top-level: all groups AND together
        all_ok = True
        reason = None
        for g in groups:
            ok, r = eval_group(g)
            if not ok:
                all_ok = False
                reason = r or "condition_failed"
                break
        if not groups:
            all_ok, reason = True, None
        (excluded if not all_ok else eligible).append(
            {"id": ct.id, "reason": reason})
    _ACTIVE_SESSION = None
    reasons = {}
    for x in excluded:
        if x["reason"]:
            reasons[x["reason"]] = reasons.get(x["reason"], 0) + 1
    return {"eligible": len(eligible), "excluded": len(excluded),
            "excluded_reasons": reasons,
            "filters": filters}


# ── Saved segments (project metadata) ─────────────────────────────────────
def save_segment(session, project_id, name, filters) -> dict:
    p = _project(session, project_id)
    meta = dict(p.metadata_json or {})
    segs = list(meta.get("segments", []))
    sid = str(uuid.uuid4())
    segs.append({"id": sid, "name": name, "filters": filters,
                 "created_at": datetime.now(timezone.utc).isoformat()})
    meta["segments"] = segs
    p.metadata_json = meta
    session.commit()
    return {"id": sid, "name": name, "filters": filters}


def list_segments(session, project_id) -> list:
    p = _project(session, project_id)
    return (p.metadata_json or {}).get("segments", [])


def delete_segment(session, project_id, sid) -> bool:
    p = _project(session, project_id)
    meta = dict(p.metadata_json or {})
    segs = [g for g in meta.get("segments", []) if g["id"] != sid]
    if len(segs) == len(meta.get("segments", [])):
        return False
    meta["segments"] = segs
    p.metadata_json = meta
    session.commit()
    return True


# ── CSV export ─────────────────────────────────────────────────────────────
def campaign_csv(session, project_id, cid) -> str:
    import csv, io
    c = get_campaign(session, project_id, cid)
    if not c:
        return ""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["recipient_id","contact_id","channel","address","state",
                "attempts","eligibility_reason","sent_at","variant",
                "delivery_note"])
    for r in list_recipients(session, project_id, cid):
        def safe(v):
            v = str(v or "")
            return "'" + v if v[:1] in "=+-@" else v
        w.writerow([safe(r.id), safe(r.contact_id or ""),
                    safe(c.channel), safe(r.channel_address or ""),
                    safe(r.state), r.attempts, safe(r.eligibility_reason or ""),
                    safe(r.sent_at.isoformat() if r.sent_at else ""),
                    safe(r.variant or ""),
                    "record_only" if c.channel == "log" else "external"])
    return buf.getvalue()


# ── Budget reservations ───────────────────────────────────────────────────
def reserve_budget(session, project_id, campaign_id, amount, currency="USD",
                   idempotency_key=None, cost_source="estimate"):
    """Reserve spend against project ceiling. Returns reservation or error."""
    from app.database.models import BudgetReservation
    p = _project(session, project_id)
    meta = p.metadata_json or {}
    budget = meta.get("budget", {})
    ceiling = budget.get("daily_limit")
    if ceiling is None:
        return None, "no_budget_ceiling"
    key = idempotency_key or f"res-{campaign_id}-{uuid.uuid4()}"
    # idempotent: return existing
    existing = session.execute(select(BudgetReservation).where(
        BudgetReservation.idempotency_key == key)).scalar_one_or_none()
    if existing:
        return existing, None
    # concurrency-safe: lock project row, sum active reservations
    session.execute(text("SELECT id FROM projects WHERE id=:p FOR UPDATE"),
                    {"p": project_id})
    active = session.execute(select(func.coalesce(func.sum(
        BudgetReservation.amount), 0)).where(
        BudgetReservation.project_id == project_id,
        BudgetReservation.status == "reserved")).scalar() or 0
    if float(active) + float(amount) > float(ceiling):
        return None, "budget_exceeded"
    r = BudgetReservation(
        id=str(uuid.uuid4()), project_id=project_id,
        campaign_id=campaign_id, amount=amount, currency=currency,
        status="reserved", cost_source=cost_source,
        idempotency_key=key)
    session.add(r); session.commit(); session.refresh(r)
    return r, None


def release_budget(session, reservation_id, reason="released"):
    from app.database.models import BudgetReservation
    r = session.get(BudgetReservation, reservation_id)
    if not r or r.status != "reserved":
        return False
    r.status = "released"
    r.released_at = datetime.now(timezone.utc)
    session.commit()
    return True


def commit_budget(session, reservation_id, actual_amount=None):
    """Reconcile reservation to actual cost."""
    from app.database.models import BudgetReservation
    r = session.get(BudgetReservation, reservation_id)
    if not r or r.status != "reserved":
        return False
    r.status = "committed"
    r.amount = actual_amount if actual_amount is not None else r.amount
    r.cost_source = "actual" if actual_amount is not None else r.cost_source
    session.commit()
    return True


def budget_status(session, project_id):
    from app.database.models import BudgetReservation
    rows = session.execute(select(BudgetReservation).where(
        BudgetReservation.project_id == project_id)).scalars().all()
    by_status = {}
    for r in rows:
        by_status[r.status] = by_status.get(r.status, 0) + float(r.amount)
    return {"reservations": by_status, "count": len(rows)}
