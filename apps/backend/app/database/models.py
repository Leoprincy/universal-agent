import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(140), unique=True, index=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(50), nullable=False, default="other")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    owner: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="default",
        server_default="default",
        index=True,
    )
    target_audience: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column("metadata", JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class ResearchRecord(Base):
    __tablename__ = "research_records"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    source_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    author: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    source_quote: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    observation_summary: Mapped[str] = mapped_column(Text, nullable=False)
    interpretation_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_data: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    observed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_research_records_id_project"),
        CheckConstraint(
            "source_type IN ('user_interview', 'app_review', 'competitor_analysis', 'analytics', 'market_report', 'manual_observation')",
            name="ck_research_records_source_type",
        ),
        Index("ix_research_records_project_source_type", "project_id", "source_type"),
        Index("ix_research_records_project_collected_at", "project_id", "collected_at"),
    )


class GrowthOpportunity(Base):
    __tablename__ = "growth_opportunities"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), nullable=False)
    problem_statement: Mapped[str] = mapped_column(Text, nullable=False)
    hypothesis: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_mechanism: Mapped[str] = mapped_column(Text, nullable=False)
    target_audience: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="draft", server_default="draft"
    )
    estimated_impact: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium"
    )
    estimated_effort: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium"
    )
    confidence_score: Mapped[Optional[float]] = mapped_column(Numeric(3, 2), nullable=True)
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="p2_medium", server_default="p2_medium"
    )
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_growth_opportunities_id_project"),
        UniqueConstraint("project_id", "slug", name="uq_growth_opportunities_project_slug"),
        CheckConstraint(
            "category IN ('acquisition', 'activation', 'retention', 'referral', 'revenue', 'experimentation')",
            name="ck_growth_opportunities_category",
        ),
        CheckConstraint(
            "status IN ('draft', 'in_review', 'approved', 'rejected', 'archived')",
            name="ck_growth_opportunities_status",
        ),
        CheckConstraint(
            "estimated_impact IN ('low', 'medium', 'high', 'critical')",
            name="ck_growth_opportunities_estimated_impact",
        ),
        CheckConstraint(
            "estimated_effort IN ('low', 'medium', 'high')",
            name="ck_growth_opportunities_estimated_effort",
        ),
        CheckConstraint(
            "priority IN ('p0_urgent', 'p1_high', 'p2_medium', 'p3_low')",
            name="ck_growth_opportunities_priority",
        ),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0.00 AND confidence_score <= 1.00)",
            name="ck_growth_opportunities_confidence",
        ),
        Index("ix_growth_opportunities_project_status", "project_id", "status"),
        Index("ix_growth_opportunities_project_category", "project_id", "category"),
        Index("ix_growth_opportunities_project_priority", "project_id", "priority"),
    )


class OpportunityStatusHistory(Base):
    __tablename__ = "opportunity_status_history"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    opportunity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    system_metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "system_metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["opportunity_id", "project_id"],
            ["growth_opportunities.id", "growth_opportunities.project_id"],
            name="fk_history_opportunity_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "new_status IN ('draft', 'in_review', 'approved', 'rejected', 'archived')",
            name="ck_history_new_status",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('draft', 'in_review', 'approved', 'rejected', 'archived')",
            name="ck_history_previous_status",
        ),
        Index("ix_opportunity_status_history_opp_created", "opportunity_id", "created_at"),
        Index("ix_opportunity_status_history_project", "project_id", "created_at"),
    )


class OpportunityResearchAssociation(Base):
    __tablename__ = "opportunity_research_associations"

    opportunity_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    research_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["opportunity_id", "project_id"],
            ["growth_opportunities.id", "growth_opportunities.project_id"],
            name="fk_assoc_opportunity_project",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["research_id", "project_id"],
            ["research_records.id", "research_records.project_id"],
            name="fk_assoc_research_project",
            ondelete="CASCADE",
        ),
        Index("ix_assoc_research_id", "research_id"),
        Index("ix_assoc_project_id", "project_id"),
    )


class GrowthStrategy(Base):
    __tablename__ = "growth_strategies"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    strategic_vision: Mapped[str] = mapped_column(Text, nullable=False)
    target_audience: Mapped[str] = mapped_column(Text, nullable=False)
    strategic_constraints: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    budget_envelope: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="USD", server_default="USD"
    )
    time_horizon: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="draft", server_default="draft"
    )
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_growth_strategies_id_project"),
        UniqueConstraint("project_id", "slug", name="uq_growth_strategies_project_slug"),
        CheckConstraint(
            "status IN ('draft', 'in_review', 'approved', 'active', 'completed', 'archived')",
            name="ck_growth_strategies_status",
        ),
        CheckConstraint(
            "budget_envelope IS NULL OR budget_envelope >= 0.00",
            name="ck_growth_strategies_budget",
        ),
        CheckConstraint(
            "length(currency) = 3",
            name="ck_growth_strategies_currency",
        ),
        Index("ix_growth_strategies_project_status", "project_id", "status"),
        Index("ix_growth_strategies_project_time_horizon", "project_id", "time_horizon"),
    )


class StrategyGoal(Base):
    __tablename__ = "strategy_goals"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metric_name: Mapped[str] = mapped_column(String(100), nullable=False)
    metric_unit: Mapped[str] = mapped_column(String(50), nullable=False)
    baseline_value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    current_value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    target_value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    deadline: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", server_default="pending"
    )
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["strategy_id", "project_id"],
            ["growth_strategies.id", "growth_strategies.project_id"],
            name="fk_strategy_goals_strategy_project",
            ondelete="CASCADE",
        ),
        UniqueConstraint("id", "project_id", name="uq_strategy_goals_id_project"),
        CheckConstraint(
            "status IN ('pending', 'on_track', 'at_risk', 'behind', 'achieved', 'abandoned')",
            name="ck_strategy_goals_status",
        ),
        Index("ix_strategy_goals_strategy_status", "strategy_id", "status"),
        Index("ix_strategy_goals_project_status", "project_id", "status"),
    )


class StrategyOpportunityAssociation(Base):
    __tablename__ = "strategy_opportunity_associations"

    strategy_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    opportunity_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    strategic_rationale: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["strategy_id", "project_id"],
            ["growth_strategies.id", "growth_strategies.project_id"],
            name="fk_assoc_strat_strategy_project",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["opportunity_id", "project_id"],
            ["growth_opportunities.id", "growth_opportunities.project_id"],
            name="fk_assoc_strat_opportunity_project",
            ondelete="CASCADE",
        ),
        Index("ix_assoc_strat_opportunity_id", "opportunity_id"),
        Index("ix_assoc_strat_project_id", "project_id"),
    )


class StrategyStatusHistory(Base):
    __tablename__ = "strategy_status_history"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    strategy_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    system_metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "system_metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["strategy_id", "project_id"],
            ["growth_strategies.id", "growth_strategies.project_id"],
            name="fk_strat_history_strategy_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "new_status IN ('draft', 'in_review', 'approved', 'active', 'completed', 'archived')",
            name="ck_strategy_history_new_status",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('draft', 'in_review', 'approved', 'active', 'completed', 'archived')",
            name="ck_strategy_history_previous_status",
        ),
        Index("ix_strategy_status_history_strat_created", "strategy_id", "created_at"),
        Index("ix_strategy_status_history_project", "project_id", "created_at"),
    )


class GoalMetricUpdate(Base):
    __tablename__ = "goal_metric_updates"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    goal_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    previous_value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    new_value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["goal_id", "project_id"],
            ["strategy_goals.id", "strategy_goals.project_id"],
            name="fk_metric_update_goal_project",
            ondelete="RESTRICT",
        ),
        Index("ix_goal_metric_updates_goal_created", "goal_id", "created_at"),
        Index("ix_goal_metric_updates_project", "project_id", "created_at"),
    )


class GoalStatusHistory(Base):
    __tablename__ = "goal_status_history"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    goal_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    system_metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "system_metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["goal_id", "project_id"],
            ["strategy_goals.id", "strategy_goals.project_id"],
            name="fk_goal_history_goal_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "new_status IN ('pending', 'on_track', 'at_risk', 'behind', 'achieved', 'abandoned')",
            name="ck_goal_history_new_status",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('pending', 'on_track', 'at_risk', 'behind', 'achieved', 'abandoned')",
            name="ck_goal_history_previous_status",
        ),
        Index("ix_goal_status_history_goal_created", "goal_id", "created_at"),
        Index("ix_goal_status_history_project", "project_id", "created_at"),
    )


class IntegrationProvider(Base):
    __tablename__ = "integration_providers"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    adapter_type: Mapped[str] = mapped_column(String(50), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sandbox_only: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    config_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "config_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_integration_provider_project_name"),
        UniqueConstraint("id", "project_id", name="uq_integration_provider_id_project"),
        ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_integration_provider_project", ondelete="CASCADE"
        ),
        CheckConstraint("rate_limit_per_minute > 0", name="ck_integration_provider_rate_limit"),
        Index("ix_integration_providers_project", "project_id", "created_at"),
    )


class IntegrationCredential(Base):
    __tablename__ = "integration_credentials"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    provider_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("provider_id", name="uq_integration_credential_provider"),
        ForeignKeyConstraint(
            ["provider_id", "project_id"],
            ["integration_providers.id", "integration_providers.project_id"],
            name="fk_credential_provider_project",
            ondelete="RESTRICT",
        ),
    )


class IntegrationAction(Base):
    __tablename__ = "integration_actions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), nullable=False)
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(
        "payload_json", JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending_approval", nullable=False)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    approver: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pending_approval_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    approval_expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decided_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    executed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    result_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "result_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "provider_id", "idempotency_key", name="uq_integration_action_idempotency"
        ),
        UniqueConstraint("id", "project_id", name="uq_integration_action_id_project"),
        ForeignKeyConstraint(
            ["provider_id", "project_id"],
            ["integration_providers.id", "integration_providers.project_id"],
            name="fk_action_provider_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending_approval', 'approved', 'rejected', 'expired', 'executing', 'succeeded', 'failed', 'cancelled')",
            name="ck_integration_action_status",
        ),
        Index("ix_integration_actions_project_status", "project_id", "status"),
        Index("ix_integration_actions_provider_status", "provider_id", "status"),
    )


class IntegrationActionEvent(Base):
    __tablename__ = "integration_action_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    action_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    detail_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "detail_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["action_id", "project_id"],
            ["integration_actions.id", "integration_actions.project_id"],
            name="fk_action_event_action_project",
            ondelete="RESTRICT",
        ),
        Index("ix_integration_action_events_action", "action_id", "created_at"),
        Index("ix_integration_action_events_project", "project_id", "created_at"),
    )


class IntegrationCallLog(Base):
    __tablename__ = "integration_call_logs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    action_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    response_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["action_id", "project_id"],
            ["integration_actions.id", "integration_actions.project_id"],
            name="fk_call_log_action_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint("mode IN ('sandbox', 'live')", name="ck_call_log_mode"),
        Index("ix_integration_call_logs_action", "action_id", "created_at"),
        Index("ix_integration_call_logs_provider_created", "provider_id", "created_at"),
    )


class Experiment(Base):
    __tablename__ = "experiments"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(36), nullable=False)
    goal_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    hypothesis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    success_criteria_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "success_criteria_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ends_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_experiments_id_project"),
        ForeignKeyConstraint(
            ["strategy_id", "project_id"],
            ["growth_strategies.id", "growth_strategies.project_id"],
            name="fk_experiments_strategy_project",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["goal_id", "project_id"],
            ["strategy_goals.id", "strategy_goals.project_id"],
            name="fk_experiments_goal_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('draft', 'in_review', 'running', 'completed', 'cancelled')",
            name="ck_experiments_status",
        ),
        Index("ix_experiments_strategy_status", "strategy_id", "status"),
        Index("ix_experiments_project_status", "project_id", "status"),
        Index("ix_experiments_project_created", "project_id", "created_at"),
    )


class ExperimentStatusHistory(Base):
    __tablename__ = "experiment_status_history"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    experiment_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    system_metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "system_metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["experiment_id", "project_id"],
            ["experiments.id", "experiments.project_id"],
            name="fk_exp_history_experiment_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "new_status IN ('draft', 'in_review', 'running', 'completed', 'cancelled')",
            name="ck_exp_history_new_status",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('draft', 'in_review', 'running', 'completed', 'cancelled')",
            name="ck_exp_history_previous_status",
        ),
        UniqueConstraint("experiment_id", "seq", name="uq_exp_history_exp_seq"),
        Index("ix_exp_history_experiment_created", "experiment_id", "created_at"),
        Index("ix_exp_history_experiment_seq", "experiment_id", "seq"),
        Index("ix_exp_history_project", "project_id", "created_at"),
    )


class ExperimentOutcome(Base):
    __tablename__ = "experiment_outcomes"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    experiment_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    sample_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    source: Mapped[str] = mapped_column(String(30), default="manual", nullable=False)
    source_ref: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    supersedes_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_exp_outcomes_id_project"),
        ForeignKeyConstraint(
            ["experiment_id", "project_id"],
            ["experiments.id", "experiments.project_id"],
            name="fk_exp_outcome_experiment_project",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["supersedes_id", "project_id"],
            ["experiment_outcomes.id", "experiment_outcomes.project_id"],
            name="fk_exp_outcome_supersedes_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "source IN ('manual', 'integration', 'import')",
            name="ck_exp_outcome_source",
        ),
        Index("ix_exp_outcomes_experiment_created", "experiment_id", "created_at"),
        Index("ix_exp_outcomes_project", "project_id", "created_at"),
        Index("ix_exp_outcomes_metric", "experiment_id", "metric_name"),
    )


class ExperimentEvaluation(Base):
    __tablename__ = "experiment_evaluations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    experiment_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    verdict: Mapped[str] = mapped_column(String(30), nullable=False)
    rationale_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "rationale_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["experiment_id", "project_id"],
            ["experiments.id", "experiments.project_id"],
            name="fk_exp_eval_experiment_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "verdict IN ('succeeded', 'inconclusive', 'failed')",
            name="ck_exp_eval_verdict",
        ),
        Index("ix_exp_evals_experiment_created", "experiment_id", "created_at"),
        Index("ix_exp_evals_project", "project_id", "created_at"),
    )


class LearningRecord(Base):
    __tablename__ = "learning_records"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    strategy_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    experiment_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    insight: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="candidate", nullable=False)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "evidence_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    validated_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    validated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejected_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    rejected_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_learning_records_id_project"),
        ForeignKeyConstraint(
            ["strategy_id", "project_id"],
            ["growth_strategies.id", "growth_strategies.project_id"],
            name="fk_learning_strategy_project",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["experiment_id", "project_id"],
            ["experiments.id", "experiments.project_id"],
            name="fk_learning_experiment_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('candidate', 'validated', 'rejected')",
            name="ck_learning_records_status",
        ),
        Index("ix_learning_records_project_status", "project_id", "status"),
        Index("ix_learning_records_experiment", "experiment_id"),
    )


