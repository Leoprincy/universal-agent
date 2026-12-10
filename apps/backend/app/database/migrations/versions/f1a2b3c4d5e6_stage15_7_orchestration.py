"""stage15_7_orchestration

Revision ID: f1a2b3c4d5e6
Revises: e0f1a2b3c4d5
Create Date: 2026-12-03 16:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = 'f1a2b3c4d5e6'
down_revision: Union[str, None] = 'e0f1a2b3c4d5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "orchestration_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner", sa.String(120), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="planned"),
        sa.Column("idempotency_key", sa.String(80), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('planned','running','paused','completed',"
            "'partial','failed','cancelled')",
            name="ck_orchestration_runs_status"),
        sa.UniqueConstraint("owner", "idempotency_key",
                            name="uq_orch_run_idem"),
    )
    op.create_index("ix_orch_runs_owner_status",
                    "orchestration_runs", ["owner", "status"])
    op.create_table(
        "orchestration_steps",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36),
                  sa.ForeignKey("orchestration_runs.id",
                                ondelete="CASCADE"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("depends_on", _jsonb(), nullable=False,
                  server_default="[]"),
        sa.Column("priority", sa.Integer(), nullable=False,
                  server_default="0"),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("required_capability", sa.String(60), nullable=True),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="pending"),
        sa.Column("job_id", sa.String(36), nullable=True),
        sa.Column("payload_json", _jsonb(), nullable=True),
        sa.Column("result_json", _jsonb(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("expected_outcome", sa.Text(), nullable=True),
        sa.Column("risk", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "action IN ('knowledge.extract','portfolio.assess','noop.verify')",
            name="ck_orch_steps_action"),
        sa.CheckConstraint(
            "status IN ('pending','running','completed','failed',"
            "'skipped','cancelled')",
            name="ck_orch_steps_status"),
        sa.UniqueConstraint("run_id", "seq", name="uq_orch_step_seq"),
    )
    op.create_index("ix_orch_steps_run_status",
                    "orchestration_steps", ["run_id", "status"])


def downgrade() -> None:
    op.drop_table("orchestration_steps")
    op.drop_table("orchestration_runs")
