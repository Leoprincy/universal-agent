"""stage6 intelligence runs, steps, knowledge items

Revision ID: e8f1a2b3c4d5
Revises: c4e6a8b0d2f4
Create Date: 2026-02-14

Adds the Stage 6 intelligence layer tables: bounded workflow runs,
per-step audit trail, and provenance-tagged project knowledge.
Additive only.
"""

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e8f1a2b3c4d5"
down_revision: Union[str, None] = "c4e6a8b0d2f4"
branch_labels = None
depends_on = None

JSONB_TYPE = postgresql.JSONB(astext_type=sa.Text())
JSON_TYPE = JSONB_TYPE.with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "intelligence_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("objective", sa.Text, nullable=False),
        sa.Column("autonomy_level", sa.Integer, nullable=False, server_default="0"),
        sa.Column("provider", sa.String(50), nullable=False, server_default="mock"),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("job_id", sa.String(36), nullable=True),
        sa.Column("max_model_calls", sa.Integer, nullable=False, server_default="6"),
        sa.Column("model_calls_used", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("result_summary", sa.Text, nullable=True),
        sa.Column("created_by", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed','cancelled')",
            name="ck_intelligence_runs_status"),
        sa.CheckConstraint(
            "autonomy_level >= 0 AND autonomy_level <= 4",
            name="ck_intelligence_runs_autonomy"),
        sa.CheckConstraint(
            "max_model_calls > 0 AND max_model_calls <= 50",
            name="ck_intelligence_runs_budget"),
    )
    op.create_index("ix_intelligence_runs_project_status",
                    "intelligence_runs", ["project_id", "status"])
    op.create_index("ix_intelligence_runs_project_id",
                    "intelligence_runs", ["project_id"])

    op.create_table(
        "intelligence_run_steps",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("step", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("detail_json", JSON_TYPE, nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("run_id", "seq", name="uq_intelligence_steps_run_seq"),
        sa.CheckConstraint(
            "status IN ('pending','running','succeeded','failed','skipped')",
            name="ck_intelligence_steps_status"),
    )
    op.create_index("ix_intelligence_run_steps_run_id",
                    "intelligence_run_steps", ["run_id"])

    op.create_table(
        "knowledge_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(36), nullable=True),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("provenance", sa.String(30), nullable=False),
        sa.Column("source_ref", sa.String(500), nullable=True),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata_json", JSON_TYPE, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "provenance IN ('verified','user_provided','external_observation',"
            "'model_hypothesis','mock_simulated','unverified_assumption')",
            name="ck_knowledge_items_provenance"),
        sa.CheckConstraint(
            "kind IN ('product_context','market','competitor','customer',"
            "'finding','opportunity','strategy','lesson','other')",
            name="ck_knowledge_items_kind"),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0.00 AND confidence <= 1.00)",
            name="ck_knowledge_items_confidence"),
    )
    op.create_index("ix_knowledge_items_project_id",
                    "knowledge_items", ["project_id"])
    op.create_index("ix_knowledge_items_run_id", "knowledge_items", ["run_id"])
    op.create_index("ix_knowledge_items_project_kind",
                    "knowledge_items", ["project_id", "kind"])
    op.create_index("ix_knowledge_items_project_provenance",
                    "knowledge_items", ["project_id", "provenance"])


def downgrade() -> None:
    op.drop_table("knowledge_items")
    op.drop_table("intelligence_run_steps")
    op.drop_table("intelligence_runs")
