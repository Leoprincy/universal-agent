# Runbook: migrate PostgreSQL → pgvector image (Stage 24 RAG)

Verified end-to-end on 2026-12-26 against real dev data (148 tables).

## Why

Stage 24 adds `rag_chunks.embedding vector(768)` + HNSW. The migration
(`o9p0q1r2s3t4`) **requires the pgvector extension**; on a stock
`postgres:16-alpine` image it degrades to a `text` column (FTS-only).
To get vector search you must run a pgvector-capable image.

## Path (zero-downtime-ish, dump/restore into a NEW volume)

Do **not** edit the existing volume in place. Restore into a fresh
pgvector container, verify, then repoint the app.

```bash
# 1. Dump the OLD database (run inside the old container)
docker exec <old-pg> pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -Fc -f /tmp/uga.dump
docker cp <old-pg>:/tmp/uga.dump ./uga.dump

# 2. Start the NEW pgvector container (new volume)
docker run -d --name <new-pg> \
    -e POSTGRES_DB="$POSTGRES_DB" -e POSTGRES_USER="$POSTGRES_USER" \
    -e POSTGRES_PASSWORD="$POSTGRES_PASSWORD" \
    -p 127.0.0.1:<port>:5432 \
    -v <new-volume>:/var/lib/postgresql/data \
    pgvector/pgvector:pg16

# 3. Restore
docker cp uga.dump <new-pg>:/tmp/uga.dump
docker exec <new-pg> pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    --no-owner --no-privileges /tmp/uga.dump

# 4. Enable the extension, then migrate schema
docker exec <new-pg> psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "CREATE EXTENSION IF NOT EXISTS vector;"
cd apps/backend
UGA_DATABASE_URL="postgresql+psycopg://<user>:<pass>@127.0.0.1:<port>/<db>" \
    .venv/Scripts/python -m alembic upgrade head

# 5. Verify row counts match the old DB (see check below), then repoint
#    UGA_DATABASE_URL / compose to the new container and restart.
```

## Verification performed (2026-12-26)

- Dump of dev `universal_growth` (postgres:16-alpine content) restored
  into `pgvector/pgvector:pg16`: **148/148 tables, row counts identical**
  (diffed every public base table).
- `alembic upgrade head` on the pgvector container: `rag_*` tables
  created, `embedding vector(768)`, `ix_rag_chunk_embedding_hnsw` present,
  `alembic_version = o9p0q1r2s3t4`.

Row-count check used:

```sql
-- run on BOTH databases, diff the outputs
select string_agg(format('select %L as t, count(*) as c from %I.%I',
    table_name, table_schema, table_name), ' union all ')
from information_schema.tables
where table_schema='public' and table_type='BASE TABLE';
-- then: <that query> order by 1
```

## Gotchas

- **Direction matters.** Restoring a pgvector dump INTO plain
  `postgres:16` fails on `rag_chunks` (unknown type `vector`) — the
  rag tables simply won't exist there; `alembic` will recreate them as
  `text` on next upgrade. Always migrate plain → pgvector, never back.
- `CREATE EXTENSION vector` must run **before** `alembic upgrade head`
  or the migration takes the FTS-only fallback path.
- `UGA_RAG_EMBED_DIM` (default 768) must match the embedding model's
  output dimension at migration time.
- After cutover, run a backfill to populate the index:
  `python -m app.rag.backfill --all` (or `POST /rag/index`).
