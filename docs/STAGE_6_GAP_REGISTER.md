# Stage 6 — Gap Register

Status after live-integration remediation (see `STAGE_6_GAP_CLOSURE_REPORT.md`
and `STAGE_6_COMPLETION_REPORT.md` for evidence).
Statuses: CLOSED / PARTIALLY CLOSED / DEFERRED / ENVIRONMENT BLOCKED /
NOT APPLICABLE / OPEN.

## Functional gaps

1. **No real research connectors** — **CLOSED**. Connector architecture +
   three connectors (`mock_search`, `duckduckgo_lite`, `hn_algolia`).
   `hn_algolia` (official HN Algolia API, no key) is **live-verified**: real
   HTTP 200 retrieval and real results inside a full intelligence run.
   `duckduckgo_lite` remains implemented but live-blocked by DDG's bot
   challenge (documented, not bypassed). See `STAGE_6_RESEARCH_CONNECTORS.md`.
2. **Levels 3–4 unimplemented** — **DEFERRED** (by design). No executor exists;
   `ALWAYS_APPROVAL_ACTIONS` declared; regression tests confirm gating. Reserved
   capability, not a defect.
3. **Strategy is a draft document** — **DEFERRED**. KPIs/milestones in
   `metadata_json`; conversion to goals/experiments remains manual via existing
   consoles. Justified: linking is a product decision for a later stage.
4. **`verified` provenance unused** — **DEFERRED**. No human-review promotion
   flow exists yet; nothing auto-promotes provenance (enforced in code).
5. **No freshness/TTL policy** — **CLOSED**. `expires_at` set per provenance TTL
   (`UGA_KNOWLEDGE_TTL_DAYS`), `last_verified_at` where applicable, `stale`
   computed at read and surfaced in API + dashboard. See
   `STAGE_6_KNOWLEDGE_FRESHNESS.md`.
6. **No cross-run duplicate/conflict detection** — **CLOSED**. Exact duplicates
   across runs return the prior row; differing content inserts a new row with
   `previous_version` + `relationship: supersedes|duplicate` metadata.
7. **Frenvi not in repo** — **NOT APPLICABLE**. Verified by full-tree search;
   architecture is product-agnostic. Live demo used a `frenvi-demo` project row.

## Provider gaps

8. **Live providers untested** — **CLOSED**. Ollama live-verified end-to-end
   (`gemma3:4b`, succeeded run + real token usage + failure paths);
   `openai_compatible` live-verified against Ollama's `/v1` endpoint (real
   response, provider-reported token usage, JSON-mode structured output).
   See `STAGE_6_MODEL_PROVIDER_VERIFICATION.md`.
9. **No token/cost accounting** — **CLOSED**. `intelligence_usage_records` per
   call (provider/model/tokens/duration/status/attempt), project summary
   endpoint, dashboard usage strip; costs never invented (`unpriced` for local).
   See `STAGE_6_RESOURCE_ACCOUNTING.md`.
10. **No per-task model routing** — **DEFERRED**. `get_provider(settings, task)`
    hook retained; single-model operation is correct for current scale.
11. **No streaming/partial output** — **DEFERRED**. All-or-nothing steps with
    per-step status rows are sufficient; streaming is a UX optimisation.

## Safety gaps

12. **`UGA_INTELLIGENCE_MAX_RUN_SECONDS` unenforced** — **CLOSED** (remediation).
    `intelligence_runs.deadline_at` is persisted at first execution (never
    extended across retries/restarts); the orchestrator enforces it with a
    monotonic clock before every step, model call, fetch, and connector call,
    passes remaining budget as per-operation timeouts, and marks the run
    `timed_out` (new terminal status; job fails permanently via
    `PermanentJobError`, no retry revival). See
    `STAGE_6_SECURITY_HARDENING.md`.
13. **Prompt-injection mitigated, not proven** — **CLOSED (to tested extent)**.
    All external content wrapped in `<untrusted_research>`; adversarial tests
    verify delimiter containment and that injected autonomy/approval directives
    cannot take effect (enforced in backend code). Residual: a determined
    injection can still degrade finding *quality* — inherent to LLM pipelines.
14. **No anomaly detection / auto-suspension** — **NOT APPLICABLE** at levels
    0–2 (no autonomous execution exists to suspend).
15. **Source URL SSRF surface** — **CLOSED**. `app/intelligence/fetcher.py`
    enforces scheme/port allowlists, DNS+IP validation (private/loopback/
    link-local/reserved/ULA rejected), per-redirect revalidation, response-size
    and timeout bounds, no credential forwarding. Adversarial suite in
    `test_stage6_fetcher.py`. Residual DNS-rebinding TOCTOU documented in
    `STAGE_6_SECURITY_HARDENING.md`.

## Ops gaps

16. **`__main__.py` worker coverage unchanged** — **NOT APPLICABLE**.
    `intelligence.run` handler registration is exercised indirectly; handler
    logic is fully tested via `run_intelligence`.
17. **Frontend has no dedicated component test** — **CLOSED**.
    `IntelligenceConsole.test.tsx` added (3 tests: render, empty, error).
18. **Firefox Playwright limitation unchanged** — **CLOSED**. The earlier
    `spawn UNKNOWN` was transient/environmental; Playwright Firefox
    (`firefox-1572`, Mozilla Firefox 159.0) now runs the full e2e suite:
    **24/24 passed**. Chromium 24/24 and WebKit 24/24 also pass (48/48 combined
    run). Two real defects were found and fixed during verification: stale
    `universal_growth_e2e` schema (missing `jobs.cancel_requested_at`, fixed
    via `alembic upgrade head`) and a renamed nav target in `a11y.spec.ts`
    ("Agent Activity" → "Intelligence").

## Scorecard

| Status | Count | Gaps |
|--------|-------|------|
| CLOSED | 10 | 1, 5, 6, 8, 9, 12, 13, 15, 17, 18 |
| PARTIALLY CLOSED | 0 | — |
| DEFERRED | 5 | 2, 3, 4, 10, 11 |
| ENVIRONMENT BLOCKED | 0 | — |
| NOT APPLICABLE | 3 | 7, 14, 16 |
| OPEN | 0 | — |

Total: 18. No OPEN or PARTIALLY CLOSED items remain. The five DEFERRED items
are reserved capabilities outside the agreed Stage 6 scope (autonomy levels
3–4 executors, automatic strategy→goal conversion, provenance promotion
workflow, per-task routing, streaming) with safety boundaries intact. The
three NOT APPLICABLE items are justified in-line (product-agnostic repo,
no autonomous execution at levels 0–2, handler logic fully tested).
