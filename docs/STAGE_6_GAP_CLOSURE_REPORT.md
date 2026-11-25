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

---

## Addendum — Security & Reliability Remediation

Post-gap-closure remediation (this phase) addressed the residual items:

- **SSRF/DNS-rebinding**: verified the actual connection boundary — the
  fetcher resolves once per hop, validates all answers, and connects to the
  pinned IP literal; httpcore's `sni_hostname` preserves TLS SNI + cert
  hostname verification. Statefully-rebinding resolver test proves a second
  DNS answer is never consulted. See `STAGE_6_SECURITY_HARDENING.md`.
- **Prompt injection**: delimiter-escape sanitization added; knowledge →
  opportunities → strategy propagation now re-wraps all derived content;
  tamper tests confirm model output cannot set autonomy/approvals.
- **Hard deadline**: `deadline_at` persisted (migration `b2c3d4e5f6a`),
  monotonic in-process enforcement before every step/call/fetch, remaining
  budget passed as per-op timeouts, `timed_out` terminal status, no retry
  revival. Gap 12 → CLOSED.
- **Cancellation**: idempotent duplicate cancel; `cancelled`/`timed_out` can
  no longer be overwritten by late failures; terminal-state conflicts tested.
- **Tests**: `test_stage6_remediation.py` (18 tests) + updated fetcher/
  gap-closure/intelligence suites. Backend **513 passed / 2 skipped**;
  frontend 34 vitest + tsc + eslint clean.
- **Gap register**: 0 OPEN; 7 CLOSED, 2 PARTIALLY CLOSED (environment-bound),
  5 DEFERRED, 4 NOT APPLICABLE.

---

## Addendum — Live Integration & Final Verification

Final phase closed the two PARTIALLY CLOSED environment-bound items and the
Firefox N/A:

- **Gap 1 → CLOSED**: `hn_algolia` connector implemented
  (`app/intelligence/connectors.py`) and **live-verified** against
  `hn.algolia.com` (HTTP 200, real stories with points/comments/author
  metadata). Results flow through the secured fetcher, carry provenance +
  `retrieved_at`, and are untrusted-wrapped downstream. DDG Lite stays
  implemented; its bot challenge is documented, not bypassed.
- **Gap 8 → CLOSED**: `openai_compatible` live-verified against Ollama's
  `/v1` endpoint — real chat completion, provider-reported usage, JSON-mode
  output. See `STAGE_6_MODEL_PROVIDER_VERIFICATION.md`.
- **Gap 18 → CLOSED**: Firefox e2e 24/24 (plus Chromium/WebKit 48/48). The
  earlier `spawn UNKNOWN` was transient; verification surfaced and fixed two
  real defects (stale e2e schema, renamed nav target).
- **Register final**: 10 CLOSED / 5 DEFERRED / 3 N/A / 0 OPEN / 0 PARTIAL.