class Job(Base):
    """Persistent background job record (Phase 8).

    PostgreSQL is the durable source of truth; Redis carries only job ID
    references for queue delivery.
    """

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "payload_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    correlation_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    locked_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    locked_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_jobs_id_project"),
        UniqueConstraint(
            "project_id", "idempotency_key", name="uq_jobs_project_idempotency"
        ),
        ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_jobs_project",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN ('pending', 'queued', 'running', 'completed', 'failed', 'cancelled')",
            name="ck_jobs_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_jobs_attempt_count"),
        CheckConstraint("max_attempts > 0", name="ck_jobs_max_attempts"),
        Index("ix_jobs_project_status", "project_id", "status"),
        Index("ix_jobs_project_created", "project_id", "created_at"),
        Index("ix_jobs_dispatch", "status", "scheduled_at"),
        Index("ix_jobs_job_type", "job_type"),
    )


class JobEvent(Base):
    """Append-only job lifecycle audit log (Phase 8)."""

    __tablename__ = "job_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("job_id", "seq", name="uq_job_events_job_seq"),
        ForeignKeyConstraint(
            ["job_id", "project_id"],
            ["jobs.id", "jobs.project_id"],
            name="fk_job_events_job_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "event_type IN ('created', 'queued', 'started', 'completed', 'failed', 'cancelled', 'requeued', 'cancel_requested')",
            name="ck_job_events_type",
        ),
        Index("ix_job_events_job_seq", "job_id", "seq"),
        Index("ix_job_events_project", "project_id", "created_at"),
    )


class JobOutboxEvent(Base):
    """Transactional outbox row for job dispatch (Phase 8).

    Written in the same transaction as the job state change; a publisher
    drains pending rows to the queue independently, making dispatch
    recoverable after crashes.
    """

    __tablename__ = "job_outbox_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    published_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "project_id"],
            ["jobs.id", "jobs.project_id"],
            name="fk_job_outbox_job_project",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending', 'published', 'failed')",
            name="ck_job_outbox_status",
        ),
        Index("ix_job_outbox_status_created", "status", "created_at"),
        Index("ix_job_outbox_project", "project_id", "created_at"),
    )


class JobSchedule(Base):
    """Persistent recurring job schedule (Phase 8).

    Interval-based (no cron dependency). The scheduler materializes each due
    occurrence as a Job whose idempotency_key encodes the schedule slot,
    preventing duplicate occurrences across restarts.
    """

    __tablename__ = "job_schedules"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    job_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "payload_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_run_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_job_schedules_project_name"),
        ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_job_schedules_project",
            ondelete="CASCADE",
        ),
        CheckConstraint("interval_seconds > 0", name="ck_job_schedules_interval"),
        Index("ix_job_schedules_due", "enabled", "next_run_at"),
        Index("ix_job_schedules_project", "project_id"),
    )


class IntelligenceRun(Base):
    """A bounded intelligence workflow run (Stage 6).

    Orchestrated by the `intelligence.run` job handler. Tracks autonomy
    level, model budget, and lifecycle; steps/findings are child rows.
    """

    __tablename__ = "intelligence_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    # Optional structured research parameters (audience, geography, market
    # category, competitors, constraints) submitted with the run. Stored
    # as JSON so the orchestrator and UI can inspect exactly what the
    # research was scoped to. NULL for runs created before this column.
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "parameters_json", JSON().with_variant(JSONB, "postgresql"),
        nullable=True,
    )
    autonomy_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    provider: Mapped[str] = mapped_column(String(50), default="mock", nullable=False)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="queued", server_default="queued", nullable=False
    )
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    max_model_calls: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    model_calls_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    result_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Hard intelligence-run deadline (wall clock). Persisted at first
    # execution so a worker restart cannot extend the budget; the
    # orchestrator enforces it with a monotonic clock in-process.
    deadline_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', "
            "'cancelled', 'timed_out')",
            name="ck_intelligence_runs_status",
        ),
        CheckConstraint(
            "autonomy_level >= 0 AND autonomy_level <= 4",
            name="ck_intelligence_runs_autonomy",
        ),
        CheckConstraint(
            "max_model_calls > 0 AND max_model_calls <= 50",
            name="ck_intelligence_runs_budget",
        ),
        Index("ix_intelligence_runs_project_status", "project_id", "status"),
    )


class IntelligenceRunStep(Base):
    """One orchestrated step inside an intelligence run (audit trail)."""

    __tablename__ = "intelligence_run_steps"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    step: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending", nullable=False
    )
    detail_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "detail_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_intelligence_steps_run_seq"),
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'skipped')",
            name="ck_intelligence_steps_status",
        ),
    )


class KnowledgeItem(Base):
    """Project-scoped knowledge with provenance (Stage 6).

    `provenance` distinguishes verified facts, user-provided context,
    external observations, model-generated hypotheses, and simulated
    (mock-provider) output. Model output is NEVER stored as verified.
    """

    __tablename__ = "knowledge_items"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    run_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    provenance: Mapped[str] = mapped_column(String(30), nullable=False)
    source_ref: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Numeric(3, 2), nullable=True)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "provenance IN ('verified', 'user_provided', 'external_observation', "
            "'model_hypothesis', 'mock_simulated', 'unverified_assumption')",
            name="ck_knowledge_items_provenance",
        ),
        CheckConstraint(
            "kind IN ('product_context', 'market', 'competitor', 'customer', "
            "'finding', 'opportunity', 'strategy', 'lesson', 'other')",
            name="ck_knowledge_items_kind",
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0.00 AND confidence <= 1.00)",
            name="ck_knowledge_items_confidence",
        ),
        Index("ix_knowledge_items_project_kind", "project_id", "kind"),
        Index("ix_knowledge_items_project_provenance", "project_id", "provenance"),
    )


class IntelligenceUsageRecord(Base):
    """Per-model-call resource accounting (Stage 6 gap closure).

    Tokens are recorded ONLY when the provider reports them — never
    invented. Cost is NULL unless a provider/config explicitly supplies a
    price; `cost_source` distinguishes provider_reported / configured /
    unknown so local providers show honest zero-cost rather than fake math.
    """

    __tablename__ = "intelligence_usage_records"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    task: Mapped[str] = mapped_column(String(50), nullable=False)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    estimated_cost: Mapped[Optional[float]] = mapped_column(Numeric(12, 6), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    cost_source: Mapped[str] = mapped_column(
        String(20), default="unknown", server_default="unknown", nullable=False
    )
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('success','failed','invalid_output')",
            name="ck_intel_usage_status",
        ),
        CheckConstraint(
            "cost_source IN ('provider_reported','configured','unknown')",
            name="ck_intel_usage_cost_source",
        ),
        Index("ix_intel_usage_project_created", "project_id", "created_at"),
    )


class TargetProfile(Base):
    """Stage 8: configurable prospect target profile (project-scoped)."""

    __tablename__ = "target_profiles"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    target_type: Mapped[str] = mapped_column(
        String(40), default="organization", server_default="organization",
        nullable=False,
    )
    industries: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    target_audience: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    org_sizes: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    geography: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    locations: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    products_services: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    business_needs: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    desired_characteristics: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    excluded_industries: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    excluded_types: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    qualification_criteria: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    keywords: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    search_constraints: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    min_qualification_score: Mapped[float] = mapped_column(
        Numeric(5, 2), default=0, server_default="0", nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False)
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
        Index("ix_target_profiles_project_active", "project_id", "is_active"),
    )


class Prospect(Base):
    """Stage 8: normalized prospect entity discovered for a project."""

    __tablename__ = "prospects"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    target_profile_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("target_profiles.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_name: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    prospect_type: Mapped[str] = mapped_column(
        String(40), default="organization",
        server_default="organization", nullable=False)
    website: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    normalized_domain: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    industry: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    geography: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    qualification_score: Mapped[Optional[float]] = mapped_column(
        Numeric(5, 2), nullable=True)
    qualification_status: Mapped[str] = mapped_column(
        String(30), default="discovered",
        server_default="discovered", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(30), default="unverified",
        server_default="unverified", nullable=False)
    discovery_source: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    first_discovered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    last_discovered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    review_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(
        String(20), default="new", server_default="new", nullable=False)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata", JSON().with_variant(JSONB, "postgresql"), nullable=True)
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
            "qualification_status IN ('discovered','under_review','qualified','disqualified','archived')",
            name="ck_prospects_qual_status"),
        CheckConstraint(
            "verification_status IN ('unverified','partially_verified','verified','verification_failed')",
            name="ck_prospects_verif_status"),
        Index("ix_prospects_project_domain", "project_id", "normalized_domain"),
        Index("ix_prospects_project_name", "project_id", "normalized_name"),
        Index("ix_prospects_project_qual", "project_id", "qualification_status"),
        Index("ix_prospects_project_score", "project_id", "qualification_score"),
        Index("ix_prospects_profile", "target_profile_id"),
    )


class ProspectEvidence(Base):
    """Stage 8: evidence record supporting a prospect."""

    __tablename__ = "prospect_evidence"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    prospect_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    source_url: Mapped[Optional[str]] = mapped_column(
        String(2048), nullable=True)
    source_title: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    source_provider: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    evidence_type: Mapped[str] = mapped_column(
        String(40), default="web_page",
        server_default="web_page", nullable=False)
    evidence_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_timestamp: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(30), default="unverified",
        server_default="unverified", nullable=False)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata", JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_prospect_evidence_prospect", "prospect_id"),
        Index("ix_prospect_evidence_project", "project_id"),
        Index("ix_prospect_evidence_url", "source_url"),
    )


class ProspectDiscoveryRun(Base):
    """Stage 8: discovery execution record."""

    __tablename__ = "prospect_discovery_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    target_profile_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("target_profiles.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_prospect_runs_status"),
        Index("ix_prospect_runs_project_created",
              "project_id", "created_at"),
        Index("ix_prospect_runs_profile", "target_profile_id"),
    )


class OpportunityDiscoveryRun(Base):
    """Stage 13.1: market & opportunity discovery execution record."""

    __tablename__ = "opportunity_discovery_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_opp_discovery_runs_status"),
        Index("ix_opp_discovery_runs_project_created",
              "project_id", "created_at"),
    )


class IndirectOpportunityRun(Base):
    """Stage 13.2: indirect (relationship-based) opportunity discovery
    execution record."""

    __tablename__ = "indirect_opportunity_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_indirect_opp_runs_status"),
        Index("ix_indirect_opp_runs_project_created",
              "project_id", "created_at"),
    )


class ConstraintDiscoveryRun(Base):
    """Stage 13.3: constraint & loophole discovery execution record."""

    __tablename__ = "constraint_discovery_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_constraint_runs_status"),
        Index("ix_constraint_runs_project_created",
              "project_id", "created_at"),
    )


class BusinessConstraint(Base):
    """Stage 13.3: a business constraint (regulatory, licensing, platform
    policy, contractual, geographic, operational or commercial) with its
    provenance and any documented exemptions or alternative pathways."""

    __tablename__ = "business_constraints"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    run_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("constraint_discovery_runs.id",
                              ondelete="SET NULL"),
        nullable=True, index=True)
    opportunity_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("growth_opportunities.id",
                              ondelete="SET NULL"),
        nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    constraint_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="operational",
        server_default="operational")
    jurisdiction: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    source_name: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(
        String(1000), nullable=True)
    severity: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium",
        server_default="medium")
    confidence: Mapped[Optional[float]] = mapped_column(
        Numeric(3, 2), nullable=True)
    validity: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unclear",
        server_default="unclear")
    exemption_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="none",
        server_default="none")
    exemption_details: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    requires_professional_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="active",
        server_default="active")
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"),
        nullable=True)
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
            "constraint_type IN ('regulatory','licensing','platform_policy',"
            "'contractual','geographic','operational','commercial')",
            name="ck_business_constraints_type"),
        CheckConstraint(
            "severity IN ('low','medium','high','critical')",
            name="ck_business_constraints_severity"),
        CheckConstraint(
            "exemption_type IN ('none','verified_exception',"
            "'documented_exemption','alternative_pathway',"
            "'unverified_interpretation')",
            name="ck_business_constraints_exemption"),
        CheckConstraint(
            "status IN ('active','needs_review','verified','dismissed')",
            name="ck_business_constraints_status"),
        CheckConstraint(
            "validity IN ('current','outdated','unclear')",
            name="ck_business_constraints_validity"),
        Index("ix_business_constraints_project_type",
              "project_id", "constraint_type"),
    )


class PathwayAnalysisRun(Base):
    """Stage 13.4: alternative-path analysis execution record."""

    __tablename__ = "pathway_analysis_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_pathway_runs_status"),
        Index("ix_pathway_runs_project_created",
              "project_id", "created_at"),
    )


class PathwayOption(Base):
    """Stage 13.4: one alternative pathway compared within an analysis
    run. Dimensions are stored individually — unknown values are NULL,
    never invented."""

    __tablename__ = "pathway_options"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    run_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("pathway_analysis_runs.id",
                               ondelete="SET NULL"),
        nullable=True, index=True)
    opportunity_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("growth_opportunities.id",
                              ondelete="SET NULL"),
        nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    pathway_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="operations",
        server_default="operations")
    # Comparison dimensions — NULL means "unknown / not estimated".
    estimated_cost: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    complexity: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    time_to_value: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    scalability: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    risk: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    potential_value: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    prerequisites: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    missing_information: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    advantages: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    disadvantages: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    dependencies: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    is_recommended: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    recommendation_reasoning: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(
        Numeric(3, 2), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="proposed",
        server_default="proposed")
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"),
        nullable=True)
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
            "pathway_type IN ('business_model','distribution',"
            "'acquisition','provider','operations','eligibility',"
            "'cost_saving')",
            name="ck_pathway_options_type"),
        CheckConstraint(
            "status IN ('proposed','selected','rejected','archived')",
            name="ck_pathway_options_status"),
        Index("ix_pathway_options_project_run",
              "project_id", "run_id"),
    )


# ── Stage 13.5: Evidence & Market Validation ─────────────────────────────

class ValidationRun(Base):
    """Stage 13.5 evidence-validation run for one project."""

    __tablename__ = "validation_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_validation_runs_status"),
        Index("ix_validation_runs_project_created",
              "project_id", "created_at"),
    )


class ValidationAssessment(Base):
    """Stage 13.5 validation outcome for one opportunity.

    Assessments are append-only history: a new assessment for the same
    opportunity supersedes earlier 'active' rows rather than overwriting
    them, so prior assessments remain preserved.
    """

    __tablename__ = "validation_assessments"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("validation_runs.id", ondelete="CASCADE"),
        nullable=False, index=True)
    opportunity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active",
        server_default="active")
    evidence_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0")
    credible_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0")
    fresh_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0")
    independent_sources: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0")
    duplicate_sources: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0")
    contradictions: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0")
    evidence_quality: Mapped[Optional[float]] = mapped_column(
        Numeric(3, 2), nullable=True)
    demand_assessment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pain_assessment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    market_relevance: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assumptions: Mapped[Optional[list[Any]]] = mapped_column(JSON, nullable=True)
    reasoning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requires_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    assessed_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"),
        nullable=True)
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
        ForeignKeyConstraint(
            ["opportunity_id", "project_id"],
            ["growth_opportunities.id", "growth_opportunities.project_id"],
            name="fk_validation_assessment_opportunity_project",
            ondelete="CASCADE"),
        CheckConstraint(
            "outcome IN ('validated','partially_validated','insufficient_evidence','rejected','needs_review')",
            name="ck_validation_assessments_outcome"),
        CheckConstraint(
            "status IN ('active','superseded','dismissed')",
            name="ck_validation_assessments_status"),
        Index("ix_validation_assessments_project_opp",
              "project_id", "opportunity_id"),
        Index("ix_validation_assessments_project_outcome",
              "project_id", "outcome"),
        Index("ix_validation_assessments_run", "run_id"),
    )


