"""stage18_learning_engine

Revision ID: i3j4k5l6m7n8
Revises: h2i3j4k5l6m7
Create Date: 2024-01-01 00:00:00.000000

Creates learning engine tables for autonomous self-improvement.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "i3j4k5l6m7n8"
down_revision: Union[str, Sequence[str], None] = "h2i3j4k5l6m7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Task Evaluations
    op.create_table(
        "task_evaluations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evaluation_type", sa.String(50), nullable=False),
        sa.Column("target_id", sa.String(36), nullable=False),
        sa.Column("target_type", sa.String(50), nullable=False),
        sa.Column("objective_metrics_json", postgresql.JSONB(), nullable=False),
        sa.Column("qualitative_metrics_json", postgresql.JSONB(), nullable=True),
        sa.Column("overall_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False),
        sa.Column("evaluator_type", sa.String(50), nullable=False),
        sa.Column("evaluation_version", sa.String(20), nullable=False),
        sa.Column("evidence_json", postgresql.JSONB(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "evaluation_type IN ('job','action','experiment','reflection','prompt_test','tool_test')",
            name="ck_task_evals_type"
        ),
        sa.CheckConstraint(
            "evaluator_type IN ('deterministic','llm_judge','hybrid','manual')",
            name="ck_task_evals_evaluator"
        ),
    )
    op.create_index("ix_task_evals_project_type", "task_evaluations", ["project_id", "evaluation_type"])
    op.create_index("ix_task_evals_target", "task_evaluations", ["target_id", "target_type"])

    # Reflections
    op.create_table(
        "reflections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("trigger_type", sa.String(50), nullable=False),
        sa.Column("trigger_id", sa.String(36), nullable=False),
        sa.Column("expected_outcome", sa.Text(), nullable=False),
        sa.Column("actual_outcome", sa.Text(), nullable=False),
        sa.Column("success_factors_json", postgresql.JSONB(), nullable=True),
        sa.Column("failure_causes_json", postgresql.JSONB(), nullable=True),
        sa.Column("incorrect_assumptions_json", postgresql.JSONB(), nullable=True),
        sa.Column("improvement_opportunities_json", postgresql.JSONB(), nullable=True),
        sa.Column("reusable_lessons_json", postgresql.JSONB(), nullable=True),
        sa.Column("uncertainties_json", postgresql.JSONB(), nullable=True),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False),
        sa.Column("is_proven_cause", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("learning_record_id", sa.String(36), sa.ForeignKey("learning_records.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "trigger_type IN ('job_completion','experiment_end','manual','scheduled')",
            name="ck_reflections_trigger"
        ),
        sa.CheckConstraint(
            "status IN ('pending','processing','completed','failed')",
            name="ck_reflections_status"
        ),
    )
    op.create_index("ix_reflections_project_trigger", "reflections", ["project_id", "trigger_type"])
    op.create_index("ix_reflections_status", "reflections", ["project_id", "status"])

    # Prompt Templates
    op.create_table(
        "prompt_templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("template_type", sa.String(50), nullable=False),
        sa.Column("active_version_id", sa.String(36), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("project_id", "name", name="uq_prompt_project_name"),
        sa.CheckConstraint(
            "template_type IN ('system','task','evaluation','reflection','tool_generation','custom')",
            name="ck_prompt_template_type"
        ),
        sa.CheckConstraint(
            "status IN ('active','deprecated','testing','archived')",
            name="ck_prompt_template_status"
        ),
    )

    # Prompt Versions
    op.create_table(
        "prompt_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("template_id", sa.String(36), sa.ForeignKey("prompt_templates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("variables_json", postgresql.JSONB(), nullable=True),
        sa.Column("change_description", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(100), nullable=False),
        sa.Column("evaluation_score", sa.Numeric(5, 4), nullable=True),
        sa.Column("evaluation_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_baseline", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_candidate", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deprecated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("template_id", "version_number", name="uq_prompt_version"),
        sa.CheckConstraint(
            "status IN ('draft','testing','active','deprecated','rolled_back')",
            name="ck_prompt_version_status"
        ),
    )
    op.create_index("ix_prompt_versions_template", "prompt_versions", ["template_id", "version_number"])

    # Tool Definitions
    op.create_table(
        "tool_definitions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("input_schema_json", postgresql.JSONB(), nullable=False),
        sa.Column("output_schema_json", postgresql.JSONB(), nullable=False),
        sa.Column("code_json", postgresql.JSONB(), nullable=False),
        sa.Column("required_scopes_json", postgresql.JSONB(), nullable=True),
        sa.Column("sandbox_required", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("test_results_json", postgresql.JSONB(), nullable=True),
        sa.Column("test_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("approval_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("approved_by", sa.String(100), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_tool_id", sa.String(36), sa.ForeignKey("tool_definitions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "test_status IN ('pending','passed','failed','skipped')",
            name="ck_tool_test_status"
        ),
        sa.CheckConstraint(
            "approval_status IN ('pending','approved','rejected','revoked')",
            name="ck_tool_approval_status"
        ),
        sa.CheckConstraint(
            "status IN ('draft','testing','approved','active','deprecated','disabled','rolled_back')",
            name="ck_tool_status"
        ),
    )

    # Improvement Cycles
    op.create_table(
        "improvement_cycles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("improvement_type", sa.String(50), nullable=False),
        sa.Column("target_id", sa.String(36), nullable=False),
        sa.Column("target_type", sa.String(50), nullable=False),
        sa.Column("baseline_version_id", sa.String(36), nullable=False),
        sa.Column("candidate_version_id", sa.String(36), nullable=False),
        sa.Column("baseline_score", sa.Numeric(5, 4), nullable=True),
        sa.Column("candidate_score", sa.Numeric(5, 4), nullable=True),
        sa.Column("improvement_delta", sa.Numeric(5, 4), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="evaluating"),
        sa.Column("promoted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("promoted_by", sa.String(100), nullable=True),
        sa.Column("rolled_back_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rollback_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "improvement_type IN ('prompt','tool','strategy','configuration','custom')",
            name="ck_improvement_type"
        ),
        sa.CheckConstraint(
            "status IN ('evaluating','comparing','approved','promoted','monitoring','rolled_back','rejected')",
            name="ck_improvement_status"
        ),
    )

    # Learning Effectiveness
    op.create_table(
        "learning_effectiveness",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("measurement_type", sa.String(50), nullable=False),
        sa.Column("measurement_target_id", sa.String(36), nullable=False),
        sa.Column("baseline_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("post_improvement_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("improvement_delta", sa.Numeric(5, 4), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False),
        sa.Column("evaluation_period_days", sa.Integer(), nullable=False),
        sa.Column("regression_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rollback_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("improvement_cost", sa.Numeric(10, 2), nullable=True),
        sa.Column("is_significant", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "measurement_type IN ('prompt','tool','strategy','process','custom')",
            name="ck_effectiveness_type"
        ),
    )
    op.create_index("ix_effectiveness_project", "learning_effectiveness", ["project_id", "measurement_type"])


def downgrade() -> None:
    op.drop_table("learning_effectiveness")
    op.drop_table("improvement_cycles")
    op.drop_table("tool_definitions")
    op.drop_table("prompt_versions")
    op.drop_table("prompt_templates")
    op.drop_table("reflections")
    op.drop_table("task_evaluations")
