# Stage 24 — RAG over project data (local Ollama only)

Branch: `feature/rag-chat` (off `main`, **not merged**)
Date: 2026-12-26

## What was built

Grounded, cited question-answering over a project's own data using only
local Ollama (embeddings + chat). Structured questions keep using the
existing deterministic workspace tools; open questions go to RAG.

### Storage
- `docker-compose.yml` + `docker-compose.prod.yml`: postgres image →
  `pgvector/pgvector:pg16`.
- Alembic `o9p0q1r2s3t4` (single head): `CREATE EXTENSION vector`,
  `rag_documents`, `rag_chunks` (`embedding vector(768)`),
  `rag_index_runs`; HNSW cosine index + GIN full-text index; falls back
  to text column / FTS-only when the extension is absent
  (`store.vector_capable()` probes `udt_name`).

### Embeddings (`app/rag/embeddings.py`)
- Ollama `/api/embed`, default `nomic-embed-text` (`UGA_RAG_EMBED_MODEL`),
  batching (`UGA_RAG_EMBED_BATCH`), timeout, one retry, fail-closed
  (`EmbedError`). Model name + dim recorded per chunk; model change
  triggers re-embed (`chunks_need_rebuild`).

### Ingestion (`app/rag/sources.py`, `indexer.py`, `store.py`, `handlers.py`)
- Sources: research records, prospects, prospect evidence, learnings,
  campaigns, thread messages, security cases, workspace files
  (txt/md/csv/json/pdf/docx + code/log types).
- Idempotent via `content_hash`; changed content re-chunks, vanished
  sources soft-delete, per-doc failures don't kill the run.
- Secrets never indexed: `.env`, keys, credentials by name; metadata
  keys matching secret patterns dropped; values coerced JSON-safe.
- Size caps: `UGA_RAG_MAX_DOCS_PER_RUN`, `UGA_RAG_MAX_FILE_BYTES`.
- Worker job `rag.index` + backfill CLI:
  `python -m app.rag.backfill --project <slug>` (`--all`, `--source-type`).

### Retrieval (`app/rag/retrieve.py`)
- Hybrid: pgvector cosine `<=>` + Postgres `tsvector`/`ts_rank`, merged
  with RRF (k=60). Mandatory `project_id` filter on every query —
  cross-project returns nothing by construction.
- Filters: `source_type`, date range, group tag. top-k default 8
  (`UGA_RAG_TOP_K`), vector floor `UGA_RAG_MIN_VECTOR_SCORE` (0.5),
  ≤2 chunks per document for diversity, de-duplicated.
- FTS-only degradation when the vector extension/column is missing or
  Ollama embeddings fail.

### Answering (`app/rag/ask.py`)
- `POST /projects/{p}/rag/ask` and `/rag/ask/stream` (SSE deltas).
- Prompt: excerpts in the **user** turn inside `<<<EXCERPT n>>>`
  delimiters; system prompt declares them untrusted data and requires
  inline `[n]` citations; answers only from excerpts or says
  "I don't have that in the data." `num_ctx=8192`.
- Sufficiency gate: top chunk needs an FTS hit or vector score ≥ floor;
  otherwise `status=insufficient` without calling the model.
- Per-project toggle: `PUT /rag/settings`, status: `GET /rag/index/status`,
  reindex: `POST /rag/index` (queued job, or `{"sync": true}`).
- Chat integration (`services/workspace.py`): `/ask <question>` forces
  RAG; unmatched questions that look like questions go to RAG; tool
  matches with an open research angle run **both** and show both.
  Deterministic commands/memory/slash unchanged.

## Verification

- Backend tests: **1217 passed** on real PostgreSQL (pgvector) + Redis,
  including 21 new `tests/test_rag.py` covering isolation, deletion,
  reindex, changed-content, injection-as-data, FTS fallback, Ollama
  down, oversized/secret files, embed batching/retry, model-change
  re-embed.
- Dashboard tests: **34 passed** (frontend untouched).
- Alembic: single head `o9p0q1r2s3t4`.

## Eval — 42 questions on `frenvi-demo` (real data)

Index: 59 documents / 69 chunks, all embedded (nomic-embed-text, GPU).
Idempotent re-index: 59 seen / 0 written in ~1s.

| Metric | Result |
|---|---|
| recall@5 vector-only | **1.00** (29 answerable) |
| recall@5 FTS-only | 0.31 |
| recall@5 hybrid (RRF) | **1.00** |
| answerable answered | 29/29 |
| correctly grounded (heuristic) | 25/29 |
| correct refusals (of 13) | **13/13** |
| retrieve latency p50 | 342 ms |
| answer latency p50 / mean | 3.9 s / 6.3 s |

Honest failures:
- 4 answerable questions were refused by the 7B model despite good
  retrieval (restaurant-staffing ×3, Munger ×1) — retrieved chunks are
  raw page dumps with nav junk; the answer text is present but buried.
  Better excerpt selection / source cleanup would help.
- FTS-only recall is weak (0.31): `plainto_tsquery` ANDs all query
  terms, so natural-language questions rarely match. Hybrid covers it,
  but FTS is not a standalone-quality leg.
- Grounding metric is a heuristic (≥30% content-word overlap with
  retrieved text + citations present), not human-verified.

Full per-question results: `apps/backend/scripts/rag_eval_results.json`;
questions: `apps/backend/scripts/rag_eval_questions.json`;
harness: `apps/backend/scripts/eval_rag.py`.

## Known limits / decisions for you

1. **Chat model is qwen2.5-coder:7b** — answers are grounded but the
   refusal-vs-answer calibration is imperfect (4 false refusals above).
   A better instruct model would likely fix most of them.
2. **Incremental indexing** is run-based (full project scan, idempotent).
   There's no per-record hook on every CRUD path yet — edits are picked
   up on the next `rag.index` run/backfill. Want per-source job triggers?
3. **`thread_messages` is empty** in dev data; conversation indexing is
   implemented but unproven at scale.
4. **Workspace files** index only when `UGA_WORKSPACE_DIR` is set.
5. pgvector prod compose uses the same image; prod DB needs
   `alembic upgrade head` on deploy.