# ── Stage 13.6: Feasibility & Risk Intelligence ──────────────────────────

class FeasibilityRun(Base):
    """Stage 13.6 feasibility & risk assessment run for one project."""

    __tablename__ = "feasibility_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_feasibility_runs_status"),
        Index("ix_feasibility_runs_project_created",
              "project_id", "created_at"),
    )


class FeasibilityAssessment(Base):
    """Stage 13.6 feasibility & risk assessment for one opportunity.

    Append-only history like Stage 13.5: a new assessment supersedes
    prior ``active`` rows for the same opportunity.
    """

    __tablename__ = "feasibility_assessments"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("feasibility_runs.id", ondelete="CASCADE"),
        nullable=False, index=True)
    opportunity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    validation_assessment_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active",
        server_default="active")
    feasibility_score: Mapped[Optional[float]] = mapped_column(
        Numeric(3, 2), nullable=True)
    dimensions: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    required_resources: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    dependencies: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    implementation_difficulties: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    risk_register: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    scenarios: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    financial_data_note: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    conditions: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    reasoning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requires_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    assessed_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"),
        nullable=True)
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
        ForeignKeyConstraint(
            ["opportunity_id", "project_id"],
            ["growth_opportunities.id", "growth_opportunities.project_id"],
            name="fk_feasibility_assessment_opportunity_project",
            ondelete="CASCADE"),
        CheckConstraint(
            "outcome IN ('feasible','feasible_with_conditions','high_risk','not_feasible','insufficient_information')",
            name="ck_feasibility_assessments_outcome"),
        CheckConstraint(
            "status IN ('active','superseded','dismissed')",
            name="ck_feasibility_assessments_status"),
        Index("ix_feasibility_assessments_project_opp",
              "project_id", "opportunity_id"),
        Index("ix_feasibility_assessments_project_outcome",
              "project_id", "outcome"),
    )


# ── Stage 13.7: Prioritization & Decision Intelligence ───────────────────

class DecisionRun(Base):
    """Stage 13.7 prioritization run for one project."""

    __tablename__ = "decision_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_decision_runs_status"),
        Index("ix_decision_runs_project_created",
              "project_id", "created_at"),
    )


class OpportunityDecision(Base):
    """Stage 13.7 system recommendation for one opportunity.

    ``decision`` is the SYSTEM recommendation; ``approval_status`` is the
    separate USER decision (pending → approved|rejected|dismissed).
    Rows are append-only history: a new run supersedes prior ``active``
    decisions for the same opportunity.
    """

    __tablename__ = "opportunity_decisions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("decision_runs.id", ondelete="CASCADE"),
        nullable=False, index=True)
    opportunity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    decision: Mapped[str] = mapped_column(String(40), nullable=False)
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending",
        server_default="pending")
    decided_by_user: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True)
    user_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    score: Mapped[Optional[float]] = mapped_column(
        Numeric(3, 2), nullable=True)
    score_breakdown: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    reasoning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    risk_factors: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    prerequisites: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    next_action: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(
        Numeric(3, 2), nullable=True)
    requires_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    experiment_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active",
        server_default="active")
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"),
        nullable=True)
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
        ForeignKeyConstraint(
            ["opportunity_id", "project_id"],
            ["growth_opportunities.id", "growth_opportunities.project_id"],
            name="fk_decision_opportunity_project",
            ondelete="CASCADE"),
        CheckConstraint(
            "decision IN ('pursue','validate_further','research_further','run_experiment','defer','reject','escalate_review')",
            name="ck_opportunity_decisions_decision"),
        CheckConstraint(
            "approval_status IN ('pending','approved','rejected','dismissed')",
            name="ck_opportunity_decisions_approval"),
        CheckConstraint(
            "status IN ('active','superseded','dismissed')",
            name="ck_opportunity_decisions_status"),
        Index("ix_opportunity_decisions_project_opp",
              "project_id", "opportunity_id"),
        Index("ix_opportunity_decisions_project_decision",
              "project_id", "decision"),
    )


class IntelligencePipelineRun(Base):
    """Stage 13.8: unified opportunity-intelligence pipeline execution.

    One row coordinates the Stage 13.1–13.7 engines plus learning and
    change-detection steps for a single project. ``steps_json`` holds the
    ordered step records (status, sub-run id, stats, error) so progress,
    partial failure and retry state are all visible. The pipeline never
    bypasses per-stage honesty guards, approvals or the kill switch —
    each step delegates to the same engine the standalone route uses.
    """

    __tablename__ = "intelligence_pipeline_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending",
        nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    steps_json: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(
        JSON, nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_intel_pipeline_runs_status"),
        Index("ix_intel_pipeline_runs_project_created",
              "project_id", "created_at"),
    )


# ── Stage 9: Universal CRM ────────────────────────────────────────────────

class CrmOrganization(Base):
    """CRM organization — may link to a Stage 8 prospect."""

    __tablename__ = "crm_organizations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="SET NULL"),
        nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_name: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    normalized_domain: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    website: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    industry: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    org_type: Mapped[str] = mapped_column(
        String(40), default="organization",
        server_default="organization", nullable=False)
    geography: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    identity_confidence: Mapped[Optional[float]] = mapped_column(
        Numeric(4, 3), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(30), default="unverified",
        server_default="unverified", nullable=False)
    provenance: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata", JSON().with_variant(JSONB, "postgresql"), nullable=True)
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
        Index("ix_crm_orgs_project_domain", "project_id",
              "normalized_domain"),
        Index("ix_crm_orgs_project_name", "project_id", "normalized_name"),
    )


class CrmContact(Base):
    """CRM contact — may link to an organization and/or prospect."""

    __tablename__ = "crm_contacts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    organization_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_organizations.id", ondelete="SET NULL"),
        nullable=True, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="SET NULL"),
        nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    role: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    profile_url: Mapped[Optional[str]] = mapped_column(
        String(2048), nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(30), default="unverified",
        server_default="unverified", nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata", JSON().with_variant(JSONB, "postgresql"), nullable=True)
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
        Index("ix_crm_contacts_project", "project_id"),
    )


class CrmLifecycleHistory(Base):
    """Append-only lifecycle transition log per prospect."""

    __tablename__ = "crm_lifecycle_history"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    from_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(
        String(100), default="system", server_default="system",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_crm_lifecycle_prospect", "prospect_id"),
    )


class CrmInteraction(Base):
    """Manually recorded relationship interaction (never auto-faked)."""

    __tablename__ = "crm_interactions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="SET NULL"),
        nullable=True, index=True)
    organization_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_organizations.id", ondelete="SET NULL"),
        nullable=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True)
    interaction_type: Mapped[str] = mapped_column(
        String(40), nullable=False)
    direction: Mapped[str] = mapped_column(
        String(20), default="internal", server_default="internal",
        nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    outcome: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    next_action: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_crm_interactions_project", "project_id"),
        Index("ix_crm_interactions_prospect", "prospect_id"),
    )


class CrmFollowup(Base):
    """Follow-up recommendation (generated or manual)."""

    __tablename__ = "crm_followups"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=True, index=True)
    organization_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_organizations.id", ondelete="SET NULL"),
        nullable=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True)
    action: Mapped[str] = mapped_column(String(300), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(
        String(20), default="normal", server_default="normal",
        nullable=False)
    due_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending",
        nullable=False)
    source: Mapped[str] = mapped_column(
        String(30), default="manual", server_default="manual",
        nullable=False)
    dedup_key: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata", JSON().with_variant(JSONB, "postgresql"), nullable=True)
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
        UniqueConstraint("project_id", "dedup_key",
                         name="uq_crm_followups_dedup"),
        Index("ix_crm_followups_status", "project_id", "status"),
    )


class CrmOutreachDraft(Base):
    """Outreach draft — never sent automatically."""

    __tablename__ = "crm_outreach_drafts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="CASCADE"),
        nullable=True, index=True)
    organization_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_organizations.id", ondelete="SET NULL"),
        nullable=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True)
    draft_type: Mapped[str] = mapped_column(String(40), nullable=False)
    subject: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    generation_source: Mapped[str] = mapped_column(
        String(30), default="template",
        server_default="template", nullable=False)
    context_refs: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="draft", server_default="draft",
        nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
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
        Index("ix_crm_drafts_project", "project_id"),
    )


class CrmConversion(Base):
    """Conversion or loss record — explicit data only."""

    __tablename__ = "crm_conversions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="SET NULL"),
        nullable=True, index=True)
    organization_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_organizations.id", ondelete="SET NULL"),
        nullable=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    conversion_type: Mapped[Optional[str]] = mapped_column(
        String(60), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    value: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    loss_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "outcome IN ('converted','lost')", name="ck_crm_conv_outcome"),
        Index("ix_crm_conversions_project", "project_id"),
    )


# Add lifecycle_status to prospects (Stage 9 pipeline).




# ── Stage 10: Campaigns & Growth Execution ────────────────────────────────

class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
        default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(String(36),
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    objective: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    campaign_type: Mapped[str] = mapped_column(String(40), default="custom",
        server_default="custom", nullable=False)
    channel: Mapped[str] = mapped_column(String(30), default="email",
        server_default="email", nullable=False)
    audience_filter: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    content: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft",
        server_default="draft", nullable=False)
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
    max_recipients: Mapped[int] = mapped_column(Integer, default=100,
        server_default="100", nullable=False)
    max_per_day: Mapped[int] = mapped_column(Integer, default=50,
        server_default="50", nullable=False)
    approval_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata", JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','review','approved','scheduled','running',"
            "'paused','completed','cancelled','failed')",
            name="ck_campaign_status"),
        Index("ix_campaigns_project_status", "project_id", "status"),
    )


class CampaignApproval(Base):
    __tablename__ = "campaign_approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
        default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(String(36),
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[str] = mapped_column(String(36),
        ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    channel: Mapped[str] = mapped_column(String(30), nullable=False)
    max_recipients: Mapped[int] = mapped_column(Integer, nullable=False)
    max_per_day: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending",
        server_default="pending", nullable=False)
    approver: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    scope: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','rejected','expired','revoked')",
            name="ck_approval_status"),
        Index("ix_approvals_campaign", "campaign_id"),
    )


class CampaignRecipient(Base):
    __tablename__ = "campaign_recipients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
        default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(String(36),
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[str] = mapped_column(String(36),
        ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(String(36),
        ForeignKey("prospects.id", ondelete="SET NULL"), nullable=True)
    contact_id: Mapped[Optional[str]] = mapped_column(String(36),
        ForeignKey("crm_contacts.id", ondelete="SET NULL"), nullable=True)
    organization_id: Mapped[Optional[str]] = mapped_column(String(36),
        ForeignKey("crm_organizations.id", ondelete="SET NULL"), nullable=True)
    channel_address: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    state: Mapped[str] = mapped_column(String(20), default="pending",
        server_default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0,
        server_default="0", nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    eligibility_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    experiment_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    variant: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("campaign_id", "idempotency_key",
                         name="uq_campaign_recipient_idem"),
        UniqueConstraint("campaign_id", "contact_id",
                         name="uq_campaign_recipient_contact"),
        Index("ix_campaign_recipients_state", "campaign_id", "state"),
        CheckConstraint(
            "state IN ('pending','approved','queued','sending','sent',"
            "'delivered','bounced','failed','cancelled','suppressed',"
            "'rejected')", name="ck_recipient_state"),
    )


class CampaignEvent(Base):
    __tablename__ = "campaign_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
        default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(String(36),
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[str]] = mapped_column(String(36),
        ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=True)
    recipient_id: Mapped[Optional[str]] = mapped_column(String(36),
        ForeignKey("campaign_recipients.id", ondelete="SET NULL"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_event_id: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    payload: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("provider_event_id", "event_type",
                         name="uq_campaign_event_provider"),
        Index("ix_campaign_events_campaign", "campaign_id"),
    )


class CampaignSuppression(Base):
    __tablename__ = "campaign_suppressions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
        default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(String(36),
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    channel: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    address: Mapped[str] = mapped_column(String(300), nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("project_id", "channel", "address",
                         name="uq_suppression_addr"),
    )


class GrowthExperiment(Base):
    __tablename__ = "growth_experiments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
        default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(String(36),
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[str]] = mapped_column(String(36),
        ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    hypothesis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    variants: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft",
        server_default="draft", nullable=False)
    result: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)


class BudgetReservation(Base):
    """Budget hold against a project/campaign spend ceiling."""
    __tablename__ = "budget_reservations"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_budget_res_idem"),
        Index("ix_budget_res_project", "project_id", "status"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False)
    campaign_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="USD",
                                          nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="reserved",
                                        nullable=False)
    cost_source: Mapped[str] = mapped_column(String(20), default="estimate",
                                             nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(80),
                                                 nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
    released_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)


class GrowthLoop(Base):
    """Stage 12 — continuous autonomous growth loop."""
    __tablename__ = "growth_loops"
    __table_args__ = (
        Index("ix_growth_loops_project", "project_id", "status"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    target_outcome: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft",
                                        nullable=False)
    mode: Mapped[str] = mapped_column(String(30), default="observe_only",
                                      nullable=False)
    cycle_interval_hours: Mapped[int] = mapped_column(Integer, default=24,
                                                      nullable=False)
    max_cycles: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cycles_run: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stop_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    current_hypothesis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_cycle_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    next_cycle_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now())


class GrowthCycle(Base):
    """One bounded loop iteration: observe→diagnose→decide→act→measure."""
    __tablename__ = "growth_cycles"
    __table_args__ = (
        UniqueConstraint("loop_id", "cycle_number",
                         name="uq_growth_cycle_loop_num"),
        Index("ix_growth_cycles_loop", "loop_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    loop_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("growth_loops.id", ondelete="CASCADE"),
        nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False)
    cycle_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="running",
                                        nullable=False)
    observation: Mapped[Optional[dict]] = mapped_column(
        "observation_json", JSON().with_variant(JSONB, "postgresql"), nullable=True)
    diagnoses: Mapped[Optional[list[Any]]] = mapped_column(
        "diagnoses_json", JSON().with_variant(JSONB, "postgresql"), nullable=True)
    decision: Mapped[Optional[dict]] = mapped_column(
        "decision_json", JSON().with_variant(JSONB, "postgresql"), nullable=True)
    actions: Mapped[Optional[list[Any]]] = mapped_column(
        "actions_json", JSON().with_variant(JSONB, "postgresql"), nullable=True)
    measurement: Mapped[Optional[dict]] = mapped_column(
        "measurement_json", JSON().with_variant(JSONB, "postgresql"), nullable=True)
    learnings: Mapped[Optional[list[Any]]] = mapped_column(
        "learnings_json", JSON().with_variant(JSONB, "postgresql"), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())


class GrowthActionAudit(Base):
    """Stage 12 — persistent audit for growth-loop actions."""
    __tablename__ = "growth_action_audit"
    __table_args__ = (
        Index("ix_growth_audit_project", "project_id", "created_at"),
        Index("ix_growth_audit_cycle", "cycle_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False)
    loop_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    cycle_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    action_type: Mapped[str] = mapped_column(String(60), nullable=False)
    source: Mapped[str] = mapped_column(String(20), default="manual",
                                        nullable=False)
    params: Mapped[Optional[dict]] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approval_status: Mapped[str] = mapped_column(String(20),
                                                  default="none",
                                                  nullable=False)
    approver: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    checks: Mapped[Optional[dict]] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="planned",
                                        nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    result: Mapped[Optional[dict]] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    measurements: Mapped[Optional[list[Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())


# ── Stage 14.1: Cybersecurity Intelligence ────────────────────────────────
# Authorized-security domain. Every assessment requires an active
# SecurityAuthorizationScope; enforcement lives in app/security/service.py
# and is re-checked inside the job handler — the API is never the only
# gate.


class SecurityAuthorizationScope(Base):
    """Explicit authorization for security assessments against registered
    targets. States: pending -> active -> suspended|revoked; expired is
    derived from ``expires_at`` (and persisted lazily on access)."""

    __tablename__ = "security_authorization_scopes"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending",
        nullable=False)
    # [{"type": "domain"|"ip"|"ip_range"|"asset"|"url", "value": "..."}]
    authorized_targets_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list)
    permitted_types_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list)
    prohibited_types_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list)
    authorization_ref: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    valid_from: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    max_requests_per_minute: Mapped[int] = mapped_column(
        Integer, default=30, server_default="30", nullable=False)
    max_concurrent_jobs: Mapped[int] = mapped_column(
        Integer, default=2, server_default="2", nullable=False)
    # [{"days": [0-6], "start": "HH:MM", "end": "HH:MM"}] in UTC; empty = always
    allowed_windows_json: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(
        JSON, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    approved_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    suspended_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    suspended_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','active','suspended','expired','revoked')",
            name="ck_sec_scope_status"),
        Index("ix_sec_scope_project_status", "project_id", "status"),
    )


class SecurityAsset(Base):
    """Asset ownership record — a registered thing that may be referenced
    by authorization scopes."""

    __tablename__ = "security_assets"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(30), nullable=False)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    owner_contact: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "asset_type IN ('domain','hostname','ip','ip_range','url','other')",
            name="ck_sec_asset_type"),
        Index("ix_sec_asset_project", "project_id", "created_at"),
    )


