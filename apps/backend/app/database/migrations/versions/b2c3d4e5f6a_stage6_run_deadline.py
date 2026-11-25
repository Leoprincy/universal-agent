"""stage6: persisted intelligence-run deadline

Revision ID: b2c3d4e5f6a
Revises: a1b2c3d4e5f6
Create Date: 2025-11-25

Adds ``intelligence_runs.deadline_at`` so the hard run deadline survives
worker restarts. The orchestrator enforces it with a monotonic clock in
process and this persisted wall-clock value across retries/restarts.
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "intelligence_runs",
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
    )
    # 'timed_out' is a new terminal run status for hard-deadline expiry.
    op.drop_constraint(
        "ck_intelligence_runs_status", "intelligence_runs", type_="check")
    op.create_check_constraint(
        "ck_intelligence_runs_status",
        "intelligence_runs",
        "status IN ('queued', 'running', 'succeeded', 'failed', "
        "'cancelled', 'timed_out')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_intelligence_runs_status", "intelligence_runs", type_="check")
    op.create_check_constraint(
        "ck_intelligence_runs_status",
        "intelligence_runs",
        "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
    )
    op.drop_column("intelligence_runs", "deadline_at")
