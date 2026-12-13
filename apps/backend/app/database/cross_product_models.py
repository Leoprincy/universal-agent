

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
