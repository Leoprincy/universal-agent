"""Stage 16: Advanced Autonomy & Permission Intelligence

Revision ID: g1h2i3j4k5l6
Revises: f7a1b2c3d4e5
Create Date: 2025-01-01 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'g1h2i3j4k5l6'
down_revision = 'a2b3c4d5e6f7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # AutonomyConfig table
    op.create_table(
        'autonomy_configs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('global_level', sa.String(10), nullable=False, server_default='A'),
        sa.Column('action_levels_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('action_overrides_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('daily_budget_usd', sa.Numeric(12, 4), nullable=True),
        sa.Column('monthly_budget_usd', sa.Numeric(12, 4), nullable=True),
        sa.Column('max_concurrent_actions', sa.Integer, nullable=False, server_default='5'),
        sa.Column('max_actions_per_hour', sa.Integer, nullable=False, server_default='100'),
        sa.Column('max_execution_time_seconds', sa.Integer, nullable=False, server_default='3600'),
        sa.Column('max_retries', sa.Integer, nullable=False, server_default='3'),
        sa.Column('require_approval_for_external', sa.Boolean, nullable=False, server_default='true'),
        sa.Column('require_approval_for_financial', sa.Boolean, nullable=False, server_default='true'),
        sa.Column('require_approval_for_destructive', sa.Boolean, nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('project_id', name='uq_autonomy_config_project'),
        sa.CheckConstraint("global_level IN ('A','B','C')", name='ck_autonomy_config_level'),
    )
    op.create_index('ix_autonomy_configs_project', 'autonomy_configs', ['project_id'])

    # AutonomyDecision table
    op.create_table(
        'autonomy_decisions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('requesting_agent', sa.String(100), nullable=False),
        sa.Column('action_type', sa.String(100), nullable=False),
        sa.Column('action_category', sa.String(50), nullable=False),
        sa.Column('action_description', sa.Text(), nullable=False),
        sa.Column('action_payload_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('technical_feasible', sa.Boolean, nullable=False, server_default='true'),
        sa.Column('technical_notes', sa.Text(), nullable=True),
        sa.Column('authorized', sa.Boolean, nullable=False, server_default='false'),
        sa.Column('authorization_reason', sa.Text(), nullable=True),
        sa.Column('risk_score', sa.Numeric(5, 4), nullable=False, server_default='0'),
        sa.Column('risk_classification', sa.String(20), nullable=False, server_default='low'),
        sa.Column('risk_factors_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('autonomy_level', sa.String(10), nullable=False),
        sa.Column('approval_id', sa.String(36), nullable=True),
        sa.Column('approval_status', sa.String(20), nullable=True),
        sa.Column('resource_reservation_id', sa.String(36), nullable=True),
        sa.Column('estimated_cost', sa.Numeric(12, 4), nullable=True),
        sa.Column('actual_cost', sa.Numeric(12, 4), nullable=True),
        sa.Column('decision', sa.String(20), nullable=False),
        sa.Column('decision_reason', sa.Text(), nullable=False),
        sa.Column('execution_status', sa.String(20), nullable=True),
        sa.Column('execution_result_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('execution_error', sa.Text(), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('executed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("autonomy_level IN ('A','B','C')", name='ck_autonomy_decision_level'),
        sa.CheckConstraint("decision IN ('approved','denied','pending_approval','executed','failed','cancelled')", name='ck_autonomy_decision_status'),
        sa.CheckConstraint("risk_classification IN ('low','medium','high','critical')", name='ck_autonomy_risk_class'),
    )
    op.create_index('ix_autonomy_decisions_project', 'autonomy_decisions', ['project_id', 'created_at'])
    op.create_index('ix_autonomy_decisions_status', 'autonomy_decisions', ['project_id', 'decision'])
    op.create_index('ix_autonomy_decisions_agent', 'autonomy_decisions', ['requesting_agent'])

    # ResourceReservation table
    op.create_table(
        'resource_reservations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('decision_id', sa.String(36), sa.ForeignKey('autonomy_decisions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('resource_type', sa.String(50), nullable=False),
        sa.Column('amount', sa.Numeric(12, 4), nullable=False),
        sa.Column('unit', sa.String(20), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='reserved'),
        sa.Column('idempotency_key', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('released_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('idempotency_key', name='uq_resource_res_idem'),
        sa.CheckConstraint("resource_type IN ('budget','api_calls','concurrent_slots','execution_time','rate_limit')", name='ck_resource_type'),
        sa.CheckConstraint("status IN ('reserved','committed','released','expired')", name='ck_resource_status'),
    )
    op.create_index('ix_resource_res_project', 'resource_reservations', ['project_id', 'status'])
    op.create_index('ix_resource_res_type', 'resource_reservations', ['resource_type', 'status'])

    # ApprovalRequest table
    op.create_table(
        'approval_requests',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('decision_id', sa.String(36), sa.ForeignKey('autonomy_decisions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('action_type', sa.String(100), nullable=False),
        sa.Column('action_description', sa.Text(), nullable=False),
        sa.Column('risk_score', sa.Numeric(5, 4), nullable=False),
        sa.Column('risk_classification', sa.String(20), nullable=False),
        sa.Column('approval_scope_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('decided_by', sa.String(120), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('decision_reason', sa.Text(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('approval_version', sa.Integer, nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('pending','approved','rejected','expired','revoked')", name='ck_approval_status'),
        sa.CheckConstraint("risk_classification IN ('low','medium','high','critical')", name='ck_approval_risk_class'),
    )
    op.create_index('ix_approval_requests_project', 'approval_requests', ['project_id', 'status'])
    op.create_index('ix_approval_requests_decision', 'approval_requests', ['decision_id'])
    op.create_index('ix_approval_requests_expires', 'approval_requests', ['expires_at'])


def downgrade() -> None:
    op.drop_table('approval_requests')
    op.drop_table('resource_reservations')
    op.drop_table('autonomy_decisions')
    op.drop_table('autonomy_configs')
