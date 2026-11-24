# Stage 6 — Gap Closure Report

Continuation work on top of `fb1c8b8`. Full evidence in the sibling docs;
this file records outcomes per gap.

## Test totals

- Backend: **495 passed, 2 skipped** (Redis env-gated) — includes
  `test_stage6_fetcher.py` (SSRF suite) and `test_stage6_gap_closure.py`
  (17 tests: usage, freshness, connectors, injection, tamper, idempotency,
  autonomy regression).
- Frontend: **34 vitest passed** (incl. new `IntelligenceConsole.test.tsx`,
  3 tests), `tsc --noEmit` clean, `eslint` clean.
- Live: Ollama end-to-end run succeeded (see provider verification doc);
  DDG connector live call blocked by bot challenge (documented).

## Defects found & fixed this phase

1. `cancel_run` orphaned `pending`/`queued` jobs — now cancels the job in any
   non-terminal state.
2. `OllamaProvider` lacked JSON-mode → small local models returned prose;
   added `response_format: json_object` (`json_mode`).
3. `_model_call` did not persist usage → added `intelligence_usage_records`.
4. Knowledge had no freshness → TTL `expires_at`, `last_verified_at`, stale
   flag, cross-run supersession metadata.
5. `source_urls`/connector content reached prompts unwrapped in some paths →
   all external content now inside `<untrusted_research>` blocks (adversarial
   test asserts delimiter containment).
6. Duplicate run submission → idempotent create via idempotency key.
7. Fetcher had no egress policy → new SSRF-hardened `fetcher.py`.

## Live verification results

- **Ollama `gemma3:4b`**: full run succeeded — 3 calls, 5 findings, real token
  usage recorded. `qwen3.5:9b` timed out (documented failure path).
- **DDG Lite connector**: live endpoint reachable but returns bot-challenge
  page; connector handles gracefully, contract fully tested. Live result
  retrieval requires an authorised API-keyed search connector (future config).
- **openai_compatible**: no live endpoint; contract tests only.

## Remaining limitations (see gap register for per-gap status)

- Levels 3–4 reserved; no executor exists (by design).
- `UGA_INTELLIGENCE_MAX_RUN_SECONDS` still not a hard wall — job timeout bounds
  runs (300s default); declared config documented.
- Strategy drafts are documents, not linked goal/experiment rows.
- `verified` provenance has no human-review promotion path yet.
- Per-task model routing hook exists, unused.
- No streaming/partial output.
- DDG live search blocked by anti-bot; alternate connector needs credentials.