class SecurityPolicy(Base):
    """Project-level assessment policy — additional rules layered on top
    of per-scope authorization."""

    __tablename__ = "security_policies"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False)
    # {"prohibited_types": [...], "allowed_types": [...],
    #  "max_targets_per_request": int, "require_approval": bool}
    rules_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_sec_policy_project", "project_id", "enabled"),
    )


class SecurityScanProfile(Base):
    """Reusable scan profile — assessment type + parameters bound to a
    scope (optionally) for repeatable authorized assessments."""

    __tablename__ = "security_scan_profiles"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_authorization_scopes.id", ondelete="SET NULL"),
        nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    assessment_type: Mapped[str] = mapped_column(String(60), nullable=False)
    parameters_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(
        Integer, default=300, server_default="300", nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(100), default="default", server_default="default",
        nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_sec_profile_project", "project_id", "created_at"),
    )


class SecurityAssessment(Base):
    """A requested/authorized security assessment — the security job
    record. ``job_id`` links the Stage 12 job that executes it."""

    __tablename__ = "security_assessments"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_authorization_scopes.id", ondelete="RESTRICT"),
        nullable=False, index=True)
    scan_profile_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_scan_profiles.id", ondelete="SET NULL"),
        nullable=True)
    assessment_type: Mapped[str] = mapped_column(String(60), nullable=False)
    target: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="requested", server_default="requested",
        nullable=False)
    # Full policy decision record: every check, pass/fail, reason.
    policy_decision_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(100), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    result_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('requested','authorized','running','completed',"
            "'blocked','failed','cancelled')",
            name="ck_sec_assessment_status"),
        Index("ix_sec_assessment_project_created",
              "project_id", "created_at"),
        Index("ix_sec_assessment_scope_status", "scope_id", "status"),
    )


class SecurityAuditEvent(Base):
    """Append-only security audit trail. Application interfaces only ever
    INSERT rows — there are no update/delete paths."""

    __tablename__ = "security_audit_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    assessment_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    details_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_sec_audit_project_created", "project_id", "created_at"),
        Index("ix_sec_audit_scope", "scope_id", "created_at"),
        Index("ix_sec_audit_assessment", "assessment_id"),
    )

# ── Stage 14.2: authorized asset discovery & inventory ────────────────────


class SecurityInventoryAsset(Base):
    """Discovered/registered asset in the project inventory.

    ``identifier`` is the normalized dedup key (lowercase host, canonical
    IP/CIDR, normalized URL). Uniqueness is (project_id, asset_type,
    identifier) — repeated discovery updates ``last_seen_at`` instead of
    creating duplicates. Assets are never deleted when a source stops
    reporting them; ``miss_count``/``state`` track that honestly.
    """

    __tablename__ = "security_inventory_assets"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # scope that authorized the discovery; NULL for manual imports
    scope_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_authorization_scopes.id", ondelete="SET NULL"),
        nullable=True, index=True)
    asset_type: Mapped[str] = mapped_column(String(30), nullable=False)
    identifier: Mapped[str] = mapped_column(String(500), nullable=False)
    parent_asset_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="SET NULL"),
        nullable=True)
    discovery_source: Mapped[str] = mapped_column(
        String(40), default="manual", server_default="manual",
        nullable=False)
    verification_state: Mapped[str] = mapped_column(
        String(20), default="unverified", server_default="unverified",
        nullable=False)
    # active | inactive — inactive after repeated discovery misses
    state: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active",
        nullable=False)
    miss_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    risk_state: Mapped[str] = mapped_column(
        String(20), default="unknown", server_default="unknown",
        nullable=False)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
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
        server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "asset_type IN ('domain','subdomain','hostname','ip','ip_range',"
            "'url','service','certificate','technology','cloud_endpoint',"
            "'api')",
            name="ck_sec_inv_asset_type"),
        CheckConstraint(
            "verification_state IN ('unverified','verified','invalid')",
            name="ck_sec_inv_verification"),
        CheckConstraint(
            "state IN ('active','inactive')", name="ck_sec_inv_state"),
        CheckConstraint(
            "risk_state IN ('unknown','none','low','medium','high','critical')",
            name="ck_sec_inv_risk"),
        UniqueConstraint("project_id", "asset_type", "identifier",
                         name="uq_sec_inv_asset_dedup"),
        Index("ix_sec_inv_project_type", "project_id", "asset_type"),
        Index("ix_sec_inv_scope", "scope_id", "last_seen_at"),
    )


class SecurityAssetRelationship(Base):
    """Evidence-backed edge between two inventory assets.

    ``evidence_json`` records what produced the link (DNS record, CT
    entry, HTTP observation…) so relationships are never assumed.
    """

    __tablename__ = "security_asset_relationships"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    source_asset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="CASCADE"),
        nullable=False, index=True)
    target_asset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="CASCADE"),
        nullable=False, index=True)
    relationship_type: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    discovery_source: Mapped[str] = mapped_column(
        String(40), default="manual", server_default="manual",
        nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), onupdate=func.now(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "relationship_type IN ('resolves_to','delegates_to','hosts',"
            "'covers','issued_for','runs_service','uses_technology',"
            "'parent_of','same_host')",
            name="ck_sec_rel_type"),
        UniqueConstraint(
            "project_id", "source_asset_id", "target_asset_id",
            "relationship_type", "discovery_source",
            name="uq_sec_rel_dedup"),
        Index("ix_sec_rel_target", "target_asset_id"),
    )


class SecurityDiscoveryRun(Base):
    """A bounded, authorization-gated discovery job record."""

    __tablename__ = "security_discovery_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_authorization_scopes.id", ondelete="RESTRICT"),
        nullable=False, index=True)
    # SecurityAssessment rows created per method — the enforcement audit
    assessment_ids_json: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    methods_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list)
    targets_json: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="requested", server_default="requested",
        nullable=False)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str] = mapped_column(String(100), nullable=False)
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('requested','authorized','running','completed',"
            "'partial','failed','blocked','cancelled')",
            name="ck_sec_disc_status"),
        Index("ix_sec_disc_project_created", "project_id", "created_at"),
    )


class SecurityAssetEvent(Base):
    """Append-only change history for inventory assets."""

    __tablename__ = "security_asset_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="CASCADE"),
        nullable=False, index=True)
    run_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    details_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_sec_asset_event_asset", "asset_id", "created_at"),
    )


# ── Stage 14.3: vulnerability intelligence ────────────────────────────────


class SecuritySoftwareComponent(Base):
    """Identified software running on an authorized asset.

    Versions are only recorded when real evidence exists (explicit
    inventory entry or verified detection). ``version`` stays NULL when
    unknown — weak fingerprints never invent versions.
    """

    __tablename__ = "security_software_components"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="CASCADE"),
        nullable=False, index=True)
    vendor: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    product: Mapped[str] = mapped_column(String(200), nullable=False)
    component: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    version: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ecosystem: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    version_confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unknown",
        server_default="unknown")
    detection_source: Mapped[str] = mapped_column(
        String(60), nullable=False, default="manual",
        server_default="manual")
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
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
            "version_confidence IN ('high','medium','low','unknown')",
            name="ck_sec_sw_version_confidence"),
        Index("ix_sec_sw_asset", "asset_id"),
        Index("ix_sec_sw_product", "project_id", "product"),
    )


class SecurityVulnCacheEntry(Base):
    """TTL cache for public vulnerability feed responses."""

    __tablename__ = "security_vuln_cache"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    cache_key: Mapped[str] = mapped_column(String(300), nullable=False)
    payload_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("source", "cache_key",
                         name="uq_sec_vuln_cache_key"),
        Index("ix_sec_vuln_cache_fetched", "source", "fetched_at"),
    )


class SecurityVulnScanRun(Base):
    """One authorized vulnerability-intelligence scan over software
    components of in-scope assets."""

    __tablename__ = "security_vuln_scan_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_authorization_scopes.id", ondelete="CASCADE"),
        nullable=False, index=True)
    assessment_ids_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    component_ids_json: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="requested",
        server_default="requested")
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('requested','authorized','running','completed',"
            "'partial','failed','blocked','cancelled')",
            name="ck_sec_vuln_scan_status"),
    )


class SecurityFinding(Base):
    """A vulnerability finding correlated to an inventory asset."""

    __tablename__ = "security_findings"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="CASCADE"),
        nullable=False, index=True)
    component_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_software_components.id", ondelete="SET NULL"),
        nullable=True, index=True)
    cve_id: Mapped[str] = mapped_column(String(40), nullable=False)
    vuln_id: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    state: Mapped[str] = mapped_column(
        String(20), nullable=False, default="needs_verification",
        server_default="needs_verification")
    confidence: Mapped[str] = mapped_column(
        String(10), nullable=False, default="low",
        server_default="low")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open",
        server_default="open")
    suppression_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    severity: Mapped[str] = mapped_column(
        String(12), nullable=False, default="unknown",
        server_default="unknown")
    cvss_score: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True)
    cisa_kev: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    affected_version: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    remediation_json: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    modified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "state IN ('confirmed','probable','potential',"
            "'not_affected','needs_verification')",
            name="ck_sec_finding_state"),
        CheckConstraint(
            "confidence IN ('high','medium','low')",
            name="ck_sec_finding_confidence"),
        CheckConstraint(
            "status IN ('open','suppressed','resolved','false_positive')",
            name="ck_sec_finding_status"),
        CheckConstraint(
            "severity IN ('critical','high','medium','low','none','unknown')",
            name="ck_sec_finding_severity"),
        UniqueConstraint("project_id", "asset_id", "vuln_id",
                         name="uq_sec_finding_dedup"),
        Index("ix_sec_finding_severity", "project_id", "severity"),
        Index("ix_sec_finding_state", "project_id", "state"),
    )


class SecurityConfigAssessmentRun(Base):
    """One authorized security-configuration & exposure assessment over
    inventory assets (Stage 14.4)."""

    __tablename__ = "security_config_assessment_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_authorization_scopes.id", ondelete="CASCADE"),
        nullable=False, index=True)
    assessment_ids_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    asset_ids_json: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    check_ids_json: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="requested",
        server_default="requested")
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('requested','authorized','running','completed',"
            "'partial','failed','blocked','cancelled')",
            name="ck_sec_config_run_status"),
    )


class SecurityConfigFinding(Base):
    """A configuration/exposure check result for an inventory asset.

    One row per (project, asset, check) — re-assessment refreshes the
    row; ``run_id``/``checked_at`` point at the latest assessment."""

    __tablename__ = "security_config_findings"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="CASCADE"),
        nullable=False, index=True)
    run_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_config_assessment_runs.id",
                   ondelete="SET NULL"),
        nullable=True, index=True)
    check_id: Mapped[str] = mapped_column(String(80), nullable=False)
    check_title: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    result: Mapped[str] = mapped_column(
        String(24), nullable=False, default="unable_to_verify",
        server_default="unable_to_verify")
    severity: Mapped[str] = mapped_column(
        String(12), nullable=False, default="info",
        server_default="info")
    confidence: Mapped[str] = mapped_column(
        String(10), nullable=False, default="low",
        server_default="low")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open",
        server_default="open")
    suppression_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    remediation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    method: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True)
    checked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "result IN ('passed','failed','warning','not_applicable',"
            "'unable_to_verify')",
            name="ck_sec_config_result"),
        CheckConstraint(
            "confidence IN ('high','medium','low')",
            name="ck_sec_config_confidence"),
        CheckConstraint(
            "status IN ('open','acknowledged','resolved','false_positive')",
            name="ck_sec_config_status"),
        CheckConstraint(
            "severity IN ('critical','high','medium','low','info')",
            name="ck_sec_config_severity"),
        UniqueConstraint("project_id", "asset_id", "check_id",
                         name="uq_sec_config_finding_dedup"),
        Index("ix_sec_config_result", "project_id", "result"),
        Index("ix_sec_config_check", "project_id", "check_id"),
    )


class SecurityThreatSyncRun(Base):
    """One threat-intelligence ingestion + correlation run (Stage 14.5).

    Unlike target assessments, a sync never contacts authorized assets —
    it fetches *public* threat feeds and correlates them against
    inventory that was already authorized/discovered. It therefore has
    no scope/assessment gate, but still honours the project kill switch
    and records audit events.
    """

    __tablename__ = "security_threat_sync_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True, index=True)
    feeds_json: Mapped[Optional[list[Any]]] = mapped_column(
        JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="requested",
        server_default="requested")
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str] = mapped_column(
        String(120), default="system", server_default="system",
        nullable=False)
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('requested','running','completed','partial',"
            "'failed','blocked','cancelled')",
            name="ck_sec_threat_run_status"),
        Index("ix_sec_threat_run_project", "project_id", "created_at"),
    )


