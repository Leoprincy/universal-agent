"""Stage 24 RAG — retrieval-augmented answers over project data.

Local-only: embeddings and chat completions go to the configured Ollama
instance. Retrieval is hybrid (pgvector cosine + Postgres full-text,
merged with reciprocal rank fusion) and always filtered by project_id.
"""
