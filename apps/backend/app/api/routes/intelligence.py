"""Stage 6 project-scoped intelligence routes."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import (
    AuthIdentity,
    get_current_identity,
    get_db_session,
    get_intelligence_service,
    get_project_service,
)
from app.intelligence.service import IntelligenceService
from app.schemas.intelligence import (
    IntelligenceRunCreate,
    IntelligenceRunDetailResponse,
    IntelligenceRunListResponse,
    IntelligenceRunResponse,
    IntelligenceRunStepResponse,
    KnowledgeItemResponse,
    KnowledgeListResponse,
    UsageRecordResponse,
    UsageSummaryResponse,
)
from app.services.project import ProjectService

router = APIRouter()


def _opp_brief(o) -> dict[str, Any]:
    return {
        "id": o.id, "slug": o.slug, "title": o.title,
        "category": o.category, "status": o.status,
        "priority": o.priority,
        "estimated_impact": o.estimated_impact,
        "estimated_effort": o.estimated_effort,
        "confidence_score": (
            float(o.confidence_score) if o.confidence_score is not None else None
        ),
        "metadata_json": o.metadata_json,
    }


def _strat_brief(s) -> dict[str, Any]:
    return {
        "id": s.id, "slug": s.slug, "name": s.name,
        "status": s.status, "metadata_json": s.metadata_json,
    }


def _knowledge_response(k) -> KnowledgeItemResponse:
    resp = KnowledgeItemResponse.model_validate(k)
    now = datetime.now(timezone.utc)
    exp = k.expires_at
    if exp is not None and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    resp.stale = exp is not None and exp < now
    return resp


@router.get("", response_model=IntelligenceRunListResponse,
            summary="List intelligence runs for a project")
def list_runs(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> IntelligenceRunListResponse:
    project = project_service.get_project(project_id_or_slug, owner=identity.owner)
    runs = service.list_runs(project.id, limit=limit, offset=offset)
    total = service.count_runs(project.id)
    return IntelligenceRunListResponse(
        items=[IntelligenceRunResponse.model_validate(r) for r in runs],
        total=total, limit=limit, offset=offset,
    )


@router.post("", response_model=IntelligenceRunResponse, status_code=201,
             summary="Start a bounded intelligence run")
async def create_run(
    project_id_or_slug: str,
    data: IntelligenceRunCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> IntelligenceRunResponse:
    project = project_service.get_project(project_id_or_slug, owner=identity.owner)
    run = await service.create_run(
        project_id=project.id,
        objective=data.objective,
        autonomy_level=data.autonomy_level,
        actor=identity.owner,
        source_urls=data.source_urls,
        max_model_calls=data.max_model_calls,
        parameters=(
            data.parameters.model_dump(exclude_none=True)
            if data.parameters else None
        ),
    )
    return IntelligenceRunResponse.model_validate(run)


@router.get("/knowledge", response_model=KnowledgeListResponse,
            summary="List project knowledge items")
def list_knowledge(
    project_id_or_slug: str,
    kind: str | None = Query(None),
    provenance: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> KnowledgeListResponse:
    project = project_service.get_project(project_id_or_slug, owner=identity.owner)
    items = service.list_knowledge(
        project.id, kind=kind, provenance=provenance,
        limit=limit, offset=offset,
    )
    total = service.count_knowledge(project.id, kind=kind, provenance=provenance)
    return KnowledgeListResponse(
        items=[_knowledge_response(k) for k in items],
        total=total, limit=limit, offset=offset,
    )


@router.get("/usage", response_model=UsageSummaryResponse,
            summary="Project-level model usage accounting")
def usage_summary(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> UsageSummaryResponse:
    project = project_service.get_project(project_id_or_slug, owner=identity.owner)
    return UsageSummaryResponse.model_validate(
        service.usage_summary(project.id))


@router.get("/capabilities", summary="Research/intelligence provider capabilities")
def research_capabilities(
    project_id_or_slug: str,
    request: Request,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
) -> dict[str, Any]:
    """Report which providers are configured — booleans only, never secrets.

    Lets the dashboard honestly show whether a run will perform real web
    search, real model inference, or simulated/mock output.
    """
    project = project_service.get_project(project_id_or_slug, owner=identity.owner)
    settings = request.app.state.settings
    search_provider = settings.research_search_provider
    search_configured = search_provider not in (None, "", "none")
    search_needs_key = False
    if search_provider == "brave":
        key = settings.brave_search_api_key
        search_configured = bool(
            key and key.get_secret_value()
        )
        search_needs_key = not search_configured
    model_provider = settings.model_provider
    model_configured = model_provider != "mock"
    if model_provider == "ollama":
        model_configured = bool(settings.ollama_url and settings.ollama_model)
    elif model_provider == "openai_compatible":
        model_configured = bool(
            settings.openai_compatible_base_url
            and settings.openai_compatible_model
        )
    return {
        "project_id": project.id,
        "search_provider": search_provider,
        "search_configured": search_configured,
        "search_requires_api_key": search_needs_key,
        "model_provider": model_provider,
        "model_configured": model_configured,
        "model_simulated": model_provider == "mock",
        "max_autonomy_level": settings.max_autonomy_level,
    }


@router.get("/{run_id}", response_model=IntelligenceRunDetailResponse,
            summary="Intelligence run detail: steps, knowledge, outputs")
def get_run(
    project_id_or_slug: str,
    run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> IntelligenceRunDetailResponse:
    project = project_service.get_project(project_id_or_slug, owner=identity.owner)
    detail = service.run_detail(service.get_run(project.id, run_id))
    return IntelligenceRunDetailResponse(
        run=IntelligenceRunResponse.model_validate(detail["run"]),
        steps=[
            IntelligenceRunStepResponse.model_validate(s)
            for s in detail["steps"]
        ],
        knowledge=[_knowledge_response(k) for k in detail["knowledge"]],
        opportunities=[_opp_brief(o) for o in detail["opportunities"]],
        strategies=[_strat_brief(s) for s in detail["strategies"]],
        usage=[UsageRecordResponse.model_validate(u) for u in detail["usage"]],
    )


@router.post("/{run_id}/cancel", response_model=IntelligenceRunResponse,
             summary="Cancel a queued or running intelligence run")
def cancel_run(
    project_id_or_slug: str,
    run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> IntelligenceRunResponse:
    project = project_service.get_project(project_id_or_slug, owner=identity.owner)
    run = service.cancel_run(project.id, run_id, actor=identity.owner)
    return IntelligenceRunResponse.model_validate(run)
