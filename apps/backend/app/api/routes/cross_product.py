"""Adaptive cross-product learning API routes.

Endpoints for semantic similarity, strategy adaptation, and transfer learning.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session, get_current_identity
from app.database.models import (
    ProductComparison,
    StrategyAdaptation,
    TransferOutcome,
    TransferLearning,
    Project,
)
from app.services.semantic_similarity import SemanticSimilarityEngine
from app.services.strategy_adaptation import StrategyAdaptationService
from app.services.transfer_learning import TransferLearningService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/cross-product", tags=["cross-product-learning"])


# ── Request/Response Models ────────────────────────────────────────────────


class ProductComparisonResponse(BaseModel):
    id: str
    source_project_id: str
    dest_project_id: str
    overall_similarity: float
    business_model_score: float
    industry_score: float
    audience_score: float
    goals_score: float
    channels_score: float
    pricing_score: float
    constraints_score: float
    capabilities_score: float
    confidence: float
    status: str
    created_at: datetime


class StrategyAdaptationResponse(BaseModel):
    id: str
    source_project_id: str
    dest_project_id: str
    original_strategy_id: str
    original_knowledge_id: Optional[str]
    transfer_confidence: float
    transfer_classification: str
    status: str
    version: int
    experiment_id: Optional[str]
    created_at: datetime


class TransferOutcomeResponse(BaseModel):
    id: str
    adaptation_id: str
    project_id: str
    predicted_suitability: float
    actual_suitability: float
    evaluation_score: float
    confidence: float
    status: str
    created_at: datetime


class TransferLearningResponse(BaseModel):
    id: str
    project_id: str
    learning_type: str
    dest_project_id: str
    pattern: str
    context: Optional[str]
    confidence: float
    validation_status: str
    created_at: datetime


# ── Request Models ─────────────────────────────────────────────────────────


class CompareProductsRequest(BaseModel):
    source_project_id: str
    dest_project_id: str


class AdaptStrategyRequest(BaseModel):
    source_project_id: str
    dest_project_id: str
    original_strategy_id: str
    original_knowledge_id: Optional[str] = None


class RecordOutcomeRequest(BaseModel):
    actual_suitability: float
    actual_outcome: dict[str, Any]


class TransferStatsRequest(BaseModel):
    project_id: str


# ── Product Comparison Endpoints ────────────────────────────────────────────


@router.post("/compare", response_model=ProductComparisonResponse)
async def compare_products(
    request: CompareProductsRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Compare two products semantically."""
    # Get projects
    src_project = db.execute(
        select(Project).where(Project.id == request.source_project_id)
    ).scalar_one_or_none()
    dst_project = db.execute(
        select(Project).where(Project.id == request.dest_project_id)
    ).scalar_one_or_none()

    if not src_project or not dst_project:
        raise HTTPException(status_code=404, detail="One or both projects not found")

    engine = SemanticSimilarityEngine(db)
    comparison = engine.compare_products(src_project, dst_project)
    return comparison


