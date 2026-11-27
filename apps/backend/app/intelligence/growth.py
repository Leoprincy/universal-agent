"""Stage 11 — Growth intelligence, experimentation & optimization.

Deterministic metrics/attribution/experiments/opportunities/learning/
recommendations computed from existing Stage 7-10 records.
LLM-free core; honest unknown-vs-zero semantics throughout.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    Campaign, CampaignRecipient, CrmContact, CrmConversion,
    CrmFollowup, GrowthExperiment, GrowthOpportunity, LearningRecord,
    Prospect,
)

ZERO = 0
UNKNOWN = "unknown"


# ── Metrics engine ─────────────────────────────────────────────────────────

def growth_metrics(session: Session, project_id: str,
                   days: int = 30) -> dict[str, Any]:
    """Deterministic metrics from real records. Zero != unknown."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    prospects = session.execute(select(Prospect).where(
        Prospect.project_id == project_id)).scalars().all()
    campaigns = session.execute(select(Campaign).where(
        Campaign.project_id == project_id)).scalars().all()
    recipients = session.execute(select(CampaignRecipient).join(
        Campaign, Campaign.id == CampaignRecipient.campaign_id).where(
        Campaign.project_id == project_id)).scalars().all()
    conversions = session.execute(select(CrmConversion).where(
        CrmConversion.project_id == project_id)).scalars().all()
    followups = session.execute(select(CrmFollowup).where(
        CrmFollowup.project_id == project_id)).scalars().all()

    by_lc: dict[str, int] = {}
    for p in prospects:
        k = p.lifecycle_status or "new"
        by_lc[k] = by_lc.get(k, 0) + 1
    camp_by_status: dict[str, int] = {}
    for c in campaigns:
        camp_by_status[c.status] = camp_by_status.get(c.status, 0) + 1
    rec_by_state: dict[str, int] = {}
    for r in recipients:
        rec_by_state[r.state] = rec_by_state.get(r.state, 0) + 1
    conv_outcomes: dict[str, int] = {}
    for cv in conversions:
        conv_outcomes[cv.outcome] = conv_outcomes.get(cv.outcome, 0) + 1

    sent = rec_by_state.get("sent", 0)
    delivered = rec_by_state.get("delivered", 0)
    bounced = rec_by_state.get("bounced", 0)
    failed = rec_by_state.get("failed", 0)
    suppressed = rec_by_state.get("suppressed", 0)
    total_recipients = len(recipients)

    # honest denominators: log-channel 'sent' is record-only, NOT delivery
    log_only = all(c.channel == "log" for c in campaigns) if campaigns else True
    return {
        "window_days": days,
        "prospects": {
            "total": len(prospects), "by_lifecycle": by_lc,
            "qualified": by_lc.get("qualified", 0),
            "engaged": by_lc.get("engaged", 0),
            "converted": conv_outcomes.get("converted", 0),
            "lost": conv_outcomes.get("lost", 0),
        },
        "campaigns": {
            "total": len(campaigns), "by_status": camp_by_status,
            "completed": camp_by_status.get("completed", 0),
            "failed": camp_by_status.get("failed", 0),
        },
        "recipients": {
            "total": total_recipients, "by_state": rec_by_state,
            "sent_record_only": sent if log_only else 0,
            "external_sent": 0 if log_only else sent,
            "delivered": delivered, "bounced": bounced,
            "failed": failed, "suppressed": suppressed,
            "delivery_rate": (round(delivered / sent, 3)
                              if sent and delivered else
                              (0 if sent else UNKNOWN)),
            "note": "log-channel sends are record-only, not delivery",
        },
        "conversions": {
            "total": len(conversions), "by_outcome": conv_outcomes,
            "rate": (round(conv_outcomes.get("converted", 0)
                           / max(len(prospects), 1), 4)
                     if prospects else UNKNOWN),
        },
        "followups": {"total": len(followups),
                      "pending": sum(1 for f in followups
                                     if f.status == "pending")},
        "data_coverage": {
            "has_campaigns": bool(campaigns),
            "has_recipients": bool(recipients),
            "has_conversions": bool(conversions),
            "has_delivery_evidence": delivered > 0,
        },
    }


# ── Attribution ────────────────────────────────────────────────────────────

