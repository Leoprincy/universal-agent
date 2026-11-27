"""Stage 13.1: market & opportunity discovery engine.

Discovers growth opportunities for a project from persisted research
evidence (Stage 7) plus a model-provider synthesis pass. Deterministic
dedup + explainable scoring; honest failure when providers are
unavailable. Never fabricates evidence.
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
    OpportunityDiscoveryRun,
    Project,
    ResearchRecord,
)
from app.intelligence.providers import ModelProviderError, get_provider
from app.intelligence.research import is_duplicate_title, score_opportunity
from app.schemas.association import AssociationItem
from app.schemas.opportunity import OpportunityCreate
from app.services.opportunity import OpportunityService

logger = logging.getLogger(__name__)

EVIDENCE_LIMIT = 20
OPPORTUNITY_LIMIT = 5


class DiscoveryRunNotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _evidence_digest(session: Session, project_id: str) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(ResearchRecord)
        .where(ResearchRecord.project_id == project_id)
        .order_by(ResearchRecord.created_at.desc())
        .limit(EVIDENCE_LIMIT)
    ).all()
    return [
        {
            "id": r.id,
            "title": r.title,
            "source_name": r.source_name,
            "source_url": r.source_url,
            "summary": (r.observation_summary or "")[:400],
        }
        for r in rows
    ]


def _resolve_refs(refs: list[str], evidence: list[dict[str, Any]]) -> list[str]:
    """Match declared evidence refs against real research record
    titles/urls/ids. Unmatched refs are dropped — never fabricated."""
    resolved = []
    for ref in refs or []:
        ref_l = str(ref).lower()
        for e in evidence:
            if (ref_l == str(e["id"]).lower()
                    or ref_l == str(e["title"]).lower()
                    or (e["source_url"] and ref_l == str(e["source_url"]).lower())):
                resolved.append(e["id"])
                break
    return list(dict.fromkeys(resolved))


async def run_opportunity_discovery(
    sf: sessionmaker, settings: Settings, run_id: str
) -> dict[str, Any]:
    with sf() as session:
        run = session.get(OpportunityDiscoveryRun, run_id)
        if not run:
            raise DiscoveryRunNotFound(f"discovery run {run_id} not found")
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
            "model_calls": 0, "simulated": False,
        }
        try:
            evidence = _evidence_digest(session, project.id)
            stats["evidence_records"] = len(evidence)

            provider = get_provider(settings)
            system = (
                "You are a growth strategist. Identify concrete, "
                "evidence-backed growth opportunities. Output JSON only: "
                '{"opportunities": [{title, problem_statement, hypothesis, '
                "proposed_mechanism, target_audience, category, "
                "estimated_impact, estimated_effort, estimated_cost, "
                "time_to_validate, confidence_score, validation_method, "
                "evidence_refs, risks, unsupported_assumptions, "
                "suggested_next_action}]}. category in acquisition|"
                "activation|retention|referral|revenue|experimentation. "
                "estimated_cost in low|medium|high; time_to_validate in "
                "days|weeks|months. Cite evidence_refs by copying exact "
                "titles or URLs from the Evidence list — never invent "
                "citations. Max 5."
            )
            ev_lines = "\n".join(
                f"- [{e['id']}] {e['title']} ({e['source_name'] or 'unknown'}): "
                f"{e['summary'][:200]}" for e in evidence
            ) or "(no persisted research evidence)"
            user = (
                f"Project: {project.name}\n"
                f"Description: {project.description or '(none)'}\n"
                f"Target audience: {project.target_audience or '(none)'}\n"
                f"Category: {project.category}\n\n"
                f"Evidence sources ({len(evidence)}):\n{ev_lines}\n\n"
                "Identify growth opportunities supported by this evidence. "
                "If evidence is insufficient, return fewer or zero "
                "opportunities — do not fabricate."
            )
            resp = await provider.complete(
                task="opportunity_generation", system=system, user=user,
                max_tokens=2048,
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
            existing_titles = list(session.scalars(
                select(GrowthOpportunity.title).where(
                    GrowthOpportunity.project_id == project.id
                )).all())
            created_ids: list[str] = []
            for d in opps[:OPPORTUNITY_LIMIT]:
                title = str(d.get("title", "")).strip()[:200]
                if not title:
                    continue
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
                            "discovery_method": "stage13_opportunity_discovery",
                            "validation_method": d.get("validation_method"),
                            "evidence_refs": list(
                                d.get("evidence_refs") or []),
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
                                notes=f"Evidence cited by opportunity "
                                      f"discovery run {run.id}",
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