class SecurityThreatIndicator(Base):
    """Normalized indicator of compromise (IOC) ingested from a
    threat-intelligence feed.

    Feed content is untrusted input: values are normalized and
    truncated, raw payloads are stored sanitized and bounded, and
    nothing from a feed is ever executed. ``status`` tracks feed-side
    lifecycle: active → expired (past ``expires_at`` or not re-observed
    within the source TTL) / revoked (feed withdrew it).
    """

    __tablename__ = "security_threat_indicators"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    indicator_type: Mapped[str] = mapped_column(
        String(20), nullable=False)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    source_ref: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True)
    confidence: Mapped[str] = mapped_column(
        String(10), nullable=False, default="medium",
        server_default="medium")
    context_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    raw_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active",
        server_default="active")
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
            "indicator_type IN ('ip','domain','url','hash','cve','other')",
            name="ck_sec_threat_ind_type"),
        CheckConstraint(
            "confidence IN ('high','medium','low')",
            name="ck_sec_threat_ind_confidence"),
        CheckConstraint(
            "status IN ('active','expired','revoked')",
            name="ck_sec_threat_ind_status"),
        UniqueConstraint("project_id", "source", "indicator_type", "value",
                         name="uq_sec_threat_ind_dedup"),
        Index("ix_sec_threat_ind_project_type",
              "project_id", "indicator_type", "status"),
        Index("ix_sec_threat_ind_value", "project_id", "value"),
    )


class SecurityThreatAlert(Base):
    """Evidence-backed correlation between a threat indicator and
    project assets / vulnerability or configuration findings.

    ``match_type`` distinguishes direct matches (indicator equals an
    asset identifier or finding CVE), contextual associations (related
    domain/IP via inventory relationships) and weak matches (indicator
    type cannot be tied to a specific asset). Alerts never assert that
    an asset *is* compromised — they report that defensive intelligence
    matched authorized infrastructure.
    """

    __tablename__ = "security_threat_alerts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    indicator_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_threat_indicators.id", ondelete="CASCADE"),
        nullable=False, index=True)
    asset_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="SET NULL"),
        nullable=True, index=True)
    finding_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_findings.id", ondelete="SET NULL"),
        nullable=True, index=True)
    component_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_software_components.id",
                   ondelete="SET NULL"),
        nullable=True)
    match_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="weak",
        server_default="weak")
    severity: Mapped[str] = mapped_column(
        String(12), nullable=False, default="medium",
        server_default="medium")
    confidence: Mapped[str] = mapped_column(
        String(10), nullable=False, default="medium",
        server_default="medium")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open",
        server_default="open")
    suppression_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    run_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_threat_sync_runs.id", ondelete="SET NULL"),
        nullable=True, index=True)
    dedup_key: Mapped[str] = mapped_column(
        String(80), nullable=False)
    acknowledged_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "match_type IN ('direct','contextual','weak')",
            name="ck_sec_threat_alert_match"),
        CheckConstraint(
            "confidence IN ('high','medium','low')",
            name="ck_sec_threat_alert_confidence"),
        CheckConstraint(
            "status IN ('open','acknowledged','suppressed','resolved',"
            "'false_positive')",
            name="ck_sec_threat_alert_status"),
        CheckConstraint(
            "severity IN ('critical','high','medium','low','info')",
            name="ck_sec_threat_alert_severity"),
        UniqueConstraint("project_id", "dedup_key",
                         name="uq_sec_threat_alert_dedup"),
        Index("ix_sec_threat_alert_status", "project_id", "status"),
        Index("ix_sec_threat_alert_severity", "project_id", "severity"),
    )


class SecurityRiskSyncRun(Base):
    """One risk-prioritization pass over vulnerability, configuration
    and threat-correlation findings (Stage 14.6).

    A risk sync never contacts targets or feeds — it re-reads findings
    already produced by authorized assessments and recomputes explainable
    risk scores. Honors the project kill switch and audit trail.
    """

    __tablename__ = "security_risk_sync_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="requested",
        server_default="requested")
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str] = mapped_column(
        String(120), default="system", server_default="system",
        nullable=False)
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('requested','running','completed','partial',"
            "'failed','blocked','cancelled')",
            name="ck_sec_risk_run_status"),
        Index("ix_sec_risk_run_project", "project_id", "created_at"),
    )


class SecurityRiskItem(Base):
    """Unified, explainably-scored remediation item (Stage 14.6).

    Normalizes one open issue from vulnerability findings, configuration
    findings or threat-correlation findings while preserving the source
    identity (``source_type`` + ``source_id``) and evidence. ``score``
    is produced by a versioned, deterministic function — ``factors_json``
    exposes every contribution and ``score_version`` pins the algorithm.
    ``severity``/``confidence``/``business_impact`` stay separate axes;
    a missing input contributes zero and is listed under ``missing`` —
    scores are never inflated by absent information.
    """

    __tablename__ = "security_risk_items"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    source_id: Mapped[str] = mapped_column(String(36), nullable=False)
    asset_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="SET NULL"),
        nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(
        String(12), nullable=False, default="unknown",
        server_default="unknown")
    confidence: Mapped[str] = mapped_column(
        String(10), nullable=False, default="low",
        server_default="low")
    business_impact: Mapped[Optional[str]] = mapped_column(
        String(12), nullable=True)
    score: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default="0")
    band: Mapped[str] = mapped_column(
        String(12), nullable=False, default="info",
        server_default="info")
    score_version: Mapped[str] = mapped_column(
        String(20), nullable=False, default="risk-v1",
        server_default="risk-v1")
    factors_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    recommendation_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open",
        server_default="open")
    status_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    resolution_ref: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    status_changed_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    status_changed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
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
            "source_type IN ('vuln_finding','config_finding',"
            "'threat_alert')",
            name="ck_sec_risk_item_source"),
        CheckConstraint(
            "confidence IN ('high','medium','low')",
            name="ck_sec_risk_item_confidence"),
        CheckConstraint(
            "severity IN ('critical','high','medium','low','info',"
            "'unknown','none')",
            name="ck_sec_risk_item_severity"),
        CheckConstraint(
            "band IN ('critical','high','medium','low','info')",
            name="ck_sec_risk_item_band"),
        CheckConstraint(
            "status IN ('open','accepted','in_progress','resolved',"
            "'risk_accepted','false_positive','reopened')",
            name="ck_sec_risk_item_status"),
        CheckConstraint(
            "business_impact IS NULL OR business_impact IN "
            "('critical','high','medium','low')",
            name="ck_sec_risk_item_impact"),
        UniqueConstraint("project_id", "source_type", "source_id",
                         name="uq_sec_risk_item_dedup"),
        Index("ix_sec_risk_item_band", "project_id", "band"),
        Index("ix_sec_risk_item_status", "project_id", "status"),
        Index("ix_sec_risk_item_asset", "project_id", "asset_id"),
    )


class SecurityRiskItemEvent(Base):
    """Append-only remediation status history for a risk item."""

    __tablename__ = "security_risk_item_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    item_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_risk_items.id", ondelete="CASCADE"),
        nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    from_status: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    resolution_ref: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_sec_risk_event_item", "item_id", "created_at"),
    )


# ── Stage 14.7: security monitoring & incident intelligence ───────────────


class SecurityMonitorRun(Base):
    """One defensive monitoring pass over persisted security state.

    Runs diff the current observation snapshot (inventory, DNS/TLS
    probe, software, vulnerability/config/threat findings, risk items)
    against the previous completed run and emit deduplicated security
    events for meaningful changes. ``snapshot_json`` stores the full
    per-dimension observation map so the next run can diff against it.
    Temporary source failures mark a dimension ``error`` — they never
    produce disappearance events.
    """

    __tablename__ = "security_monitor_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    trigger: Mapped[str] = mapped_column(
        String(12), nullable=False, default="manual",
        server_default="manual")
    schedule_name: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True)
    # {"scope_id": ..., "dimensions": [...], "asset_limit": int}
    config_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="requested", server_default="requested",
        nullable=False)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    snapshot_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str] = mapped_column(
        String(100), nullable=False, default="system",
        server_default="system")
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "trigger IN ('manual','scheduled','workflow')",
            name="ck_sec_monitor_trigger"),
        CheckConstraint(
            "status IN ('requested','authorized','running','completed',"
            "'partial','failed','blocked','cancelled')",
            name="ck_sec_monitor_status"),
        Index("ix_sec_monitor_project_created",
              "project_id", "created_at"),
        Index("ix_sec_monitor_active",
              "project_id", "status"),
    )


class SecurityMonitorEvent(Base):
    """A deduplicated defensive security event / alert.

    ``dedup_key`` identifies the underlying condition (e.g.
    ``vuln_confirmed:<finding_id>``). While an open/acknowledged event
    exists for a key, repeats only bump ``occurrences``/
    ``last_seen_at`` — alert history is preserved, not duplicated.
    """

    __tablename__ = "security_monitor_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    run_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_monitor_runs.id", ondelete="SET NULL"),
        nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(12), nullable=False, default="info",
        server_default="info")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    asset_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_inventory_assets.id", ondelete="SET NULL"),
        nullable=True, index=True)
    refs_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    dedup_key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open",
        server_default="open")
    occurrences: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1")
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    acknowledged_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "severity IN ('critical','high','medium','low','info')",
            name="ck_sec_mon_event_severity"),
        CheckConstraint(
            "status IN ('open','acknowledged','resolved')",
            name="ck_sec_mon_event_status"),
        # at most one live (open/acknowledged) event per dedup key —
        # resolved events may recur as new rows
        Index(
            "uq_sec_mon_event_live_dedup",
            "project_id", "dedup_key",
            unique=True,
            postgresql_where=text(
                "status IN ('open','acknowledged')"),
            sqlite_where=text("status IN ('open','acknowledged')"),
        ),
        Index("ix_sec_mon_event_status", "project_id", "status"),
        Index("ix_sec_mon_event_type", "project_id", "event_type"),
    )


class SecurityIncident(Base):
    """A security incident record aggregating events, findings and
    assets under investigation.

    Creating an incident records that an operator is investigating —
    it never asserts confirmed compromise. ``related_json`` carries
    typed references (``asset_ids``, ``finding_ids``, ``event_ids``,
    ``risk_item_ids``) resolved at read time.
    """

    __tablename__ = "security_incidents"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(12), nullable=False, default="medium",
        server_default="medium")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open",
        server_default="open")
    owner: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    related_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    resolution_notes: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    resolved_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    closed_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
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
            "severity IN ('critical','high','medium','low','info')",
            name="ck_sec_incident_severity"),
        CheckConstraint(
            "status IN ('open','investigating','contained','resolved',"
            "'closed')",
            name="ck_sec_incident_status"),
        Index("ix_sec_incident_status", "project_id", "status"),
        Index("ix_sec_incident_created", "project_id", "created_at"),
    )


class SecurityIncidentEvent(Base):
    """Append-only timeline entry for an incident (notes, status
    changes, evidence, assignments, links)."""

    __tablename__ = "security_incident_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_incidents.id", ondelete="CASCADE"),
        nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    actor: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "kind IN ('created','status_change','note','evidence',"
            "'assignment','link','resolution')",
            name="ck_sec_incident_event_kind"),
        Index("ix_sec_incident_event_timeline",
              "incident_id", "created_at"),
    )



# ── Stage 14.8 — autonomous defensive operations & acceptance ─────────────


class SecurityAutonomyPolicy(Base):
    """Per-project bounded-autonomy policy.

    ``level``: manual (every run human-initiated), assisted (UGA may
    recommend next operations; runs still human-approved),
    pre_authorized (UGA may run explicitly permitted bounded steps
    without a fresh human request — anything outside still requires a
    SecurityApproval).
    """

    __tablename__ = "security_autonomy_policies"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False)
    level: Mapped[str] = mapped_column(
        String(20), default="manual", server_default="manual",
        nullable=False)
    # step names permitted to run without per-step approval under
    # pre_authorized; empty/None = all registered non-intrusive steps
    allowed_steps_json: Mapped[Optional[list[str]]] = mapped_column(
        JSON, nullable=True)
    # bounded limits enforced on autonomous runs
    limits_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    updated_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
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
            "level IN ('manual','assisted','pre_authorized')",
            name="ck_sec_autonomy_level"),
        Index("uq_sec_autonomy_project", "project_id", unique=True),
    )


class SecurityApproval(Base):
    """Explicit human approval for elevated security actions.

    Approvals are never inferred: each row binds one approval_type to
    a payload, has an expiry, and records who decided.
    """

    __tablename__ = "security_approvals"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    approval_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending",
        nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    payload_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    requested_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
    decided_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    decision_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "approval_type IN ('scope_expansion','new_method',"
            "'limit_increase','risk_acceptance','intrusive_action',"
            "'external_change')",
            name="ck_sec_approval_type"),
        CheckConstraint(
            "status IN ('pending','approved','rejected','expired')",
            name="ck_sec_approval_status"),
        Index("ix_sec_approval_project_status",
              "project_id", "status"),
    )


class SecurityWorkflow(Base):
    """An orchestrated defensive workflow — chains the Stage 14.2–14.7
    services (discovery, vuln intel, config assessment, threat
    correlation, risk, monitoring, report) inside one auditable,
    cancellable job."""

    __tablename__ = "security_workflows"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("security_authorization_scopes.id", ondelete="SET NULL"),
        nullable=True)
    name: Mapped[str] = mapped_column(
        String(200), nullable=False, default="defensive-workflow",
        server_default="defensive-workflow")
    autonomy_level: Mapped[str] = mapped_column(
        String(20), nullable=False, default="manual",
        server_default="manual")
    steps_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list)
    params_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending",
        nullable=False)
    current_step: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True)
    stats_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    report_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    requested_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
    cancel_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    cancel_requested_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "status IN ('pending','running','awaiting_approval',"
            "'completed','partial','failed','blocked','cancelled')",
            name="ck_sec_workflow_status"),
        CheckConstraint(
            "autonomy_level IN ('manual','assisted','pre_authorized')",
            name="ck_sec_workflow_autonomy"),
        Index("ix_sec_workflow_project_status",
              "project_id", "status"),
    )


class SecurityWorkflowStep(Base):
    """One step inside a workflow — links to the underlying stage run
    (discovery/vuln/config/threat/risk/monitor) for provenance."""

    __tablename__ = "security_workflow_steps"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workflow_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("security_workflows.id", ondelete="CASCADE"),
        nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    step: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending",
        nullable=False)
    run_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    run_type: Mapped[Optional[str]] = mapped_column(
        String(60), nullable=True)
    detail_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','partial',"
            "'blocked','skipped','failed','awaiting_approval',"
            "'cancelled')",
            name="ck_sec_wfstep_status"),
        Index("uq_sec_wfstep", "workflow_id", "seq", unique=True),
    )


class SecurityReport(Base):
    """Generated defensive security report — verified facts,
    potential findings and unknowns kept distinct, with provenance
    back to the underlying runs."""

    __tablename__ = "security_reports"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    workflow_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    title: Mapped[str] = mapped_column(
        String(200), nullable=False, default="Security report",
        server_default="Security report")
    status: Mapped[str] = mapped_column(
        String(20), default="final", server_default="final",
        nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False, default=dict)
    generated_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="system",
        server_default="system")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','final')", name="ck_sec_report_status"),
        Index("ix_sec_report_project", "project_id", "created_at"),
    )


# ── Stage 15.2: Cross-product security & data boundaries ─────────────────

