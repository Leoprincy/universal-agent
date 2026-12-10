"""Stage 13.6: feasibility & risk intelligence engine.

Determines whether an opportunity can realistically be implemented,
reusing Stage 13.5 validation assessments as the evidence gate.

Rules:
- The latest ACTIVE ``ValidationAssessment`` per opportunity is the
  evidence gate: no assessment or ``insufficient_evidence`` →
  ``insufficient_information``; ``rejected`` → ``not_feasible``.
- Feasibility dimensions (technical, operational, commercial,
  financial, legal, strategic) are qualitative levels
  ``low|medium|high|unknown`` — never invented scores.
- The risk register stores likelihood/impact/severity/mitigation;
  severity is computed deterministically from a likelihood×impact
  matrix, not asserted by the model.
- Scenarios are conservative/base/optimistic QUALITATIVE descriptors
  only — whitelisted keys, no financial figures, probabilities or
  forecasts. ``financial_data_note`` states plainly that no verified
  financial data exists.
- ``feasibility_score`` is a deterministic 0..1 composite of evidence
  quality, dimension difficulty and risk severity.
- Same honesty guard: simulated provider + no linked evidence still
  produces an honest (usually ``insufficient_information``) outcome.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.models import (
    BusinessConstraint,
    FeasibilityAssessment,
    FeasibilityRun,
    GrowthOpportunity,
    Project,
    ValidationAssessment,
)
from app.intelligence.providers import (
    ModelProviderError, get_provider, model_health_note)
from app.intelligence.validation import _linked_evidence

logger = logging.getLogger(__name__)

OUTCOMES = {
    "feasible", "feasible_with_conditions", "high_risk",
    "not_feasible", "insufficient_information",
}
ASSESSMENT_STATUSES = {"active", "superseded", "dismissed"}
LEVELS = {"low", "medium", "high", "unknown"}
DIFFICULTY = {"low": 1, "medium": 2, "high": 3}
SEVERITY_ORDER = {"low": 1, "medium": 2, "high": 3}

OPPORTUNITY_LIMIT = 10
RISK_LIMIT = 8
SCENARIO_KEYS = ("conservative", "base", "optimistic")
SCENARIO_FIELDS = {"description", "key_assumptions", "evidence_basis"}

DIMENSIONS = (
    "technical", "operational", "commercial",
    "financial", "legal", "strategic",
)

# Deterministic likelihood×impact → severity matrix.
_SEVERITY_MATRIX = {
    ("low", "low"): "low",
    ("low", "medium"): "low",
    ("low", "high"): "medium",
    ("medium", "low"): "low",
    ("medium", "medium"): "medium",
    ("medium", "high"): "high",
    ("high", "low"): "medium",
    ("high", "medium"): "high",
    ("high", "high"): "high",
}

FINANCIAL_NOTE = (
    "No verified financial data exists for this assessment. Any "
    "figures, costs or probabilities mentioned are qualitative "
    "estimates and assumptions — not actuals, forecasts or "
    "measurements."
)


class FeasibilityRunNotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lvl(v: Any) -> str:
    s = str(v or "").strip().lower()
    return s if s in LEVELS else "unknown"


def _str_list(v: Any, limit: int = 10) -> list[str]:
    if isinstance(v, list):
        return [str(x)[:300] for x in v][:limit]
    if v:
        return [str(v)[:300]]
    return []


def _latest_validation(
    session: Session, opportunity_id: str, project_id: str,
) -> ValidationAssessment | None:
    return session.scalar(
        select(ValidationAssessment)
        .where(
            ValidationAssessment.opportunity_id == opportunity_id,
            ValidationAssessment.project_id == project_id,
            ValidationAssessment.status == "active",
        )
        .order_by(ValidationAssessment.created_at.desc())
        .limit(1)
    )


def _sanitize_risks(raw: Any) -> tuple[list[dict[str, Any]], int]:
    """Validate model risks; severity computed deterministically."""
    risks: list[dict[str, Any]] = []
    missing_mitigation = 0
    if not isinstance(raw, list):
        return risks, missing_mitigation
    for item in raw[:RISK_LIMIT]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("risk") or "").strip()[:300]
        if not title:
            continue
        likelihood = _lvl(item.get("likelihood"))
        impact = _lvl(item.get("impact"))
        if likelihood == "unknown" or impact == "unknown":
            likelihood, impact = "medium", "medium"
        severity = _SEVERITY_MATRIX.get(
            (likelihood, impact), "medium")
        mitigation = str(item.get("mitigation") or "")[:500]
        if not mitigation:
            missing_mitigation += 1
        risks.append({
            "title": title,
            "category": str(item.get("category") or "general")[:60],
            "likelihood": likelihood,
            "impact": impact,
            "severity": severity,
            "mitigation": mitigation or None,
        })
    return risks, missing_mitigation


def _sanitize_scenarios(raw: Any) -> tuple[dict[str, Any], int]:
    """Keep only whitelisted qualitative scenario fields.

    Returns (scenarios, dropped_fields). Anything outside
    SCENARIO_FIELDS — including numbers, currency or probabilities —
    is dropped so no financial forecast can be invented.
    """
    scenarios: dict[str, Any] = {}
    dropped = 0
    src = raw if isinstance(raw, dict) else {}
    for key in SCENARIO_KEYS:
        entry = src.get(key)
        if isinstance(entry, dict):
            kept = {
                f: entry[f] for f in SCENARIO_FIELDS
                if f in entry and entry[f] is not None
            }
            dropped += len(set(entry.keys()) - set(SCENARIO_FIELDS))
            if "key_assumptions" in kept:
                kept["key_assumptions"] = _str_list(
                    kept["key_assumptions"], 8)
            if "evidence_basis" in kept:
                kept["evidence_basis"] = _str_list(
                    kept["evidence_basis"], 8)
            scenarios[key] = kept or {
                "description": "unknown — insufficient evidence"}
        elif isinstance(entry, str) and entry.strip():
            scenarios[key] = {"description": entry.strip()[:1000]}
        else:
            scenarios[key] = {
                "description": "unknown — insufficient evidence"}
            dropped += 1
    return scenarios, dropped


def _dimension_scores(dims: dict[str, Any]) -> float:
    """Deterministic 0..1 feasibility score from dimensions + risks."""
    known = [DIFFICULTY.get(dims.get(d), 0) for d in DIMENSIONS]
    known = [k for k in known if k]
    dim_avg = (sum(known) / len(known)) if known else 2.0
    # difficulty 1..3 → base 1.0..0.0
    dim_score = max(0.0, 1.0 - (dim_avg - 1.0) / 2.0)
    return dim_score


def _decide_outcome(
    *,
    has_validation: bool,
    validation_outcome: str | None,
    dim_score: float,
    evidence_quality: float,
    high_severity_risks: int,
    review_constraints: int,
    conditions_count: int,
    model_suggested: str | None,
) -> tuple[str, bool]:
    """Deterministic, explainable outcome."""
    if not has_validation or validation_outcome == "insufficient_evidence":
        return "insufficient_information", False
    if validation_outcome == "rejected":
        return "not_feasible", True
    score = 0.5 * dim_score + 0.5 * evidence_quality
    score -= 0.08 * high_severity_risks
    score -= 0.05 * review_constraints
    score = round(max(0.0, min(1.0, score)), 2)

    if model_suggested == "not_feasible" and score < 0.45:
        return "not_feasible", score < 0.3
    if score >= 0.65 and high_severity_risks == 0 and review_constraints == 0:
        return "feasible", False
    if score >= 0.4 or conditions_count > 0:
        return "feasible_with_conditions", review_constraints > 0
    if score >= 0.2 or high_severity_risks > 0:
        return "high_risk", True
    return "not_feasible", True


async def run_feasibility(
    sf: sessionmaker, settings: Settings, run_id: str
) -> dict[str, Any]:
    with sf() as session:
        run = session.get(FeasibilityRun, run_id)
        if not run:
            raise FeasibilityRunNotFound(
                f"feasibility run {run_id} not found")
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
                run.status = "failed"
                run.error = ("opportunity_id not found in this project "
                             "(cross-project reference rejected)")
                run.finished_at = _now()
                session.commit()
                return {"status": "failed", "error": run.error}

        # Project-level constraint context.
        constraints = session.scalars(
            select(BusinessConstraint)
            .where(BusinessConstraint.project_id == project.id)
            .limit(15)
        ).all()
        review_constraints = sum(
            1 for c in constraints if c.requires_professional_review)

        stats: dict[str, Any] = {
            "opportunities_assessed": 0, "assessments_created": 0,
            "outcomes": {}, "model_calls": 0, "simulated": False,
            "risks_created": 0, "risks_missing_mitigation": 0,
            "scenario_fields_dropped": 0,
            "constraints_considered": len(constraints),
        }
        try:
            provider = get_provider(settings)
            assessment_ids: list[str] = []

            for opp in opps:
                validation = _latest_validation(
                    session, opp.id, project.id)
                records = _linked_evidence(
                    session, opp.id, project.id)
                evidence_quality = (
                    float(validation.evidence_quality)
                    if validation and validation.evidence_quality
                    is not None else 0.0)

                dims_raw: dict[str, Any] = {}
                risks_raw: Any = []
                scenarios_raw: Any = {}
                conditions_raw: Any = []
                resources_raw: Any = []
                deps_raw: Any = []
                difficulties_raw: Any = []
                reasoning = None
                model_suggested = None
                assessed_by = "deterministic"

                try:
                    ev_lines = "\n".join(
                        f"- {r.title} ({r.source_type}/"
                        f"{r.source_name or 'unknown'}): "
                        f"{(r.observation_summary or '')[:200]}"
                        for r in records
                    ) or "(no linked evidence)"
                    con_lines = "\n".join(
                        f"- {c.title} [{c.constraint_type}/"
                        f"{c.severity}"
                        f"{'; review' if c.requires_professional_review else ''}]"
                        for c in constraints
                    ) or "(none)"
                    val_txt = (
                        f"Validation outcome: {validation.outcome} "
                        f"(quality {evidence_quality})"
                        if validation else "No Stage 13.5 validation yet")
                    system = (
                        "You are a feasibility and risk analyst. Assess "
                        "whether this opportunity can realistically be "
                        "implemented. Rate six dimensions "
                        "(technical, operational, commercial, "
                        "financial, legal, strategic) as "
                        "low|medium|high|unknown difficulty based ONLY "
                        "on the evidence — use 'unknown' rather than "
                        "guessing. List risks with likelihood, impact "
                        "(low|medium|high) and a mitigation for each. "
                        "Describe conservative/base/optimistic scenarios "
                        "QUALITATIVELY — never invent costs, revenue, "
                        "probabilities or market-size figures. List "
                        "required_resources, dependencies, "
                        "implementation_difficulties and conditions "
                        "that must hold for feasibility. Output JSON "
                        'only: {"dimensions": {"technical": "...", '
                        '"operational": "...", "commercial": "...", '
                        '"financial": "...", "legal": "...", '
                        '"strategic": "..."}, "risks": [{"title": '
                        '"...", "category": "...", "likelihood": '
                        '"...", "impact": "...", "mitigation": '
                        '"..."}], "scenarios": {"conservative": '
                        '{"description": "...", "key_assumptions": '
                        '["..."], "evidence_basis": ["..."]}, '
                        '"base": {...}, "optimistic": {...}}, '
                        '"required_resources": ["..."], '
                        '"dependencies": ["..."], '
                        '"implementation_difficulties": ["..."], '
                        '"conditions": ["..."], '
                        '"suggested_outcome": "feasible|'
                        'feasible_with_conditions|high_risk|'
                        'not_feasible|insufficient_information", '
                        '"reasoning": "...", "confidence": 0.0}'
                    )
                    user = (
                        f"Project: {project.name}\n"
                        f"Opportunity: {opp.title}\n"
                        f"Category: {opp.category} | "
                        f"Impact: {opp.estimated_impact} | "
                        f"Effort: {opp.estimated_effort}\n"
                        f"Problem: {str(opp.problem_statement or '')[:300]}\n"
                        f"Hypothesis: {str(opp.hypothesis or '')[:300]}\n"
                        f"{val_txt}\n\n"
                        f"Known constraints:\n{con_lines}\n\n"
                        f"Linked evidence ({len(records)}):\n{ev_lines}\n\n"
                        "Assess realistic implementability. If evidence "
                        "is thin, prefer 'unknown' dimensions and "
                        "insufficient_information-style honesty over "
                        "optimism."
                    )
                    resp = await provider.complete(
                        task="feasibility_risk_assessment",
                        system=system, user=user, max_tokens=2048,
                    )
                    assessed_by = (
                        f"{getattr(resp, 'provider', 'unknown')}/"
                        f"{getattr(resp, 'model', 'unknown')}")
                    stats["model_calls"] += 1
                    stats["simulated"] = stats["simulated"] or bool(
                        resp.simulated)
                    payload = json.loads(resp.text)
                    dims_raw = payload.get("dimensions") or {}
                    risks_raw = payload.get("risks")
                    scenarios_raw = payload.get("scenarios")
                    conditions_raw = payload.get("conditions")
                    resources_raw = payload.get("required_resources")
                    deps_raw = payload.get("dependencies")
                    difficulties_raw = payload.get(
                        "implementation_difficulties")
                    reasoning = str(payload.get("reasoning") or "")[:2000] or None
                    sug = str(payload.get("suggested_outcome") or "")
                    model_suggested = sug if sug in OUTCOMES else None
                except (ModelProviderError, json.JSONDecodeError,
                        ValueError) as exc:
                    stats.setdefault("model_errors", 0)
                    stats["model_errors"] += 1
                    logger.warning(
                        "feasibility model call failed for %s: %s",
                        opp.id, exc)

                dims = {d: _lvl(dims_raw.get(d)) for d in DIMENSIONS} \
                    if isinstance(dims_raw, dict) else {
                        d: "unknown" for d in DIMENSIONS}
                dim_score = _dimension_scores(dims)
                risks, missing_mit = _sanitize_risks(risks_raw)
                scenarios, dropped = _sanitize_scenarios(scenarios_raw)
                conditions = _str_list(conditions_raw, 8)
                stats["risks_created"] += len(risks)
                stats["risks_missing_mitigation"] += missing_mit
                stats["scenario_fields_dropped"] += dropped

                high_sev = sum(
                    1 for r in risks if r["severity"] == "high")
                has_validation = validation is not None
                val_outcome = validation.outcome if validation else None
                outcome, requires_review = _decide_outcome(
                    has_validation=has_validation,
                    validation_outcome=val_outcome,
                    dim_score=dim_score,
                    evidence_quality=evidence_quality,
                    high_severity_risks=high_sev,
                    review_constraints=review_constraints,
                    conditions_count=len(conditions),
                    model_suggested=model_suggested,
                )
                requires_review = requires_review or missing_mit > 0

                # Recompute score for storage (same formula).
                score = 0.5 * dim_score + 0.5 * evidence_quality
                score -= 0.08 * high_sev
                score -= 0.05 * review_constraints
                score = round(max(0.0, min(1.0, score)), 2)

                session.execute(
                    update(FeasibilityAssessment)
                    .where(
                        FeasibilityAssessment.opportunity_id == opp.id,
                        FeasibilityAssessment.project_id == project.id,
                        FeasibilityAssessment.status == "active",
                    )
                    .values(status="superseded")
                )
                assessment = FeasibilityAssessment(
                    id=str(uuid.uuid4()),
                    project_id=project.id,
                    run_id=run.id,
                    opportunity_id=opp.id,
                    validation_assessment_id=(
                        validation.id if validation else None),
                    outcome=outcome,
                    status="active",
                    feasibility_score=score,
                    dimensions=dims,
                    required_resources=_str_list(resources_raw, 10),
                    dependencies=_str_list(deps_raw, 10),
                    implementation_difficulties=_str_list(
                        difficulties_raw, 10),
                    risk_register=risks or None,
                    scenarios=scenarios,
                    financial_data_note=FINANCIAL_NOTE,
                    conditions=conditions or None,
                    reasoning=reasoning,
                    requires_review=requires_review,
                    assessed_by=assessed_by,
                    metadata_json={
                        "discovery_method":
                            "stage13_6_feasibility_risk",
                        "dim_score": round(dim_score, 2),
                        "high_severity_risks": high_sev,
                        "validation_outcome": val_outcome,
                        "simulated": stats["simulated"],
                        "model_suggested_outcome": model_suggested,
                        "qualitative_scenarios_only": True,
                    },
                )
                session.add(assessment)
                session.flush()
                assessment_ids.append(assessment.id)
                stats["assessments_created"] += 1
                stats["opportunities_assessed"] += 1
                stats["outcomes"][outcome] = (
                    stats["outcomes"].get(outcome, 0) + 1)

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
) -> FeasibilityAssessment | None:
    return session.scalar(
        select(FeasibilityAssessment).where(
            FeasibilityAssessment.id == assessment_id,
            FeasibilityAssessment.project_id == project_id,
        )
    )


def list_assessments(
    session: Session, project_id: str, *,
    opportunity_id: str | None = None,
    outcome: str | None = None,
    status: str | None = None,
    run_id: str | None = None,
    limit: int = 100, offset: int = 0,
) -> tuple[list[FeasibilityAssessment], int]:
    stmt = select(FeasibilityAssessment).where(
        FeasibilityAssessment.project_id == project_id)
    count_stmt = select(FeasibilityAssessment).where(
        FeasibilityAssessment.project_id == project_id)
    for col, val in (
        (FeasibilityAssessment.opportunity_id, opportunity_id),
        (FeasibilityAssessment.outcome, outcome),
        (FeasibilityAssessment.status, status),
        (FeasibilityAssessment.run_id, run_id),
    ):
        if val:
            stmt = stmt.where(col == val)
            count_stmt = count_stmt.where(col == val)
    total = session.scalar(
        select(func.count()).select_from(count_stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(FeasibilityAssessment.created_at.desc())
        .limit(limit).offset(offset)
    ).all()
    return list(rows), int(total)


def set_assessment_status(
    session: Session, assessment: FeasibilityAssessment, status: str,
) -> FeasibilityAssessment:
    if status not in ASSESSMENT_STATUSES:
        raise ValueError(f"invalid status '{status}'")
    assessment.status = status
    session.flush()
    return assessment
