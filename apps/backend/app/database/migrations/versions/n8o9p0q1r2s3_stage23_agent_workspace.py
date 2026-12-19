"""Stage 23: Agent Workspace

Revision ID: n8o9p0q1r2s3
Revises: m7n8o9p0q1r2
Create Date: 2024-01-23

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'n8o9p0q1r2s3'
down_revision = 'm7n8o9p0q1r2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'workspace_conversations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('title', sa.String(300), nullable=False,
                  server_default='New chat'),
        sa.Column('summary', sa.Text, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index('ix_workspace_conv_project',
                    'workspace_conversations', ['project_id', 'updated_at'])

    op.create_table(
        'workspace_messages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('conversation_id', sa.String(36),
                  sa.ForeignKey('workspace_conversations.id',
                                ondelete='CASCADE'),
                  nullable=False),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('content', sa.Text, nullable=False, server_default=''),
        sa.Column('tool_calls', postgresql.JSONB, nullable=True),
        sa.Column('results', postgresql.JSONB, nullable=True),
        sa.Column('steps', postgresql.JSONB, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "role IN ('user','assistant','tool','system')",
            name='ck_workspace_message_role'),
    )
    op.create_index('ix_workspace_msg_conv', 'workspace_messages',
                    ['conversation_id', 'created_at'])
    op.create_index('ix_workspace_messages_project_id',
                    'workspace_messages', ['project_id'])
    op.create_index('ix_workspace_messages_conversation_id',
                    'workspace_messages', ['conversation_id'])

    op.create_table(
        'workspace_memory',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('note', sa.Text, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index('ix_workspace_memory_project_id',
                    'workspace_memory', ['project_id'])


def downgrade() -> None:
    op.drop_table('workspace_memory')
    op.drop_table('workspace_messages')
    op.drop_table('workspace_conversations')