@router.get("/comparisons/{project_id}", response_model=list[ProductComparisonResponse])
async def get_product_comparisons(
    project_id: str,
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get product comparisons for a project."""
    engine = SemanticSimilarityEngine(db)
    comparisons = engine.list_comparisons(project_id, limit)
    return comparisons


@router.get("/comparisons/{source_id}/{dest_id}", response_model=ProductComparisonResponse)
async def get_product_comparison(
    source_id: str,
    dest_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get a specific product comparison."""
    engine = SemanticSimilarityEngine(db)
    comparison = engine.get_comparison(source_id, dest_id)
    if not comparison:
        raise HTTPException(status_code=404, detail="Comparison not found")
    return comparison


# ── Strategy Adaptation Endpoints ───────────────────────────────────────────


@router.post("/adapt", response_model=StrategyAdaptationResponse)
async def adapt_strategy(
    request: AdaptStrategyRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Adapt a strategy from source to destination product."""
    # Get projects
    src_project = db.execute(
        select(Project).where(Project.id == request.source_project_id)
    ).scalar_one_or_none()
    dst_project = db.execute(
        select(Project).where(Project.id == request.dest_project_id)
    ).scalar_one_or_none()

    if not src_project or not dst_project:
        raise HTTPException(status_code=404, detail="One or both projects not found")

    service = StrategyAdaptationService(db)
    try:
        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            request.original_strategy_id,
            request.original_knowledge_id,
        )
        return adaptation
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/adaptations/{project_id}", response_model=list[StrategyAdaptationResponse])
async def get_adaptations(
    project_id: str,
    status: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get strategy adaptations for a project."""
    service = StrategyAdaptationService(db)
    adaptations = service.list_adaptations(project_id, status, limit)
    return adaptations


@router.get("/adaptations/{project_id}/{adaptation_id}", response_model=StrategyAdaptationResponse)
async def get_adaptation(
    project_id: str,
    adaptation_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get a specific adaptation."""
    service = StrategyAdaptationService(db)
    adaptation = service.get_adaptation(adaptation_id, project_id)
    if not adaptation:
        raise HTTPException(status_code=404, detail="Adaptation not found")
    return adaptation


@router.post("/adaptations/{project_id}/{adaptation_id}/approve", response_model=StrategyAdaptationResponse)
async def approve_adaptation(
    project_id: str,
    adaptation_id: str,
    approved_by: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Approve an adaptation."""
    service = StrategyAdaptationService(db)
    try:
        adaptation = service.approve_adaptation(adaptation_id, project_id, approved_by)
        return adaptation
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/adaptations/{project_id}/{adaptation_id}/experiment")
async def create_experiment_for_adaptation(
    project_id: str,
    adaptation_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create an experiment for an approved adaptation."""
    service = StrategyAdaptationService(db)
    try:
        experiment = service.create_experiment_for_adaptation(adaptation_id, project_id)
        return {
            "experiment_id": experiment.id,
            "adaptation_id": adaptation_id,
            "status": "created",
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Transfer Outcome Endpoints ──────────────────────────────────────────────


@router.post("/outcomes/{project_id}/{adaptation_id}", response_model=TransferOutcomeResponse)
async def record_transfer_outcome(
    project_id: str,
    adaptation_id: str,
    request: RecordOutcomeRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Record the outcome of a transfer experiment."""
    service = TransferLearningService(db)
    try:
        outcome = service.record_transfer_outcome(
            adaptation_id,
            project_id,
            request.actual_suitability,
            request.actual_outcome,
        )
        return outcome
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/outcomes/{project_id}", response_model=list[TransferOutcomeResponse])
async def get_transfer_outcomes(
    project_id: str,
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get transfer outcomes for a project."""
    service = TransferLearningService(db)
    outcomes = service.get_transfer_outcomes(project_id, limit)
    return outcomes


# ── Transfer Learning Endpoints ─────────────────────────────────────────────


@router.get("/learnings/{project_id}", response_model=list[TransferLearningResponse])
async def get_transfer_learnings(
    project_id: str,
    learning_type: Optional[str] = Query(None),
    validation_status: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get transfer learnings for a project."""
    service = TransferLearningService(db)
    learnings = service.get_transfer_learnings(
        project_id, learning_type, validation_status, limit
    )
    return learnings


@router.get("/stats/{project_id}")
async def get_transfer_statistics(
    project_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get transfer statistics for a project."""
    service = TransferLearningService(db)
    stats = service.get_transfer_statistics(project_id)
    return stats


@router.post("/improve/{project_id}")
async def improve_transfer_recommendations(
    project_id: str,
    source_project_id: str = Query(...),
    dest_project_id: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Improve transfer recommendations based on learnings."""
    service = TransferLearningService(db)
    result = service.improve_transfer_recommendations(
        project_id, source_project_id, dest_project_id
    )
    return result
