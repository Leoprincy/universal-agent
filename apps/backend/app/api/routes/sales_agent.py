"""API routes for Stage 21: Autonomous AI Sales Agent."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session, get_current_identity, get_project_service
from app.database.models import (
    LeadScore,
    SalesMessage,
    MessageExperiment,
    FollowUpSchedule,
    ConversationIntelligence,
    PipelineStage,
    SalesOutcome,
)
from app.services.lead_scoring import LeadScoringService
from app.services.sales_personalization import SalesPersonalizationService
from app.services.message_experimentation import MessageExperimentService
from app.services.followup_management import FollowUpManagementService
from app.services.conversation_intelligence import ConversationIntelligenceService
from app.services.pipeline_automation import PipelineAutomationService
from app.services.sales_outcome import SalesOutcomeService
from app.services.project import ProjectService
from app.core.errors import NotFoundError, UnprocessableEntityError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sales-agent", tags=["sales-agent"])


# ── Request/Response Models ────────────────────────────────────────────────

class LeadScoreRequest(BaseModel):
    prospect_id: str
    contact_id: Optional[str] = None
    force_rescore: bool = False


class LeadScoreResponse(BaseModel):
    id: str
    project_id: str
    prospect_id: str
    contact_id: Optional[str]
    industry_fit_score: Optional[float]
    geographic_fit_score: Optional[float]
    org_characteristics_score: Optional[float]
    customer_requirements_score: Optional[float]
    engagement_history_score: Optional[float]
    interaction_recency_score: Optional[float]
    response_behavior_score: Optional[float]
    evidence_quality_score: Optional[float]
    historical_conversion_score: Optional[float]
    overall_score: float
    conversion_probability: Optional[float]
    confidence: str
    score_type: str
    score_breakdown: Optional[dict]
    missing_information: Optional[list]
    recommended_action: Optional[str]
    scored_at: datetime

    class Config:
        from_attributes = True


class PersonalizeMessageRequest(BaseModel):
    prospect_id: str
    message_type: str
    contact_id: Optional[str] = None
    campaign_id: Optional[str] = None
    experiment_id: Optional[str] = None
    variant_id: Optional[str] = None
    experiment_group: Optional[str] = None
    context: Optional[dict] = None
    use_llm: bool = True


class SalesMessageResponse(BaseModel):
    id: str
    project_id: str
    prospect_id: str
    contact_id: Optional[str]
    campaign_id: Optional[str]
    experiment_id: Optional[str]
    message_type: str
    subject: Optional[str]
    body: str
    personalization_factors: Optional[dict]
    verification_status: str
    verification_issues: Optional[list]
    accuracy_score: Optional[float]
    relevance_score: Optional[float]
    variant_id: Optional[str]
    experiment_group: Optional[str]
    status: str
    sent_at: Optional[datetime]
    delivered_at: Optional[datetime]
    opened_at: Optional[datetime]
    clicked_at: Optional[datetime]
    replied_at: Optional[datetime]
    converted_at: Optional[datetime]
    created_by: str
    created_at: datetime

    @field_validator("personalization_factors", mode="before")
    @classmethod
    def _coerce_factors(cls, v):
        # Legacy rows stored a bare list of factor names; normalize to dict.
        if isinstance(v, list):
            return {"factors": v}
        return v

    class Config:
        from_attributes = True


class CreateExperimentRequest(BaseModel):
    name: str
    description: Optional[str] = None
    message_type: str
    variants: list[dict]
    audience_filter: Optional[dict] = None


class ExperimentResponse(BaseModel):
    id: str
    project_id: str
    name: str
    description: Optional[str]
    message_type: str
    variants_json: list
    audience_filter: Optional[dict]
    status: str
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    total_sent: int
    total_replies: int
    total_conversions: int
    variant_results: Optional[dict]
    statistical_significance: Optional[float]
    winning_variant: Optional[str]
    created_by: str
    created_at: datetime

    class Config:
        from_attributes = True


class ScheduleFollowupRequest(BaseModel):
    prospect_id: str
    followup_type: str
    scheduled_at: datetime
    contact_id: Optional[str] = None
    timezone: str = "UTC"
    max_attempts: int = 3


class FollowUpResponse(BaseModel):
    id: str
    project_id: str
    prospect_id: str
    contact_id: Optional[str]
    followup_type: str
    scheduled_at: datetime
    timezone: str
    status: str
    attempt_count: int
    max_attempts: int
    stop_conditions_met: Optional[list]
    stop_reason: Optional[str]
    last_attempt_at: Optional[datetime]
    next_retry_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class ClassifyResponseRequest(BaseModel):
    prospect_id: str
    original_message: str
    contact_id: Optional[str] = None
    message_id: Optional[str] = None


class ConversationResponse(BaseModel):
    id: str
    project_id: str
    prospect_id: str
    contact_id: Optional[str]
    message_id: Optional[str]
    response_type: str
    confidence: float
    classification_reasoning: Optional[str]
    original_message: str
    extracted_intent: Optional[str]
    sentiment_score: Optional[float]
    requires_human_review: bool
    review_reason: Optional[str]
    routed_to: Optional[str]
    actions_taken: Optional[list]
    lifecycle_update: Optional[str]
    followup_created: bool
    classified_at: datetime

    class Config:
        from_attributes = True


class UpdatePipelineStageRequest(BaseModel):
    new_stage: str
    evidence: Optional[dict] = None


class PipelineStageResponse(BaseModel):
    id: str
    project_id: str
    prospect_id: str
    current_stage: str
    previous_stage: Optional[str]
    stage_entered_at: datetime
    evidence_json: Optional[dict]
    confidence: float
    next_best_action: Optional[str]
    stalled_reason: Optional[str]
    time_in_stage_hours: Optional[float]
    conversion_probability: Optional[float]
    churn_risk: Optional[float]
    created_at: datetime

    class Config:
        from_attributes = True


class RecordOutcomeRequest(BaseModel):
    prospect_id: str
    outcome_type: str
    outcome_value: Optional[float] = None
    outcome_details: Optional[dict] = None
    contact_id: Optional[str] = None
    campaign_id: Optional[str] = None
    message_id: Optional[str] = None
    attributed_to: Optional[str] = None
    attribution_confidence: Optional[float] = None


class OutcomeResponse(BaseModel):
    id: str
    project_id: str
    prospect_id: str
    contact_id: Optional[str]
    campaign_id: Optional[str]
    message_id: Optional[str]
    outcome_type: str
    outcome_value: Optional[float]
    outcome_details: Optional[dict]
    attributed_to: Optional[str]
    attribution_confidence: Optional[float]
    learning_record_id: Optional[str]
    occurred_at: datetime
    created_at: datetime

    class Config:
        from_attributes = True


# ── Helper Functions ───────────────────────────────────────────────────────

def _get_project(project_id_or_slug: str, identity, project_service: ProjectService):
    """Get project by ID or slug with auth check."""
    try:
        return project_service.get_project(project_id_or_slug, owner=identity.owner)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# ── Lead Scoring Endpoints ─────────────────────────────────────────────────

@router.post("/projects/{project_id}/leads/score", response_model=LeadScoreResponse)
async def score_lead(
    project_id: str,
    request: LeadScoreRequest,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Score a lead using predictive lead scoring."""
    project = _get_project(project_id, identity, project_service)
    service = LeadScoringService(session)

    try:
        score = service.score_lead(
            project.id,
            request.prospect_id,
            request.contact_id,
            request.force_rescore,
        )
        return LeadScoreResponse.model_validate(score)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/projects/{project_id}/leads/{prospect_id}/score", response_model=LeadScoreResponse)
