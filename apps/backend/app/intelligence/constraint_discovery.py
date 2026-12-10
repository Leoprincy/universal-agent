"""Stage 13.3: constraint & loophole discovery engine.

Identifies business restrictions (regulatory, licensing, platform
policy, contractual, geographic, operational, commercial) from
persisted research evidence, and documents legitimate exemptions,
permitted exceptions and alternative compliance pathways.

Safety posture: the engine NEVER recommends fraud, regulatory
evasion, deception, unauthorized access or contractual violations.
Unverified interpretations are stored as ``unverified_interpretation``
and flagged ``requires_professional_review``. Source URLs are only
accepted when they resolve against real evidence records — never
fabricated.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.models import (
    BusinessConstraint,
    ConstraintDiscoveryRun,
    GrowthOpportunity,
    Project,
)
from app.intelligence.opp_discovery import (
    _evidence_digest,
    _resolve_refs,
)
from app.intelligence.providers import ModelProviderError, get_provider
from app.intelligence.research import is_duplicate_title

logger = logging.getLogger(__name__)

CONSTRAINT_LIMIT = 8

CONSTRAINT_TYPES = {
    "regulatory", "licensing", "platform_policy", "contractual",
    "geographic", "operational", "commercial",
}
SEVERITIES = {"low", "medium", "high", "critical"}
EXEMPTION_TYPES = {
    "none", "verified_exception", "documented_exemption",
    "alternative_pathway", "unverified_interpretation",
}
VALIDITIES = {"current", "outdated", "unclear"}
# Exemption types that assert something NOT backed by an official
# source must be flagged for professional review.
REVIEW_EXEMPTIONS = {"unverified_interpretation"}

# Phrases that indicate evasion/fraud — deterministic safety net on top
# of the prompt-level prohibition.
_EVASION_TERMS = (
    "evade", "evasion", "circumvent the law", "bypass regulation",
    "avoid detection", "fake", "fraudulent", "bribe", "kickback",
    "unauthorized access", "violat", "break the contract",
    "terms of service violation",
)


class ConstraintRunNotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _contains_evasion_language(text: str) -> bool:
    low = text.lower()
    return any(t in low for t in _EVASION_TERMS)


def _resolve_source_url(url: str, evidence: list[dict[str, Any]]) -> bool:
    """A constraint source URL is only trusted when it matches a real
    evidence record's source_url (or the record has no URL and the
    source is the simulated provider itself)."""
    if not url:
        return False
    url_l = str(url).lower()
    for e in evidence:
        if e.get("source_url") and url_l == str(e["source_url"]).lower():
            return True
    return False


def _link_opportunity(
    session: Session, project_id: str, title_hint: str,
) -> str | None:
    """Match a declared related-opportunity title against real
    opportunities in the project. Unmatched hints are ignored."""
    if not title_hint:
        return None
    hint = title_hint.strip().lower()
    rows = session.scalars(
        select(GrowthOpportunity).where(
            GrowthOpportunity.project_id == project_id)
    ).all()
    for o in rows:
        if o.title.strip().lower() == hint:
            return o.id
    return None


async def run_constraint_discovery(
    sf: sessionmaker, settings: Settings, run_id: str
) -> dict[str, Any]:
    with sf() as session:
        run = session.get(ConstraintDiscoveryRun, run_id)
        if not run:
            raise ConstraintRunNotFound(
                f"constraint discovery run {run_id} not found")
        if run.status in ("completed", "partially_completed",
                          "failed", "cancelled"):
            out = dict(run.stats_json or {})
            out["idempotent_replay"] = True
            out["status"] = run.status
            return out

        run.status = "running"
        run.started_at = _now()
        session.commit()

        project = session.get(Project, run.project_id)
        if not project:
            run.status = "failed"
            run.error = "project not found"
            run.finished_at = _now()
            session.commit()
            return {"status": "failed", "error": run.error}

        stats: dict[str, Any] = {
            "evidence_records": 0, "constraints_created": 0,
            "duplicates_suppressed": 0, "unverified_sources": 0,
            "evasion_blocked": 0, "review_flagged": 0,
            "opportunities_linked": 0,
            "model_calls": 0, "simulated": False,
        }
        try:
            evidence = _evidence_digest(session, project.id)
            stats["evidence_records"] = len(evidence)
            existing_titles = list(session.scalars(
                select(BusinessConstraint.title).where(
                    BusinessConstraint.project_id == project.id)
            ).all())
            opp_titles = ", ".join(session.scalars(
                select(GrowthOpportunity.title).where(
                    GrowthOpportunity.project_id == project.id)
                .limit(15)).all()) or "(none)"

            provider = get_provider(settings)
            system = (
                "You are a compliance researcher. Identify REAL business "
                "constraints affecting this project: regulatory "
                "requirements, licensing/eligibility restrictions, "
                "platform policies, contractual limits, geographic "
                "restrictions, operational and commercial constraints. "
                "For each, document LEGITIMATE exemptions, permitted "
                "exceptions, or alternative compliance pathways — with "
                "an honest classification of how well-documented each "
                "is. Prioritize official government, regulatory and "
                "platform sources. Output JSON only: "
                '{"constraints": [{title, description, constraint_type, '
                "jurisdiction, source_name, source_url, severity, "
                "confidence, validity, exemption_type, "
                "exemption_details, requires_professional_review, "
                "related_opportunity, evidence_refs, risks}]}. "
                "constraint_type in regulatory|licensing|platform_policy|"
                "contractual|geographic|operational|commercial. severity "
                "in low|medium|high|critical. validity in "
                "current|outdated|unclear. exemption_type in "
                "none|verified_exception|documented_exemption|"
                "alternative_pathway|unverified_interpretation — use "
                "verified_exception ONLY when an official source "
                "explicitly documents it; otherwise prefer "
                "unverified_interpretation and set "
                "requires_professional_review=true. related_opportunity "
                "must copy an exact existing opportunity title or be "
                "empty. source_url must be copied verbatim from an "
                "Evidence source_url — never invent URLs. ABSOLUTELY "
                "NEVER recommend fraud, regulatory evasion, deception, "
                "unauthorized access, or contractual violations — if a "
                "constraint has no legitimate path, say so. Max 8."
            )
            ev_lines = "\n".join(
                f"- [{e['id']}] {e['title']} ({e['source_name'] or 'unknown'}): "
                f"{e['summary'][:200]}"
                + (f" URL: {e['source_url']}" if e.get("source_url") else "")
                for e in evidence
            ) or "(no persisted research evidence)"
            user = (
                f"Project: {project.name}\n"
                f"Description: {project.description or '(none)'}\n"
                f"Target audience: {project.target_audience or '(none)'}\n"
                f"Category: {project.category}\n\n"
                f"Existing opportunities (for related_opportunity links): "
                f"{opp_titles}\n\n"
                f"Evidence sources ({len(evidence)}):\n{ev_lines}\n\n"
                "Identify business constraints affecting this project and "
                "any documented exemptions or alternative compliance "
                "pathways. If evidence is insufficient, return fewer or "
                "zero constraints — do not fabricate rules or sources."
            )
            resp = await provider.complete(
                task="constraint_discovery", system=system, user=user,
                max_tokens=3072,
            )
            stats["model_calls"] = 1
            stats["simulated"] = bool(resp.simulated)

            payload = json.loads(resp.text)
            constraints = payload.get("constraints") or []
            # Honesty guard: simulated provider + zero evidence →
            # suppress (same rule as 13.1/13.2).
            if stats["simulated"] and not evidence:
                constraints = []
                stats["note"] = ("insufficient_evidence: no persisted "
                                 "research records; simulated provider "
                                 "output suppressed")

            created_ids: list[str] = []
            for d in constraints[:CONSTRAINT_LIMIT]:
                title = str(d.get("title", "")).strip()[:300]
                if not title:
                    continue
                # Deterministic safety net: never store evasion advice.
                blob = " ".join(str(d.get(k) or "") for k in (
                    "title", "description", "exemption_details"))
                if _contains_evasion_language(blob):
                    stats["evasion_blocked"] += 1
                    continue
                ctype = str(d.get("constraint_type") or "").strip()
                if ctype not in CONSTRAINT_TYPES:
                    ctype = "operational"
                severity = str(d.get("severity") or "medium").strip()
                if severity not in SEVERITIES:
                    severity = "medium"
                exemption = str(d.get("exemption_type") or "none").strip()
                if exemption not in EXEMPTION_TYPES:
                    exemption = "none"
                validity = str(d.get("validity") or "unclear").strip()
                if validity not in VALIDITIES:
                    validity = "unclear"
                # Source provenance: accept only URLs present in real
                # evidence; simulated/mock sources stay URL-less.
                raw_url = str(d.get("source_url") or "").strip()
                source_url = raw_url if _resolve_source_url(
                    raw_url, evidence) else None
                if raw_url and not source_url:
                    stats["unverified_sources"] += 1
                review = bool(d.get("requires_professional_review"))
                if exemption in REVIEW_EXEMPTIONS:
                    review = True
                # Legal/regulatory uncertainty always needs review.
                if ctype in ("regulatory", "licensing") and validity != "current":
                    review = True
                if is_duplicate_title(title, existing_titles):
                    stats["duplicates_suppressed"] += 1
                    continue
                resolved = _resolve_refs(
                    list(d.get("evidence_refs") or []), evidence)
                conf = d.get("confidence")
                try:
                    conf_val = (min(1.0, max(0.0, float(conf)))
                                if conf is not None else None)
                except (TypeError, ValueError):
                    conf_val = None
                opp_id = _link_opportunity(
                    session, project.id,
                    str(d.get("related_opportunity") or ""))
                if opp_id:
                    stats["opportunities_linked"] += 1
                if review:
                    stats["review_flagged"] += 1
                c = BusinessConstraint(
                    id=str(uuid.uuid4()),
                    project_id=project.id, run_id=run.id,
                    opportunity_id=opp_id,
                    title=title,
                    description=str(d.get("description") or title),
                    constraint_type=ctype,
                    jurisdiction=(str(d.get("jurisdiction")).strip()[:120]
                                  if d.get("jurisdiction") else None),
                    source_name=(str(d.get("source_name")).strip()[:200]
                                 if d.get("source_name") else None),
                    source_url=source_url,
                    severity=severity,
                    confidence=conf_val,
                    validity=validity,
                    exemption_type=exemption,
                    exemption_details=(
                        str(d.get("exemption_details"))[:4000]
                        if d.get("exemption_details") else None),
                    requires_professional_review=review,
                    status="needs_review" if review else "active",
                    metadata_json={
                        "discovery_method": "stage13_3_constraint_discovery",
                        "evidence_refs": list(d.get("evidence_refs") or []),
                        "resolved_evidence_ids": resolved,
                        "risks": list(d.get("risks") or []),
                        "simulated": stats["simulated"],
                        "generated_by": resp.provider,
                        "model": resp.model,
                        "legal_notice": (
                            "Informational only — not legal advice. "
                            "Verify with a qualified professional."),
                    },
                )
                session.add(c)
                existing_titles.append(title)
                created_ids.append(c.id)
                stats["constraints_created"] += 1

            session.flush()
            run.status = ("completed"
                          if stats["constraints_created"] or not constraints
                          else "partially_completed")
            if not constraints:
                run.status = "completed"
            run.stats_json = {**stats, "constraint_ids": created_ids}
            run.finished_at = _now()
            session.commit()
            return {"run_id": run.id, "status": run.status, **stats}

        except ModelProviderError as exc:
            run.status = "failed"
            run.error = f"model provider error: {exc}"
            run.stats_json = stats
            run.finished_at = _now()
            session.commit()
            return {"run_id": run.id, "status": "failed",
                    "error": run.error}
        except Exception as exc:  # honest failure, bounded by job retries
            run.status = "failed"
            run.error = str(exc)[:500]
            run.stats_json = stats
            run.finished_at = _now()
            session.commit()
            raise
