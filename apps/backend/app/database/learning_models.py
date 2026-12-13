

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
