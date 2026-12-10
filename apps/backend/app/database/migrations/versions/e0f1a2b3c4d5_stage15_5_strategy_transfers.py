"""stage15_5_strategy_transfers

Revision ID: e0f1a2b3c4d5
Revises: d9e0f1a2b3c4
"""
from typing import Sequence, Union
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'e0f1a2b3c4d5'
down_revision: Union[str, None] = 'd9e0f1a2b3c4'
branch_labels = None
depends_on = None

def _jsonb():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

def upgrade() -> None:
    op.create_table(
        "strategy_transfers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("dest_project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="proposed"),
        sa.Column("suitability", sa.Numeric(3, 2), nullable=False,
                  server_default="0.0"),
        sa.Column("factors_json", _jsonb(), nullable=True),
        sa.Column("evidence_json", _jsonb(), nullable=True),
        sa.Column("recommendation_json", _jsonb(), nullable=True),
        sa.Column("created_strategy_id", sa.String(36), nullable=True),
        sa.Column("approved_by", sa.String(120), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome_json", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('proposed','approved','rejected','expired')",
            name="ck_strategy_transfers_status"),
    )
    op.create_index("ix_strategy_transfers_source",
                    "strategy_transfers", ["source_project_id"])
    op.create_index("ix_strategy_transfers_dest",
                    "strategy_transfers", ["dest_project_id", "status"])

def downgrade() -> None:
    op.drop_table("strategy_transfers")
