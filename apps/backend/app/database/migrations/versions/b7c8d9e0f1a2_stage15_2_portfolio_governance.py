"""stage15_2_portfolio_governance

Cross-product security & data boundaries: per-project share policies,
sanitized shared knowledge and append-only cross-project access audit.

Revision ID: b7c8d9e0f1a2
Revises: 9af4e26cc867
Create Date: 2026-12-03 13:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = 'b7c8d9e0f1a2'
down_revision: Union[str, None] = '9af4e26cc867'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "portfolio_share_policies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False,
                  server_default="false"),
        sa.Column("share_kinds", _jsonb(), nullable=False,
                  server_default="[]"),
        sa.Column("updated_by", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_portfolio_share_policies_project",
                    "portfolio_share_policies", ["project_id"])

    op.create_table(
        "portfolio_shared_knowledge",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload_json", _jsonb(), nullable=True),
        sa.Column("published_by", sa.String(120), nullable=False,
                  server_default="default"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('insight','metric','playbook','learning')",
            name="ck_portfolio_knowledge_kind"),
    )
    op.create_index("ix_portfolio_knowledge_project",
                    "portfolio_shared_knowledge", ["project_id"])
    op.create_index("ix_portfolio_knowledge_project_created",
                    "portfolio_shared_knowledge",
                    ["project_id", "created_at"])

    op.create_table(
        "portfolio_access_audit",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("actor_owner", sa.String(120), nullable=False),
        sa.Column("actor_project_id", sa.String(36), nullable=True),
        sa.Column("target_project_id", sa.String(36), nullable=True),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("resource", sa.String(200), nullable=True),
        sa.Column("details_json", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_portfolio_audit_target",
                    "portfolio_access_audit",
                    ["target_project_id", "created_at"])
    op.create_index("ix_portfolio_audit_created",
                    "portfolio_access_audit", ["created_at"])


def downgrade() -> None:
    op.drop_table("portfolio_access_audit")
    op.drop_table("portfolio_shared_knowledge")
    op.drop_table("portfolio_share_policies")
