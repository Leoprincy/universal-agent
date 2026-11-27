"""stage7: intelligence run research parameters

Revision ID: e6f8a0b2c4d6
Revises: b2c3d4e5f6a
Create Date: 2026-11-25

Adds ``intelligence_runs.parameters_json`` so structured research
parameters (target audience, geography, market category, competitors,
constraints) submitted with a run are persisted and visible to the
orchestrator and the dashboard. Nullable — existing runs are unaffected.
"""

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e6f8a0b2c4d6"
down_revision: Union[str, None] = "b2c3d4e5f6a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "intelligence_runs",
        sa.Column(
            "parameters_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("intelligence_runs", "parameters_json")
