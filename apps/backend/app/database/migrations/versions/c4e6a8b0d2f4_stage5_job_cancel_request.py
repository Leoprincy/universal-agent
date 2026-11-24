"""stage5 job cooperative cancellation request

Revision ID: c4e6a8b0d2f4
Revises: b2d4f6a8c1e3
Create Date: 2026-02-14

Adds jobs.cancel_requested_at / cancel_requested_by so the API can flag a
running job for cooperative cancellation. The worker polls the flag and
cancels the handler task; the job transitions running -> cancelled only
when the flag is set. Non-destructive, additive-only migration.
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4e6a8b0d2f4"
down_revision: Union[str, None] = "b2d4f6a8c1e3"
branch_labels = None
depends_on = None


_EVENT_TYPES = (
    "'created', 'queued', 'started', 'completed', 'failed', "
    "'cancelled', 'requeued', 'cancel_requested'"
)


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("cancel_requested_by", sa.String(length=100), nullable=True),
    )
    with op.batch_alter_table("job_events") as batch:
        batch.drop_constraint("ck_job_events_type", type_="check")
        batch.create_check_constraint(
            "ck_job_events_type",
            f"event_type IN ({_EVENT_TYPES})",
        )


def downgrade() -> None:
    with op.batch_alter_table("job_events") as batch:
        batch.drop_constraint("ck_job_events_type", type_="check")
        batch.create_check_constraint(
            "ck_job_events_type",
            "event_type IN ('created', 'queued', 'started', 'completed', "
            "'failed', 'cancelled', 'requeued')",
        )
    op.drop_column("jobs", "cancel_requested_by")
    op.drop_column("jobs", "cancel_requested_at")
