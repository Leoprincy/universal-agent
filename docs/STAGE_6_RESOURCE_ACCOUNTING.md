# Stage 6 — Resource & Cost Accounting

## What is recorded

Every model call writes an `intelligence_usage_records` row (migration
`a1b2c3d4e5f6`) with:

| Field | Source |
|-------|--------|
| `run_id`, `project_id` | orchestrator context |
| `task` | synthesis / opportunity / strategy step |
| `provider`, `model` | provider response metadata |
| `simulated` | provider flag (mock = true) |
| `status` | `success` / `failed` / `invalid_output` |
| `prompt_tokens`, `completion_tokens`, `total_tokens` | **provider-reported only** |
| `estimated_cost`, `currency` | `null` unless a priced provider reports it |
| `cost_source` | `provider_reported` / `unpriced` / `estimated` |
| `duration_ms` | measured wall time |
| `attempt` | 1 = first try, 2 = repair retry |
| `error` | exception class/message, secrets stripped |

## Honest accounting rules

- **Never invent tokens** — fields stay `NULL` when the provider doesn't report
  usage (e.g. Ollama without usage block, failed requests).
- **Never invent money** — local/self-hosted providers are `unpriced`;
  `estimated_cost` is only populated from provider-reported billing data.
- Mock provider estimates tokens as chars/4 and is marked `simulated` +
  `cost_source="estimated"` — clearly distinguishable.
- Failed and invalid-output calls are recorded too (verified live: the failed
  gemma3 run wrote `invalid_output` rows with real token counts).

## Budgets still enforced

- `max_model_calls` per run (default 6) — checked before every call.
- Model-call timeout (`UGA_MODEL_CALL_TIMEOUT_SECONDS`).
- Job-level timeout bounds the whole run.
- Repair retry is bounded to exactly one extra attempt per step.

## Project-level summary

`GET /projects/{id}/intelligence/usage` → `UsageSummaryResponse`:

```
total_calls, successful_calls, failed_calls, invalid_output_calls,
simulated_calls, prompt_tokens, completion_tokens, total_tokens,
estimated_cost, cost_source, by_provider{...}
```

Token totals are `NULL`-safe sums (providers that don't report don't corrupt
the aggregate). The dashboard renders a compact usage strip on the Intelligence
page.

## Tests

`test_stage6_gap_closure.py`: usage rows written per call incl. failure and
invalid-output paths; summary aggregation; simulated flag; no secrets in
records. Live evidence in `STAGE_6_MODEL_PROVIDER_VERIFICATION.md`.
