"""stage14_1_cybersecurity

Revision ID: b3d5f7a9c1e2
Revises: 90a9413645b8
Create Date: 2026-11-28 23:30:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b3d5f7a9c1e2'
down_revision: Union[str, None] = '90a9413645b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('security_authorization_scopes',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='pending', nullable=False),
    sa.Column('authorized_targets_json', sa.JSON(), nullable=False),
    sa.Column('permitted_types_json', sa.JSON(), nullable=False),
    sa.Column('prohibited_types_json', sa.JSON(), nullable=False),
    sa.Column('authorization_ref', sa.String(length=300), nullable=True),
    sa.Column('valid_from', sa.DateTime(timezone=True), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('max_requests_per_minute', sa.Integer(), server_default='30', nullable=False),
    sa.Column('max_concurrent_jobs', sa.Integer(), server_default='2', nullable=False),
    sa.Column('allowed_windows_json', sa.JSON(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_by', sa.String(length=100), server_default='default', nullable=False),
    sa.Column('approved_by', sa.String(length=100), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('suspended_by', sa.String(length=100), nullable=True),
    sa.Column('suspended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_by', sa.String(length=100), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('pending','active','suspended','expired','revoked')", name='ck_sec_scope_status'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_scope_project_status', 'security_authorization_scopes', ['project_id', 'status'], unique=False)
    op.create_index(op.f('ix_security_authorization_scopes_project_id'), 'security_authorization_scopes', ['project_id'], unique=False)

    op.create_table('security_assets',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('asset_type', sa.String(length=30), nullable=False),
    sa.Column('value', sa.String(length=500), nullable=False),
    sa.Column('owner_contact', sa.String(length=200), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('metadata_json', sa.JSON(), nullable=True),
    sa.Column('created_by', sa.String(length=100), server_default='default', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("asset_type IN ('domain','hostname','ip','ip_range','url','other')", name='ck_sec_asset_type'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_asset_project', 'security_assets', ['project_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_security_assets_project_id'), 'security_assets', ['project_id'], unique=False)

    op.create_table('security_policies',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('rules_json', sa.JSON(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_by', sa.String(length=100), server_default='default', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_policy_project', 'security_policies', ['project_id', 'enabled'], unique=False)
    op.create_index(op.f('ix_security_policies_project_id'), 'security_policies', ['project_id'], unique=False)

    op.create_table('security_scan_profiles',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('scope_id', sa.String(length=36), nullable=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('assessment_type', sa.String(length=60), nullable=False),
    sa.Column('parameters_json', sa.JSON(), nullable=True),
    sa.Column('timeout_seconds', sa.Integer(), server_default='300', nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('created_by', sa.String(length=100), server_default='default', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['scope_id'], ['security_authorization_scopes.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_profile_project', 'security_scan_profiles', ['project_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_security_scan_profiles_project_id'), 'security_scan_profiles', ['project_id'], unique=False)

    op.create_table('security_assessments',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('scope_id', sa.String(length=36), nullable=False),
    sa.Column('scan_profile_id', sa.String(length=36), nullable=True),
    sa.Column('assessment_type', sa.String(length=60), nullable=False),
    sa.Column('target', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='requested', nullable=False),
    sa.Column('policy_decision_json', sa.JSON(), nullable=True),
    sa.Column('job_id', sa.String(length=36), nullable=True),
    sa.Column('requested_by', sa.String(length=100), nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('result_json', sa.JSON(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('cancel_requested_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancel_requested_by', sa.String(length=100), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('requested','authorized','running','completed','blocked','failed','cancelled')", name='ck_sec_assessment_status'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['scan_profile_id'], ['security_scan_profiles.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['scope_id'], ['security_authorization_scopes.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_assessment_project_created', 'security_assessments', ['project_id', 'created_at'], unique=False)
    op.create_index('ix_sec_assessment_scope_status', 'security_assessments', ['scope_id', 'status'], unique=False)
    op.create_index(op.f('ix_security_assessments_project_id'), 'security_assessments', ['project_id'], unique=False)
    op.create_index(op.f('ix_security_assessments_scope_id'), 'security_assessments', ['scope_id'], unique=False)

    op.create_table('security_audit_events',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('scope_id', sa.String(length=36), nullable=True),
    sa.Column('assessment_id', sa.String(length=36), nullable=True),
    sa.Column('event_type', sa.String(length=60), nullable=False),
    sa.Column('actor', sa.String(length=100), nullable=False),
    sa.Column('details_json', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_audit_project_created', 'security_audit_events', ['project_id', 'created_at'], unique=False)
    op.create_index('ix_sec_audit_scope', 'security_audit_events', ['scope_id', 'created_at'], unique=False)
    op.create_index('ix_sec_audit_assessment', 'security_audit_events', ['assessment_id'], unique=False)
    op.create_index(op.f('ix_security_audit_events_project_id'), 'security_audit_events', ['project_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_security_audit_events_project_id'), table_name='security_audit_events')
    op.drop_index('ix_sec_audit_assessment', table_name='security_audit_events')
    op.drop_index('ix_sec_audit_scope', table_name='security_audit_events')
    op.drop_index('ix_sec_audit_project_created', table_name='security_audit_events')
    op.drop_table('security_audit_events')
    op.drop_index(op.f('ix_security_assessments_scope_id'), table_name='security_assessments')
    op.drop_index(op.f('ix_security_assessments_project_id'), table_name='security_assessments')
    op.drop_index('ix_sec_assessment_scope_status', table_name='security_assessments')
    op.drop_index('ix_sec_assessment_project_created', table_name='security_assessments')
    op.drop_table('security_assessments')
    op.drop_index(op.f('ix_security_scan_profiles_project_id'), table_name='security_scan_profiles')
    op.drop_index('ix_sec_profile_project', table_name='security_scan_profiles')
    op.drop_table('security_scan_profiles')
    op.drop_index(op.f('ix_security_policies_project_id'), table_name='security_policies')
    op.drop_index('ix_sec_policy_project', table_name='security_policies')
    op.drop_table('security_policies')
    op.drop_index(op.f('ix_security_assets_project_id'), table_name='security_assets')
    op.drop_index('ix_sec_asset_project', table_name='security_assets')
    op.drop_table('security_assets')
    op.drop_index(op.f('ix_security_authorization_scopes_project_id'), table_name='security_authorization_scopes')
    op.drop_index('ix_sec_scope_project_status', table_name='security_authorization_scopes')
    op.drop_table('security_authorization_scopes')
