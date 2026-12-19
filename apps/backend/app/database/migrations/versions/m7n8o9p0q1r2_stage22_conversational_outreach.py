"""Stage 22: Conversational Outreach

Revision ID: m7n8o9p0q1r2
Revises: l6m7n8o9p0q1
Create Date: 2024-01-22

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'm7n8o9p0q1r2'
down_revision = 'l6m7n8o9p0q1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'conversation_threads',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('prospect_id', sa.String(36),
                  sa.ForeignKey('prospects.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('contact_id', sa.String(36),
                  sa.ForeignKey('crm_contacts.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('channel', sa.String(30), nullable=False,
                  server_default='email'),
        sa.Column('prospect_address', sa.String(300), nullable=False),
        sa.Column('our_address', sa.String(300), nullable=True),
        sa.Column('subject', sa.String(500), nullable=True),
        sa.Column('status', sa.String(30), nullable=False,
                  server_default='open'),
        sa.Column('auto_reply_count', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('last_inbound_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_outbound_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('open','closed','suppressed')",
            name='ck_conversation_thread_status'),
    )
    op.create_index('ix_conversation_threads_project_id',
                    'conversation_threads', ['project_id'])
    op.create_index('ix_conversation_threads_prospect_id',
                    'conversation_threads', ['prospect_id'])
    op.create_index('ix_conversation_threads_contact_id',
                    'conversation_threads', ['contact_id'])
    op.create_index('ix_conversation_threads_project_prospect',
                    'conversation_threads', ['project_id', 'prospect_id'])
    op.create_index('ix_conversation_threads_project_address',
                    'conversation_threads', ['project_id', 'prospect_address'])

    op.create_table(
        'thread_messages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('thread_id', sa.String(36),
                  sa.ForeignKey('conversation_threads.id',
                                ondelete='CASCADE'),
                  nullable=True),
        sa.Column('prospect_id', sa.String(36),
                  sa.ForeignKey('prospects.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('direction', sa.String(10), nullable=False),
        sa.Column('channel', sa.String(30), nullable=False,
                  server_default='email'),
        sa.Column('from_address', sa.String(300), nullable=True),
        sa.Column('to_address', sa.String(300), nullable=True),
        sa.Column('subject', sa.String(500), nullable=True),
        sa.Column('body_text', sa.Text, nullable=False, server_default=''),
        sa.Column('rfc_message_id', sa.String(500), nullable=True),
        sa.Column('in_reply_to', sa.String(500), nullable=True),
        sa.Column('references', sa.Text, nullable=True),
        sa.Column('classification', sa.String(40), nullable=True),
        sa.Column('confidence', sa.Numeric(5, 4), nullable=True),
        sa.Column('classification_reason', sa.Text, nullable=True),
        sa.Column('classification_flags', postgresql.JSONB, nullable=True),
        sa.Column('facts_used', postgresql.JSONB, nullable=True),
        sa.Column('requires_human', sa.Boolean, nullable=False,
                  server_default=sa.false()),
        sa.Column('human_reason', sa.Text, nullable=True),
        sa.Column('matched', sa.Boolean, nullable=False,
                  server_default=sa.false()),
        sa.Column('auto_generated', sa.Boolean, nullable=False,
                  server_default=sa.false()),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('provider_message_id', sa.String(200), nullable=True),
        sa.Column('error', sa.String(500), nullable=True),
        sa.Column('raw_size', sa.Integer, nullable=True),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "direction IN ('inbound','outbound')",
            name='ck_thread_message_direction'),
        sa.CheckConstraint(
            "status IN ('received','classified','actioned','unmatched',"
            "'draft_pending','approved','auto_approved','queued','sent',"
            "'failed','rejected','suppressed')",
            name='ck_thread_message_status'),
    )
    op.create_index('ix_thread_messages_project_id',
                    'thread_messages', ['project_id'])
    op.create_index('ix_thread_messages_thread_id',
                    'thread_messages', ['thread_id'])
    op.create_index('ix_thread_messages_prospect_id',
                    'thread_messages', ['prospect_id'])
    op.create_index('ix_thread_messages_thread',
                    'thread_messages', ['thread_id', 'created_at'])
    op.create_index('ix_thread_messages_project_status',
                    'thread_messages', ['project_id', 'status'])
    op.create_index('ix_thread_messages_unmatched',
                    'thread_messages', ['project_id', 'matched'])

    op.create_table(
        'outreach_inbox_state',
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  primary_key=True),
        sa.Column('last_poll_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_status', sa.String(40), nullable=True),
        sa.Column('last_error', sa.String(500), nullable=True),
        sa.Column('messages_fetched', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('consecutive_failures', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('next_retry_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table('outreach_inbox_state')
    op.drop_table('thread_messages')
    op.drop_table('conversation_threads')
