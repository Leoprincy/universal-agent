"""Stage 13.2: indirect (relationship-based) opportunity intelligence.

Discovers non-obvious growth opportunities by connecting different
markets, customer segments, products and business models found in
persisted research evidence (Stage 7) and existing opportunities.

Every produced opportunity must explain the *connection* that generated
it (which markets/segments/products were bridged), cite resolvable
evidence, and is stored as a hypothesis — never a proven opportunity.
Deterministic dedup + the same explainable scoring as Stage 13.1;
honest suppression when a simulated provider has no evidence.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.models import (
    GrowthOpportunity,
    IndirectOpportunityRun,
    Project,
)
from app.intelligence.opp_discovery import (
    _evidence_digest,
    _resolve_refs,
)
from app.intelligence.providers import ModelProviderError, get_provider
from app.intelligence.research import is_duplicate_title, score_opportunity
from app.schemas.association import AssociationItem
from app.schemas.opportunity import OpportunityCreate
from app.services.opportunity import OpportunityService

logger = logging.getLogger(__name__)

OPPORTUNITY_LIMIT = 5
DISCOVERY_METHOD = "stage13_2_indirect_opportunity"

RELATIONSHIP_TYPES = {
    "adjacent_market",
    "alternative_segment",
    "complementary_product",
    "unusual_use_case",
    "value_chain_gap",
    "cross_industry",
    "distribution_channel",
}


class IndirectRunNotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _existing_opportunity_titles(session: Session, project_id: str) -> list[str]:
    return list(session.scalars(
        select(GrowthOpportunity.title).where(
            GrowthOpportunity.project_id == project_id)
    ).all())


async def run_indirect_discovery(
    sf: sessionmaker, settings: Settings, run_id: str
) -> dict[str, Any]:
    with sf() as session:
        run = session.get(IndirectOpportunityRun, run_id)
        if not run:
            raise IndirectRunNotFound(f"indirect discovery run {run_id} not found")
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
            "evidence_records": 0, "opportunities_created": 0,
            "duplicates_suppressed": 0, "unresolved_refs": 0,
            "missing_connection": 0, "model_calls": 0, "simulated": False,
        }
        try:
            evidence = _evidence_digest(session, project.id)
            stats["evidence_records"] = len(evidence)
            existing_titles = _existing_opportunity_titles(
                session, project.id)

            provider = get_provider(settings)
            system = (
                "You are a growth strategist specializing in NON-OBVIOUS, "
                "indirect opportunities. Find opportunities created by "
                "connecting different markets, customer segments, products, "
                "or business models present in the evidence — e.g. an "
                "adjacent market, an underserved alternative segment, a "
                "complementary product, an unusual use case, a value-chain "
                "gap, a cross-industry transfer, or an overlooked "
                "distribution channel. Output JSON only: "
                '{"opportunities": [{title, problem_statement, hypothesis, '
                "proposed_mechanism, target_audience, category, "
                "relationship_type, connection, estimated_impact, "
                "estimated_effort, estimated_cost, time_to_validate, "
                "confidence_score, validation_method, evidence_refs, "
                "assumptions, risks, unsupported_assumptions, "
                "suggested_next_action}]}. relationship_type in "
                "adjacent_market|alternative_segment|complementary_product|"
                "unusual_use_case|value_chain_gap|cross_industry|"
                "distribution_channel. 'connection' MUST explain exactly "
                "which two or more markets/segments/products/models are "
                "being connected and why that creates the opportunity — "
                "an opportunity without a clear connection is worthless. "
                "estimated_cost in low|medium|high; time_to_validate in "
                "days|weeks|months. Cite evidence_refs by copying exact "
                "titles or URLs from the Evidence list — never invent "
                "citations. These are hypotheses, not proven opportunities. "
                "Max 5."
            )
            ev_lines = "\n".join(
                f"- [{e['id']}] {e['title']} ({e['source_name'] or 'unknown'}): "
                f"{e['summary'][:200]}" for e in evidence
            ) or "(no persisted research evidence)"
            known = ", ".join(existing_titles[:15]) or "(none)"
            user = (
                f"Project: {project.name}\n"
                f"Description: {project.description or '(none)'}\n"
                f"Target audience: {project.target_audience or '(none)'}\n"
                f"Category: {project.category}\n\n"
                f"Evidence sources ({len(evidence)}):\n{ev_lines}\n\n"
                f"Existing opportunities (do NOT duplicate): {known}\n\n"
                "Identify INDIRECT opportunities: non-obvious connections "
                "between the markets, segments, products or business "
                "models above. If evidence is insufficient to support a "
                "connection, return fewer or zero opportunities — do not "
                "fabricate."
            )
            resp = await provider.complete(
                task="indirect_opportunity_discovery", system=system,
                user=user, max_tokens=2048,
            )
            stats["model_calls"] = 1
            stats["simulated"] = bool(resp.simulated)

            payload = json.loads(resp.text)
            opps = payload.get("opportunities") or []
            # Honesty guard: a simulated provider with zero persisted
            # evidence must not manufacture opportunities.
            if stats["simulated"] and not evidence:
                opps = []
                stats["note"] = ("insufficient_evidence: no persisted "
                                 "research records; simulated provider "
                                 "output suppressed")

            service = OpportunityService(session)
            created_ids: list[str] = []
            for d in opps[:OPPORTUNITY_LIMIT]:
                title = str(d.get("title", "")).strip()[:200]
                if not title:
                    continue
                connection = str(d.get("connection") or "").strip()
                if not connection:
                    # Indirect opportunities must explain their connection;
                    # drop candidates that cannot.
                    stats["missing_connection"] += 1
                    continue
                rel_type = str(d.get("relationship_type") or "").strip()
                if rel_type not in RELATIONSHIP_TYPES:
                    rel_type = "cross_industry"
                if is_duplicate_title(title, existing_titles):
                    stats["duplicates_suppressed"] += 1
                    continue
                resolved = _resolve_refs(
                    list(d.get("evidence_refs") or []), evidence)
                total_refs = len(d.get("evidence_refs") or [])
                if total_refs and not resolved:
                    stats["unresolved_refs"] += 1
                scoring = score_opportunity(
                    estimated_impact=d.get("estimated_impact", "medium"),
                    estimated_effort=d.get("estimated_effort", "medium"),
                    estimated_cost=d.get("estimated_cost", "medium"),
                    time_to_validate=d.get("time_to_validate", "weeks"),
                    risks=list(d.get("risks") or []),
                    unsupported_assumptions=list(
                        d.get("unsupported_assumptions") or []),
                    evidence_resolved=len(resolved),
                    evidence_refs_total=total_refs,
                )
                opp = service.create_opportunity(
                    OpportunityCreate(
                        title=title,
                        problem_statement=str(
                            d.get("problem_statement") or title),
                        hypothesis=str(d.get("hypothesis") or ""),
                        proposed_mechanism=str(
                            d.get("proposed_mechanism") or ""),
                        target_audience=str(
                            d.get("target_audience") or ""),
                        category=d.get("category", "experimentation"),
                        estimated_impact=d.get(
                            "estimated_impact", "medium"),
                        estimated_effort=d.get(
                            "estimated_effort", "medium"),
                        confidence_score=d.get("confidence_score"),
                        metadata={
                            "discovery_run_id": run.id,
                            "discovery_method": DISCOVERY_METHOD,
                            "relationship_type": rel_type,
                            "connection": connection,
                            "hypothesis_only": True,
                            "validation_method": d.get("validation_method"),
                            "evidence_refs": list(
                                d.get("evidence_refs") or []),
                            "assumptions": list(
                                d.get("assumptions") or []),
                            "risks": list(d.get("risks") or []),
                            "unsupported_assumptions": list(
                                d.get("unsupported_assumptions") or []),
                            "suggested_next_action": d.get(
                                "suggested_next_action"),
                            "estimated_cost": d.get(
                                "estimated_cost", "medium"),
                            "time_to_validate": d.get(
                                "time_to_validate", "weeks"),
                            "ranking": scoring,
                            "generated_by": resp.provider,
                            "model": resp.model,
                            "simulated": stats["simulated"],
                        },
                    ),
                    project_id=project.id,
                    actor=run.created_by,
                )
                if resolved:
                    try:
                        service.associate_research(
                            opp.id,
                            [AssociationItem(
                                research_id=rid,
                                notes=f"Evidence cited by indirect "
                                      f"opportunity run {run.id}",
                            ) for rid in resolved],
                            project_id=project.id,
                        )
                    except Exception:
                        logger.warning(
                            "evidence association failed for %s",
                            opp.id, exc_info=True)
                existing_titles.append(opp.title)
                created_ids.append(opp.id)
                stats["opportunities_created"] += 1

            run.status = ("completed" if stats["opportunities_created"]
                          or not opps else "partially_completed")
            if not opps:
                run.status = "completed"
            run.stats_json = stats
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