def attribute_outcomes(session: Session, project_id: str) -> dict[str, Any]:
    """First-touch/last-touch/campaign attribution from real records."""
    prospects = session.execute(select(Prospect).where(
        Prospect.project_id == project_id)).scalars().all()
    recipients = session.execute(select(CampaignRecipient).join(
        Campaign).where(Campaign.project_id == project_id)
        ).scalars().all()
    conversions = session.execute(select(CrmConversion).where(
        CrmConversion.project_id == project_id)).scalars().all()

    # map contact/prospect -> campaigns touched
    contact_campaigns: dict[str, list[str]] = {}
    for r in recipients:
        if r.contact_id:
            contact_campaigns.setdefault(r.contact_id, []).append(
                r.campaign_id)
    conv_records = []
    for cv in conversions:
        cid = getattr(cv, "contact_id", None) or getattr(
            cv, "prospect_id", None)
        campaigns_touched = contact_campaigns.get(cid, [])
        conv_records.append({
            "conversion_id": cv.id, "outcome": cv.outcome,
            "contact_id": cid,
            "campaign_ids": campaigns_touched,
            "attribution": ("campaign_associated"
                            if campaigns_touched else "unattributed"),
            "first_touch": campaigns_touched[0] if campaigns_touched
                           else None,
            "last_touch": campaigns_touched[-1] if campaigns_touched
                          else None,
        })
    return {
        "project_id": project_id,
        "conversions": conv_records,
        "attributed": sum(1 for c in conv_records
                          if c["attribution"] != "unattributed"),
        "unattributed": sum(1 for c in conv_records
                            if c["attribution"] == "unattributed"),
        "note": "association only — not causal attribution",
    }


# ── Experiment evaluation ──────────────────────────────────────────────────

def evaluate_experiment(session: Session, project_id: str,
                        eid: str) -> Optional[dict[str, Any]]:
    e = session.execute(select(GrowthExperiment).where(
        GrowthExperiment.id == eid,
        GrowthExperiment.project_id == project_id)).scalar_one_or_none()
    if not e:
        return None
    # per-variant metrics from campaign recipients
    rows = session.execute(select(
        CampaignRecipient.variant, CampaignRecipient.state,
        func.count()).join(Campaign,
            Campaign.id == CampaignRecipient.campaign_id).where(
        Campaign.project_id == project_id,
        CampaignRecipient.experiment_id == eid,
        CampaignRecipient.variant.isnot(None))
        .group_by(CampaignRecipient.variant,
                  CampaignRecipient.state)).all()
    per_variant: dict[str, dict[str, int]] = {}
    for v, st, n in rows:
        per_variant.setdefault(v, {})[st] = n
    variants = e.variants or []
    # min sample check
    MIN_SAMPLE = 30
    total = sum(sum(d.values()) for d in per_variant.values())
    verdict = "insufficient_evidence"
    if total >= MIN_SAMPLE and len(per_variant) >= 2:
        # compare sent rates honestly
        rates = {}
        for v, d in per_variant.items():
            sent = d.get("sent", 0)
            tot = sum(d.values())
            rates[v] = sent / tot if tot else 0
        best = max(rates, key=rates.get)
        worst = min(rates, key=rates.get)
        if rates[best] - rates[worst] > 0.05:
            verdict = "promising" if rates[best] > rates[worst] else \
                "inconclusive"
        else:
            verdict = "inconclusive"
    elif total > 0:
        verdict = "insufficient_evidence"
    e.result = {"per_variant": per_variant, "total": total,
                "verdict": verdict, "min_sample": MIN_SAMPLE,
                "evaluated_at": datetime.now(timezone.utc).isoformat()}
    e.status = "completed" if e.status == "running" else e.status
    session.commit()
    return e.result


# ── Opportunity discovery ──────────────────────────────────────────────────

