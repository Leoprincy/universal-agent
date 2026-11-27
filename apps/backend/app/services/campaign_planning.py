"""Stage 10 advanced planning + AI content generation.

Deterministic planning consumes Stage 7/8/9/10 records.
Content generation uses the existing LLM provider with a
deterministic template fallback — never invents facts.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    Campaign, CrmContact, CrmConversion, CrmFollowup,
    CrmOrganization, GrowthOpportunity, Project, Prospect,
    TargetProfile,
)
from app.services.campaigns import get_campaign


def _smtp_ready() -> bool:
    return bool(os.environ.get("UGA_SMTP_HOST"))


def plan_campaigns(session: Session, project_id: str) -> dict[str, Any]:
    prospects = session.execute(select(Prospect).where(
        Prospect.project_id == project_id)).scalars().all()
    contacts = session.execute(select(CrmContact).where(
        CrmContact.project_id == project_id)).scalars().all()
    followups = session.execute(select(CrmFollowup).where(
        CrmFollowup.project_id == project_id,
        CrmFollowup.status == "pending")).scalars().all()
    conversions = session.execute(select(CrmConversion).where(
        CrmConversion.project_id == project_id,
        CrmConversion.outcome == "converted")).scalars().all()
    losses = session.execute(select(CrmConversion).where(
        CrmConversion.project_id == project_id,
        CrmConversion.outcome == "lost")).scalars().all()
    opportunities = session.execute(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == project_id)).scalars().all()
    profiles = session.execute(select(TargetProfile).where(
        TargetProfile.project_id == project_id)).scalars().all()
    from app.database.models import LearningRecord
    learnings = session.execute(select(LearningRecord).where(
        LearningRecord.project_id == project_id,
        LearningRecord.category == "campaign_outcome")
        .order_by(LearningRecord.created_at.desc()).limit(10)
    ).scalars().all()

    by_lc: dict[str, int] = {}
    for p in prospects:
        k = p.lifecycle_status or "new"
        by_lc[k] = by_lc.get(k, 0) + 1
    qualified = by_lc.get("qualified", 0)
    engaged = by_lc.get("engaged", 0)
    contacted = by_lc.get("contacted", 0)
    emails = sum(1 for c in contacts if c.email)
    prior = session.execute(select(Campaign).where(
        Campaign.project_id == project_id)).scalars().all()
    prior_types = {c.campaign_type for c in prior}

    recs: list[dict[str, Any]] = []

    def _rec(ctype, channel, objective, audience, evidence, missing, kpis):
        recs.append({
            "type": ctype, "channel": channel, "objective": objective,
            "audience_size": audience, "evidence": evidence,
            "missing": missing, "kpis": kpis,
            "previously_run": ctype in prior_types,
        })

    if qualified and emails:
        _rec("nurture", "email",
             f"Nurture {qualified} qualified prospects", qualified,
             f"{qualified} prospects at 'qualified'; {emails} contacts "
             f"with email", [], ["reply_rate", "qualified_to_engaged"])
    if followups:
        _rec("reengagement", "email",
             f"Clear {len(followups)} pending follow-ups",
             len(followups),
             f"{len(followups)} open CRM follow-up recommendations",
             [], ["followups_completed", "replies"])
    if engaged:
        _rec("partnership", "email",
             f"Deepen {engaged} engaged relationships", engaged,
             f"{engaged} prospects at 'engaged' lifecycle",
             [], ["meetings", "conversions"])
    if contacted and not engaged:
        _rec("nurture", "email",
             f"Advance {contacted} contacted prospects", contacted,
             f"{contacted} contacted but not engaged",
             [], ["engaged_rate"])
    if opportunities:
        _rec("acquisition", "email",
             f"Act on opportunity: {opportunities[0].title[:80]}",
             len(prospects),
             f"{len(opportunities)} Stage-7 opportunities; top: "
             f"{opportunities[0].title[:60]}",
             [] if emails else ["contact_details"],
             ["responses", "conversions"])
    if losses:
        _rec("reengagement", "email",
             f"Re-engage {len(losses)} lost opportunities",
             len(losses),
             f"{len(losses)} recorded losses — win-back audience",
             [], ["re_engagement_rate"])
    if not recs:
        _rec("acquisition", "email", "Build initial audience",
             len(prospects),
             f"{len(prospects)} prospects ({by_lc.get('new', 0)} new), "
             f"{len(contacts)} contacts, {len(profiles)} profiles",
             ["contact_details"] if not emails else
             ["qualified_prospects"],
             ["eligible_recipients", "responses"])

    for r in recs:
        r["informed_by_learnings"] = bool(learnings)
        if learnings:
            r["evidence"] += (f"; {len(learnings)} prior campaign "
                              "outcomes reviewed")
    return {
        "project_id": project_id,
        "funnel": {
            "prospects": len(prospects), "lifecycle": by_lc,
            "contacts": len(contacts),
            "contacts_with_email": emails,
            "pending_followups": len(followups),
            "conversions": len(conversions), "losses": len(losses),
            "opportunities": len(opportunities),
            "target_profiles": len(profiles),
            "prior_campaigns": len(prior),
        },
        "top_opportunities": [o.title for o in opportunities[:3]],
        "learnings": [{"id": l.id, "title": l.title,
                       "insight": l.insight[:200]}
                      for l in learnings],
        "learning_note": (f"{len(learnings)} validated campaign "
                          "outcomes inform these recommendations"
                          if learnings else
                          "no validated campaign outcomes yet"),
        "recommendations": recs,
        "channels": {
            "email": "smtp" if _smtp_ready() else "unavailable",
            "log": "record_only",
        },
        "note": "Deterministic from Stage 7/8/9/10 records; "
                "execution requires approval.",
    }


# ── AI content generation ─────────────────────────────────────────────────

_TEMPLATES = {
    "intro": "Hi {name},\n\n{product_line}\n\nWould you be open to a "
             "brief conversation?",
    "followup": "Hi {name},\n\nFollowing up on our note about {topic}.",
    "partnership": "Hi {name},\n\n{product_line}\n\nWe would like to "
                   "explore a partnership.",
    "product": "Hi {name},\n\nIntroducing {product_line}",
    "reengagement": "Hi {name},\n\nIt has been a while — {product_line}",
    "meeting": "Hi {name},\n\n{product_line}\n\nWould a 20-minute call "
               "work?",
}


def generate_campaign_content(
    session: Session, project_id: str, campaign_id: str,
    draft_type: str = "intro", contact_id: Optional[str] = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    c = get_campaign(session, project_id, campaign_id)
    if not c:
        return {"error": "not_found"}
    proj = session.get(Project, project_id)
    pname = proj.name if proj else "our product"
    contact = None
    if contact_id:
        contact = session.execute(select(CrmContact).where(
            CrmContact.id == contact_id,
            CrmContact.project_id == project_id)).scalar_one_or_none()
    name = (contact.name.split()[0] if contact and contact.name
            else "there")
    org = ""
    if contact and contact.organization_id:
        o = session.get(CrmOrganization, contact.organization_id)
        org = o.name if o else ""
    product_line = (f"{pname} helps teams grow."
                    if not org else f"{pname} helps {org} grow.")
    topic = c.objective or c.name
    ctx = {"name": name, "product_line": product_line, "topic": topic}

    body: Optional[str] = None
    source = "template"
    if use_llm:
        try:
            from app.core.config import get_settings
            from app.intelligence.providers import get_provider
            provider = get_provider(get_settings())
            system = (
                "You write concise, honest outreach copy. Never invent "
                "facts, statistics, or relationships. Return JSON: "
                '{"subject": str, "body": str}.')
            user = (f"Type: {draft_type}. Objective: {topic}. "
                    f"Product: {pname}. Recipient: {name}. "
                    f"Org: {org or 'unknown'}.")
            resp = asyncio.new_event_loop().run_until_complete(
                provider.complete(task="campaign_content",
                                   system=system, user=user,
                                   max_tokens=600, timeout=20))
            text = getattr(resp, "text", str(resp))
            m = re.search(r"\{.*\}", text, re.S)
            if m:
                parsed = json.loads(m.group(0))
                if parsed.get("body") and len(parsed["body"]) < 5000:
                    body = parsed["body"]
                    source = "llm"
        except Exception:
            body = None
    if body is None:
        tpl = _TEMPLATES.get(draft_type, _TEMPLATES["intro"])
        try:
            body = tpl.format(**ctx)
        except KeyError:
            body = tpl
    subject = f"{draft_type.title()} — {c.name[:60]}"
    versions = list((c.content or {}).get("versions", []))
    versions.append({
        "type": draft_type, "subject": subject, "body": body,
        "source": source,
        "at": datetime.now(timezone.utc).isoformat(),
        "contact_id": contact_id,
    })
    c.content = {**(c.content or {}), "subject": subject, "body": body,
                 "versions": versions[-20:]}
    c.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(c)
    return {"subject": subject, "body": body, "source": source,
            "versions": len(versions)}
