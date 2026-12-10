"""Stage 13.4: alternative-path analysis engine.

Compares legitimate alternative pathways to achieve a business
objective, reusing Stage 13.1–13.3 outputs (opportunities, constraints)
plus persisted research evidence.

Rules:
- Never invent costs or financial estimates — unknown values stay NULL
  and are listed under ``missing_information``.
- ``is_recommended`` is enforced to at most one option per run;
  recommendations carry transparent reasoning and are NEVER executed.
- ``opportunity_id`` links are validated against project ownership —
  cross-project references are rejected.
- Same honesty guard: simulated provider + zero evidence → suppressed.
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
    GrowthOpportunity,
    PathwayAnalysisRun,
    PathwayOption,
    Project,
)
from app.intelligence.opp_discovery import (
    _evidence_digest,
    _resolve_refs,
)
from app.intelligence.providers import ModelProviderError, get_provider
from app.intelligence.research import is_duplicate_title

logger = logging.getLogger(__name__)

OPTION_LIMIT = 6

PATHWAY_TYPES = {
    "business_model", "distribution", "acquisition", "provider",
    "operations", "eligibility", "cost_saving",
}
LEVELS = {"low", "medium", "high"}
COST_LEVELS = {"low", "medium", "high", "unknown"}


class PathwayRunNotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lvl(v: Any, allowed: set[str], default: str | None) -> str | None:
    s = str(v or "").strip().lower()
    return s if s in allowed else default


def _str_list(v: Any) -> list[str]:
    if isinstance(v, list):
        return [str(x)[:300] for x in v][:10]
    if v:
        return [str(v)[:300]]
    return []


def _resolve_opportunity(
    session: Session, project_id: str, opp_id: str | None,
) -> GrowthOpportunity | None:
    """Validate an opportunity link belongs to this project."""
    if not opp_id:
        return None
    opp = session.get(GrowthOpportunity, opp_id)
    if not opp or opp.project_id != project_id:
        return None
    return opp


async def run_pathway_analysis(
    sf: sessionmaker, settings: Settings, run_id: str
) -> dict[str, Any]:
    with sf() as session:
        run = session.get(PathwayAnalysisRun, run_id)
        if not run:
            raise PathwayRunNotFound(
                f"pathway analysis run {run_id} not found")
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

        # Optional scoping: analyze alternatives for one opportunity.
        params = run.parameters_json or {}
        focus_opp = _resolve_opportunity(
            session, project.id, params.get("opportunity_id"))
        if params.get("opportunity_id") and not focus_opp:
            run.status = "failed"
            run.error = ("opportunity_id not found in this project "
                         "(cross-project reference rejected)")
            run.finished_at = _now()
            session.commit()
            return {"status": "failed", "error": run.error}

        stats: dict[str, Any] = {
            "evidence_records": 0, "options_created": 0,
            "duplicates_suppressed": 0, "unresolved_refs": 0,
            "missing_cost_marked": 0, "recommendation": None,
            "constraints_considered": 0, "opportunities_considered": 0,
            "model_calls": 0, "simulated": False,
        }
        try:
            evidence = _evidence_digest(session, project.id)
            stats["evidence_records"] = len(evidence)

            opps = session.scalars(select(GrowthOpportunity).where(
                GrowthOpportunity.project_id == project.id)
                .limit(15)).all()
            stats["opportunities_considered"] = len(opps)
            constraints = session.scalars(select(BusinessConstraint).where(
                BusinessConstraint.project_id == project.id)
                .limit(15)).all()
            stats["constraints_considered"] = len(constraints)

            existing_titles = list(session.scalars(
                select(PathwayOption.title).where(
                    PathwayOption.project_id == project.id)
            ).all())

            provider = get_provider(settings)
            system = (
                "You are a strategy analyst comparing LEGITIMATE "
                "alternative pathways to achieve a business objective. "
                "Generate 2-4 genuinely different alternatives spanning "
                "business models, distribution, acquisition, providers, "
                "operations, eligibility pathways, or cost-saving "
                "approaches. For EACH option compare: estimated_cost "
                "(low|medium|high|unknown — use 'unknown' rather than "
                "inventing numbers), complexity, time_to_value, "
                "scalability, risk, potential_value (each low|medium|"
                "high), prerequisites, missing_information, advantages, "
                "disadvantages, dependencies. Then recommend exactly ONE "
                "option with transparent reasoning — or recommend none "
                "if evidence is insufficient. Output JSON only: "
                '{"options": [{title, description, pathway_type, '
                "estimated_cost, complexity, time_to_value, scalability, "
                "risk, potential_value, prerequisites, "
                "missing_information, advantages, disadvantages, "
                "dependencies, is_recommended, "
                "recommendation_reasoning, confidence, "
                "related_opportunity, evidence_refs}], "
                '"recommendation_reasoning": "..."}. pathway_type in '
                "business_model|distribution|acquisition|provider|"
                "operations|eligibility|cost_saving. related_opportunity "
                "must copy an exact existing opportunity title or be "
                "empty. evidence_refs must copy exact titles or URLs "
                "from the Evidence list — never invent citations. "
                "These are ANALYSES, not commitments — nothing is "
                "executed."
            )
            ev_lines = "\n".join(
                f"- [{e['id']}] {e['title']} ({e['source_name'] or 'unknown'}): "
                f"{e['summary'][:200]}" for e in evidence
            ) or "(no persisted research evidence)"
            opp_lines = "\n".join(
                f"- {o.title} [{o.category}/{o.status}]"
                for o in opps) or "(none)"
            con_lines = "\n".join(
                f"- {c.title} [{c.constraint_type}/{c.severity}"
                f"{'; review' if c.requires_professional_review else ''}]"
                for c in constraints) or "(none)"
            focus = (f"\nFocus opportunity: {focus_opp.title} — "
                     f"{focus_opp.problem_statement}\n"
                     f"Hypothesis: {focus_opp.hypothesis}\n"
                     if focus_opp else "")
            user = (
                f"Project: {project.name}\n"
                f"Description: {project.description or '(none)'}\n"
                f"Target audience: {project.target_audience or '(none)'}\n"
                f"Category: {project.category}\n{focus}\n"
                f"Existing opportunities:\n{opp_lines}\n\n"
                f"Known constraints:\n{con_lines}\n\n"
                f"Evidence sources ({len(evidence)}):\n{ev_lines}\n\n"
                "Compare legitimate alternative pathways to the project "
                "objective (or the focus opportunity). Respect known "
                "constraints — do not propose pathways that violate "
                "them. If evidence is insufficient, return fewer "
                "options or none."
            )
            resp = await provider.complete(
                task="pathway_analysis", system=system, user=user,
                max_tokens=3072,
            )
            stats["model_calls"] = 1
            stats["simulated"] = bool(resp.simulated)

            payload = json.loads(resp.text)
            options = payload.get("options") or []
            if stats["simulated"] and not evidence:
                options = []
                stats["note"] = ("insufficient_evidence: no persisted "
                                 "research records; simulated provider "
                                 "output suppressed")

            recommended_set = False
            created_ids: list[str] = []
            top_reasoning = str(payload.get("recommendation_reasoning")
                                or "")[:2000] or None
            for d in options[:OPTION_LIMIT]:
                title = str(d.get("title", "")).strip()[:300]
                if not title:
                    continue
                if is_duplicate_title(title, existing_titles):
                    stats["duplicates_suppressed"] += 1
                    continue
                ptype = _lvl(d.get("pathway_type"), PATHWAY_TYPES,
                             "operations")
                cost = _lvl(d.get("estimated_cost"), COST_LEVELS,
                            "unknown")
                if cost == "unknown" or d.get("estimated_cost") in (
                        None, "", "unknown"):
                    stats["missing_cost_marked"] += 1
                resolved = _resolve_refs(
                    list(d.get("evidence_refs") or []), evidence)
                total_refs = len(d.get("evidence_refs") or [])
                if total_refs and not resolved:
                    stats["unresolved_refs"] += 1
                # Opportunity link: only via exact title match against
                # THIS project's opportunities.
                opp_id = None
                rel_title = str(d.get("related_opportunity") or "")
                if rel_title:
                    for o in opps:
                        if o.title.strip().lower() == rel_title.strip().lower():
                            opp_id = o.id
                            break
                # At most one recommendation per run.
                wants_rec = bool(d.get("is_recommended"))
                is_rec = wants_rec and not recommended_set
                if wants_rec and recommended_set:
                    stats.setdefault("extra_recommendations_dropped", 0)
                    stats["extra_recommendations_dropped"] += 1
                if is_rec:
                    recommended_set = True
                    stats["recommendation"] = title
                conf = d.get("confidence")
                try:
                    conf_val = (min(1.0, max(0.0, float(conf)))
                                if conf is not None else None)
                except (TypeError, ValueError):
                    conf_val = None
                opt = PathwayOption(
                    id=str(uuid.uuid4()),
                    project_id=project.id, run_id=run.id,
                    opportunity_id=opp_id,
                    title=title,
                    description=str(d.get("description") or title),
                    pathway_type=ptype or "operations",
                    estimated_cost=cost,
                    complexity=_lvl(d.get("complexity"), LEVELS, None),
                    time_to_value=_lvl(
                        d.get("time_to_value"),
                        {"days", "weeks", "months", "unknown"}, None),
                    scalability=_lvl(d.get("scalability"), LEVELS, None),
                    risk=_lvl(d.get("risk"), LEVELS, None),
                    potential_value=_lvl(
                        d.get("potential_value"), LEVELS, None),
                    prerequisites=_str_list(d.get("prerequisites")),
                    missing_information=_str_list(
                        d.get("missing_information")),
                    advantages=_str_list(d.get("advantages")),
                    disadvantages=_str_list(d.get("disadvantages")),
                    dependencies=_str_list(d.get("dependencies")),
                    is_recommended=is_rec,
                    recommendation_reasoning=(
                        str(d.get("recommendation_reasoning")
                            or top_reasoning or "")[:2000] or None),
                    confidence=conf_val,
                    status="proposed",
                    metadata_json={
                        "discovery_method": "stage13_4_pathway_analysis",
                        "focus_opportunity_id": (
                            focus_opp.id if focus_opp else None),
                        "evidence_refs": list(
                            d.get("evidence_refs") or []),
                        "resolved_evidence_ids": resolved,
                        "simulated": stats["simulated"],
                        "generated_by": resp.provider,
                        "model": resp.model,
                        "not_executed": True,
                    },
                )
                session.add(opt)
                existing_titles.append(title)
                created_ids.append(opt.id)
                stats["options_created"] += 1

            session.flush()
            run.status = ("completed"
                          if stats["options_created"] or not options
                          else "partially_completed")
            if not options:
                run.status = "completed"
            run.stats_json = {**stats, "option_ids": created_ids}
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
