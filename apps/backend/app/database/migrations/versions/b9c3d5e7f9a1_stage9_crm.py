"""stage9 universal crm

Revision ID: b9c3d5e7f9a1
Revises: a8b2c4d6e8f0
Create Date: 2026-11-26
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "b9c3d5e7f9a1"
down_revision = "a8b2c4d6e8f0"
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def _ts():
    return sa.Column("created_at", sa.DateTime(timezone=True),
                     server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.add_column("prospects", sa.Column(
        "lifecycle_status", sa.String(20), nullable=False,
        server_default="new"))

    op.create_table(
        "crm_organizations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("prospect_id", sa.String(36),
                  sa.ForeignKey("prospects.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("normalized_name", sa.String(300), nullable=True),
        sa.Column("normalized_domain", sa.String(300), nullable=True),
        sa.Column("website", sa.String(2048), nullable=True),
        sa.Column("industry", sa.String(200), nullable=True),
        sa.Column("org_type", sa.String(40), nullable=False,
                  server_default="organization"),
        sa.Column("geography", sa.String(200), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("identity_confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("verification_status", sa.String(30), nullable=False,
                  server_default="unverified"),
        sa.Column("provenance", sa.String(200), nullable=True),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_crm_orgs_project_domain", "crm_organizations",
                    ["project_id", "normalized_domain"])
    op.create_index("ix_crm_orgs_project_name", "crm_organizations",
                    ["project_id", "normalized_name"])
    op.create_index("ix_crm_orgs_project_id", "crm_organizations",
                    ["project_id"])
    op.create_index("ix_crm_orgs_prospect", "crm_organizations",
                    ["prospect_id"])

    op.create_table(
        "crm_contacts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("organization_id", sa.String(36),
                  sa.ForeignKey("crm_organizations.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("prospect_id", sa.String(36),
                  sa.ForeignKey("prospects.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("normalized_name", sa.String(200), nullable=True),
        sa.Column("role", sa.String(120), nullable=True),
        sa.Column("email", sa.String(300), nullable=True),
        sa.Column("phone", sa.String(60), nullable=True),
        sa.Column("profile_url", sa.String(2048), nullable=True),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("source", sa.String(200), nullable=True),
        sa.Column("verification_status", sa.String(30), nullable=False,
                  server_default="unverified"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_crm_contacts_project", "crm_contacts",
                    ["project_id"])
    op.create_index("ix_crm_contacts_org", "crm_contacts",
                    ["organization_id"])
    op.create_index("ix_crm_contacts_prospect", "crm_contacts",
                    ["prospect_id"])

    op.create_table(
        "crm_lifecycle_history",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("prospect_id", sa.String(36),
                  sa.ForeignKey("prospects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("from_status", sa.String(30), nullable=True),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(100), nullable=False,
                  server_default="system"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_crm_lifecycle_project", "crm_lifecycle_history",
                    ["project_id"])
    op.create_index("ix_crm_lifecycle_prospect", "crm_lifecycle_history",
                    ["prospect_id"])

    op.create_table(
        "crm_interactions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("prospect_id", sa.String(36),
                  sa.ForeignKey("prospects.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("organization_id", sa.String(36),
                  sa.ForeignKey("crm_organizations.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("contact_id", sa.String(36),
                  sa.ForeignKey("crm_contacts.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("interaction_type", sa.String(40), nullable=False),
        sa.Column("direction", sa.String(20), nullable=False,
                  server_default="internal"),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.String(500), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("outcome", sa.String(200), nullable=True),
        sa.Column("next_action", sa.String(300), nullable=True),
        sa.Column("source", sa.String(120), nullable=True),
        sa.Column("created_by", sa.String(100), nullable=False,
                  server_default="default"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_crm_interactions_project", "crm_interactions",
                    ["project_id"])
    op.create_index("ix_crm_interactions_prospect", "crm_interactions",
                    ["prospect_id"])

    op.create_table(
        "crm_followups",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("prospect_id", sa.String(36),
                  sa.ForeignKey("prospects.id", ondelete="CASCADE"),
                  nullable=True),
        sa.Column("organization_id", sa.String(36),
                  sa.ForeignKey("crm_organizations.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("contact_id", sa.String(36),
                  sa.ForeignKey("crm_contacts.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("action", sa.String(300), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("priority", sa.String(20), nullable=False,
                  server_default="normal"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="pending"),
        sa.Column("source", sa.String(30), nullable=False,
                  server_default="manual"),
        sa.Column("dedup_key", sa.String(300), nullable=True),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("project_id", "dedup_key",
                            name="uq_crm_followups_dedup"),
    )
    op.create_index("ix_crm_followups_project", "crm_followups",
                    ["project_id"])
    op.create_index("ix_crm_followups_prospect", "crm_followups",
                    ["prospect_id"])
    op.create_index("ix_crm_followups_status", "crm_followups",
                    ["project_id", "status"])

    op.create_table(
        "crm_outreach_drafts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("prospect_id", sa.String(36),
                  sa.ForeignKey("prospects.id", ondelete="CASCADE"),
                  nullable=True),
        sa.Column("organization_id", sa.String(36),
                  sa.ForeignKey("crm_organizations.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("contact_id", sa.String(36),
                  sa.ForeignKey("crm_contacts.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("draft_type", sa.String(40), nullable=False),
        sa.Column("subject", sa.String(300), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("generation_source", sa.String(30), nullable=False,
                  server_default="template"),
        sa.Column("context_refs", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="draft"),
        sa.Column("created_by", sa.String(100), nullable=False,
                  server_default="default"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_crm_drafts_project", "crm_outreach_drafts",
                    ["project_id"])
    op.create_index("ix_crm_drafts_prospect", "crm_outreach_drafts",
                    ["prospect_id"])

    op.create_table(
        "crm_conversions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("prospect_id", sa.String(36),
                  sa.ForeignKey("prospects.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("organization_id", sa.String(36),
                  sa.ForeignKey("crm_organizations.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("contact_id", sa.String(36),
                  sa.ForeignKey("crm_contacts.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("conversion_type", sa.String(60), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("loss_reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("source", sa.String(120), nullable=True),
        sa.Column("created_by", sa.String(100), nullable=False,
                  server_default="default"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("outcome IN ('converted','lost')",
                           name="ck_crm_conv_outcome"),
    )
    op.create_index("ix_crm_conversions_project", "crm_conversions",
                    ["project_id"])
    op.create_index("ix_crm_conversions_prospect", "crm_conversions",
                    ["prospect_id"])


def downgrade() -> None:
    op.drop_table("crm_conversions")
    op.drop_table("crm_outreach_drafts")
    op.drop_table("crm_followups")
    op.drop_table("crm_interactions")
    op.drop_table("crm_lifecycle_history")
    op.drop_table("crm_contacts")
    op.drop_table("crm_organizations")
    op.drop_column("prospects", "lifecycle_status")