class PortfolioSharePolicy(Base):
    """Per-project sharing policy for cross-product intelligence.

    Absence of a row means nothing is shared. 'share_kinds' lists the
    knowledge kinds the project allows other projects to read.
    """

    __tablename__ = "portfolio_share_policies"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    share_kinds: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False, default=list, server_default="[]")
    updated_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)


class PortfolioSharedKnowledge(Base):
    """Sanitized reusable knowledge explicitly published by a project.

    Content is validated at publish time — raw PII, credentials and
    private project records are rejected before persistence.
    """

    __tablename__ = "portfolio_shared_knowledge"

    SHARE_KINDS = ("insight", "metric", "playbook", "learning")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    published_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="default",
        server_default="default")
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "kind IN ('insight','metric','playbook','learning')",
            name="ck_portfolio_knowledge_kind"),
        Index("ix_portfolio_knowledge_project", "project_id", "created_at"),
    )


class PortfolioAccessAudit(Base):
    """Append-only audit of cross-project access and knowledge sharing."""

    __tablename__ = "portfolio_access_audit"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_owner: Mapped[str] = mapped_column(
        String(120), nullable=False)
    actor_project_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    target_project_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    resource: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    details_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False, index=True)

    __table_args__ = (
        Index("ix_portfolio_audit_target", "target_project_id", "created_at"),
    )


# ── Stage 15.3: Universal knowledge & experience sharing ─────────────────

class ReusableKnowledgeItem(Base):
    """Reusable knowledge extracted from project experience (Stage 15.3).

    Lifecycle: proposed -> validated -> deprecated | rejected.
    Only 'validated' items are discoverable across projects, and only
    when the source project's share policy permits the mapped kind.
    Distinct from Stage 6 project-scoped KnowledgeItem.
    """

    __tablename__ = "reusable_knowledge_items"

    KINDS = (
        "learning", "experiment_outcome", "conversion",
        "campaign_experiment", "prospect_pattern", "operational",
    )
    STATUSES = ("proposed", "validated", "deprecated", "rejected")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    context_tags: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False, default=list, server_default="[]")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="proposed",
        server_default="proposed")
    confidence: Mapped[float] = mapped_column(
        Numeric(3, 2), nullable=False, default=0.4, server_default="0.4")
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1")
    supersedes_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    dedup_key: Mapped[str] = mapped_column(String(64), nullable=False)
    provenance_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    extracted_by: Mapped[str] = mapped_column(
        String(20), nullable=False, default="deterministic",
        server_default="deterministic")
    validated_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    validated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    status_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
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
            "kind IN ('learning','experiment_outcome','conversion',"
            "'campaign_experiment','prospect_pattern','operational')",
            name="ck_reusable_knowledge_kind"),
        CheckConstraint(
            "status IN ('proposed','validated','deprecated','rejected')",
            name="ck_reusable_knowledge_status"),
        UniqueConstraint(
            "source_project_id", "dedup_key", "version",
            name="uq_reusable_knowledge_dedup_version"),
        Index("ix_reusable_knowledge_status", "status", "kind"),
    )


# ── Stage 15.4: Cross-product pattern recognition ────────────────────────

class PortfolioPattern(Base):
    """Cross-project pattern identified from reusable knowledge.

    Deterministic clustering of validated ReusableKnowledgeItems across
    projects. Requires >=2 distinct source projects; confidence grows
    with evidence. Re-analysis updates in place (signature dedup).
    """

    __tablename__ = "portfolio_patterns"

    TYPES = (
        "repeated_success", "repeated_failure", "audience_similarity",
        "acquisition_opportunity", "retention_pattern",
        "conversion_bottleneck", "operational_inefficiency",
        "repeated_pattern",
    )
    STATUSES = ("proposed", "validated", "rejected", "deprecated")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    pattern_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    signature: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="proposed",
        server_default="proposed")
    confidence: Mapped[float] = mapped_column(
        Numeric(3, 2), nullable=False, default=0.3, server_default="0.3")
    scope: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unverified",
        server_default="unverified")
    applicability_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    project_ids: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False, default=list, server_default="[]")
    item_ids: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False, default=list, server_default="[]")
    analysis_run: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1")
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
            "pattern_type IN ('repeated_success','repeated_failure',"
            "'audience_similarity','acquisition_opportunity',"
            "'retention_pattern','conversion_bottleneck',"
            "'operational_inefficiency','repeated_pattern')",
            name="ck_portfolio_patterns_type"),
        CheckConstraint(
            "status IN ('proposed','validated','rejected','deprecated')",
            name="ck_portfolio_patterns_status"),
        CheckConstraint(
            "scope IN ('universal','industry_specific','project_specific',"
            "'unverified')",
            name="ck_portfolio_patterns_scope"),
        UniqueConstraint("signature", name="uq_portfolio_patterns_sig"),
        Index("ix_portfolio_patterns_status", "status", "pattern_type"),
    )


# ── Stage 15.5: Intelligent strategy transfer ────────────────────────────

class StrategyTransfer(Base):
    """Adaptation of validated cross-product knowledge/strategy from a
    source project to a destination project.

    A transfer is a RECOMMENDATION, never an executable action. It must be
    explicitly approved before any destination strategy is drafted, and
    even then the draft flows through existing Stage 7/11 approval gates.
    """

    __tablename__ = "strategy_transfers"

    STATUSES = ("proposed", "approved", "rejected", "expired")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    dest_project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="proposed",
        server_default="proposed")
    suitability: Mapped[float] = mapped_column(
        Numeric(3, 2), nullable=False, default=0.0, server_default="0.0")
    factors_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    recommendation_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_strategy_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    outcome_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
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
            "status IN ('proposed','approved','rejected','expired')",
            name="ck_strategy_transfers_status"),
        Index("ix_strategy_transfers_dest", "dest_project_id", "status"),
    )


# ── Stage 15.7: Multi-product planning & orchestration ───────────────────

class OrchestrationRun(Base):
    """Portfolio-level orchestration run coordinating project-scoped steps
    through the existing job/worker infrastructure."""

    __tablename__ = "orchestration_runs"

    STATUSES = (
        "planned", "running", "paused", "completed",
        "partial", "failed", "cancelled",
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner: Mapped[str] = mapped_column(String(120), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="planned",
        server_default="planned")
    idempotency_key: Mapped[Optional[str]] = mapped_column(
        String(80), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "status IN ('planned','running','paused','completed',"
            "'partial','failed','cancelled')",
            name="ck_orchestration_runs_status"),
        UniqueConstraint("owner", "idempotency_key",
                         name="uq_orch_run_idem"),
        Index("ix_orch_runs_owner_status", "owner", "status"),
    )


class OrchestrationStep(Base):
    """One project-scoped unit of work inside an orchestration run.

    Executed via the existing Job queue (job_type='orchestration.step'),
    so worker recovery, retries and audit come for free.
    """

    __tablename__ = "orchestration_steps"

    ACTIONS = ("knowledge.extract", "portfolio.assess", "noop.verify")
    STATUSES = (
        "pending", "running", "completed", "failed",
        "skipped", "cancelled",
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("orchestration_runs.id", ondelete="CASCADE"),
        nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    depends_on: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False, default=list, server_default="[]")
    priority: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0")
    deadline: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    required_capability: Mapped[Optional[str]] = mapped_column(
        String(60), nullable=True)
    requires_approval: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending",
        server_default="pending")
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    payload_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    result_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expected_outcome: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    risk: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "action IN ('knowledge.extract','portfolio.assess','noop.verify')",
            name="ck_orch_steps_action"),
        CheckConstraint(
            "status IN ('pending','running','completed','failed',"
            "'skipped','cancelled')",
            name="ck_orch_steps_status"),
        UniqueConstraint("run_id", "seq", name="uq_orch_step_seq"),
        Index("ix_orch_steps_run_status", "run_id", "status"),
    )


# ── Stage 15.8: Governed cross-product execution ─────────────────────────

class OrchestrationApproval(Base):
    """Human approval gate for governed orchestration steps.

    A step with requires_approval=True cannot dispatch until an
    'approved' approval row exists for it. Denial/expy skips the step.
    """

    __tablename__ = "orchestration_approvals"

    STATUSES = ("pending", "approved", "denied", "expired")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    step_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("orchestration_steps.id", ondelete="CASCADE"),
        nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("orchestration_runs.id", ondelete="CASCADE"),
        nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    expected_cost: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 4), nullable=True)
    risks_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    scope_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending",
        server_default="pending")
    decided_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','denied','expired')",
            name="ck_orch_approvals_status"),
        Index("ix_orch_approvals_step", "step_id", "status"),
    )


class OrchestrationControl(Base):
    """Singleton global control for the orchestration engine.

    key='global' row holds paused/execution_disabled flags — a global
    kill that never bypasses project-level restrictions (steps still
    revalidate their own scope/permissions when they run).
    """

    __tablename__ = "orchestration_controls"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    paused: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    execution_disabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)


# ── Stage 16: Advanced Autonomy & Permission Intelligence ─────────────────


class AutonomyConfig(Base):
    """Project-level autonomy configuration.

    Defines which autonomy levels are allowed for different action
    categories. Most restrictive applicable permission wins.
    """

    __tablename__ = "autonomy_configs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Global autonomy level for this project (A/B/C)
    global_level: Mapped[str] = mapped_column(
        String(10), nullable=False, default="A",
        server_default="A")
    # Action category -> autonomy level mapping
    # e.g., {"research": "A", "analysis": "A", "external_action": "C"}
    action_levels_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False,
        default=dict)
    # Individual action overrides
    # e.g., {"send_email": "C", "publish_post": "C"}
    action_overrides_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False,
        default=dict)
    # Resource limits
    daily_budget_usd: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 4), nullable=True)
    monthly_budget_usd: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 4), nullable=True)
    max_concurrent_actions: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default="5")
    max_actions_per_hour: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default="100")
    max_execution_time_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3600, server_default="3600")
    max_retries: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3")
    # Approval requirements
    require_approval_for_external: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
    require_approval_for_financial: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
    require_approval_for_destructive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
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
        UniqueConstraint("project_id", name="uq_autonomy_config_project"),
        CheckConstraint(
            "global_level IN ('A','B','C')",
            name="ck_autonomy_config_level"),
    )


class AutonomyDecision(Base):
    """Complete autonomous decision record.

    Persists the full decision-making process for audit and learning.
    """

    __tablename__ = "autonomy_decisions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Requesting agent/system
    requesting_agent: Mapped[str] = mapped_column(
        String(100), nullable=False)
    # Requested action details
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    action_category: Mapped[str] = mapped_column(String(50), nullable=False)
    action_description: Mapped[str] = mapped_column(Text, nullable=False)
    action_payload_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Technical feasibility assessment
    technical_feasible: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True)
    technical_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Authorization assessment
    authorized: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)
    authorization_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    # Risk assessment
    risk_score: Mapped[float] = mapped_column(
        Numeric(5, 4), nullable=False, default=0.0)
    risk_classification: Mapped[str] = mapped_column(
        String(20), nullable=False, default="low")
    risk_factors_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Autonomy level applied
    autonomy_level: Mapped[str] = mapped_column(
        String(10), nullable=False)
    # Approval reference (if required)
    approval_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    approval_status: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    # Resource allocation
    resource_reservation_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    estimated_cost: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 4), nullable=True)
    actual_cost: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 4), nullable=True)
    # Final decision
    decision: Mapped[str] = mapped_column(
        String(20), nullable=False)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False)
    # Execution result
    execution_status: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True)
    execution_result_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    execution_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Timestamps
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    executed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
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
            "autonomy_level IN ('A','B','C')",
            name="ck_autonomy_decision_level"),
        CheckConstraint(
            "decision IN ('approved','denied','pending_approval','executed','failed','cancelled')",
            name="ck_autonomy_decision_status"),
        CheckConstraint(
            "risk_classification IN ('low','medium','high','critical')",
            name="ck_autonomy_risk_class"),
        Index("ix_autonomy_decisions_project", "project_id", "created_at"),
        Index("ix_autonomy_decisions_status", "project_id", "decision"),
        Index("ix_autonomy_decisions_agent", "requesting_agent"),
    )


class ResourceReservation(Base):
    """Resource governor reservation for concurrency-safe resource allocation."""

    __tablename__ = "resource_reservations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    decision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("autonomy_decisions.id", ondelete="CASCADE"),
        nullable=False)
    # Resource types: budget, api_calls, concurrent_slots, execution_time
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    # Status: reserved, committed, released, expired
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="reserved")
    # Idempotency
    idempotency_key: Mapped[str] = mapped_column(
        String(100), nullable=False)
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    released_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_resource_res_idem"),
        CheckConstraint(
            "resource_type IN ('budget','api_calls','concurrent_slots','execution_time','rate_limit')",
            name="ck_resource_type"),
        CheckConstraint(
            "status IN ('reserved','committed','released','expired')",
            name="ck_resource_status"),
        Index("ix_resource_res_project", "project_id", "status"),
        Index("ix_resource_res_type", "resource_type", "status"),
    )


class ApprovalRequest(Base):
    """Approval request for autonomous actions requiring human authorization."""

    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    decision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("autonomy_decisions.id", ondelete="CASCADE"),
        nullable=False)
    # Request details
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    action_description: Mapped[str] = mapped_column(Text, nullable=False)
    risk_score: Mapped[float] = mapped_column(
        Numeric(5, 4), nullable=False)
    risk_classification: Mapped[str] = mapped_column(
        String(20), nullable=False)
    # Approval scope
    approval_scope_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Status: pending, approved, rejected, expired, revoked
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending")
    # Decision
    decided_by: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Expiration
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    # Concurrent approval protection
    approval_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1)
    # Timestamps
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
            "status IN ('pending','approved','rejected','expired','revoked')",
            name="ck_approval_status"),
        CheckConstraint(
            "risk_classification IN ('low','medium','high','critical')",
            name="ck_approval_risk_class"),
        Index("ix_approval_requests_project", "project_id", "status"),
        Index("ix_approval_requests_decision", "decision_id"),
        Index("ix_approval_requests_expires", "expires_at"),
    )


# ── Stage 17: Advanced Boundary & Loophole Intelligence ───────────────────


class PolicyDocument(Base):
    """Uploaded policy/contract/terms document for analysis."""

    __tablename__ = "policy_documents"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Document metadata
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    document_type: Mapped[str] = mapped_column(
        String(50), nullable=False,
        default="policy")  # policy, contract, terms, technical_spec, usage_rules
    source_url: Mapped[Optional[str]] = mapped_column(
        String(1000), nullable=True)
    source_name: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    # Content storage
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Analysis status
    analysis_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending")
    analysis_completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    # Timestamps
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
            "document_type IN ('policy','contract','terms','technical_spec','usage_rules','permission_doc','operational_req')",
            name="ck_policy_doc_type"),
        CheckConstraint(
            "analysis_status IN ('pending','analyzing','completed','failed')",
            name="ck_policy_doc_status"),
        Index("ix_policy_docs_project", "project_id", "created_at"),
    )


