"""stage8 prospect intelligence

Revision ID: a8b2c4d6e8f0
Revises: e6f8a0b2c4d6
Create Date: 2026-11-26

Adds Stage 8 prospect-discovery tables: target_profiles, prospects,
prospect_evidence, prospect_discovery_runs.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "a8b2c4d6e8f0"
down_revision = "e6f8a0b2c4d6"
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.create_table(
        "target_profiles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("target_type", sa.String(40), nullable=False,
                  server_default="organization"),
        sa.Column("industries", sa.JSON(), nullable=True),
        sa.Column("target_audience", sa.Text(), nullable=True),
        sa.Column("org_sizes", sa.JSON(), nullable=True),
        sa.Column("geography", sa.String(200), nullable=True),
        sa.Column("locations", sa.JSON(), nullable=True),
        sa.Column("products_services", sa.Text(), nullable=True),
        sa.Column("business_needs", sa.Text(), nullable=True),
        sa.Column("desired_characteristics", sa.JSON(), nullable=True),
        sa.Column("excluded_industries", sa.JSON(), nullable=True),
        sa.Column("excluded_types", sa.JSON(), nullable=True),
        sa.Column("qualification_criteria", sa.JSON(), nullable=True),
        sa.Column("keywords", sa.JSON(), nullable=True),
        sa.Column("search_constraints", sa.Text(), nullable=True),
        sa.Column("min_qualification_score", sa.Numeric(5, 2),
                  nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False,
                  server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_target_profiles_project_active",
                    "target_profiles", ["project_id", "is_active"])

    op.create_table(
        "prospects",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("target_profile_id", sa.String(36),
                  sa.ForeignKey("target_profiles.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("normalized_name", sa.String(300), nullable=True),
        sa.Column("prospect_type", sa.String(40), nullable=False,
                  server_default="organization"),
        sa.Column("website", sa.String(2048), nullable=True),
        sa.Column("normalized_domain", sa.String(300), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("industry", sa.String(200), nullable=True),
        sa.Column("geography", sa.String(200), nullable=True),
        sa.Column("location", sa.String(300), nullable=True),
        sa.Column("qualification_score", sa.Numeric(5, 2), nullable=True),
        sa.Column("qualification_status", sa.String(30), nullable=False,
                  server_default="discovered"),
        sa.Column("verification_status", sa.String(30), nullable=False,
                  server_default="unverified"),
        sa.Column("discovery_source", sa.String(120), nullable=True),
        sa.Column("first_discovered_at", sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column("last_discovered_at", sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "qualification_status IN ('discovered','under_review','qualified','disqualified','archived')",
            name="ck_prospects_qual_status"),
        sa.CheckConstraint(
            "verification_status IN ('unverified','partially_verified','verified','verification_failed')",
            name="ck_prospects_verif_status"),
    )
    op.create_index("ix_prospects_project_domain", "prospects",
                    ["project_id", "normalized_domain"])
    op.create_index("ix_prospects_project_name", "prospects",
                    ["project_id", "normalized_name"])
    op.create_index("ix_prospects_project_qual", "prospects",
                    ["project_id", "qualification_status"])
    op.create_index("ix_prospects_project_score", "prospects",
                    ["project_id", "qualification_score"])
    op.create_index("ix_prospects_profile", "prospects",
                    ["target_profile_id"])
    op.create_index("ix_prospects_project_id", "prospects", ["project_id"])

    op.create_table(
        "prospect_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("prospect_id", sa.String(36),
                  sa.ForeignKey("prospects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("source_url", sa.String(2048), nullable=True),
        sa.Column("source_title", sa.String(300), nullable=True),
        sa.Column("source_provider", sa.String(120), nullable=True),
        sa.Column("evidence_type", sa.String(40), nullable=False,
                  server_default="web_page"),
        sa.Column("evidence_text", sa.Text(), nullable=True),
        sa.Column("evidence_timestamp", sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_status", sa.String(30), nullable=False,
                  server_default="unverified"),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_prospect_evidence_prospect", "prospect_evidence",
                    ["prospect_id"])
    op.create_index("ix_prospect_evidence_project", "prospect_evidence",
                    ["project_id"])
    op.create_index("ix_prospect_evidence_url", "prospect_evidence",
                    ["source_url"])

    op.create_table(
        "prospect_discovery_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("target_profile_id", sa.String(36),
                  sa.ForeignKey("target_profiles.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("job_id", sa.String(36), nullable=True),
        sa.Column("status", sa.String(30), nullable=False,
                  server_default="pending"),
        sa.Column("parameters_json", sa.JSON(), nullable=True),
        sa.Column("stats_json", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(100), nullable=False,
                  server_default="default"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending','running','completed','partially_completed','failed','cancelled')",
            name="ck_prospect_runs_status"),
    )
    op.create_index("ix_prospect_runs_project_created",
                    "prospect_discovery_runs", ["project_id", "created_at"])
    op.create_index("ix_prospect_runs_profile", "prospect_discovery_runs",
                    ["target_profile_id"])
    op.create_index("ix_prospect_runs_project_id", "prospect_discovery_runs",
                    ["project_id"])


def downgrade() -> None:
    op.drop_table("prospect_discovery_runs")
    op.drop_table("prospect_evidence")
    op.drop_table("prospects")
    op.drop_table("target_profiles")
