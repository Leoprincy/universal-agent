"""stage19_cross_product_learning

Revision ID: j4k5l6m7n8o9
Revises: i3j4k5l6m7n8
Create Date: 2024-01-01 00:00:00.000000

Creates adaptive cross-product learning tables.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "j4k5l6m7n8o9"
down_revision: Union[str, Sequence[str], None] = "i3j4k5l6m7n8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Product Comparisons
    op.create_table(
        "product_comparisons",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dest_project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("overall_similarity", sa.Numeric(3, 2), nullable=False),
        sa.Column("business_model_score", sa.Numeric(3, 2), nullable=False),
        sa.Column("industry_score", sa.Numeric(3, 2), nullable=False),
        sa.Column("audience_score", sa.Numeric(3, 2), nullable=False),
        sa.Column("goals_score", sa.Numeric(3, 2), nullable=False),
        sa.Column("channels_score", sa.Numeric(3, 2), nullable=False),
        sa.Column("pricing_score", sa.Numeric(3, 2), nullable=False),
        sa.Column("constraints_score", sa.Numeric(3, 2), nullable=False),
        sa.Column("capabilities_score", sa.Numeric(3, 2), nullable=False),
        sa.Column("dimension_details_json", postgresql.JSONB(), nullable=False),
        sa.Column("evidence_json", postgresql.JSONB(), nullable=True),
        sa.Column("missing_information_json", postgresql.JSONB(), nullable=True),
        sa.Column("incompatibility_indicators_json", postgresql.JSONB(), nullable=True),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="completed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("source_project_id", "dest_project_id", name="uq_product_comparison"),
        sa.CheckConstraint(
            "status IN ('pending','completed','failed')",
            name="ck_product_comparison_status"
        ),
    )
    op.create_index("ix_product_comparisons_source", "product_comparisons", ["source_project_id", "created_at"])
    op.create_index("ix_product_comparisons_dest", "product_comparisons", ["dest_project_id", "created_at"])

    # Strategy Adaptations
    op.create_table(
        "strategy_adaptations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dest_project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("original_strategy_id", sa.String(36), nullable=False),
        sa.Column("original_knowledge_id", sa.String(36), sa.ForeignKey("reusable_knowledge_items.id", ondelete="SET NULL"), nullable=True),
        sa.Column("adapted_strategy_json", postgresql.JSONB(), nullable=False),
        sa.Column("adaptation_explanations_json", postgresql.JSONB(), nullable=True),
        sa.Column("incompatible_assumptions_json", postgresql.JSONB(), nullable=True),
        sa.Column("expected_outcomes_json", postgresql.JSONB(), nullable=True),
        sa.Column("uncertainty_notes_json", postgresql.JSONB(), nullable=True),
        sa.Column("transfer_confidence", sa.Numeric(3, 2), nullable=False),
        sa.Column("confidence_factors_json", postgresql.JSONB(), nullable=True),
        sa.Column("transfer_classification", sa.String(50), nullable=False, server_default="requires_review"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("experiment_id", sa.String(36), sa.ForeignKey("experiments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_adaptation_id", sa.String(36), sa.ForeignKey("strategy_adaptations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "transfer_classification IN ('suitable_for_recommendation','eligible_for_controlled_experiment','requires_human_review','incompatible','insufficient_evidence')",
            name="ck_adaptation_classification"
        ),
        sa.CheckConstraint(
            "status IN ('draft','testing','approved','rejected','active','completed','failed')",
            name="ck_adaptation_status"
        ),
    )
    op.create_index("ix_adaptations_source_dest", "strategy_adaptations", ["source_project_id", "dest_project_id"])
    op.create_index("ix_adaptations_status", "strategy_adaptations", ["status", "transfer_classification"])

    # Transfer Outcomes
    op.create_table(
        "transfer_outcomes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("adaptation_id", sa.String(36), sa.ForeignKey("strategy_adaptations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("predicted_suitability", sa.Numeric(3, 2), nullable=False),
        sa.Column("actual_suitability", sa.Numeric(3, 2), nullable=False),
        sa.Column("predicted_outcome", postgresql.JSONB(), nullable=True),
        sa.Column("actual_outcome", postgresql.JSONB(), nullable=True),
        sa.Column("success_factors_json", postgresql.JSONB(), nullable=True),
        sa.Column("failure_factors_json", postgresql.JSONB(), nullable=True),
        sa.Column("context_differences_json", postgresql.JSONB(), nullable=True),
        sa.Column("evaluation_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending','evaluating','completed','failed')",
            name="ck_transfer_outcome_status"
        ),
    )
    op.create_index("ix_transfer_outcomes_adaptation", "transfer_outcomes", ["adaptation_id", "created_at"])
    op.create_index("ix_transfer_outcomes_project", "transfer_outcomes", ["project_id", "status"])

    # Transfer Learnings
    op.create_table(
        "transfer_learnings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("learning_type", sa.String(50), nullable=False),
        sa.Column("source_adaptation_id", sa.String(36), sa.ForeignKey("strategy_adaptations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("dest_project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pattern", sa.Text(), nullable=False),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column("evidence_json", postgresql.JSONB(), nullable=True),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False),
        sa.Column("validation_status", sa.String(20), nullable=False, server_default="proposed"),
        sa.Column("applicable_to_json", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "learning_type IN ('success_pattern','failure_pattern','context_factor','assumption_validation','general')",
            name="ck_transfer_learning_type"
        ),
        sa.CheckConstraint(
            "validation_status IN ('proposed','validated','rejected','deprecated')",
            name="ck_transfer_learning_status"
        ),
    )
    op.create_index("ix_transfer_learnings_project", "transfer_learnings", ["project_id", "validation_status"])
    op.create_index("ix_transfer_learnings_dest", "transfer_learnings", ["dest_project_id", "learning_type"])


def downgrade() -> None:
    op.drop_table("transfer_learnings")
    op.drop_table("transfer_outcomes")
    op.drop_table("strategy_adaptations")
    op.drop_table("product_comparisons")
