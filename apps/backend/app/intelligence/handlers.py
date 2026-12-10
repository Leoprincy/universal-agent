"""Job handler registration for intelligence runs (Stage 6)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.intelligence.orchestrator import (
    RunDeadlineExceeded,
    run_intelligence,
)
from app.workers.handlers import JobContext, PermanentJobError, register_handler

logger = logging.getLogger(__name__)


class IntelligenceRunPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)
    source_urls: list[str] = Field(default_factory=list, max_length=3)


async def intelligence_run_handler(payload: dict[str, Any], ctx: JobContext) -> dict:
    data = IntelligenceRunPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        from app.workers.handlers import PermanentJobError
        raise PermanentJobError(f"growth_disabled:{dis}")
    aid = payload.get("audit_id")
    if aid:
        from app.intelligence.loop import arm_measurement
        arm_measurement(ctx.session, aid)
    # The orchestrator manages many short-lived sessions; bind a factory to
    # the same database engine the worker's claim session uses.
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_intelligence(
            sf, get_settings(), data.run_id, data.source_urls
        )
    except RunDeadlineExceeded as exc:
        # Deadline expiry is terminal for this run — fail the job without
        # retry so a later attempt cannot revive or overwrite it.
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "intelligence.run",
    intelligence_run_handler,
    payload_model=IntelligenceRunPayload,
)


class OpportunityDiscoveryPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def opportunity_discovery_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.1: market & opportunity discovery run."""
    data = OpportunityDiscoveryPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.opp_discovery import (
        DiscoveryRunNotFound, run_opportunity_discovery)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_opportunity_discovery(
            sf, get_settings(), data.run_id)
    except DiscoveryRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "opportunity_discovery.run",
    opportunity_discovery_handler,
    payload_model=OpportunityDiscoveryPayload,
)


class IndirectDiscoveryPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def indirect_discovery_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.2: indirect (relationship-based) opportunity discovery."""
    data = IndirectDiscoveryPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.indirect_discovery import (
        IndirectRunNotFound, run_indirect_discovery)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_indirect_discovery(
            sf, get_settings(), data.run_id)
    except IndirectRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "indirect_opportunity.run",
    indirect_discovery_handler,
    payload_model=IndirectDiscoveryPayload,
)


class ConstraintDiscoveryPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def constraint_discovery_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.3: constraint & loophole discovery run."""
    data = ConstraintDiscoveryPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.constraint_discovery import (
        ConstraintRunNotFound, run_constraint_discovery)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_constraint_discovery(
            sf, get_settings(), data.run_id)
    except ConstraintRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "constraint_discovery.run",
    constraint_discovery_handler,
    payload_model=ConstraintDiscoveryPayload,
)


class PathwayAnalysisPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def pathway_analysis_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.4: alternative-path analysis run."""
    data = PathwayAnalysisPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.pathway_analysis import (
        PathwayRunNotFound, run_pathway_analysis)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_pathway_analysis(
            sf, get_settings(), data.run_id)
    except PathwayRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "pathway_analysis.run",
    pathway_analysis_handler,
    payload_model=PathwayAnalysisPayload,
)


class ValidationPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def validation_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.5: evidence & market validation run."""
    data = ValidationPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.validation import (
        ValidationRunNotFound, run_validation)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_validation(
            sf, get_settings(), data.run_id)
    except ValidationRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "validation.run",
    validation_handler,
    payload_model=ValidationPayload,
)


class FeasibilityPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def feasibility_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.6: feasibility & risk assessment run."""
    data = FeasibilityPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.feasibility import (
        FeasibilityRunNotFound, run_feasibility)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_feasibility(
            sf, get_settings(), data.run_id)
    except FeasibilityRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "feasibility.run",
    feasibility_handler,
    payload_model=FeasibilityPayload,
)


class DecisionPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=36)


async def decision_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.7: prioritization & decision run (deterministic — no
    model call required)."""
    data = DecisionPayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.decisions import (
        DecisionRunNotFound, run_decisions)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_decisions(
            sf, get_settings(), data.run_id)
    except DecisionRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"run_id": data.run_id, "result": result}


register_handler(
    "decision.run",
    decision_handler,
    payload_model=DecisionPayload,
)


class PipelinePayload(BaseModel):
    pipeline_run_id: str = Field(min_length=1, max_length=36)


async def pipeline_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    """Stage 13.8: unified opportunity-intelligence pipeline."""
    data = PipelinePayload.model_validate(payload)
    from app.intelligence.loop import growth_disabled
    dis = growth_disabled(ctx.session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"growth_disabled:{dis}")
    from app.intelligence.pipeline import (
        PipelineRunNotFound, run_pipeline)
    bind = ctx.session.get_bind()
    sf = sessionmaker(bind=bind)
    try:
        result = await run_pipeline(
            sf, get_settings(), data.pipeline_run_id,
            job_id=ctx.job_id)
    except asyncio.CancelledError:
        # Cooperative cancel mid-run: preserve completed steps, skip the
        # rest, cancel any in-flight sub-run, then re-raise so the worker
        # records the job cancellation.
        with sf() as session:
            from app.intelligence.pipeline import mark_pipeline_cancelled
            mark_pipeline_cancelled(session, data.pipeline_run_id)
        raise
    except PipelineRunNotFound as exc:
        raise PermanentJobError(str(exc)) from exc
    return {"pipeline_run_id": data.pipeline_run_id, "result": result}


register_handler(
    "intelligence_pipeline.run",
    pipeline_handler,
    payload_model=PipelinePayload,
)
