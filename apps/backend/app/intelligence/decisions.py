"""Stage 13.7: opportunity prioritization & decision intelligence.

Ranks opportunities and recommends next actions, reusing Stage 13.5
validation and Stage 13.6 feasibility assessments plus the opportunity
record itself. Stage 11 experiments are used for proposals only —
nothing is launched.

Rules:
- Score = weighted sum of explicit, named factors. Every factor value,
  weight and contribution is stored in ``score_breakdown`` so the
  ranking is fully explainable and reproducible.
- Project-level weight overrides come from run ``parameters.weights``
  (validated, renormalized) — never hardcoded to a product.
- Safety gates cannot be outweighed by impact: rejected validation /
  not-feasible feasibility → ``reject``; contradictions or review
  flags → ``escalate_review``; missing evidence → research/validate.
- ``decision`` is the SYSTEM recommendation. ``approval_status`` is the
  separate USER decision — approving never launches anything.
- Rejected/archived opportunities are never re-recommended; prior
  ``pursue``/``run_experiment`` decisions reversed by new evidence are
  flagged ``requires_review``.
- Experiment proposals are created as Stage 11 ``draft`` experiments
  attached to the project's strategy — never started.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.models import (
    BusinessConstraint,
    DecisionRun,
    Experiment,
    FeasibilityAssessment,
    GrowthOpportunity,
    GrowthStrategy,
    LearningRecord,
    OpportunityDecision,
    Project,
    ValidationAssessment,
)
from app.schemas.experiment import ExperimentCreate
from app.services.experiment import ExperimentService
from app.core.config import get_settings

logger = logging.getLogger(__name__)

DECISIONS = {
    "pursue", "validate_further", "research_further", "run_experiment",
    "defer", "reject", "escalate_review",
}
APPROVAL_STATUSES = {"pending", "approved", "rejected", "dismissed"}
RECORD_STATUSES = {"active", "superseded", "dismissed"}

OPPORTUNITY_LIMIT = 15

# Default explicit weights — sum to 1.0. Overridable per run.
def _load_default_weights() -> dict[str, float]:
    settings = get_settings()
    return {
        "evidence_quality": settings.decision_weight_evidence_quality,
        "validation": settings.decision_weight_validation,
        "feasibility": settings.decision_weight_feasibility,
        "impact": settings.decision_weight_impact,
        "effort": settings.decision_weight_effort,
        "strategic": settings.decision_weight_strategic,
        "confidence": settings.decision_weight_confidence,
        "risk": settings.decision_weight_risk,
    }

DEFAULT_WEIGHTS = _load_default_weights()
WEIGHT_KEYS = set(DEFAULT_WEIGHTS)

IMPACT_SCORE = {"low": 0.34, "medium": 0.67, "high": 1.0, "critical": 1.0}
EFFORT_SCORE = {"low": 0.8, "medium": 0.5, "high": 0.2}
PRIORITY_SCORE = {
    "p0_urgent": 1.0, "p1_high": 0.75, "p2_medium": 0.5, "p3_low": 0.25,
}
VALIDATION_SCORE = {
    "validated": 1.0, "partially_validated": 0.7,
    "needs_review": 0.4, "insufficient_evidence": 0.2,
    "rejected": 0.0,
}
FEASIBILITY_SCORE = {
    "feasible": 1.0, "feasible_with_conditions": 0.7,
    "high_risk": 0.4, "insufficient_information": 0.2,
    "not_feasible": 0.0,
}
# Decisions that represent forward commitment — reversal needs review.
FORWARD_DECISIONS = {"pursue", "run_experiment"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


class DecisionRunNotFound(Exception):
    pass


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return round(max(lo, min(hi, v)), 4)


def _latest_active(
    session: Session, model, opportunity_id: str, project_id: str,
):
    return session.scalar(
        select(model)
        .where(
            model.opportunity_id == opportunity_id,
            model.project_id == project_id,
            model.status == "active",
        )
        .order_by(model.created_at.desc())
        .limit(1)
    )


def _resolve_weights(params: dict[str, Any]) -> dict[str, float]:
    """Resolve scoring weights.

    Default: DEFAULT_WEIGHTS. If ``parameters.weights`` supplies any
    valid factor keys, it REPLACES the scheme entirely (renormalized
    to 1.0) — a complete custom weighting, not a partial merge.
    """
    raw = (params or {}).get("weights")
    weights: dict[str, float] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in WEIGHT_KEYS:
                try:
                    fv = float(v)
                except (TypeError, ValueError):
                    continue
                if fv > 0.0:
                    weights[k] = fv
    if not weights:
        weights = dict(DEFAULT_WEIGHTS)
    total = sum(weights.values())
    if total <= 0:
        return dict(DEFAULT_WEIGHTS)
    return {k: round(v / total, 4) for k, v in weights.items()}


def _factor_values(
    opp: GrowthOpportunity,
    validation: ValidationAssessment | None,
    feasibility: FeasibilityAssessment | None,
    high_sev_risks: int,
    review_constraints: int,
    contradictions: int,
) -> dict[str, float]:
    """Each factor normalized to 0..1 (higher = better)."""
    evidence_quality = (
        float(validation.evidence_quality)
        if validation and validation.evidence_quality is not None
        else 0.0)
    validation_f = (
        VALIDATION_SCORE.get(validation.outcome, 0.2)
        if validation else 0.2)
    feasibility_f = (
        _clamp(float(feasibility.feasibility_score))
        if feasibility and feasibility.feasibility_score is not None
        else (FEASIBILITY_SCORE.get(feasibility.outcome, 0.2)
              if feasibility else 0.2))
    impact = IMPACT_SCORE.get(opp.estimated_impact, 0.5)
    effort = EFFORT_SCORE.get(opp.estimated_effort, 0.5)
    strategic = PRIORITY_SCORE.get(opp.priority, 0.5)
    confidence = (
        float(opp.confidence_score)
        if opp.confidence_score is not None else 0.5)
    # Risk factor: start at 1.0, subtract for severe risks, review
    # constraints and contradictions. Never goes below 0.
    risk = 1.0 - 0.15 * min(high_sev_risks, 3) \
        - 0.10 * min(review_constraints, 3) \
        - (0.25 if contradictions > 0 else 0.0)
    return {
        "evidence_quality": _clamp(evidence_quality),
        "validation": validation_f,
        "feasibility": _clamp(feasibility_f),
        "impact": impact,
        "effort": effort,
        "strategic": strategic,
        "confidence": _clamp(confidence),
        "risk": _clamp(risk),
    }


# Learning influence: only VALIDATED learnings carrying an explicit
# ``decision_directive`` in evidence_json may adjust a score. Candidate and
# rejected records are never consumed. Each directive moves the score by at
# most LEARNING_DIRECTIVE_CAP; the summed adjustment is additionally capped
# at LEARNING_TOTAL_CAP. Every applied adjustment is recorded verbatim in
# ``score_breakdown["learning_adjustment"]`` and ``metadata_json`` — the
# influence is fully auditable and reproducible.
LEARNING_DIRECTIVE_CAP = 0.15
LEARNING_TOTAL_CAP = 0.25
VALID_OPPORTUNITY_CATEGORIES = {
    "acquisition", "activation", "retention", "referral", "revenue",
    "experimentation",
}


def _validated_learning_directives(
    session: Session, project_id: str,
) -> list[tuple[LearningRecord, dict[str, Any]]]:
    """Validated learnings with a well-formed decision directive."""
    rows = session.scalars(
        select(LearningRecord).where(
            LearningRecord.project_id == project_id,
            LearningRecord.status == "validated",
        )
    ).all()
    out: list[tuple[LearningRecord, dict[str, Any]]] = []
    for rec in rows:
        ev = rec.evidence_json or {}
        d = ev.get("decision_directive")
        if not isinstance(d, dict):
            continue
        direction = d.get("direction")
        if direction not in ("increase", "decrease"):
            continue
        try:
            magnitude = float(d.get("magnitude"))
        except (TypeError, ValueError):
            continue
        if not (0.0 < magnitude <= 1.0):
            continue
        scope = str(d.get("scope") or "project")[:120]
        out.append((rec, {
            "direction": direction,
            "magnitude": min(magnitude, LEARNING_DIRECTIVE_CAP),
            "scope": scope,
        }))
    return out


def _directive_applies(scope: str, opp: GrowthOpportunity) -> bool:
    if scope == "project":
        return True
    if scope.startswith("opportunity:"):
        return scope.split(":", 1)[1] == opp.id
    if scope.startswith("category:"):
        return scope.split(":", 1)[1] == opp.category
    # Bare category name shorthand
    return scope in VALID_OPPORTUNITY_CATEGORIES and scope == opp.category


def _apply_learning_adjustments(
    score: float,
    breakdown: dict[str, Any],
    opp: GrowthOpportunity,
    directives: list[tuple[LearningRecord, dict[str, Any]]],
) -> tuple[float, list[str], dict[str, Any] | None]:
    """Apply validated-learning directives to a base score.

    Returns (adjusted_score, applied_learning_ids, breakdown_entry).
    """
    applied_ids: list[str] = []
    details: list[dict[str, Any]] = []
    delta = 0.0
    for rec, d in directives:
        if not _directive_applies(d["scope"], opp):
            continue
        sign = 1.0 if d["direction"] == "increase" else -1.0
        step = sign * d["magnitude"]
        # cap cumulative delta
        new_delta = max(-LEARNING_TOTAL_CAP,
                        min(LEARNING_TOTAL_CAP, delta + step))
        step = new_delta - delta
        delta = new_delta
        if step == 0.0:
            continue
        applied_ids.append(rec.id)
        details.append({
            "learning_id": rec.id,
            "learning_title": rec.title,
            "direction": d["direction"],
            "magnitude": d["magnitude"],
            "scope": d["scope"],
            "score_delta": round(step, 4),
        })
    if not details:
        return score, applied_ids, None
    adjusted = _clamp(score + delta)
    entry = {
        "value": round(delta, 4),
        "applied": details,
        "note": ("score adjustment from validated learning "
                 "decision_directives; candidate/rejected learnings "
                 "are never applied"),
    }
    breakdown["learning_adjustment"] = entry
    return adjusted, applied_ids, entry


def _score(
    factors: dict[str, float], weights: dict[str, float],
) -> tuple[float, dict[str, Any]]:
    breakdown: dict[str, Any] = {}
    total = 0.0
    for k, w in weights.items():
        v = factors.get(k, 0.0)
        contrib = round(w * v, 4)
        total += contrib
        breakdown[k] = {
            "value": round(v, 4), "weight": w, "contribution": contrib,
        }
    return _clamp(total), breakdown


def _risk_factors(
    validation: ValidationAssessment | None,
    feasibility: FeasibilityAssessment | None,
    high_sev_risks: int,
    review_constraints: int,
    contradictions: int,
) -> list[str]:
    out: list[str] = []
    if contradictions > 0:
        out.append(f"{contradictions} contradictory evidence signal(s)")
    if high_sev_risks:
        out.append(f"{high_sev_risks} high-severity risk(s) in register")
    if review_constraints:
        out.append(f"{review_constraints} constraint(s) require "
                   "professional review")
    if validation and validation.requires_review:
        out.append("validation flagged for review")
    if feasibility and feasibility.requires_review:
        out.append("feasibility flagged for review")
    if feasibility and feasibility.outcome == "high_risk":
        out.append("feasibility outcome is high_risk")
    return out


def _decide(
    opp: GrowthOpportunity,
    validation: ValidationAssessment | None,
    feasibility: FeasibilityAssessment | None,
    score: float,
    high_sev_risks: int,
    review_constraints: int,
    contradictions: int,
    has_strategy: bool,
) -> tuple[str, bool, list[str]]:
    """Deterministic decision rules. Returns (decision, requires_review,
    prerequisites)."""
    prereq: list[str] = []

    # Lifecycle gate: rejected/archived opportunities are never
    # re-recommended without new evidence (handled by supersede +
    # requires_review on reversal).
    if opp.status in ("rejected", "archived"):
        return "reject", False, ["opportunity lifecycle is "
                                 f"{opp.status}"]

    val_out = validation.outcome if validation else None
    feas_out = feasibility.outcome if feasibility else None

    if val_out == "rejected" or feas_out == "not_feasible":
        return "reject", False, ["evidence contradicts the opportunity"
                                 if val_out == "rejected" else
                                 "feasibility assessment: not feasible"]

    # Safety escalation cannot be outweighed by score.
    if (contradictions > 0 or review_constraints > 0
            or (validation and validation.requires_review)
            or (feasibility and feasibility.requires_review)):
        return "escalate_review", True, [
            "resolve contradictory evidence / professional review "
            "flags before proceeding"]

    if (not validation or val_out == "insufficient_evidence"
            or feas_out == "insufficient_information"):
        prereq.append("collect and link supporting research evidence")
        return ("research_further" if (not validation or val_out ==
                "insufficient_evidence") else "validate_further",
                False, prereq)

    if feas_out == "high_risk" or high_sev_risks >= 2:
        prereq.append("mitigate or accept high-severity risks")
        return "defer", True, prereq

    if val_out in ("validated", "partially_validated") and feas_out in (
            "feasible", "feasible_with_conditions"):
        if score >= 0.65:
            if not has_strategy:
                prereq.append("create a growth strategy to host the "
                              "experiment proposal")
            return "run_experiment", False, prereq
        if score >= 0.45:
            prereq.append("close remaining evidence gaps")
            return "validate_further", False, prereq
        prereq.append("reassess after more evidence")
        return "defer", False, prereq

    return "research_further", False, [
        "insufficient validation/feasibility signal"]


_NEXT_ACTIONS: dict[str, dict[str, Any]] = {
    "pursue": {
        "action_type": "prepare_implementation",
        "objective": "Prepare a scoped implementation plan",
        "required_inputs": ["approved decision", "resource owner"],
        "expected_output": "Implementation plan document",
        "success_criteria": "Plan reviewed and resourced",
        "requires_approval": True,
        "estimated_effort": "medium",
    },
    "validate_further": {
        "action_type": "collect_evidence",
        "objective": "Close the remaining evidence gaps",
        "required_inputs": ["linked research records",
                            "customer interviews or market data"],
        "expected_output": "Additional linked evidence + re-run "
                           "Stage 13.5 validation",
        "success_criteria": "Validation outcome improves or "
                            "contradictions resolve",
        "requires_approval": False,
        "estimated_effort": "medium",
    },
    "research_further": {
        "action_type": "research_market",
        "objective": "Gather missing market/customer evidence",
        "required_inputs": ["research provider access",
                            "target segment definition"],
        "expected_output": "New ResearchRecords linked to the "
                           "opportunity",
        "success_criteria": "At least one credible independent "
                            "source linked",
        "requires_approval": False,
        "estimated_effort": "medium",
    },
    "run_experiment": {
        "action_type": "review_experiment_proposal",
        "objective": "Review the draft Stage 11 experiment proposal",
        "required_inputs": ["draft experiment", "success criteria"],
        "expected_output": "Human approve/reject on the experiment "
                           "transition",
        "success_criteria": "Experiment approved or explicitly "
                            "rejected with reason",
        "requires_approval": True,
        "estimated_effort": "low",
    },
    "defer": {
        "action_type": "reassess_later",
        "objective": "Revisit when blocking conditions change",
        "required_inputs": ["resolved risks or new evidence"],
        "expected_output": "New decision run after conditions "
                           "change",
        "success_criteria": "Blocking condition resolved",
        "requires_approval": False,
        "estimated_effort": "low",
    },
    "reject": {
        "action_type": "archive_with_rationale",
        "objective": "Record rejection rationale and archive",
        "required_inputs": ["decision reasoning"],
        "expected_output": "Opportunity status updated by user",
        "success_criteria": "Rationale preserved in decision history",
        "requires_approval": True,
        "estimated_effort": "low",
    },
    "escalate_review": {
        "action_type": "request_expert_review",
        "objective": "Obtain professional/expert review of flags",
        "required_inputs": ["contradictions or review flags"],
        "expected_output": "Expert sign-off or documented concern",
        "success_criteria": "Review completed; flags resolved or "
                            "accepted",
        "requires_approval": True,
        "estimated_effort": "medium",
    },
}


def _next_action(decision: str, prerequisites: list[str],
                 experiment_id: str | None) -> dict[str, Any]:
    action = dict(_NEXT_ACTIONS.get(decision, _NEXT_ACTIONS["defer"]))
    action["dependencies"] = prerequisites
    if experiment_id:
        action["experiment_id"] = experiment_id
    return action


def _create_experiment_proposal(
    session: Session, project: Project, opp: GrowthOpportunity,
    actor: str,
) -> str | None:
    """Create a Stage 11 DRAFT experiment — never started."""
    strategy = session.scalar(
        select(GrowthStrategy)
        .where(GrowthStrategy.project_id == project.id)
        .order_by(GrowthStrategy.created_at)
        .limit(1)
    )
    if not strategy:
        return None
    service = ExperimentService(session)
    try:
        exp = service.create_experiment(
            strategy.id,
            ExperimentCreate(
                name=f"[13.7 proposal] {opp.title[:120]}",
                hypothesis=(
                    f"{opp.hypothesis}\n\n"
                    "(Auto-generated Stage 13.7 proposal — requires "
                    "human review before any launch.)"[:4000]),
                success_criteria=None,
                ends_at=_now() + timedelta(days=30),
            ),
            project_id=project.id,
            actor=actor,
        )
        return exp.id
    except Exception as exc:  # honest: proposal is best-effort
        logger.warning("experiment proposal failed for %s: %s",
                       opp.id, exc)
        return None


async def run_decisions(
    sf: sessionmaker, settings: Settings, run_id: str
) -> dict[str, Any]:
    with sf() as session:
        run = session.get(DecisionRun, run_id)
        if not run:
            raise DecisionRunNotFound(
                f"decision run {run_id} not found")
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
        weights = _resolve_weights(params)
        learning_directives = _validated_learning_directives(
            session, project.id)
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
                run.status = "failed"
                run.error = ("opportunity_id not found in this project "
                             "(cross-project reference rejected)")
                run.finished_at = _now()
                session.commit()
                return {"status": "failed", "error": run.error}

        constraints = session.scalars(
            select(BusinessConstraint)
            .where(BusinessConstraint.project_id == project.id)
            .limit(50)
        ).all()
        review_constraints_by_opp: dict[str, int] = {}
        for c in constraints:
            if c.requires_professional_review and c.opportunity_id:
                review_constraints_by_opp[c.opportunity_id] = (
                    review_constraints_by_opp.get(c.opportunity_id, 0) + 1)
        has_strategy = session.scalar(
            select(GrowthStrategy.id)
            .where(GrowthStrategy.project_id == project.id)
            .limit(1)
        ) is not None

        stats: dict[str, Any] = {
            "opportunities_decided": 0, "decisions_created": 0,
            "decision_counts": {}, "experiment_proposals": 0,
            "decision_reversals_flagged": 0,
            "learning_directives_available": len(learning_directives),
            "learning_adjustments_applied": 0,
            "weights_used": weights,
            "constraints_considered": len(constraints),
        }
        try:
            decision_ids: list[str] = []
            for opp in opps:
                validation = _latest_active(
                    session, ValidationAssessment, opp.id, project.id)
                feasibility = _latest_active(
                    session, FeasibilityAssessment, opp.id, project.id)
                high_sev = 0
                if feasibility and feasibility.risk_register:
                    high_sev = sum(
                        1 for r in feasibility.risk_register
                        if isinstance(r, dict)
                        and r.get("severity") == "high")
                contradictions = (
                    int(validation.contradictions)
                    if validation else 0)
                review_constraints = review_constraints_by_opp.get(
                    opp.id, 0)

                factors = _factor_values(
                    opp, validation, feasibility, high_sev,
                    review_constraints, contradictions)
                score, breakdown = _score(factors, weights)
                score, learning_ids, learning_entry = (
                    _apply_learning_adjustments(
                        score, breakdown, opp, learning_directives))

                decision, requires_review, prereq = _decide(
                    opp, validation, feasibility, score, high_sev,
                    review_constraints, contradictions, has_strategy)

                # Consistency: reversed forward decisions need review.
                prev = _latest_active(
                    session, OpportunityDecision, opp.id, project.id)
                if (prev and prev.decision in FORWARD_DECISIONS
                        and decision not in FORWARD_DECISIONS):
                    requires_review = True
                    stats["decision_reversals_flagged"] += 1
                    prereq = prereq + [
                        "prior forward decision superseded by new "
                        "evidence — review before re-committing"]

                experiment_id = None
                if decision == "run_experiment":
                    experiment_id = _create_experiment_proposal(
                        session, project, opp, run.created_by)
                    if experiment_id:
                        stats["experiment_proposals"] += 1
                    else:
                        prereq.append(
                            "no growth strategy — experiment proposal "
                            "not created")

                reasoning_parts = [
                    f"score {score:.2f} from {len(weights)} weighted "
                    f"factors",
                ]
                if validation:
                    reasoning_parts.append(
                        f"validation={validation.outcome}")
                if feasibility:
                    reasoning_parts.append(
                        f"feasibility={feasibility.outcome}")
                if high_sev:
                    reasoning_parts.append(
                        f"{high_sev} high-severity risk(s)")
                if contradictions:
                    reasoning_parts.append(
                        f"{contradictions} contradiction signal(s)")
                if learning_ids:
                    reasoning_parts.append(
                        f"adjusted by {len(learning_ids)} validated "
                        "learning directive(s)")
                reasoning = "; ".join(reasoning_parts)[:2000]

                session.execute(
                    update(OpportunityDecision)
                    .where(
                        OpportunityDecision.opportunity_id == opp.id,
                        OpportunityDecision.project_id == project.id,
                        OpportunityDecision.status == "active",
                    )
                    .values(status="superseded")
                )
                dec = OpportunityDecision(
                    id=str(uuid.uuid4()),
                    project_id=project.id,
                    run_id=run.id,
                    opportunity_id=opp.id,
                    decision=decision,
                    approval_status="pending",
                    score=score,
                    score_breakdown=breakdown,
                    reasoning=reasoning,
                    risk_factors=_risk_factors(
                        validation, feasibility, high_sev,
                        review_constraints, contradictions) or None,
                    prerequisites=prereq or None,
                    next_action=_next_action(
                        decision, prereq, experiment_id),
                    confidence=(
                        float(opp.confidence_score)
                        if opp.confidence_score is not None else None),
                    requires_review=requires_review,
                    experiment_id=experiment_id,
                    status="active",
                    metadata_json={
                        "discovery_method":
                            "stage13_7_decision_intelligence",
                        "validation_assessment_id": (
                            validation.id if validation else None),
                        "feasibility_assessment_id": (
                            feasibility.id if feasibility else None),
                        "validation_outcome": (
                            validation.outcome if validation else None),
                        "feasibility_outcome": (
                            feasibility.outcome if feasibility else None),
                        "system_recommendation": True,
                        "user_approved": False,
                        "weights": weights,
                        "learning_ids_applied": learning_ids or None,
                    },
                )
                session.add(dec)
                session.flush()
                decision_ids.append(dec.id)
                stats["decisions_created"] += 1
                stats["opportunities_decided"] += 1
                if learning_ids:
                    stats["learning_adjustments_applied"] += 1
                stats["decision_counts"][decision] = (
                    stats["decision_counts"].get(decision, 0) + 1)

            run.status = "completed"
            run.stats_json = {**stats, "decision_ids": decision_ids}
            run.finished_at = _now()
            session.commit()
            return {"run_id": run.id, "status": run.status, **stats}

        except Exception as exc:  # honest failure, bounded by retries
            run.status = "failed"
            run.error = str(exc)[:500]
            run.stats_json = stats
            run.finished_at = _now()
            session.commit()
            raise


def get_decision(
    session: Session, decision_id: str, project_id: str,
) -> OpportunityDecision | None:
    return session.scalar(
        select(OpportunityDecision).where(
            OpportunityDecision.id == decision_id,
            OpportunityDecision.project_id == project_id,
        )
    )


def list_decisions(
    session: Session, project_id: str, *,
    opportunity_id: str | None = None,
    decision: str | None = None,
    approval_status: str | None = None,
    status: str | None = None,
    run_id: str | None = None,
    min_score: float | None = None,
    limit: int = 100, offset: int = 0,
) -> tuple[list[OpportunityDecision], int]:
    stmt = select(OpportunityDecision).where(
        OpportunityDecision.project_id == project_id)
    count_stmt = select(OpportunityDecision).where(
        OpportunityDecision.project_id == project_id)
    for col, val in (
        (OpportunityDecision.opportunity_id, opportunity_id),
        (OpportunityDecision.decision, decision),
        (OpportunityDecision.approval_status, approval_status),
        (OpportunityDecision.status, status),
        (OpportunityDecision.run_id, run_id),
    ):
        if val:
            stmt = stmt.where(col == val)
            count_stmt = count_stmt.where(col == val)
    if min_score is not None:
        stmt = stmt.where(OpportunityDecision.score >= min_score)
        count_stmt = count_stmt.where(
            OpportunityDecision.score >= min_score)
    total = session.scalar(
        select(func.count()).select_from(count_stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(OpportunityDecision.score.desc().nulls_last(),
                      OpportunityDecision.created_at.desc())
        .limit(limit).offset(offset)
    ).all()
    return list(rows), int(total)


def set_approval(
    session: Session, decision: OpportunityDecision,
    approval_status: str, actor: str, note: str | None = None,
) -> OpportunityDecision:
    """Record the USER decision — separate from the system recommendation.
    Approving never launches campaigns or spends money."""
    if approval_status not in {"approved", "rejected", "dismissed"}:
        raise ValueError(f"invalid approval_status '{approval_status}'")
    decision.approval_status = approval_status
    decision.decided_by_user = actor
    if note:
        decision.user_note = note[:2000]
    session.flush()
    return decision
