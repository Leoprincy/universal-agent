"""stage15_3_reusable_knowledge_items

Universal reusable knowledge extracted from project experience, with
lifecycle (proposed/validated/deprecated/rejected), dedup+versioning and
provenance.

Revision ID: c8d9e0f1a2b3
Revises: b7c8d9e0f1a2
Create Date: 2026-12-03 14:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = 'c8d9e0f1a2b3'
down_revision: Union[str, None] = 'b7c8d9e0f1a2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "reusable_knowledge_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("pattern", sa.Text(), nullable=False),
        sa.Column("context_tags", _jsonb(), nullable=False,
                  server_default="[]"),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="proposed"),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False,
                  server_default="0.4"),
        sa.Column("version", sa.Integer(), nullable=False,
                  server_default="1"),
        sa.Column("supersedes_id", sa.String(36), nullable=True),
        sa.Column("dedup_key", sa.String(64), nullable=False),
        sa.Column("provenance_json", _jsonb(), nullable=True),
        sa.Column("evidence_json", _jsonb(), nullable=True),
        sa.Column("extracted_by", sa.String(20), nullable=False,
                  server_default="deterministic"),
        sa.Column("validated_by", sa.String(120), nullable=True),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('learning','experiment_outcome','conversion',"
            "'campaign_experiment','prospect_pattern','operational')",
            name="ck_reusable_knowledge_items_kind"),
        sa.CheckConstraint(
            "status IN ('proposed','validated','deprecated','rejected')",
            name="ck_reusable_knowledge_items_status"),
        sa.UniqueConstraint(
            "source_project_id", "dedup_key", "version",
            name="uq_reusable_knowledge_items_dedup_version"),
    )
    op.create_index("ix_reusable_knowledge_items_project",
                    "reusable_knowledge_items", ["source_project_id"])
    op.create_index("ix_reusable_knowledge_items_status",
                    "reusable_knowledge_items", ["status", "kind"])


def downgrade() -> None:
    op.drop_table("reusable_knowledge_items")
