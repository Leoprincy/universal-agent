"""stage15_8_governed_execution

Revision ID: a2b3c4d5e6f7
Revises: f1a2b3c4d5e6
"""
from typing import Sequence, Union
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'a2b3c4d5e6f7'
down_revision: Union[str, None] = 'f1a2b3c4d5e6'
branch_labels = None
depends_on = None

def _jsonb():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

def upgrade() -> None:
    op.add_column("orchestration_steps",
                  sa.Column("requires_approval", sa.Boolean(),
                            nullable=False, server_default="false"))
    op.create_table(
        "orchestration_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("step_id", sa.String(36),
                  sa.ForeignKey("orchestration_steps.id",
                                ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(36),
                  sa.ForeignKey("orchestration_runs.id",
                                ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("evidence_json", _jsonb(), nullable=True),
        sa.Column("expected_cost", sa.Numeric(12, 4), nullable=True),
        sa.Column("risks_json", _jsonb(), nullable=True),
        sa.Column("scope_json", _jsonb(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="pending"),
        sa.Column("decided_by", sa.String(120), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending','approved','denied','expired')",
            name="ck_orch_approvals_status"),
    )
    op.create_index("ix_orch_approvals_step",
                    "orchestration_approvals", ["step_id", "status"])
    op.create_table(
        "orchestration_controls",
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("paused", sa.Boolean(), nullable=False,
                  server_default="false"),
        sa.Column("execution_disabled", sa.Boolean(), nullable=False,
                  server_default="false"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(120), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )

def downgrade() -> None:
    op.drop_table("orchestration_controls")
    op.drop_table("orchestration_approvals")
    op.drop_column("orchestration_steps", "requires_approval")