def discover_opportunities(session: Session, project_id: str) -> list[dict]:
    """Deterministic opportunities from real metrics — deduplicated."""
    m = growth_metrics(session, project_id)
    existing = session.execute(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == project_id)).scalars().all()
    existing_keys = {o.slug for o in existing}
    new_opps = []

    def _opp(key, title, category, evidence, confidence, effort,
             action):
        if key in existing_keys:
            return
        slug = hashlib.sha256(f"{project_id}:{key}".encode()).hexdigest()[:16]
        if slug in existing_keys:
            return
        op = GrowthOpportunity(
            id=__import__("uuid").uuid4().hex[:36] if False else
            str(__import__("uuid").uuid4()),
            project_id=project_id, title=title[:200], slug=slug,
            problem_statement=evidence[:2000],
            hypothesis=f"Addressing {category} may improve growth",
            proposed_mechanism=action[:2000],
            target_audience="qualified prospects",
            category=category[:50],
            estimated_impact="medium", estimated_effort=effort,
            confidence_score=0.7 if confidence == "high" else
                (0.5 if confidence == "medium" else 0.3),
            priority="p2_medium", status="draft")
        session.add(op)
        new_opps.append({"slug": slug, "title": title,
                         "category": category, "evidence": evidence,
                         "confidence": confidence})

    # underperforming: campaigns completed but low send rate
    rs = m["recipients"]
    if rs["total"] > 0 and rs["suppressed"] > rs["total"] * 0.5:
        _opp("high_suppression", "High suppression rate",
             "acquisition",
             f"{rs['suppressed']}/{rs['total']} recipients suppressed",
             "medium", "low",
             "Review permission/suppression sources")
    # missed follow-ups
    if m["followups"]["pending"] > 5:
        _opp("followup_backlog", "Follow-up backlog",
             "activation",
             f"{m['followups']['pending']} pending follow-ups",
             "high", "low", "Clear pending follow-up queue")
    # no conversions despite activity
    if m["campaigns"]["completed"] > 0 and \
            m["conversions"]["total"] == 0:
        _opp("no_conversions", "Activity without conversions",
             "revenue",
             f"{m['campaigns']['completed']} completed campaigns, "
             "0 conversions recorded",
             "medium", "medium",
             "Review targeting and offer alignment")
    # low engagement
    if rs["total"] > 10 and rs.get("delivered", 0) == 0 and \
            rs.get("sent_record_only", 0) > 0:
        _opp("record_only_only", "No verified delivery evidence",
             "experimentation",
             "All sends are record-only; no delivery confirmation",
             "high", "low",
             "Configure real delivery provider or accept limitation")
    session.commit()
    return new_opps


# ── Learning capture ───────────────────────────────────────────────────────

def capture_learning(session: Session, project_id: str,
                     category: str, observation: str,
                     evidence: dict, confidence: str = "observed",
                     source: str = "growth_engine") -> Optional[LearningRecord]:
    """Idempotent learning write — dedup on title+category."""
    title = f"{category}:{hashlib.sha256(observation.encode()).hexdigest()[:12]}"
    existing = session.execute(select(LearningRecord).where(
        LearningRecord.project_id == project_id,
        LearningRecord.title == title)).scalar_one_or_none()
    if existing:
        return None
    from app.schemas.learning import LearningCreate
    from app.services.learning import LearningService
    rec = LearningService(session).create(
        LearningCreate(title=title, insight=observation,
                       category=category),
        project_id=project_id, actor=source)
    return rec


# ── Strategy recommendations ───────────────────────────────────────────────

def generate_recommendations(session: Session,
                             project_id: str) -> list[dict]:
    """Deterministic recommendations from metrics + learnings."""
    m = growth_metrics(session, project_id)
    learnings = session.execute(select(LearningRecord).where(
        LearningRecord.project_id == project_id)).scalars().all()
    recs = []
    cov = m["data_coverage"]
    if not cov["has_campaigns"]:
        recs.append({"type": "bootstrap", "priority": "high",
                     "recommendation": "Create first campaign",
                     "reason": "No campaigns exist",
                     "evidence": "campaigns.total=0",
                     "approval_required": True})
    if m["followups"]["pending"] > 3:
        recs.append({"type": "crm_hygiene", "priority": "medium",
                     "recommendation": "Clear follow-up backlog",
                     "reason": f"{m['followups']['pending']} pending",
                     "evidence": "followups.pending",
                     "approval_required": False})
    if cov["has_campaigns"] and not cov["has_delivery_evidence"]:
        recs.append({"type": "experimentation", "priority": "high",
                     "recommendation": "Enable delivery tracking",
                     "reason": "No verified delivery evidence",
                     "evidence": "data_coverage.has_delivery_evidence=false",
                     "approval_required": False})
    if learnings:
        recs.append({"type": "leverage_learning", "priority": "low",
                     "recommendation": "Review validated learnings",
                     "reason": f"{len(learnings)} learning records",
                     "evidence": "learning_records.count",
                     "approval_required": False})
    return recs


# ── Optimization cycle (idempotent) ────────────────────────────────────────

def optimization_cycle(session: Session, project_id: str) -> dict:
    """One bounded optimization pass. Idempotent via dedup keys."""
    metrics = growth_metrics(session, project_id)
    opps = discover_opportunities(session, project_id)
    recs = generate_recommendations(session, project_id)
    # capture learning from metrics snapshot
    learn = capture_learning(
        session, project_id, "metrics_snapshot",
        f"Metrics: {metrics['prospects']['total']} prospects, "
        f"{metrics['campaigns']['total']} campaigns, "
        f"{metrics['conversions']['total']} conversions",
        {"metrics": metrics})
    return {
        "project_id": project_id,
        "metrics": metrics,
        "new_opportunities": len(opps),
        "opportunities": opps,
        "recommendations": recs,
        "learning_recorded": learn is not None,
        "ran_at": datetime.now(timezone.utc).isoformat(),
    }
