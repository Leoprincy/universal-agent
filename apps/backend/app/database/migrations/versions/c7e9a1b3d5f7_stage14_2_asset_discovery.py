"""stage14_2_asset_discovery

Revision ID: c7e9a1b3d5f7
Revises: b3d5f7a9c1e2
Create Date: 2026-11-28 23:59:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c7e9a1b3d5f7'
down_revision: Union[str, None] = 'b3d5f7a9c1e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('security_inventory_assets',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('scope_id', sa.String(length=36), nullable=True),
    sa.Column('asset_type', sa.String(length=30), nullable=False),
    sa.Column('identifier', sa.String(length=500), nullable=False),
    sa.Column('parent_asset_id', sa.String(length=36), nullable=True),
    sa.Column('discovery_source', sa.String(length=40), server_default='manual', nullable=False),
    sa.Column('verification_state', sa.String(length=20), server_default='unverified', nullable=False),
    sa.Column('state', sa.String(length=20), server_default='active', nullable=False),
    sa.Column('miss_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('risk_state', sa.String(length=20), server_default='unknown', nullable=False),
    sa.Column('metadata_json', sa.JSON(), nullable=True),
    sa.Column('first_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_by', sa.String(length=100), server_default='system', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("asset_type IN ('domain','subdomain','hostname','ip','ip_range','url','service','certificate','technology','cloud_endpoint','api')", name='ck_sec_inv_asset_type'),
    sa.CheckConstraint("verification_state IN ('unverified','verified','invalid')", name='ck_sec_inv_verification'),
    sa.CheckConstraint("state IN ('active','inactive')", name='ck_sec_inv_state'),
    sa.CheckConstraint("risk_state IN ('unknown','none','low','medium','high','critical')", name='ck_sec_inv_risk'),
    sa.ForeignKeyConstraint(['parent_asset_id'], ['security_inventory_assets.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['scope_id'], ['security_authorization_scopes.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'asset_type', 'identifier', name='uq_sec_inv_asset_dedup')
    )
    op.create_index('ix_sec_inv_project_type', 'security_inventory_assets', ['project_id', 'asset_type'], unique=False)
    op.create_index('ix_sec_inv_scope', 'security_inventory_assets', ['scope_id', 'last_seen_at'], unique=False)
    op.create_index(op.f('ix_security_inventory_assets_project_id'), 'security_inventory_assets', ['project_id'], unique=False)
    op.create_index(op.f('ix_security_inventory_assets_scope_id'), 'security_inventory_assets', ['scope_id'], unique=False)
    op.create_index(op.f('ix_security_inventory_assets_parent_asset_id'), 'security_inventory_assets', ['parent_asset_id'], unique=False)

    op.create_table('security_asset_relationships',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('source_asset_id', sa.String(length=36), nullable=False),
    sa.Column('target_asset_id', sa.String(length=36), nullable=False),
    sa.Column('relationship_type', sa.String(length=40), nullable=False),
    sa.Column('evidence_json', sa.JSON(), nullable=True),
    sa.Column('discovery_source', sa.String(length=40), server_default='manual', nullable=False),
    sa.Column('first_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("relationship_type IN ('resolves_to','delegates_to','hosts','covers','issued_for','runs_service','uses_technology','parent_of','same_host')", name='ck_sec_rel_type'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['source_asset_id'], ['security_inventory_assets.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['target_asset_id'], ['security_inventory_assets.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'source_asset_id', 'target_asset_id', 'relationship_type', 'discovery_source', name='uq_sec_rel_dedup')
    )
    op.create_index('ix_sec_rel_target', 'security_asset_relationships', ['target_asset_id'], unique=False)
    op.create_index(op.f('ix_security_asset_relationships_project_id'), 'security_asset_relationships', ['project_id'], unique=False)
    op.create_index(op.f('ix_security_asset_relationships_source_asset_id'), 'security_asset_relationships', ['source_asset_id'], unique=False)
    op.create_index(op.f('ix_security_asset_relationships_target_asset_id'), 'security_asset_relationships', ['target_asset_id'], unique=False)

    op.create_table('security_discovery_runs',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('scope_id', sa.String(length=36), nullable=False),
    sa.Column('assessment_ids_json', sa.JSON(), nullable=True),
    sa.Column('job_id', sa.String(length=36), nullable=True),
    sa.Column('methods_json', sa.JSON(), nullable=False),
    sa.Column('targets_json', sa.JSON(), nullable=True),
    sa.Column('status', sa.String(length=20), server_default='requested', nullable=False),
    sa.Column('stats_json', sa.JSON(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('requested_by', sa.String(length=100), nullable=False),
    sa.Column('cancel_requested_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancel_requested_by', sa.String(length=100), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('requested','authorized','running','completed','partial','failed','blocked','cancelled')", name='ck_sec_disc_status'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['scope_id'], ['security_authorization_scopes.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_disc_project_created', 'security_discovery_runs', ['project_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_security_discovery_runs_project_id'), 'security_discovery_runs', ['project_id'], unique=False)
    op.create_index(op.f('ix_security_discovery_runs_scope_id'), 'security_discovery_runs', ['scope_id'], unique=False)

    op.create_table('security_asset_events',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('asset_id', sa.String(length=36), nullable=False),
    sa.Column('run_id', sa.String(length=36), nullable=True),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('details_json', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['asset_id'], ['security_inventory_assets.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_asset_event_asset', 'security_asset_events', ['asset_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_security_asset_events_project_id'), 'security_asset_events', ['project_id'], unique=False)
    op.create_index(op.f('ix_security_asset_events_asset_id'), 'security_asset_events', ['asset_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_security_asset_events_asset_id'), table_name='security_asset_events')
    op.drop_index(op.f('ix_security_asset_events_project_id'), table_name='security_asset_events')
    op.drop_index('ix_sec_asset_event_asset', table_name='security_asset_events')
    op.drop_table('security_asset_events')
    op.drop_index(op.f('ix_security_discovery_runs_scope_id'), table_name='security_discovery_runs')
    op.drop_index(op.f('ix_security_discovery_runs_project_id'), table_name='security_discovery_runs')
    op.drop_index('ix_sec_disc_project_created', table_name='security_discovery_runs')
    op.drop_table('security_discovery_runs')
    op.drop_index(op.f('ix_security_asset_relationships_target_asset_id'), table_name='security_asset_relationships')
    op.drop_index(op.f('ix_security_asset_relationships_source_asset_id'), table_name='security_asset_relationships')
    op.drop_index(op.f('ix_security_asset_relationships_project_id'), table_name='security_asset_relationships')
    op.drop_index('ix_sec_rel_target', table_name='security_asset_relationships')
    op.drop_table('security_asset_relationships')
    op.drop_index(op.f('ix_security_inventory_assets_parent_asset_id'), table_name='security_inventory_assets')
    op.drop_index(op.f('ix_security_inventory_assets_scope_id'), table_name='security_inventory_assets')
    op.drop_index(op.f('ix_security_inventory_assets_project_id'), table_name='security_inventory_assets')
    op.drop_index('ix_sec_inv_scope', table_name='security_inventory_assets')
    op.drop_index('ix_sec_inv_project_type', table_name='security_inventory_assets')
    op.drop_table('security_inventory_assets')
