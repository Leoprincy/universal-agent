"""stage6 gap closure: usage records + knowledge freshness

Revision ID: a1b2c3d4e5f6
Revises: e8f1a2b3c4d5
Create Date: 2026-02-15

Adds per-model-call resource accounting and a last_verified_at freshness
column on knowledge items. Additive only.
"""

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "e8f1a2b3c4d5"
branch_labels = None
depends_on = None

JSONB_TYPE = postgresql.JSONB(astext_type=sa.Text())
JSON_TYPE = JSONB_TYPE.with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.add_column(
        "knowledge_items",
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "intelligence_usage_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(36), nullable=False),
        sa.Column("task", sa.String(50), nullable=False),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("simulated", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("prompt_tokens", sa.Integer, nullable=True),
        sa.Column("completion_tokens", sa.Integer, nullable=True),
        sa.Column("total_tokens", sa.Integer, nullable=True),
        sa.Column("estimated_cost", sa.Numeric(12, 6), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("cost_source", sa.String(20), nullable=False, server_default="unknown"),
        sa.Column("duration_ms", sa.Integer, nullable=True),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="1"),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('success','failed','invalid_output')",
            name="ck_intel_usage_status"),
        sa.CheckConstraint(
            "cost_source IN ('provider_reported','configured','unknown')",
            name="ck_intel_usage_cost_source"),
    )
    op.create_index("ix_intelligence_usage_records_project_id",
                    "intelligence_usage_records", ["project_id"])
    op.create_index("ix_intelligence_usage_records_run_id",
                    "intelligence_usage_records", ["run_id"])
    op.create_index("ix_intel_usage_project_created",
                    "intelligence_usage_records", ["project_id", "created_at"])


def downgrade() -> None:
    op.drop_table("intelligence_usage_records")
    op.drop_column("knowledge_items", "last_verified_at")