async def get_lead_score(
    project_id: str,
    prospect_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get the most recent lead score for a prospect."""
    project = _get_project(project_id, identity, project_service)
    service = LeadScoringService(session)

    score = service.get_lead_score(project.id, prospect_id)
    if not score:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead score not found")

    return LeadScoreResponse.model_validate(score)


@router.get("/projects/{project_id}/leads/scores", response_model=dict)
async def list_lead_scores(
    project_id: str,
    min_score: Optional[float] = Query(None),
    max_score: Optional[float] = Query(None),
    confidence: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """List lead scores with filters."""
    project = _get_project(project_id, identity, project_service)
    service = LeadScoringService(session)

    scores, total = service.list_lead_scores(
        project.id, min_score, max_score, confidence, limit, offset
    )

    return {
        "items": [LeadScoreResponse.model_validate(s) for s in scores],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/projects/{project_id}/leads/batch-score", response_model=dict)
async def batch_score_leads(
    project_id: str,
    prospect_ids: Optional[list[str]] = None,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Score multiple leads in batch."""
    project = _get_project(project_id, identity, project_service)
    service = LeadScoringService(session)

    result = service.batch_score_leads(project.id, prospect_ids)
    return result


# ── Sales Personalization Endpoints ────────────────────────────────────────

@router.post("/projects/{project_id}/messages/personalize", response_model=SalesMessageResponse)
async def personalize_message(
    project_id: str,
    request: PersonalizeMessageRequest,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Generate a personalized sales message."""
    project = _get_project(project_id, identity, project_service)
    service = SalesPersonalizationService(session)

    try:
        message = await service.generate_personalized_message(
            project.id,
            request.prospect_id,
            request.message_type,
            request.contact_id,
            request.campaign_id,
            request.experiment_id,
            request.variant_id,
            request.experiment_group,
            request.context,
            request.use_llm,
        )
        return SalesMessageResponse.model_validate(message)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/projects/{project_id}/messages/{message_id}", response_model=SalesMessageResponse)
async def get_message(
    project_id: str,
    message_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get a sales message by ID."""
    project = _get_project(project_id, identity, project_service)
    service = SalesPersonalizationService(session)

    try:
        message = service.get_message(project.id, message_id)
        return SalesMessageResponse.model_validate(message)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post("/projects/{project_id}/messages/{message_id}/approve", response_model=SalesMessageResponse)
async def approve_message(
    project_id: str,
    message_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Approve a sales message for sending."""
    project = _get_project(project_id, identity, project_service)
    service = SalesPersonalizationService(session)

    try:
        message = service.approve_message(project.id, message_id)
        return SalesMessageResponse.model_validate(message)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/projects/{project_id}/messages", response_model=dict)
async def list_messages(
    project_id: str,
    prospect_id: Optional[str] = Query(None),
    message_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    verification_status: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """List sales messages with filters."""
    project = _get_project(project_id, identity, project_service)
    service = SalesPersonalizationService(session)

    messages, total = service.list_messages(
        project.id, prospect_id, message_type, status, verification_status, limit, offset
    )

    return {
        "items": [SalesMessageResponse.model_validate(m) for m in messages],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


# ── Message Experimentation Endpoints ──────────────────────────────────────

@router.post("/projects/{project_id}/experiments", response_model=ExperimentResponse)
async def create_experiment(
    project_id: str,
    request: CreateExperimentRequest,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Create a message experiment."""
    project = _get_project(project_id, identity, project_service)
    service = MessageExperimentService(session)

    try:
        experiment = service.create_experiment(
            project.id,
            request.name,
            request.message_type,
            request.variants,
            request.description,
            request.audience_filter,
            identity.owner,
        )
        return ExperimentResponse.model_validate(experiment)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/projects/{project_id}/experiments", response_model=dict)
async def list_experiments(
    project_id: str,
    status: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """List message experiments."""
    project = _get_project(project_id, identity, project_service)
    service = MessageExperimentService(session)

    experiments, total = service.list_experiments(project.id, status, limit, offset)

    return {
        "items": [ExperimentResponse.model_validate(e) for e in experiments],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/projects/{project_id}/experiments/{experiment_id}", response_model=ExperimentResponse)
async def get_experiment(
    project_id: str,
    experiment_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get an experiment by ID."""
    project = _get_project(project_id, identity, project_service)
    service = MessageExperimentService(session)

    try:
        experiment = service.get_experiment(project.id, experiment_id)
        return ExperimentResponse.model_validate(experiment)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post("/projects/{project_id}/experiments/{experiment_id}/start", response_model=ExperimentResponse)
async def start_experiment(
    project_id: str,
    experiment_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Start a message experiment."""
    project = _get_project(project_id, identity, project_service)
    service = MessageExperimentService(session)

    try:
        experiment = service.start_experiment(project.id, experiment_id)
        return ExperimentResponse.model_validate(experiment)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/projects/{project_id}/experiments/{experiment_id}/complete", response_model=ExperimentResponse)
async def complete_experiment(
    project_id: str,
    experiment_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Complete a message experiment."""
    project = _get_project(project_id, identity, project_service)
    service = MessageExperimentService(session)

    try:
        experiment = service.complete_experiment(project.id, experiment_id)
        return ExperimentResponse.model_validate(experiment)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/projects/{project_id}/experiments/{experiment_id}/results", response_model=dict)
async def get_experiment_results(
    project_id: str,
    experiment_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get detailed experiment results."""
    project = _get_project(project_id, identity, project_service)
    service = MessageExperimentService(session)

    try:
        results = service.get_experiment_results(project.id, experiment_id)
        return results
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# ── Follow-up Management Endpoints ─────────────────────────────────────────

@router.post("/projects/{project_id}/followups/schedule", response_model=FollowUpResponse)
async def schedule_followup(
    project_id: str,
    request: ScheduleFollowupRequest,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Schedule a follow-up for a prospect."""
    project = _get_project(project_id, identity, project_service)
    service = FollowUpManagementService(session)

    try:
        followup = service.schedule_followup(
            project.id,
            request.prospect_id,
            request.followup_type,
            request.scheduled_at,
            request.contact_id,
            request.timezone,
            request.max_attempts,
        )
        return FollowUpResponse.model_validate(followup)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/projects/{project_id}/followups/process", response_model=dict)
async def process_due_followups(
    project_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Process all due follow-ups for a project."""
    project = _get_project(project_id, identity, project_service)
    service = FollowUpManagementService(session)

    result = service.process_due_followups(project.id)
    return result


@router.get("/projects/{project_id}/followups", response_model=dict)
async def list_followups(
    project_id: str,
    prospect_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    followup_type: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """List follow-ups with filters."""
    project = _get_project(project_id, identity, project_service)
    service = FollowUpManagementService(session)

    followups, total = service.list_followups(
        project.id, prospect_id, status, followup_type, limit, offset
    )

    return {
        "items": [FollowUpResponse.model_validate(f) for f in followups],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/projects/{project_id}/followups/stats", response_model=dict)
async def get_followup_stats(
    project_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get follow-up statistics."""
    project = _get_project(project_id, identity, project_service)
    service = FollowUpManagementService(session)

    stats = service.get_followup_stats(project.id)
    return stats


# ── Conversation Intelligence Endpoints ────────────────────────────────────

@router.post("/projects/{project_id}/conversations/classify", response_model=ConversationResponse)
async def classify_response(
    project_id: str,
    request: ClassifyResponseRequest,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Classify an incoming sales response."""
    project = _get_project(project_id, identity, project_service)
    service = ConversationIntelligenceService(session)

    try:
        conversation = service.classify_response(
            project.id,
            request.prospect_id,
            request.original_message,
            request.contact_id,
            request.message_id,
        )
        return ConversationResponse.model_validate(conversation)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/projects/{project_id}/conversations", response_model=dict)
async def list_conversations(
    project_id: str,
    prospect_id: Optional[str] = Query(None),
    response_type: Optional[str] = Query(None),
    requires_review: Optional[bool] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """List conversation intelligence records."""
    project = _get_project(project_id, identity, project_service)
    service = ConversationIntelligenceService(session)

    conversations, total = service.list_conversations(
        project.id, prospect_id, response_type, requires_review, limit, offset
    )

    return {
        "items": [ConversationResponse.model_validate(c) for c in conversations],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/projects/{project_id}/conversations/stats", response_model=dict)
async def get_conversation_stats(
    project_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get conversation intelligence statistics."""
    project = _get_project(project_id, identity, project_service)
    service = ConversationIntelligenceService(session)

    stats = service.get_conversation_stats(project.id)
    return stats


# ── Pipeline Automation Endpoints ──────────────────────────────────────────

@router.post("/projects/{project_id}/pipeline/{prospect_id}/stage", response_model=PipelineStageResponse)
async def update_pipeline_stage(
    project_id: str,
    prospect_id: str,
    request: UpdatePipelineStageRequest,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Update a prospect's pipeline stage."""
    project = _get_project(project_id, identity, project_service)
    service = PipelineAutomationService(session)

    try:
        stage = service.update_pipeline_stage(
            project.id, prospect_id, request.new_stage, request.evidence
        )
        return PipelineStageResponse.model_validate(stage)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/projects/{project_id}/pipeline/{prospect_id}", response_model=PipelineStageResponse)
async def get_pipeline_stage(
    project_id: str,
    prospect_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get a prospect's pipeline stage."""
    project = _get_project(project_id, identity, project_service)
    service = PipelineAutomationService(session)

    stage = service.get_pipeline_stage(project.id, prospect_id)
    if not stage:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline stage not found")

    return PipelineStageResponse.model_validate(stage)


@router.get("/projects/{project_id}/pipeline", response_model=dict)
async def list_pipeline_stages(
    project_id: str,
    stage: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """List pipeline stages."""
    project = _get_project(project_id, identity, project_service)
    service = PipelineAutomationService(session)

    stages, total = service.list_pipeline_stages(project.id, stage, limit, offset)

    return {
        "items": [PipelineStageResponse.model_validate(s) for s in stages],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/projects/{project_id}/pipeline/summary", response_model=dict)
async def get_pipeline_summary(
    project_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get pipeline summary statistics."""
    project = _get_project(project_id, identity, project_service)
    service = PipelineAutomationService(session)

    summary = service.get_pipeline_summary(project.id)
    return summary


@router.get("/projects/{project_id}/pipeline/stalled", response_model=dict)
async def get_stalled_leads(
    project_id: str,
    days_threshold: int = Query(14, ge=1),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get stalled leads."""
    project = _get_project(project_id, identity, project_service)
    service = PipelineAutomationService(session)

    stalled = service.get_stalled_leads(project.id, days_threshold)
    return {
        "items": [PipelineStageResponse.model_validate(s) for s in stalled],
        "total": len(stalled),
    }


@router.get("/projects/{project_id}/pipeline/high-priority", response_model=dict)
async def get_high_priority_leads(
    project_id: str,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get high-priority leads."""
    project = _get_project(project_id, identity, project_service)
    service = PipelineAutomationService(session)

    leads = service.get_high_priority_leads(project.id)
    return {
        "items": [PipelineStageResponse.model_validate(s) for s in leads],
        "total": len(leads),
    }


# ── Sales Outcome Endpoints ────────────────────────────────────────────────

@router.post("/projects/{project_id}/outcomes", response_model=OutcomeResponse)
async def record_outcome(
    project_id: str,
    request: RecordOutcomeRequest,
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Record a sales outcome."""
    project = _get_project(project_id, identity, project_service)
    service = SalesOutcomeService(session)

    try:
        outcome = service.record_outcome(
            project.id,
            request.prospect_id,
            request.outcome_type,
            request.outcome_value,
            request.outcome_details,
            request.contact_id,
            request.campaign_id,
            request.message_id,
            request.attributed_to,
            request.attribution_confidence,
        )
        return OutcomeResponse.model_validate(outcome)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/projects/{project_id}/outcomes", response_model=dict)
async def list_outcomes(
    project_id: str,
    prospect_id: Optional[str] = Query(None),
    outcome_type: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """List sales outcomes."""
    project = _get_project(project_id, identity, project_service)
    service = SalesOutcomeService(session)

    outcomes, total = service.list_outcomes(
        project.id, prospect_id, outcome_type, campaign_id, limit, offset
    )

    return {
        "items": [OutcomeResponse.model_validate(o) for o in outcomes],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/projects/{project_id}/outcomes/stats", response_model=dict)
async def get_outcome_stats(
    project_id: str,
    days: Optional[int] = Query(None),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get sales outcome statistics."""
    project = _get_project(project_id, identity, project_service)
    service = SalesOutcomeService(session)

    stats = service.get_outcome_stats(project.id, days)
    return stats


@router.get("/projects/{project_id}/outcomes/insights", response_model=dict)
async def get_learning_insights(
    project_id: str,
    limit: int = Query(10, ge=1, le=50),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Get learning insights from sales outcomes."""
    project = _get_project(project_id, identity, project_service)
    service = SalesOutcomeService(session)

    insights = service.get_learning_insights(project.id, limit)
    return {"insights": insights}


@router.get("/projects/{project_id}/outcomes/patterns", response_model=dict)
async def analyze_outcome_patterns(
    project_id: str,
    days: int = Query(90, ge=1, le=365),
    identity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    """Analyze patterns in sales outcomes."""
    project = _get_project(project_id, identity, project_service)
    service = SalesOutcomeService(session)

    patterns = service.analyze_outcome_patterns(project.id, days)
    return patterns