class ExtractedRule(Base):
    """Rule/restriction/definition extracted from a policy document."""

    __tablename__ = "extracted_rules"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("policy_documents.id", ondelete="CASCADE"),
        nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Rule classification
    rule_type: Mapped[str] = mapped_column(
        String(50), nullable=False)  # rule, restriction, definition, exception, condition, scope, dependency
    # Content
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    # Context
    section: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    paragraph: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Analysis
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    ambiguity_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    requires_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)
    # Relationships
    related_rules_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "rule_type IN ('rule','restriction','definition','exception','condition','scope','dependency','permission_req')",
            name="ck_extracted_rule_type"),
        Index("ix_extracted_rules_doc", "document_id", "rule_type"),
        Index("ix_extracted_rules_project", "project_id", "created_at"),
    )


class Capability(Base):
    """Individual capability in the capability graph."""

    __tablename__ = "capabilities"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Capability definition
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    # Technical details
    inputs_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    outputs_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    dependencies_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    preconditions_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    restrictions_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    permissions_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    resources_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    side_effects_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Status
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True)
    # Timestamps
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
        Index("ix_capabilities_project", "project_id", "category"),
        Index("ix_capabilities_active", "project_id", "is_active"),
    )


class CapabilityCombination(Base):
    """Analyzed combination of capabilities."""

    __tablename__ = "capability_combinations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Component capabilities
    capability_ids_json: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False)
    # Analysis results
    combined_name: Mapped[str] = mapped_column(String(300), nullable=False)
    combined_description: Mapped[str] = mapped_column(Text, nullable=False)
    expected_outcome: Mapped[str] = mapped_column(Text, nullable=False)
    # Technical assessment
    technical_feasible: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)
    technical_limitations_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    required_conditions_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Authorization assessment
    authorization_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="unclear")
    applicable_rules_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    permission_requirements_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    requires_human_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True)
    # Confidence and classification
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    permission_level: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unclear")
    # Status
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="analyzed")
    # Timestamps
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
            "authorization_status IN ('permitted','restricted','unclear','prohibited','requires_review')",
            name="ck_combination_auth_status"),
        CheckConstraint(
            "permission_level IN ('explicitly_permitted','unclear','technically_possible_contrary','clearly_prohibited')",
            name="ck_combination_perm_level"),
        CheckConstraint(
            "status IN ('analyzed','validated','rejected','needs_review')",
            name="ck_combination_status"),
        Index("ix_capability_combos_project", "project_id", "created_at"),
    )


class AdversarialAnalysis(Base):
    """Adversarial reasoning analysis of rules and constraints."""

    __tablename__ = "adversarial_analyses"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    document_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("policy_documents.id", ondelete="SET NULL"),
        nullable=True)
    constraint_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("business_constraints.id", ondelete="SET NULL"),
        nullable=True)
    # Analysis results
    analysis_type: Mapped[str] = mapped_column(
        String(50), nullable=False)
    # Findings
    findings_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False)
    # Quality metrics
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    evidence_refs_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    contradictions_found: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0)
    ambiguities_found: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0)
    # Status
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="completed")
    requires_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "analysis_type IN ('alternative_interpretation','assumption_challenge','boundary_exploration','combination_analysis','contradiction_detection')",
            name="ck_adversarial_type"),
        Index("ix_adversarial_project", "project_id", "created_at"),
    )


# ── Learning Engine Models ────────────────────────────────────────────────


# ── Learning Engine Models ────────────────────────────────────────────────


class TaskEvaluation(Base):
    """Unified evaluation record for tasks/actions."""
    __tablename__ = "task_evaluations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    evaluation_type: Mapped[str] = mapped_column(String(50), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    target_type: Mapped[str] = mapped_column(String(50), nullable=False)
    objective_metrics_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False)
    qualitative_metrics_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    overall_score: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    evaluator_type: Mapped[str] = mapped_column(String(50), nullable=False)
    evaluation_version: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_task_evals_project_type", "project_id", "evaluation_type"),
        Index("ix_task_evals_target", "target_id", "target_type"),
        CheckConstraint(
            "evaluation_type IN ('job','action','experiment','reflection','prompt_test','tool_test')",
            name="ck_task_evals_type"),
        CheckConstraint(
            "evaluator_type IN ('deterministic','llm_judge','hybrid','manual')",
            name="ck_task_evals_evaluator"),
    )


class Reflection(Base):
    """Post-task reflection record."""
    __tablename__ = "reflections"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    trigger_type: Mapped[str] = mapped_column(String(50), nullable=False)
    trigger_id: Mapped[str] = mapped_column(String(36), nullable=False)
    expected_outcome: Mapped[str] = mapped_column(Text, nullable=False)
    actual_outcome: Mapped[str] = mapped_column(Text, nullable=False)
    success_factors_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    failure_causes_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    incorrect_assumptions_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    improvement_opportunities_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    reusable_lessons_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    uncertainties_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    is_proven_cause: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending")
    learning_record_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("learning_records.id", ondelete="SET NULL"),
        nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    processed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_reflections_project_trigger", "project_id", "trigger_type"),
        Index("ix_reflections_status", "project_id", "status"),
        CheckConstraint(
            "trigger_type IN ('job_completion','experiment_end','manual','scheduled')",
            name="ck_reflections_trigger"),
        CheckConstraint(
            "status IN ('pending','processing','completed','failed')",
            name="ck_reflections_status"),
    )


class PromptTemplate(Base):
    """Version-controlled prompt template."""
    __tablename__ = "prompt_templates"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    template_type: Mapped[str] = mapped_column(String(50), nullable=False)
    active_version_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active")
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
        UniqueConstraint("project_id", "name", name="uq_prompt_project_name"),
        CheckConstraint(
            "template_type IN ('system','task','evaluation','reflection','tool_generation','custom')",
            name="ck_prompt_template_type"),
        CheckConstraint(
            "status IN ('active','deprecated','testing','archived')",
            name="ck_prompt_template_status"),
    )


class PromptVersion(Base):
    """Immutable prompt version."""
    __tablename__ = "prompt_versions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    template_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prompt_templates.id", ondelete="CASCADE"),
        nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    variables_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    change_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    evaluation_score: Mapped[Optional[float]] = mapped_column(
        Numeric(5, 4), nullable=True)
    evaluation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_baseline: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_candidate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    activated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    deprecated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("template_id", "version_number", name="uq_prompt_version"),
        CheckConstraint(
            "status IN ('draft','testing','active','deprecated','rolled_back')",
            name="ck_prompt_version_status"),
        Index("ix_prompt_versions_template", "template_id", "version_number"),
    )


class ToolDefinition(Base):
    """Synthesized tool definition."""
    __tablename__ = "tool_definitions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    input_schema_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False)
    output_schema_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False)
    code_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False)
    required_scopes_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    sandbox_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True)
    test_results_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    test_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending")
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending")
    approved_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_tool_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("tool_definitions.id", ondelete="SET NULL"),
        nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft")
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
            "test_status IN ('pending','passed','failed','skipped')",
            name="ck_tool_test_status"),
        CheckConstraint(
            "approval_status IN ('pending','approved','rejected','revoked')",
            name="ck_tool_approval_status"),
        CheckConstraint(
            "status IN ('draft','testing','approved','active','deprecated','disabled','rolled_back')",
            name="ck_tool_status"),
    )


class ImprovementCycle(Base):
    """Controlled improvement cycle tracking."""
    __tablename__ = "improvement_cycles"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    improvement_type: Mapped[str] = mapped_column(String(50), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    target_type: Mapped[str] = mapped_column(String(50), nullable=False)
    baseline_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    candidate_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    baseline_score: Mapped[Optional[float]] = mapped_column(
        Numeric(5, 4), nullable=True)
    candidate_score: Mapped[Optional[float]] = mapped_column(
        Numeric(5, 4), nullable=True)
    improvement_delta: Mapped[Optional[float]] = mapped_column(
        Numeric(5, 4), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="evaluating")
    promoted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    promoted_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    rolled_back_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    rollback_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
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
            "improvement_type IN ('prompt','tool','strategy','configuration','custom')",
            name="ck_improvement_type"),
        CheckConstraint(
            "status IN ('evaluating','comparing','approved','promoted','monitoring','rolled_back','rejected')",
            name="ck_improvement_status"),
    )


class LearningEffectiveness(Base):
    """Tracks learning effectiveness metrics."""
    __tablename__ = "learning_effectiveness"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    measurement_type: Mapped[str] = mapped_column(String(50), nullable=False)
    measurement_target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    baseline_score: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    post_improvement_score: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    improvement_delta: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    evaluation_period_days: Mapped[int] = mapped_column(Integer, nullable=False)
    regression_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rollback_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    improvement_cost: Mapped[Optional[float]] = mapped_column(
        Numeric(10, 2), nullable=True)
    is_significant: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "measurement_type IN ('prompt','tool','strategy','process','custom')",
            name="ck_effectiveness_type"),
        Index("ix_effectiveness_project", "project_id", "measurement_type"),
    )


# ── Adaptive Cross-Product Learning Models ────────────────────────────────


class ProductComparison(Base):
    """Semantic comparison between two products/projects.

    Stores dimension-wise similarity scores with evidence.
    """
    __tablename__ = "product_comparisons"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    dest_project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Overall similarity
    overall_similarity: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    # Dimension scores
    business_model_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    industry_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    audience_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    goals_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    channels_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    pricing_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    constraints_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    capabilities_score: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    # Evidence and details
    dimension_details_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    missing_information_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    incompatibility_indicators_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Confidence
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    # Status
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="completed")
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("source_project_id", "dest_project_id", name="uq_product_comparison"),
        CheckConstraint(
            "status IN ('pending','completed','failed')",
            name="ck_product_comparison_status"),
        Index("ix_product_comparisons_source", "source_project_id", "created_at"),
        Index("ix_product_comparisons_dest", "dest_project_id", "created_at"),
    )


class StrategyAdaptation(Base):
    """Adapted strategy for destination product.

    Preserves original strategy and creates versioned adaptation.
    """
    __tablename__ = "strategy_adaptations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    dest_project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Original strategy reference
    original_strategy_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_knowledge_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("reusable_knowledge_items.id", ondelete="SET NULL"),
        nullable=True)
    # Adaptation details
    adapted_strategy_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False)
    adaptation_explanations_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    incompatible_assumptions_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    expected_outcomes_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    uncertainty_notes_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Transfer confidence
    transfer_confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    confidence_factors_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Classification
    transfer_classification: Mapped[str] = mapped_column(
        String(50), nullable=False, default="requires_review")
    # Status
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft")
    # Experiment link
    experiment_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("experiments.id", ondelete="SET NULL"),
        nullable=True)
    # Version
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_adaptation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("strategy_adaptations.id", ondelete="SET NULL"),
        nullable=True)
    # Timestamps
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
            "transfer_classification IN ('suitable_for_recommendation','eligible_for_controlled_experiment','requires_human_review','incompatible','insufficient_evidence')",
            name="ck_adaptation_classification"),
        CheckConstraint(
            "status IN ('draft','testing','approved','rejected','active','completed','failed')",
            name="ck_adaptation_status"),
        Index("ix_adaptations_source_dest", "source_project_id", "dest_project_id"),
        Index("ix_adaptations_status", "status", "transfer_classification"),
    )


class TransferOutcome(Base):
    """Outcome of a strategy transfer experiment.

    Tracks predicted vs actual results for learning.
    """
    __tablename__ = "transfer_outcomes"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    adaptation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategy_adaptations.id", ondelete="CASCADE"),
        nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Predicted vs actual
    predicted_suitability: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    actual_suitability: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    predicted_outcome: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    actual_outcome: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Analysis
    success_factors_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    failure_factors_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    context_differences_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Evaluation
    evaluation_score: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    # Status
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending")
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    evaluated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','evaluating','completed','failed')",
            name="ck_transfer_outcome_status"),
        Index("ix_transfer_outcomes_adaptation", "adaptation_id", "created_at"),
        Index("ix_transfer_outcomes_project", "project_id", "status"),
    )


class TransferLearning(Base):
    """Learned patterns from transfer outcomes.

    Improves future transfer recommendations based on actual results.
    """
    __tablename__ = "transfer_learnings"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Learning details
    learning_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # learning_type: success_pattern, failure_pattern, context_factor, assumption_validation
    source_adaptation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("strategy_adaptations.id", ondelete="SET NULL"),
        nullable=True)
    dest_project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # Content
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Confidence and validation
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    validation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="proposed")
    # Applicability
    applicable_to_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    validated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "learning_type IN ('success_pattern','failure_pattern','context_factor','assumption_validation','general')",
            name="ck_transfer_learning_type"),
        CheckConstraint(
            "validation_status IN ('proposed','validated','rejected','deprecated')",
            name="ck_transfer_learning_status"),
        Index("ix_transfer_learnings_project", "project_id", "validation_status"),
        Index("ix_transfer_learnings_dest", "dest_project_id", "learning_type"),
    )


class SecurityResearchCase(Base):
    """Research case for tracking security research activities."""

    __tablename__ = "security_research_cases"

    CASE_TYPES = (
        "vulnerability_research", "threat_hunting", "incident_response",
        "penetration_test", "security_audit", "forensic_analysis",
        "malware_analysis", "threat_intelligence",
    )

    STATUSES = (
        "draft", "active", "paused", "completed", "cancelled",
        "blocked", "requires_review",
    )

    PRIORITIES = ("low", "medium", "high", "critical")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    case_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft")
    priority: Mapped[str] = mapped_column(
        String(10), nullable=False, default="medium", server_default="medium")
    assigned_to: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    scope_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_authorization_scopes.id", ondelete="SET NULL"),
        nullable=True, index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_offensive_engagements.id", ondelete="SET NULL"),
        nullable=True, index=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "case_type IN ('vulnerability_research','threat_hunting',"
            "'incident_response','penetration_test','security_audit',"
            "'forensic_analysis','malware_analysis','threat_intelligence')",
            name="ck_sec_research_case_type"),
        CheckConstraint(
            "status IN ('draft','active','paused','completed','cancelled',"
            "'blocked','requires_review')",
            name="ck_sec_research_case_status"),
        CheckConstraint(
            "priority IN ('low','medium','high','critical')",
            name="ck_sec_research_case_priority"),
        Index("ix_sec_research_case_status", "project_id", "status"),
        Index("ix_sec_research_case_type", "project_id", "case_type"),
    )


class SecurityResearchEvidence(Base):
    """Evidence tracking for security research cases."""

    __tablename__ = "security_research_evidence"

    EVIDENCE_TYPES = (
        "log", "packet_capture", "screenshot", "file_hash", "ioc",
        "vulnerability_proof", "configuration_snapshot", "memory_dump",
        "network_traffic", "system_artifact", "external_report",
    )

    CONFIDENCE_LEVELS = ("high", "medium", "low", "unverified")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("security_research_cases.id", ondelete="CASCADE"),
        nullable=False, index=True)
    evidence_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    content_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source_reference: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc), nullable=False)
    collected_by: Mapped[str] = mapped_column(String(120), nullable=False)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium")
    validation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unverified", server_default="unverified")
    validated_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    validated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "evidence_type IN ('log','packet_capture','screenshot','file_hash',"
            "'ioc','vulnerability_proof','configuration_snapshot','memory_dump',"
            "'network_traffic','system_artifact','external_report')",
            name="ck_sec_research_evidence_type"),
        CheckConstraint(
            "confidence IN ('high','medium','low','unverified')",
            name="ck_sec_research_evidence_confidence"),
        CheckConstraint(
            "validation_status IN ('unverified','validated','rejected','superseded')",
            name="ck_sec_research_evidence_validation"),
        Index("ix_sec_research_evidence_case", "case_id"),
        Index("ix_sec_research_evidence_type", "project_id", "evidence_type"),
    )


