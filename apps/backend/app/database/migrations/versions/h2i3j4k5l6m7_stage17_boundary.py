"""Stage 17: Advanced Boundary & Loophole Intelligence

Revision ID: h2i3j4k5l6m7
Revises: g1h2i3j4k5l6
Create Date: 2025-01-01 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'h2i3j4k5l6m7'
down_revision = 'g1h2i3j4k5l6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PolicyDocument table
    op.create_table(
        'policy_documents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(300), nullable=False),
        sa.Column('document_type', sa.String(50), nullable=False, server_default='policy'),
        sa.Column('source_url', sa.String(1000), nullable=True),
        sa.Column('source_name', sa.String(200), nullable=True),
        sa.Column('content_text', sa.Text(), nullable=False),
        sa.Column('content_hash', sa.String(64), nullable=False),
        sa.Column('analysis_status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('analysis_completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("document_type IN ('policy','contract','terms','technical_spec','usage_rules','permission_doc','operational_req')", name='ck_policy_doc_type'),
        sa.CheckConstraint("analysis_status IN ('pending','analyzing','completed','failed')", name='ck_policy_doc_status'),
    )
    op.create_index('ix_policy_docs_project', 'policy_documents', ['project_id', 'created_at'])

    # ExtractedRule table
    op.create_table(
        'extracted_rules',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('document_id', sa.String(36), sa.ForeignKey('policy_documents.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('rule_type', sa.String(50), nullable=False),
        sa.Column('statement', sa.Text(), nullable=False),
        sa.Column('original_text', sa.Text(), nullable=False),
        sa.Column('section', sa.String(200), nullable=True),
        sa.Column('paragraph', sa.Integer(), nullable=True),
        sa.Column('confidence', sa.Numeric(3, 2), nullable=False),
        sa.Column('ambiguity_score', sa.Numeric(3, 2), nullable=False),
        sa.Column('requires_review', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('related_rules_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("rule_type IN ('rule','restriction','definition','exception','condition','scope','dependency','permission_req')", name='ck_extracted_rule_type'),
    )
    op.create_index('ix_extracted_rules_doc', 'extracted_rules', ['document_id', 'rule_type'])
    op.create_index('ix_extracted_rules_project', 'extracted_rules', ['project_id', 'created_at'])

    # Capability table
    op.create_table(
        'capabilities',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('category', sa.String(50), nullable=False),
        sa.Column('inputs_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('outputs_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('dependencies_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('preconditions_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('restrictions_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('permissions_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('resources_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('side_effects_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_capabilities_project', 'capabilities', ['project_id', 'category'])
    op.create_index('ix_capabilities_active', 'capabilities', ['project_id', 'is_active'])

    # CapabilityCombination table
    op.create_table(
        'capability_combinations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('capability_ids_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('combined_name', sa.String(300), nullable=False),
        sa.Column('combined_description', sa.Text(), nullable=False),
        sa.Column('expected_outcome', sa.Text(), nullable=False),
        sa.Column('technical_feasible', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('technical_limitations_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('required_conditions_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('authorization_status', sa.String(50), nullable=False, server_default='unclear'),
        sa.Column('applicable_rules_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('permission_requirements_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('requires_human_review', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('confidence', sa.Numeric(3, 2), nullable=False),
        sa.Column('permission_level', sa.String(20), nullable=False, server_default='unclear'),
        sa.Column('status', sa.String(20), nullable=False, server_default='analyzed'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("authorization_status IN ('permitted','restricted','unclear','prohibited','requires_review')", name='ck_combination_auth_status'),
        sa.CheckConstraint("permission_level IN ('explicitly_permitted','unclear','technically_possible_contrary','clearly_prohibited')", name='ck_combination_perm_level'),
        sa.CheckConstraint("status IN ('analyzed','validated','rejected','needs_review')", name='ck_combination_status'),
    )
    op.create_index('ix_capability_combos_project', 'capability_combinations', ['project_id', 'created_at'])

    # AdversarialAnalysis table
    op.create_table(
        'adversarial_analyses',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('document_id', sa.String(36), sa.ForeignKey('policy_documents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('constraint_id', sa.String(36), sa.ForeignKey('business_constraints.id', ondelete='SET NULL'), nullable=True),
        sa.Column('analysis_type', sa.String(50), nullable=False),
        sa.Column('findings_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('confidence', sa.Numeric(3, 2), nullable=False),
        sa.Column('evidence_refs_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('contradictions_found', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('ambiguities_found', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('status', sa.String(20), nullable=False, server_default='completed'),
        sa.Column('requires_review', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("analysis_type IN ('alternative_interpretation','assumption_challenge','boundary_exploration','combination_analysis','contradiction_detection')", name='ck_adversarial_type'),
    )
    op.create_index('ix_adversarial_project', 'adversarial_analyses', ['project_id', 'created_at'])


def downgrade() -> None:
    op.drop_table('adversarial_analyses')
    op.drop_table('capability_combinations')
    op.drop_table('capabilities')
    op.drop_table('extracted_rules')
    op.drop_table('policy_documents')
