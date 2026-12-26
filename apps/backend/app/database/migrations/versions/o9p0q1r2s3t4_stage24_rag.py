"""Stage 24: RAG retrieval (pgvector + full-text hybrid)

Revision ID: o9p0q1r2s3t4
Revises: n8o9p0q1r2s3
Create Date: 2026-12-26

Creates rag_documents, rag_chunks and rag_index_runs. When the pgvector
extension is available the chunk embedding is a ``vector`` column with an
HNSW index; otherwise it degrades to ``text`` and retrieval falls back to
full-text search only. The migration never fails on a stock PostgreSQL
image — vector support is detected, not assumed.
"""

import os

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy import text as sql_text

revision = 'o9p0q1r2s3t4'
down_revision = 'n8o9p0q1r2s3'
branch_labels = None
depends_on = None


def _vector_available(bind) -> bool:
    row = bind.execute(sql_text(
        "SELECT COUNT(*) FROM pg_available_extensions "
        "WHERE name = 'vector'")).scalar()
    return bool(row)


def upgrade() -> None:
    bind = op.get_bind()
    has_vector = _vector_available(bind)
    if has_vector:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # pgvector index access methods require a fixed dimension. Default
    # matches nomic-embed-text (768); set UGA_EMBED_DIM before migrating
    # when using a different embedding model (e.g. 1024 for bge-m3).
    embed_dim = int(os.environ.get("UGA_EMBED_DIM", "768"))

    op.create_table(
        'rag_documents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('source_type', sa.String(60), nullable=False),
        sa.Column('source_id', sa.String(80), nullable=False),
        sa.Column('source_url', sa.String(2048), nullable=True),
        sa.Column('title', sa.String(500), nullable=False,
                  server_default=''),
        sa.Column('content_hash', sa.String(64), nullable=False),
        sa.Column('metadata_json', postgresql.JSONB, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('project_id', 'source_type', 'source_id',
                            name='uq_rag_doc_source'),
    )
    op.create_index('ix_rag_doc_project', 'rag_documents', ['project_id'])
    op.create_index('ix_rag_doc_project_type', 'rag_documents',
                    ['project_id', 'source_type'])

    op.create_table(
        'rag_chunks',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('document_id', sa.String(36),
                  sa.ForeignKey('rag_documents.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('source_type', sa.String(60), nullable=False),
        sa.Column('source_id', sa.String(80), nullable=False),
        sa.Column('source_url', sa.String(2048), nullable=True),
        sa.Column('title', sa.String(500), nullable=False,
                  server_default=''),
        sa.Column('chunk_index', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('text', sa.Text, nullable=False),
        sa.Column('embedding', sa.Text(), nullable=True),
        sa.Column('embedding_model', sa.String(120), nullable=True),
        sa.Column('embedding_dim', sa.Integer, nullable=True),
        sa.Column('content_hash', sa.String(64), nullable=False),
        sa.Column('metadata_json', postgresql.JSONB, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    )
    # The ORM declares embedding as Text for portability; the real column
    # type is fixed here where we know whether pgvector exists.
    if has_vector:
        op.execute(f"ALTER TABLE rag_chunks ALTER COLUMN embedding "
                   f"TYPE vector({embed_dim}) "
                   f"USING embedding::text::vector({embed_dim})")
    else:
        op.execute("ALTER TABLE rag_chunks ALTER COLUMN embedding "
                   "TYPE text USING embedding::text")
    op.create_index('ix_rag_chunk_project', 'rag_chunks', ['project_id'])
    op.create_index('ix_rag_chunk_project_type', 'rag_chunks',
                    ['project_id', 'source_type'])
    op.create_index('ix_rag_chunk_doc', 'rag_chunks',
                    ['document_id', 'chunk_index'])

    if has_vector:
        op.execute(
            "CREATE INDEX ix_rag_chunk_embedding_hnsw ON rag_chunks "
            "USING hnsw (embedding vector_cosine_ops)")
    # GIN full-text index (expression) — works with or without pgvector.
    op.execute(
        "CREATE INDEX ix_rag_chunk_fts ON rag_chunks USING gin "
        "(to_tsvector('english', text))")

    op.create_table(
        'rag_index_runs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('status', sa.String(20), nullable=False,
                  server_default='running'),
        sa.Column('trigger', sa.String(30), nullable=False,
                  server_default='manual'),
        sa.Column('source_types', postgresql.JSONB, nullable=True),
        sa.Column('documents_seen', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('documents_written', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('chunks_written', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('chunks_deleted', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('errors', sa.Integer, nullable=False,
                  server_default='0'),
        sa.Column('error_detail', sa.Text, nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_rag_run_project', 'rag_index_runs', ['project_id'])


def downgrade() -> None:
    op.drop_table('rag_index_runs')
    op.drop_table('rag_chunks')
    op.drop_table('rag_documents')
    # The vector extension is left installed — other objects may use it.
