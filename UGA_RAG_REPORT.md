# Stage 24 — RAG over project data (local Ollama only)

Branch: `feature/rag-chat` (off `main`, **not merged**)
Date: 2026-12-26 (updated same day with follow-up verification)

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
  batching, timeout, one retry, fail-closed (`EmbedError`). Model name +
  dim recorded per chunk; model change triggers re-embed.

### Ingestion (`app/rag/sources.py`, `indexer.py`, `store.py`, `handlers.py`)
- Sources: research records, prospects, prospect evidence, learnings,
  campaigns, thread messages, security cases, workspace files
  (txt/md/csv/json/pdf/docx + code/log types).
- Idempotent via `content_hash`; per-doc failures don't kill the run;
  vanished sources soft-delete; chunker version (`CHUNKER_VERSION`)
  forces re-chunk when cleaning logic changes.
- Secrets never indexed: blocked file names + secret-looking metadata
  keys; values coerced JSON-safe (Decimal/datetime safe).
- Size caps: `UGA_RAG_MAX_DOCS_PER_RUN`, `UGA_RAG_MAX_FILE_BYTES`.
- Worker job `rag.index` + backfill CLI:
  `python -m app.rag.backfill --project <slug>` (`--all`, `--source-type`).

### Boilerplate stripping (`app/rag/chunking.py`)
- `clean_text()` runs before chunking: HTML entities/tags, pipe-separated
  navigation segments (site chrome vocab), login/cookie/footer lines.
  Verified on real HN-dump content.

### Retrieval (`app/rag/retrieve.py`)
- Hybrid: pgvector cosine `<=>` + Postgres `tsvector`/`ts_rank`, RRF
  (k=60). Mandatory `project_id` filter — cross-project returns nothing.
- Filters: `source_type`, date range, group tag. top-k 8, vector floor
  `UGA_RAG_MIN_VECTOR_SCORE` (0.5), ≤2 chunks/document, de-duplicated.
- FTS-only degradation when pgvector or embeddings are unavailable.

### Answering (`app/rag/ask.py`)
- `POST /projects/{p}/rag/ask` + `/rag/ask/stream` (SSE deltas).
- Excerpts in user turn inside `<<<EXCERPT n>>>` delimiters; system
  prompt marks them untrusted; inline `[n]` citations; `num_ctx=8192`.
- Sufficiency gate: FTS hit or vector score ≥ floor, else
  `status=insufficient` without a model call.
- Per-project toggle (`PUT /rag/settings`), index status
  (`GET /rag/index/status`), reindex (`POST /rag/index`, job or sync).
- Chat: `/ask …` forces RAG; question-shaped unmatched messages → RAG;
  tool+RAG hybrid shows both. Deterministic commands unchanged.

## Verification

- **pgvector image**: 1217 backend tests passed (incl. 21 RAG tests:
  isolation, deletion, reindex, changed-content, injection-as-data,
  FTS fallback, Ollama down, oversized/secret files, embed
  batch/retry, model-change re-embed).
- **plain postgres:16-alpine** (no vector ext): **1216 passed, 1
  skipped** — `test_embed_dim_mismatch_reembeds` skips when
  `vector_capable()` is false; migration takes the text-column
  fallback cleanly.
- Dashboard: 34/34 (frontend untouched). Alembic single head.

## Eval — 42 questions on `frenvi-demo` (real live-test data)

Index: 59 documents / 69 chunks, nomic-embed-text on GPU;
idempotent re-index ~1s (0 writes); clean-v2 reindex 40.6s.

### Recall@5 (retrieval only)

| Leg | v1 questions | v2 questions (rebuilt from doc inventory) |
|---|---|---|
| vector | 1.00 | 0.966 |
| FTS | 0.31 | 0.241 |
| hybrid RRF | 1.00 | 0.966 |

v2 recall miss: "prospects' qualification scores range" — an aggregate
question; RAG is not for aggregates (tools own those). Honest miss.

### Model bake-off (same 42 questions, cleaned index, qwen-family prompt)

| Model | Size | Grounded (heuristic) | Correct refusals | Answer p50 | Mean |
|---|---|---|---|---|---|
| qwen2.5-coder:7b | 7B | 24/29 | 13/13 | 10.7s | 14.6s |
| qwen2.5:7b-instruct | 7B | 27/29 | 13/13 | 10.3s | 13.4s |
| **gemma3:4b** | 4B | **28/29** | 13/13 | **7.8s** | 10.3s |
| llama3.2:3b | 3B | 24/29 | 13/13 | 4.6s | 7.1s |

- All four refuse all 13 out-of-data questions correctly.
- gemma3:4b scores best AND is the only one that fits the 4 GB GPU
  comfortably (7Bs spill ~42% onto CPU). Spot-check: its answers quote
  retrieved chunks with `[n]` citations; the heuristic can overcount on
  verbose answers, so treat 28/29 as an upper bound.
- **Recommendation: `UGA_OLLAMA_MODEL=gemma3:4b`** for RAG answering.

### Boilerplate cleaning effect (honest)

- Re-run with qwen2.5-coder after `clean_text()`: grounded 24/29,
  refusals 13/13 — **0 of the 4 false refusals fixed by cleaning
  alone** (Q1/Q2/Q3 staffing+Philadelphia, Q20 Munger still refused).
- Root cause verified in the index: those stories exist only as
  title+snippet metadata (no article body was ever fetched), so the
  excerpts genuinely lack the answer — refusing was arguably correct.
  qwen2.5:7b-instruct answered 3 of the 4 correctly from adjacent
  evidence; the 4B/7B-instruct models are the real fix, not cleaning.

## pgvector migration path — tested

Runbook: `docs/runbooks/pgvector-migration.md`.

Verified live: dev `universal_growth` dumped from plain
`postgres:16-alpine` content → restored into `pgvector/pgvector:pg16`
→ **148/148 tables, row counts identical** → `CREATE EXTENSION vector`
→ `alembic upgrade head` → `rag_*` tables with `vector(768)` + HNSW.
Gotcha documented: never restore a pgvector dump into plain PG (the
`vector` type is unknown there).

## Files

- Eval harness: `apps/backend/scripts/eval_rag.py`
  (`--retrieval-only`, `--skip-index`)
- Question sets (written separately from retrieval code):
  `scripts/rag_eval_questions.json` (v1), `rag_eval_questions_v2.json`
- Results: `scripts/rag_eval_results*.json`, `rag_eval_gemma3.json`,
  `rag_eval_qwen25inst.json`, `rag_eval_llama32.json`,
  `rag_eval_v2_retrieval.json`

## Known limits / decisions for you

1. **Model choice**: gemma3:4b recommended (best score, fits GPU).
   Set `UGA_OLLAMA_MODEL=gemma3:4b` — note this also changes the
   workspace chat brain, not just RAG.
2. **Indexing**: run-based reindex is enough for now (your call).
   TODO later: trigger after research runs / reply processing / every
   few minutes.
3. **Deploy**: `alembic upgrade head` after the image swap — runbook
   above; prod compose already points at pgvector.
4. `thread_messages` empty in dev data; conversation indexing
   implemented but unproven at scale.
5. Workspace files index only when `UGA_WORKSPACE_DIR` is set.