class SecurityLabEnvironment(Base):
    """Isolated research laboratory environment."""

    __tablename__ = "security_lab_environments"

    ENV_TYPES = (
        "docker_container", "virtual_machine", "bare_metal",
        "cloud_instance", "local_process",
    )

    STATUSES = (
        "provisioning", "active", "paused", "stopped", "destroyed",
        "error", "expired",
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    environment_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="provisioning", server_default="provisioning")
    isolation_level: Mapped[str] = mapped_column(
        String(20), nullable=False, default="high", server_default="high")
    network_isolated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
    has_production_credentials: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    resource_limits_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    configuration_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "environment_type IN ('docker_container','virtual_machine',"
            "'bare_metal','cloud_instance','local_process')",
            name="ck_sec_lab_env_type"),
        CheckConstraint(
            "status IN ('provisioning','active','paused','stopped','destroyed',"
            "'error','expired')",
            name="ck_sec_lab_env_status"),
        CheckConstraint(
            "isolation_level IN ('low','medium','high','maximum')",
            name="ck_sec_lab_env_isolation"),
        Index("ix_sec_lab_env_status", "project_id", "status"),
    )


class SecurityLabSnapshot(Base):
    """Snapshots of lab environments for restoration."""

    __tablename__ = "security_lab_snapshots"

    SNAPSHOT_TYPES = (
        "full_system", "filesystem", "memory", "network_state",
        "application_state", "database_state",
    )

    STATUSES = ("creating", "ready", "restoring", "failed", "deleted")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("security_lab_environments.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snapshot_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="creating", server_default="creating")
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    checksum: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "snapshot_type IN ('full_system','filesystem','memory',"
            "'network_state','application_state','database_state')",
            name="ck_sec_lab_snapshot_type"),
        CheckConstraint(
            "status IN ('creating','ready','restoring','failed','deleted')",
            name="ck_sec_lab_snapshot_status"),
        Index("ix_sec_lab_snapshot_env", "environment_id"),
    )


class SecurityOffensiveEngagement(Base):
    """Authorized offensive security research engagement."""

    __tablename__ = "security_offensive_engagements"

    ENGAGEMENT_TYPES = (
        "penetration_test", "vulnerability_assessment", "red_team",
        "bug_bounty", "security_research", "exploit_development",
    )

    STATUSES = (
        "draft", "authorized", "active", "paused", "completed",
        "cancelled", "expired", "terminated",
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("security_authorization_scopes.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    engagement_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft")
    authorization_document: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    authorized_targets_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    excluded_targets_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    permitted_activities_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    resource_limits_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    kill_switch_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    approved_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "engagement_type IN ('penetration_test','vulnerability_assessment',"
            "'red_team','bug_bounty','security_research','exploit_development')",
            name="ck_sec_offensive_engagement_type"),
        CheckConstraint(
            "status IN ('draft','authorized','active','paused','completed',"
            "'cancelled','expired','terminated')",
            name="ck_sec_offensive_engagement_status"),
        Index("ix_sec_offensive_engagement_status", "project_id", "status"),
        Index("ix_sec_offensive_engagement_scope", "scope_id"),
    )


class SecurityAttackPath(Base):
    """Attack path modeling and analysis."""

    __tablename__ = "security_attack_paths"

    PATH_TYPES = (
        "network", "application", "supply_chain", "insider_threat",
        "physical", "social_engineering",
    )

    CONFIDENCE_LEVELS = ("verified", "inferred", "theoretical", "speculative")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    path_type: Mapped[str] = mapped_column(String(50), nullable=False)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="theoretical", server_default="theoretical")
    risk_score: Mapped[float] = mapped_column(
        Numeric(5, 2), nullable=False, default=0.0, server_default="0.0")
    steps_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    entry_point_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_inventory_assets.id", ondelete="SET NULL"),
        nullable=True)
    target_asset_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_inventory_assets.id", ondelete="SET NULL"),
        nullable=True)
    vulnerabilities_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    mitigations_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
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
            "path_type IN ('network','application','supply_chain','insider_threat',"
            "'physical','social_engineering')",
            name="ck_sec_attack_path_type"),
        CheckConstraint(
            "confidence IN ('verified','inferred','theoretical','speculative')",
            name="ck_sec_attack_path_confidence"),
        Index("ix_sec_attack_path_risk", "project_id", "risk_score"),
    )


class SecurityVulnerabilityChain(Base):
    """Vulnerability chaining and relationship analysis."""

    __tablename__ = "security_vulnerability_chains"

    CHAIN_TYPES = (
        "privilege_escalation", "lateral_movement", "data_exfiltration",
        "persistence", "command_and_control", "defense_evasion",
    )

    STATUSES = ("identified", "analyzed", "validated", "mitigated", "accepted")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    chain_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="identified", server_default="identified")
    severity: Mapped[str] = mapped_column(
        String(12), nullable=False, default="unknown", server_default="unknown")
    vulnerabilities_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    attack_path_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_attack_paths.id", ondelete="SET NULL"),
        nullable=True, index=True)
    impact_assessment_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    mitigation_steps_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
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
            "chain_type IN ('privilege_escalation','lateral_movement',"
            "'data_exfiltration','persistence','command_and_control',"
            "'defense_evasion')",
            name="ck_sec_vuln_chain_type"),
        CheckConstraint(
            "status IN ('identified','analyzed','validated','mitigated','accepted')",
            name="ck_sec_vuln_chain_status"),
        CheckConstraint(
            "severity IN ('critical','high','medium','low','none','unknown')",
            name="ck_sec_vuln_chain_severity"),
        Index("ix_sec_vuln_chain_status", "project_id", "status"),
    )


class SecurityRemediationPlan(Base):
    """Remediation automation plans and tracking."""

    __tablename__ = "security_remediation_plans"

    PLAN_TYPES = (
        "patch", "configuration_change", "network_segmentation",
        "access_control", "monitoring_enhancement", "incident_response",
    )

    STATUSES = (
        "draft", "pending_approval", "approved", "in_progress",
        "testing", "verified", "failed", "rolled_back", "completed",
    )

    PRIORITIES = ("low", "medium", "high", "critical")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    plan_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft")
    priority: Mapped[str] = mapped_column(
        String(10), nullable=False, default="medium", server_default="medium")
    target_finding_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_findings.id", ondelete="SET NULL"),
        nullable=True, index=True)
    target_risk_item_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_risk_items.id", ondelete="SET NULL"),
        nullable=True, index=True)
    remediation_steps_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    rollback_procedure_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    test_results_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending")
    approved_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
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
            "plan_type IN ('patch','configuration_change','network_segmentation',"
            "'access_control','monitoring_enhancement','incident_response')",
            name="ck_sec_remediation_plan_type"),
        CheckConstraint(
            "status IN ('draft','pending_approval','approved','in_progress',"
            "'testing','verified','failed','rolled_back','completed')",
            name="ck_sec_remediation_plan_status"),
        CheckConstraint(
            "priority IN ('low','medium','high','critical')",
            name="ck_sec_remediation_plan_priority"),
        CheckConstraint(
            "verification_status IN ('pending','passed','failed','skipped')",
            name="ck_sec_remediation_plan_verification"),
        Index("ix_sec_remediation_plan_status", "project_id", "status"),
    )


class SecurityThreatHunt(Base):
    """Threat hunting sessions and findings."""

    __tablename__ = "security_threat_hunts"

    HUNT_TYPES = (
        "ioc_hunting", "behavioral_analysis", "log_correlation",
        "anomaly_detection", "forensic_investigation", "threat_intel_validation",
    )

    STATUSES = (
        "planned", "active", "paused", "completed", "cancelled",
        "requires_review",
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    hunt_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="planned", server_default="planned")
    hypothesis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scope_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    queries_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    findings_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="low", server_default="low")
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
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
            "hunt_type IN ('ioc_hunting','behavioral_analysis','log_correlation',"
            "'anomaly_detection','forensic_investigation','threat_intel_validation')",
            name="ck_sec_threat_hunt_type"),
        CheckConstraint(
            "status IN ('planned','active','paused','completed','cancelled',"
            "'requires_review')",
            name="ck_sec_threat_hunt_status"),
        CheckConstraint(
            "confidence IN ('high','medium','low')",
            name="ck_sec_threat_hunt_confidence"),
        Index("ix_sec_threat_hunt_status", "project_id", "status"),
    )


class SecurityIoC(Base):
    """Indicators of Compromise for threat hunting."""

    __tablename__ = "security_iocs"

    IOC_TYPES = (
        "ip_address", "domain", "url", "file_hash", "email",
        "registry_key", "process_name", "mutex", "cve_id",
    )

    CONFIDENCE_LEVELS = ("high", "medium", "low", "unverified")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    ioc_type: Mapped[str] = mapped_column(String(50), nullable=False)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    source_reference: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium")
    first_seen: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    last_seen: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    expiration_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    tags_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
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
            "ioc_type IN ('ip_address','domain','url','file_hash','email',"
            "'registry_key','process_name','mutex','cve_id')",
            name="ck_sec_ioc_type"),
        CheckConstraint(
            "confidence IN ('high','medium','low','unverified')",
            name="ck_sec_ioc_confidence"),
        UniqueConstraint("project_id", "ioc_type", "value",
                        name="uq_sec_ioc_dedup"),
        Index("ix_sec_ioc_value", "project_id", "ioc_type", "value"),
        Index("ix_sec_ioc_active", "project_id", "is_active"),
    )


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


# ── Stage 22: Conversational Outreach ─────────────────────────────────────


class ConversationThread(Base):
    """One outreach conversation thread per prospect per channel.

    Threads group inbound replies and outbound replies/drafts in order.
    ``reply_mode`` lives on the project's metadata (outreach settings);
    per-thread state tracks automation counters and status only.
    """

    __tablename__ = "conversation_threads"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="SET NULL"),
        nullable=True, index=True)
    contact_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        nullable=True, index=True)
    channel: Mapped[str] = mapped_column(
        String(30), default="email", server_default="email", nullable=False)
    prospect_address: Mapped[str] = mapped_column(
        String(300), nullable=False)
    our_address: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    subject: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="open", server_default="open", nullable=False)
    auto_reply_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    last_inbound_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    last_outbound_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "status IN ('open','closed','suppressed')",
            name="ck_conversation_thread_status"),
        Index("ix_conversation_threads_project_prospect",
              "project_id", "prospect_id"),
        Index("ix_conversation_threads_project_address",
              "project_id", "prospect_address"),
    )


class ThreadMessage(Base):
    """A single inbound or outbound message inside (or outside) a thread.

    ``thread_id`` NULL + ``matched=False`` rows form the unmatched queue —
    mail that could not be tied to a known conversation. The agent never
    answers unmatched mail.
    """

    __tablename__ = "thread_messages"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    thread_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("conversation_threads.id",
                               ondelete="CASCADE"),
        nullable=True, index=True)
    prospect_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("prospects.id", ondelete="SET NULL"),
        nullable=True, index=True)
    direction: Mapped[str] = mapped_column(
        String(10), nullable=False)
    channel: Mapped[str] = mapped_column(
        String(30), default="email", server_default="email", nullable=False)
    from_address: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    to_address: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True)
    subject: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    body_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # RFC 5322 threading headers
    rfc_message_id: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True)
    in_reply_to: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True)
    references: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Reply classification (inbound) / draft state (outbound)
    classification: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True)
    confidence: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 4), nullable=True)
    classification_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    classification_flags: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    facts_used: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    requires_human: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    human_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    matched: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    auto_generated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False)
    provider_message_id: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    raw_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    received_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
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
            "direction IN ('inbound','outbound')",
            name="ck_thread_message_direction"),
        CheckConstraint(
            "status IN ('received','classified','actioned','unmatched',"
            "'draft_pending','approved','auto_approved','queued','sent',"
            "'failed','rejected','suppressed')",
            name="ck_thread_message_status"),
        Index("ix_thread_messages_thread", "thread_id", "created_at"),
        Index("ix_thread_messages_project_status",
              "project_id", "status"),
        Index("ix_thread_messages_unmatched",
              "project_id", "matched"),
    )


class OutreachInboxState(Base):
    """Per-project IMAP inbox polling state — status, last poll, backoff."""

    __tablename__ = "outreach_inbox_state"

    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True)
    last_poll_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    last_status: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True)
    messages_fetched: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)


# ── Stage 23: Agent Workspace ─────────────────────────────────────────────

class WorkspaceConversation(Base):
    """A chat conversation inside the Agent Workspace (per project)."""

    __tablename__ = "workspace_conversations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False,
                                     server_default="New chat")
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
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
        Index("ix_workspace_conv_project", "project_id", "updated_at"),
    )


class WorkspaceMessage(Base):
    """One chat message: user, assistant, or tool result payload."""

    __tablename__ = "workspace_messages"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspace_conversations.id", ondelete="CASCADE"),
        nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False,
                                         server_default="")
    tool_calls: Mapped[Optional[list]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    results: Mapped[Optional[list]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    steps: Mapped[Optional[list]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "role IN ('user','assistant','tool','system')",
            name="ck_workspace_message_role"),
        Index("ix_workspace_msg_conv", "conversation_id", "created_at"),
    )


class WorkspaceMemory(Base):
    """Per-project durable notes the agent may use ("/remember")."""

    __tablename__ = "workspace_memory"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)


class RagDocument(Base):
    """One indexable source document (evidence, prospect, file, ...)."""

    __tablename__ = "rag_documents"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(60), nullable=False)
    source_id: Mapped[str] = mapped_column(String(80), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(
        String(2048), nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False,
                                       server_default="")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"),
        nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("project_id", "source_type", "source_id",
                         name="uq_rag_doc_source"),
        Index("ix_rag_doc_project_type", "project_id", "source_type"),
    )


class RagChunk(Base):
    """One text chunk of a rag_document with its embedding.

    ``embedding`` is written/read via raw SQL only: it is a pgvector
    ``vector`` column when the extension exists, plain ``text`` otherwise.
    """

    __tablename__ = "rag_chunks"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("rag_documents.id", ondelete="CASCADE"),
        nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(60), nullable=False)
    source_id: Mapped[str] = mapped_column(String(80), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(
        String(2048), nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False,
                                       server_default="")
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False,
                                             server_default="0")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    embedding_model: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True)
    embedding_dim: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata_json", JSON().with_variant(JSONB, "postgresql"),
        nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_rag_chunk_project_type", "project_id", "source_type"),
        Index("ix_rag_chunk_doc", "document_id", "chunk_index"),
    )


class RagIndexRun(Base):
    """One ingestion/backfill run — powers index status reporting."""

    __tablename__ = "rag_index_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False,
                                        server_default="running")
    trigger: Mapped[str] = mapped_column(String(30), nullable=False,
                                         server_default="manual")
    source_types: Mapped[Optional[list]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    documents_seen: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0")
    documents_written: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0")
    chunks_written: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0")
    chunks_deleted: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0")
    errors: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0")
    error_detail: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    finished_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
