"""Stage 21: Autonomous AI Sales Agent database models.

Extends Stage 8/9/10 with intelligent lead scoring, personalization,
message experimentation, follow-up automation, conversation intelligence,
and pipeline automation.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric,
    String, Text, UniqueConstraint, func, JSON,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.models import Base


class LeadScore(Base):
    """Predictive lead scoring with explainable breakdown."""

    __tablename__ = "lead_scores"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True, index=True)
    # Score components (0-100 each)
    industry_fit_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    geographic_fit_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    org_characteristics_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    customer_requirements_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    engagement_history_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    interaction_recency_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    response_behavior_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    evidence_quality_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    historical_conversion_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    # Overall score and prediction
    overall_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False)
    conversion_probability: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 4), nullable=True)
    confidence: Mapped[str] = mapped_column(
        String(20), default="medium", server_default="medium",
        nullable=False)
    score_type: Mapped[str] = mapped_column(
        String(30), default="deterministic",
        server_default="deterministic", nullable=False)
    # Explanation and recommendations
    score_breakdown: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    missing_information: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    recommended_action: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    # Metadata
    scored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "confidence IN ('high','medium','low')",
            name="ck_lead_score_confidence"),
        CheckConstraint(
            "score_type IN ('deterministic','statistical','hybrid')",
            name="ck_lead_score_type"),
        Index("ix_lead_scores_project_prospect", "project_id", "prospect_id"),
        Index("ix_lead_scores_project_score", "project_id", "overall_score"),
    )


class SalesMessage(Base):
    """Personalized sales message with verification and experimentation."""

    __tablename__ = "sales_messages"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True, index=True)
    campaign_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("campaigns.id", ondelete="SET NULL"),
        nullable=True, index=True)
    experiment_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("experiments.id", ondelete="SET NULL"),
        nullable=True, index=True)
    # Message content
    message_type: Mapped[str] = mapped_column(
        String(30), nullable=False)
    subject: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    personalization_factors: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    # Verification
    verification_status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    verification_issues: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    accuracy_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    relevance_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    # Experimentation
    variant_id: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True)
    experiment_group: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True)
    # Status and tracking
    status: Mapped[str] = mapped_column(
        String(30), default="draft", server_default="draft",
        nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    opened_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    clicked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    replied_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    converted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    # Metadata
    created_by: Mapped[str] = mapped_column(
        String(100), default="system", server_default="system",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "message_type IN ('initial_outreach','followup','response',"
            "'meeting_request','proposal','reengagement','custom')",
            name="ck_sales_message_type"),
        CheckConstraint(
            "verification_status IN ('pending','verified','failed',"
            "'needs_review')",
            name="ck_sales_message_verification"),
        CheckConstraint(
            "status IN ('draft','pending_review','approved','sent',"
            "'delivered','opened','clicked','replied','converted',"
            "'bounced','failed','cancelled')",
            name="ck_sales_message_status"),
        Index("ix_sales_messages_project_prospect", "project_id", "prospect_id"),
        Index("ix_sales_messages_project_experiment", "project_id", "experiment_id"),
    )


class MessageExperiment(Base):
    """Controlled message experimentation with statistical analysis."""

    __tablename__ = "message_experiments"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Experiment configuration
    message_type: Mapped[str] = mapped_column(String(30), nullable=False)
    variants_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False)
    audience_filter: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    # Status and results
    status: Mapped[str] = mapped_column(
        String(30), default="draft", server_default="draft",
        nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    # Results
    total_sent: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    total_replies: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    total_conversions: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    variant_results: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    statistical_significance: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 4), nullable=True)
    winning_variant: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True)
    # Metadata
    created_by: Mapped[str] = mapped_column(
        String(100), default="system", server_default="system",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','active','paused','completed','cancelled')",
            name="ck_message_experiment_status"),
        Index("ix_message_experiments_project_status", "project_id", "status"),
    )


class FollowUpSchedule(Base):
    """Autonomous follow-up scheduling with state management."""

    __tablename__ = "followup_schedules"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True, index=True)
    # Scheduling
    followup_type: Mapped[str] = mapped_column(
        String(30), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    timezone: Mapped[str] = mapped_column(
        String(50), default="UTC", server_default="UTC", nullable=False)
    # State tracking
    status: Mapped[str] = mapped_column(
        String(30), default="scheduled", server_default="scheduled",
        nullable=False)
    attempt_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    max_attempts: Mapped[int] = mapped_column(
        Integer, default=3, server_default="3", nullable=False)
    # Stop conditions
    stop_conditions_met: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    stop_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Recovery
    last_attempt_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    # Metadata
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "followup_type IN ('initial','nurture','reengagement',"
            "'meeting_request','proposal','custom')",
            name="ck_followup_type"),
        CheckConstraint(
            "status IN ('scheduled','pending','sent','delivered',"
            "'replied','converted','stopped','failed','cancelled')",
            name="ck_followup_status"),
        Index("ix_followup_schedules_project_status", "project_id", "status"),
        Index("ix_followup_schedules_project_prospect", "project_id", "prospect_id"),
        Index("ix_followup_schedules_scheduled", "scheduled_at"),
    )


class ConversationIntelligence(Base):
    """Sales conversation intelligence with response classification."""

    __tablename__ = "conversation_intelligence"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True, index=True)
    message_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("sales_messages.id", ondelete="SET NULL"),
        nullable=True, index=True)
    # Classification
    response_type: Mapped[str] = mapped_column(
        String(30), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False)
    classification_reasoning: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    # Content
    original_message: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_intent: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    sentiment_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True)
    # Routing
    requires_human_review: Mapped[bool] = mapped_column(
        default=False, server_default="false", nullable=False)
    review_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    routed_to: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True)
    # Actions taken
    actions_taken: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    lifecycle_update: Mapped[Optional[str]] = mapped_column(
        String(30), nullable=True)
    followup_created: Mapped[bool] = mapped_column(
        default=False, server_default="false", nullable=False)
    # Metadata
    classified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "response_type IN ('positive_interest','negative_response',"
            "'objection','information_request','meeting_request',"
            "'pricing_inquiry','unsubscribe','complaint','uncertain')",
            name="ck_conversation_response_type"),
        Index("ix_conversation_intelligence_project_prospect",
              "project_id", "prospect_id"),
        Index("ix_conversation_intelligence_project_type",
              "project_id", "response_type"),
    )


class PipelineStage(Base):
    """Evidence-based pipeline stage management."""

    __tablename__ = "pipeline_stages"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Stage information
    current_stage: Mapped[str] = mapped_column(String(30), nullable=False)
    previous_stage: Mapped[Optional[str]] = mapped_column(
        String(30), nullable=True)
    stage_entered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    # Evidence and confidence
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    confidence: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False)
    # Recommendations
    next_best_action: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stalled_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Metrics
    time_in_stage_hours: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(8, 2), nullable=True)
    conversion_probability: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 4), nullable=True)
    churn_risk: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 4), nullable=True)
    # Metadata
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "current_stage IN ('qualification','contacted','engaged',"
            "'opportunity','negotiation','converted','lost','reopened')",
            name="ck_pipeline_stage"),
        Index("ix_pipeline_stages_project_stage", "project_id", "current_stage"),
        Index("ix_pipeline_stages_project_prospect", "project_id", "prospect_id"),
    )


class SalesOutcome(Base):
    """Sales outcome tracking for learning system integration."""

    __tablename__ = "sales_outcomes"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True, index=True)
    campaign_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("campaigns.id", ondelete="SET NULL"),
        nullable=True, index=True)
    message_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("sales_messages.id", ondelete="SET NULL"),
        nullable=True, index=True)
    # Outcome details
    outcome_type: Mapped[str] = mapped_column(String(30), nullable=False)
    outcome_value: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(12, 2), nullable=True)
    outcome_details: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    # Attribution
    attributed_to: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True)
    attribution_confidence: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 4), nullable=True)
    # Learning integration
    learning_record_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("learning_records.id", ondelete="SET NULL"),
        nullable=True, index=True)
    # Metadata
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "outcome_type IN ('conversion','lost','reopened','meeting_booked',"
            "'proposal_sent','negotiation_started','churn_risk')",
            name="ck_sales_outcome_type"),
        Index("ix_sales_outcomes_project_outcome", "project_id", "outcome_type"),
        Index("ix_sales_outcomes_project_prospect", "project_id", "prospect_id"),
    )
