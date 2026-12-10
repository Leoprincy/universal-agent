"""Stage 13.5: evidence & market validation engine.

Determines whether discovered opportunities are supported by credible
evidence or are merely assumptions.

Rules:
- Evidence is the Stage 7 ``ResearchRecord`` rows explicitly linked to
  the opportunity via ``OpportunityResearchAssociation`` — project-level
  research is NOT assumed to support a specific opportunity.
- Source quality, freshness, relevance, independence, duplication and
  contradiction signals are computed deterministically; the model
  provider only supplies qualitative demand/pain/relevance assessments
  and assumption verdicts.
- A high model ``confidence`` score NEVER validates an opportunity —
  the outcome is computed from evidence metrics and contradiction
  signals only.
- Assumptions are tracked per-opportunity with lifecycle status
  ``unverified | supported | contradicted | invalidated``.
- Assessments are append-only history: a new assessment supersedes
  prior ``active`` rows for the same opportunity instead of overwriting.
- Same honesty guard: simulated provider + zero linked evidence →
  ``insufficient_evidence``, never fabricated validation.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.models import (
    GrowthOpportunity,
    OpportunityResearchAssociation,
    ResearchRecord,
    ValidationAssessment,
    ValidationRun,
    Project,
)
from app.intelligence.providers import (
    ModelProviderError, get_provider, model_health_note)

logger = logging.getLogger(__name__)

OUTCOMES = {
    "validated", "partially_validated", "insufficient_evidence",
    "rejected", "needs_review",
}
ASSUMPTION_STATUSES = {
    "unverified", "supported", "contradicted", "invalidated",
}
ASSESSMENT_STATUSES = {"active", "superseded", "dismissed"}

OPPORTUNITY_LIMIT = 10
FRESH_DAYS = 180

# source_type credibility tiers (Stage 7 constraint values)
CREDIBLE_SOURCE_TYPES = {
    "user_interview", "app_review", "analytics", "market_report",
}
PRIMARY_SOURCE_TYPES = {"user_interview", "app_review", "analytics"}

# Deterministic contradiction markers — explicit negation language only.
CONTRADICTION_MARKERS = (
    "contradict", "no evidence of", "does not support", "fails to",
    "negative feedback", "customer complaints", "churn",
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ValidationRunNotFound(Exception):
    pass


def _norm_key(record: ResearchRecord) -> str:
    """Dedup key: normalized URL when present, else normalized title."""
    url = (record.source_url or "").strip().lower()
    url = re.sub(r"^https?://", "", url).rstrip("/")
    if url:
        return f"url:{url}"
    title = re.sub(r"\W+", " ", (record.title or "").lower()).strip()
    return f"title:{title}"


def _is_fresh(record: ResearchRecord, now: datetime) -> bool:
    ts = record.collected_at or record.observed_at
    if ts is None:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (now - ts) <= timedelta(days=FRESH_DAYS)


def _has_contradiction_marker(record: ResearchRecord) -> bool:
    text = " ".join(
        str(x or "") for x in (
            record.title, record.observation_summary,
            record.source_quote, record.interpretation_notes,
        )
    ).lower()
    return any(m in text for m in CONTRADICTION_MARKERS)


def _extract_assumptions(opp: GrowthOpportunity) -> list[dict[str, Any]]:
    """Pull assumption statements out of opportunity metadata/hypothesis."""
    out: list[dict[str, Any]] = []
    meta = opp.metadata_json or {}
    seen: set[str] = set()

    def add(text: Any) -> None:
        s = str(text or "").strip()[:400]
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append({"text": s, "status": "unverified", "reason": None})

    for key in ("unsupported_assumptions", "assumptions"):
        raw = meta.get(key)
        if isinstance(raw, list):
            for item in raw[:8]:
                if isinstance(item, dict):
                    add(item.get("text") or item.get("statement")
                        or item.get("assumption"))
                else:
                    add(item)
        elif isinstance(raw, str):
            add(raw)
    # The hypothesis itself is inherently an unverified claim.
    if opp.hypothesis:
        add(f"Hypothesis: {str(opp.hypothesis)[:300]}")
    return out[:12]


def _evidence_metrics(
    records: list[ResearchRecord], now: datetime, settings: Settings,
) -> dict[str, Any]:
    """Deterministic source-quality metrics for one opportunity."""
    keys = [_norm_key(r) for r in records]
    unique_keys = set(keys)
    credible = [r for r in records
                if r.source_type in CREDIBLE_SOURCE_TYPES]
    fresh = [r for r in records if _is_fresh(r, now)]
    contradictions = [r for r in records if _has_contradiction_marker(r)]
    n = len(records)
    credible_ratio = len(credible) / n if n else 0.0
    fresh_ratio = len(fresh) / n if n else 0.0
    independence_ratio = len(unique_keys) / n if n else 0.0
    dup_ratio = 1.0 - independence_ratio
    contra_ratio = len(contradictions) / n if n else 0.0
    quality = (
        settings.validation_weight_credible_ratio * credible_ratio
        + settings.validation_weight_fresh_ratio * fresh_ratio
        + settings.validation_weight_independence_ratio * independence_ratio
        - settings.validation_weight_duplicate_penalty * dup_ratio
        - settings.validation_weight_contradiction_penalty * contra_ratio
    )
    quality = round(max(0.0, min(1.0, quality)), 2)
    return {
        "evidence_count": n,
        "credible_count": len(credible),
        "primary_count": sum(
            1 for r in records if r.source_type in PRIMARY_SOURCE_TYPES),
        "fresh_count": len(fresh),
        "independent_sources": len(unique_keys),
        "duplicate_sources": n - len(unique_keys),
        "contradictions": len(contradictions),
        "evidence_quality": quality,
        "evidence_ids": [r.id for r in records],
    }


def _decide_outcome(
    metrics: dict[str, Any],
    model_outcome: str | None,
    model_requests_review: bool,
) -> tuple[str, bool]:
    """Deterministic outcome — model confidence never validates."""
    n = metrics["evidence_count"]
    if n == 0:
        return "insufficient_evidence", False
    if metrics["contradictions"] > 0 or model_requests_review:
        return "needs_review", True
    if model_outcome == "rejected" and metrics["evidence_quality"] < 0.4:
        return "rejected", False
    if (
        metrics["evidence_quality"] >= 0.6
        and metrics["credible_count"] >= 2
        and metrics["independent_sources"] >= 2
        and metrics["fresh_count"] >= 1
    ):
        return "validated", False
    if metrics["evidence_quality"] >= 0.3:
        return "partially_validated", False
    if model_outcome == "rejected":
        return "rejected", False
    return "needs_review", True


def _apply_assumption_verdicts(
    assumptions: list[dict[str, Any]],
    verdicts: Any,
) -> None:
    """Merge model verdicts into assumptions; unknown → unverified."""
    if not isinstance(verdicts, list):
        return
    by_text = {
        str(v.get("text") or "").strip().lower(): v
        for v in verdicts if isinstance(v, dict)
    }
    for a in assumptions:
        v = by_text.get(str(a["text"]).strip().lower())
        if not v:
            continue
        status = str(v.get("status") or "").strip().lower()
        if status in ASSUMPTION_STATUSES:
            a["status"] = status
            reason = str(v.get("reason") or "")[:400]
            a["reason"] = reason or None


def _linked_evidence(
    session: Session, opportunity_id: str, project_id: str,
) -> list[ResearchRecord]:
    rows = session.execute(
        select(ResearchRecord)
        .join(
            OpportunityResearchAssociation,
            OpportunityResearchAssociation.research_id == ResearchRecord.id,
        )
        .where(
            OpportunityResearchAssociation.opportunity_id == opportunity_id,
            OpportunityResearchAssociation.project_id == project_id,
            ResearchRecord.project_id == project_id,
        )
    ).scalars().all()
    return list(rows)


async def run_validation(
    sf: sessionmaker, settings: Settings, run_id: str
) -> dict[str, Any]:
    with sf() as session:
        run = session.get(ValidationRun, run_id)
        if not run:
            raise ValidationRunNotFound(
                f"validation run {run_id} not found")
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

        params = run.parameters_json or {}
        opps = session.scalars(
            select(GrowthOpportunity)
            .where(GrowthOpportunity.project_id == project.id)
            .order_by(GrowthOpportunity.created_at)
            .limit(OPPORTUNITY_LIMIT)
        ).all()
        focus_id = params.get("opportunity_id")
        if focus_id:
            opps = [o for o in opps if o.id == focus_id]
            if not opps:
                # scoped opportunity outside this project → honest failure
                run.status = "failed"
                run.error = ("opportunity_id not found in this project "
                             "(cross-project reference rejected)")
                run.finished_at = _now()
                session.commit()
                return {"status": "failed", "error": run.error}

        stats: dict[str, Any] = {
            "opportunities_assessed": 0, "assessments_created": 0,
            "outcomes": {}, "model_calls": 0, "simulated": False,
            "assumption_statuses": {},
        }
        try:
            provider = get_provider(settings)
            now = _now()
            assessment_ids: list[str] = []

            for opp in opps:
                records = _linked_evidence(
                    session, opp.id, project.id)
                metrics = _evidence_metrics(records, now, settings)
                assumptions = _extract_assumptions(opp)

                # Model supplies qualitative assessment only.
                model_outcome = None
                model_review = False
                demand_txt = pain_txt = relevance_txt = None
                reasoning = None
                assessed_by = "deterministic"
                try:
                    ev_lines = "\n".join(
                        f"- {r.title} ({r.source_type}/"
                        f"{r.source_name or 'unknown'}): "
                        f"{(r.observation_summary or '')[:200]}"
                        for r in records
                    ) or "(no linked evidence)"
                    system = (
                        "You are a market validation analyst. Assess "
                        "whether the opportunity is supported by the "
                        "LINKED evidence only. Report customer demand, "
                        "customer pain and market relevance as TEXT "
                        "descriptions grounded in the evidence — never "
                        "invent feedback, revenue or market-size "
                        "figures. Provide assumption verdicts: for each "
                        "assumption state status "
                        "supported|contradicted|invalidated|unverified "
                        "with a short reason grounded in evidence. "
                        "suggested_outcome must be one of validated|"
                        "partially_validated|insufficient_evidence|"
                        "rejected|needs_review — but the final outcome "
                        "is computed deterministically from evidence "
                        "metrics, not your confidence. Output JSON "
                        'only: {"demand_assessment": "...", '
                        '"pain_assessment": "...", '
                        '"market_relevance": "...", '
                        '"assumption_verdicts": [{"text": "...", '
                        '"status": "...", "reason": "..."}], '
                        '"contradictions_found": ["..."], '
                        '"suggested_outcome": "...", '
                        '"reasoning": "...", "confidence": 0.0}'
                    )
                    user = (
                        f"Opportunity: {opp.title}\n"
                        f"Category: {opp.category}\n"
                        f"Problem: {str(opp.problem_statement or '')[:300]}\n"
                        f"Hypothesis: {str(opp.hypothesis or '')[:300]}\n"
                        f"Linked evidence ({len(records)}):\n{ev_lines}\n\n"
                        "Assess demand/pain/market relevance strictly "
                        "from the linked evidence above."
                    )
                    resp = await provider.complete(
                        task="opportunity_validation", system=system,
                        user=user, max_tokens=1024,
                    )
                    assessed_by = (
                        f"{getattr(resp, 'provider', 'unknown')}/"
                        f"{getattr(resp, 'model', 'unknown')}")
                    stats["model_calls"] += 1
                    stats["simulated"] = stats["simulated"] or bool(
                        resp.simulated)
                    payload = json.loads(resp.text)
                    model_outcome = str(
                        payload.get("suggested_outcome") or "").strip()
                    if model_outcome not in OUTCOMES:
                        model_outcome = None
                    model_review = bool(payload.get("requires_review"))
                    demand_txt = str(
                        payload.get("demand_assessment") or "")[:2000] or None
                    pain_txt = str(
                        payload.get("pain_assessment") or "")[:2000] or None
                    relevance_txt = str(
                        payload.get("market_relevance") or "")[:2000] or None
                    reasoning = str(payload.get("reasoning") or "")[:2000] or None
                    _apply_assumption_verdicts(
                        assumptions, payload.get("assumption_verdicts"))
                    # Model-reported contradictions add to deterministic
                    # markers — never subtract.
                    model_contra = payload.get("contradictions_found")
                    if isinstance(model_contra, list) and model_contra:
                        metrics["contradictions"] += len(model_contra)
                except (ModelProviderError, json.JSONDecodeError,
                        ValueError) as exc:
                    stats.setdefault("model_errors", 0)
                    stats["model_errors"] += 1
                    logger.warning(
                        "validation model call failed for %s: %s",
                        opp.id, exc)

                outcome, requires_review = _decide_outcome(
                    metrics, model_outcome, model_review)

                # Preserve history: supersede prior active assessments.
                session.execute(
                    update(ValidationAssessment)
                    .where(
                        ValidationAssessment.opportunity_id == opp.id,
                        ValidationAssessment.project_id == project.id,
                        ValidationAssessment.status == "active",
                    )
                    .values(status="superseded")
                )
                assessment = ValidationAssessment(
                    id=str(uuid.uuid4()),
                    project_id=project.id,
                    run_id=run.id,
                    opportunity_id=opp.id,
                    outcome=outcome,
                    status="active",
                    evidence_count=metrics["evidence_count"],
                    credible_count=metrics["credible_count"],
                    fresh_count=metrics["fresh_count"],
                    independent_sources=metrics["independent_sources"],
                    duplicate_sources=metrics["duplicate_sources"],
                    contradictions=metrics["contradictions"],
                    evidence_quality=metrics["evidence_quality"],
                    demand_assessment=demand_txt,
                    pain_assessment=pain_txt,
                    market_relevance=relevance_txt,
                    assumptions=assumptions or None,
                    reasoning=reasoning,
                    requires_review=requires_review,
                    assessed_by=assessed_by,
                    metadata_json={
                        "discovery_method": "stage13_5_evidence_validation",
                        "primary_count": metrics["primary_count"],
                        "simulated": stats["simulated"],
                        "model_suggested_outcome": model_outcome,
                        "note": (
                            "insufficient_evidence: no linked research "
                            "records for this opportunity"
                            if metrics["evidence_count"] == 0 else None),
                    },
                )
                session.add(assessment)
                session.flush()
                assessment_ids.append(assessment.id)
                stats["assessments_created"] += 1
                stats["opportunities_assessed"] += 1
                stats["outcomes"][outcome] = (
                    stats["outcomes"].get(outcome, 0) + 1)
                for a in assumptions:
                    stats["assumption_statuses"][a["status"]] = (
                        stats["assumption_statuses"].get(
                            a["status"], 0) + 1)

            health = model_health_note(stats)
            run.status = "partially_completed" if health else "completed"
            run.error = health
            run.stats_json = {**stats, "assessment_ids": assessment_ids}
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


def get_assessment(
    session: Session, assessment_id: str, project_id: str,
) -> ValidationAssessment | None:
    return session.scalar(
        select(ValidationAssessment).where(
            ValidationAssessment.id == assessment_id,
            ValidationAssessment.project_id == project_id,
        )
    )


def list_assessments(
    session: Session, project_id: str, *,
    opportunity_id: str | None = None,
    outcome: str | None = None,
    status: str | None = None,
    run_id: str | None = None,
    limit: int = 100, offset: int = 0,
) -> tuple[list[ValidationAssessment], int]:
    stmt = select(ValidationAssessment).where(
        ValidationAssessment.project_id == project_id)
    count_stmt = select(ValidationAssessment).where(
        ValidationAssessment.project_id == project_id)
    for col, val in (
        (ValidationAssessment.opportunity_id, opportunity_id),
        (ValidationAssessment.outcome, outcome),
        (ValidationAssessment.status, status),
        (ValidationAssessment.run_id, run_id),
    ):
        if val:
            stmt = stmt.where(col == val)
            count_stmt = count_stmt.where(col == val)
    total = session.scalar(
        select(func.count()).select_from(count_stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(ValidationAssessment.created_at.desc())
        .limit(limit).offset(offset)
    ).all()
    return list(rows), int(total)


def set_assessment_status(
    session: Session, assessment: ValidationAssessment, status: str,
) -> ValidationAssessment:
    if status not in ASSESSMENT_STATUSES:
        raise ValueError(f"invalid status '{status}'")
    assessment.status = status
    session.flush()
    return assessment
