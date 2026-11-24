# Stage 6 — Implementation Plan (as executed)

## Reused components (no rebuild)

| Existing | Reused for |
|---|---|
| `Job` / `JobService` / outbox / `WorkerEngine` / cooperative cancel | `intelligence.run` job type; run cancellation rides Stage 5 machinery |
| `Project`, `ProjectService` | product registration/selection; project isolation on all routes |
| `ResearchRecord`, `OpportunityService`, `StrategyService` | real domain objects — opportunities/strategies created through existing services with status history |
| `IntegrationProvider` approval flow | reserved for level-3 execution (not wired in this slice) |
| React dashboard consoles pattern | `IntelligenceConsole` mirrors `JobsConsole`/`IntegrationsConsole` |
| Alembic linear migration chain | `e8f1a2b3c4d5` on top of `c4e6a8b0d2f4` |

## New components

- `app/intelligence/providers.py` — provider protocol + mock/ollama/openai_compatible.
- `app/intelligence/contracts.py` — findings/opportunities/strategy pydantic contracts.
- `app/intelligence/autonomy.py` — level gating + `ALWAYS_APPROVAL_ACTIONS`.
- `app/intelligence/orchestrator.py` — bounded step workflow, budget, provenance.
- `app/intelligence/handlers.py` — `intelligence.run` handler (binds session factory from worker ctx).
- `app/intelligence/service.py` — run CRUD/cancel/knowledge.
- `app/api/routes/intelligence.py` + `app/schemas/intelligence.py` — REST surface.
- `IntelligenceConsole.tsx` + api/types — dashboard page (was "Agent Activity" placeholder).
- Tables: `intelligence_runs`, `intelligence_run_steps`, `knowledge_items`.

## Database changes

Migration `e8f1a2b3c4d5` (additive only): 3 tables, CHECK constraints on status/provenance/
kind/confidence/autonomy/budget, indexes on project+status, run_id, project+kind,
project+provenance; unique (run_id, seq) on steps. Applied to dev + test Postgres.

## API changes

```
GET  /projects/{p}/intelligence                 list runs
POST /projects/{p}/intelligence                 create run (objective, autonomy_level, source_urls, max_model_calls)
GET  /projects/{p}/intelligence/knowledge       knowledge items (?kind, ?provenance)
GET  /projects/{p}/intelligence/{run_id}        run + steps + knowledge + linked opps/strategies
POST /projects/{p}/intelligence/{run_id}/cancel cancel run (cooperative via job flag)
```

## Worker/queue changes

`import app.intelligence.handlers` added to `app/workers/__main__.py` so `intelligence.run`
is registered in worker processes. Handler derives a sessionmaker from `ctx.session`'s bind —
no new infrastructure.

## Frontend changes

"Agent Activity" nav/page replaced by **Intelligence**: run creation form (objective,
autonomy level 0–2, optional source URLs), run list with status/provider/budget, expandable
detail (steps, knowledge cards with provenance badges, linked opportunities/strategies),
cancel action, 4s polling while runs are active, honest empty/loading/error states.

## Model/provider requirements

Default `mock` — deterministic, offline, zero cost, output labelled `mock_simulated`.
`ollama`/`openai_compatible` need only base URL + model (+ optional key); no paid API
required for the platform to be usable or tested.

## Security considerations

API-key auth + project isolation on all routes; untrusted source content delimited and
truncated; provider keys via `SecretStr`, never logged; model output schema-validated and
never executed; autonomy capped by `UGA_MAX_AUTONOMY_LEVEL` (default 2); always-approval
action classes enumerated for future enforcement.

## Testing requirements → delivered

`tests/test_stage6_intelligence.py` (22 tests): provider determinism/config errors,
contract validation, autonomy gating, full orchestrator runs at levels 0/1/2, budget
exhaustion, malformed output, provider outage, idempotent re-run, cancelled-run skip,
source-fetch failure isolation, knowledge dedupe, service-level validation/cancel,
API lifecycle + project isolation.

## Dependencies & risks

- `httpx` already a dependency (source fetch + providers).
- Risk: real providers untested against live Ollama — covered by interface tests +
  documented config; live-model verification is a documented gap.
- Risk: prompt-injection via fetched pages — mitigated by delimiters + "data not
  instructions" framing + no tool execution; residual risk documented in gap register.
