"""stage15_4_portfolio_patterns

Cross-product pattern recognition results.

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-12-03 15:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = 'd9e0f1a2b3c4'
down_revision: Union[str, None] = 'c8d9e0f1a2b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "portfolio_patterns",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pattern_type", sa.String(40), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False,
                  unique=True),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="proposed"),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False,
                  server_default="0.3"),
        sa.Column("scope", sa.String(20), nullable=False,
                  server_default="unverified"),
        sa.Column("applicability_json", _jsonb(), nullable=True),
        sa.Column("evidence_json", _jsonb(), nullable=True),
        sa.Column("project_ids", _jsonb(), nullable=False,
                  server_default="[]"),
        sa.Column("item_ids", _jsonb(), nullable=False,
                  server_default="[]"),
        sa.Column("analysis_run", sa.Integer(), nullable=False,
                  server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "pattern_type IN ('repeated_success','repeated_failure',"
            "'audience_similarity','acquisition_opportunity',"
            "'retention_pattern','conversion_bottleneck',"
            "'operational_inefficiency','repeated_pattern')",
            name="ck_portfolio_patterns_type"),
        sa.CheckConstraint(
            "status IN ('proposed','validated','rejected','deprecated')",
            name="ck_portfolio_patterns_status"),
        sa.CheckConstraint(
            "scope IN ('universal','industry_specific','project_specific',"
            "'unverified')",
            name="ck_portfolio_patterns_scope"),
    )
    op.create_index("ix_portfolio_patterns_status",
                    "portfolio_patterns", ["status", "pattern_type"])


def downgrade() -> None:
    op.drop_table("portfolio_patterns")
