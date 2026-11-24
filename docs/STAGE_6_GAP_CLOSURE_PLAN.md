# Stage 6 — Gap Closure Plan

Continuation of Stage 6 after `fb1c8b8`. Objective: close or explicitly classify all
18 gaps in `STAGE_6_GAP_REGISTER.md` with implementation evidence, tests, and docs.

## Priorities (from authorisation)

| # | Priority | Scope | Gaps addressed |
|---|----------|-------|----------------|
| P1 | Critical | SSRF-hardened research fetcher | 15 |
| P2 | High | Real model-provider verification | 8, 10 (partial) |
| P3 | High | Research connector architecture + one real connector | 1 |
| P4 | High | Knowledge freshness/provenance | 4, 5, 6 |
| P5 | Medium | Inference/resource cost accounting | 9 |
| P6 | High | Workflow correctness audit + fixes | (correctness, feeds 12/16) |
| P7 | Medium | Opportunity/strategy quality fields | (feeds register quality) |
| P8 | High | Prompt-injection audit + adversarial tests | 13 |
| P9 | High | Autonomy/approval regression tests | 2 (verification only) |
| P10 | Medium | Dashboard observability | 17 |

## Rules applied

- No gap is CLOSED on documentation alone — each needs code + tests + verification.
- Security/data-integrity risks are never downgraded for a PASS.
- Reserved capabilities (levels 3–4, streaming, anomaly detection) are DEFERRED or
  NOT APPLICABLE, never silently claimed.
- Live verification is reported honestly; mocked contract tests are kept separate.

## Deliverables

- `app/intelligence/fetcher.py` — SSRF-hardened URL fetcher.
- `app/intelligence/connectors.py` — connector registry + DuckDuckGo Lite connector.
- `app/intelligence/providers.py` — `json_mode` for Ollama; usage metadata.
- `app/intelligence/orchestrator.py` — usage recording, TTL/stale knowledge,
  cross-run dedupe/supersession, connector integration, workflow guards.
- `app/intelligence/service.py` — idempotent create, usage summary, stale flags.
- Migration `a1b2c3d4e5f6` — `intelligence_usage_records` + knowledge freshness
  columns (`last_verified_at`, `expires_at`).
- API: `GET /intelligence/usage`, stale flags on knowledge responses.
- Dashboard: usage panel, stale badges, `IntelligenceConsole.test.tsx`.
- Tests: `test_stage6_fetcher.py`, `test_stage6_gap_closure.py`,
  `IntelligenceConsole.test.tsx`.
