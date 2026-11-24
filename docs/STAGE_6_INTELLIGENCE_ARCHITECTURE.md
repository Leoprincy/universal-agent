# Stage 6 — Intelligence Architecture

Status: implemented (first vertical slice). Commit series on `master` after `7d89a12`.

## 1. What Stage 6 adds

Stage 6 turns UGA from an operational platform into an intelligence platform. It adds a
bounded, auditable workflow that turns a growth objective into sourced findings,
evidence-backed opportunities, and a measurable strategy draft — all inside the existing
job/worker/approval infrastructure. **Nothing in this layer executes external actions.**

New package: `apps/backend/app/intelligence/` (providers, contracts, autonomy, orchestrator,
handlers, service). New tables: `intelligence_runs`, `intelligence_run_steps`,
`knowledge_items` (migration `e8f1a2b3c4d5`). New API:
`/projects/{id}/intelligence` + `/intelligence/knowledge`. New dashboard page: **Intelligence**
(replaces the former "Agent Activity" placeholder).

## 2. Module map

```
app/intelligence/
├── providers.py      Model-provider abstraction (mock | ollama | openai_compatible)
├── contracts.py      Pydantic structured-output contracts per task
├── autonomy.py       Autonomy levels 0-4, step gating, always-approval action classes
├── orchestrator.py   Bounded workflow engine (runs inside a job handler)
├── handlers.py       `intelligence.run` job handler + payload validation
└── service.py        Run CRUD, cancellation, knowledge queries
```

Business logic never references a provider directly; it calls
`get_provider(settings)` → `complete(task, system, user)` → `ModelResponse`, then validates
the text against the task's contract. Swapping providers cannot change contracts.

## 3. Workflow

A run executes the steps allowed by its `autonomy_level`
(`autonomy.steps_for_level`):

| Level | Name | Steps |
|-------|------|-------|
| 0 | Observe | context → research → synthesis |
| 1 | Recommend | + opportunities |
| 2 | Plan | + strategy |
| 3 | Approved execution | reserved — no execution path exists |
| 4 | Bounded autonomy | reserved — no execution path exists |

Each step is a row in `intelligence_run_steps` with status
(`pending|running|succeeded|failed|skipped`), timestamps, and a detail payload — a full
audit trail. A step failure marks the step failed and the run `failed`; the error is stored
(truncated) on the run.

- **context** — snapshots project facts into `knowledge_items`
  (`provenance=user_provided`).
- **research** — collects the user-provided project context plus up to 3 user-supplied
  `source_urls` fetched with a 10s timeout, 200KB cap, HTML→text, 8K char cap. Fetched
  content is stored as `external_observation` and wrapped in
  `<untrusted_research>` delimiters before reaching any model — external content is data,
  never instructions.
- **synthesis** — one model call → `FindingsBatch` (≤20 findings, kinds constrained,
  confidence 0–1). Stored as knowledge with provenance `mock_simulated` or
  `model_hypothesis`.
- **opportunities** — one model call over the run's findings → `OpportunitiesBatch`
  (≤5), each persisted through `OpportunityService.create_opportunity` (real lifecycle,
  status history, priority scoring) with `metadata.intelligence_run_id`,
  `validation_method`, `evidence_refs`, `generated_by`, `simulated`.
- **strategy** — one model call → `StrategyDraft` persisted through
  `StrategyService.create_strategy` with KPIs/milestones/success/failure criteria and
  `proposed_actions` (each flagged `requires_approval`) stored in `metadata_json`.
  `requires_human_approval: true` is always set.

## 4. Model providers

`UGA_MODEL_PROVIDER` selects: `mock` (default, deterministic, offline, zero cost),
`ollama` (local, OpenAI-compatible `/v1/chat/completions`), `openai_compatible`
(any compatible endpoint, optional bearer key via `SecretStr`). Timeouts: 30s/call.
Malformed output gets one JSON-repair retry, then the run fails. Provider name/model and
`simulated` flag are recorded on the run and on every generated artifact.

Task→schema map lives in `contracts.TASK_SCHEMAS`; `get_provider(settings, task)` has a
`task` hook reserved for future per-task model selection.

## 5. Knowledge & provenance

`knowledge_items` is project-scoped persistent knowledge. `provenance` is a CHECK-constrained
enum: `verified | user_provided | external_observation | model_hypothesis |
mock_simulated | unverified_assumption`. Model output is **never** stored as `verified`.
`kind` is constrained similarly (`product_context|market|competitor|customer|finding|
opportunity|strategy|lesson|other`). Items carry `source_ref`, `confidence` (0–1),
`expires_at` (freshness hook, unused in this slice), and `metadata_json`. Dedupe is by
(run_id, title) so job retries do not duplicate rows.

Vector search/embeddings were deliberately **not** added — current retrieval is bounded
per-run context assembly; nothing yet justifies a vector store.

## 6. Resource controls & failure isolation

- `max_model_calls` per run (default `UGA_INTELLIGENCE_MAX_MODEL_CALLS`=6, hard cap 50);
  enforced inside `_model_call` before each provider call → `BudgetExhausted`.
- Job-level timeout via the existing worker engine (`UGA_WORKER_JOB_TIMEOUT`, default 300s);
  `UGA_INTELLIGENCE_MAX_RUN_SECONDS` is reserved config for a future hard cap.
- Cooperative cancellation: `POST .../intelligence/{run}/cancel` cancels the underlying job
  (`cancel_requested` flag, Stage 5 machinery) and marks the run `cancelled`; the
  orchestrator also checks run status at start and aborts on `asyncio.CancelledError`.
- Source fetches: ≤3 URLs, 10s timeout each, size caps, errors isolated per-source.
- Provider output truncated at 32K chars; prompts embed untrusted content in delimiters.
- No model output is ever executed; strategies store *proposed* actions only.

## 7. Deliberate non-goals (this slice)

- No external action execution (levels 3–4 reserved).
- No web search provider, app-store API, or analytics connectors — `source_urls` are the
  only external research input.
- No embeddings/vector store, no multi-agent recursion, no agent-spawned jobs.
- Experiment/measurement engine is unchanged (Stage 7+ territory); strategies link to the
  existing opportunity/experiment model only through metadata.
