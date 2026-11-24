# Stage 6 — Gap Register

Honest list of what is NOT done or NOT proven. None are silently claimed elsewhere.

## Functional gaps

1. **No real research connectors** — only user context + ≤3 manual URLs. No search API,
   app-store API, reviews feed, or analytics. `source_urls` is the only external input.
2. **Levels 3–4 unimplemented** — no approved-execution path for intelligence output;
   `ALWAYS_APPROVAL_ACTIONS` is declared but not yet enforced by an executor (there is
   no executor). Reserved by design.
3. **Strategy is a draft document** — KPIs/milestones live in `metadata_json`, not linked
   `StrategyGoal`/experiment rows. Conversion of a strategy draft into goals/experiments
   is manual via existing consoles.
4. **`verified` provenance unused** — no human-confirmation path writes `verified`;
   everything generated stays `model_hypothesis`/`mock_simulated` forever unless a future
   review flow promotes it.
5. **No freshness/TTL policy** — `expires_at` exists but is never set; stale knowledge is
   not detected or surfaced.
6. **No cross-run duplicate/conflict detection** — dedupe is per-run only; two runs can
   produce near-identical opportunities.
7. **Frenvi not in repo** — the brief's first-product claim could not be verified against
   repository documentation; architecture is product-agnostic by design.

## Provider gaps

8. **Live providers untested** — ollama/openai_compatible paths are code-complete and
   unit-shaped but never exercised against a real server. Interface, timeout, and error
   handling are tested via mocks only.
9. **No token/cost accounting** — `model_calls_used` counts calls, not tokens; provider
   usage is recorded when returned but not aggregated or budgeted in currency.
10. **No per-task model routing** — `get_provider(settings, task)` hook exists; all tasks
    share one model.
11. **No streaming/partial output** — runs are all-or-nothing per step.

## Safety gaps

12. **`UGA_INTELLIGENCE_MAX_RUN_SECONDS` unenforced** — declared config; the effective
    bound is the job timeout (300s default). A hard per-run wall is future work.
13. **Prompt-injection is mitigated, not proven** — delimiters + no-tool design contain
    the blast radius; a determined injection could still degrade finding quality.
14. **No anomaly detection / auto-suspension** — level-4 concern, not applicable yet.
15. **Source URL SSRF surface** — `source_urls` are fetched server-side with no allowlist
    or private-IP blocking. Bounded (3 URLs, 10s, size caps) but an operator could point
    it at internal addresses. Recommend an egress allowlist before exposing to untrusted
    users (single-operator deployment today).

## Ops gaps

16. **`__main__.py` worker coverage unchanged** — intelligence handler registration line
    is not separately covered (handler itself is tested via `run_intelligence`).
17. **Frontend has no dedicated component test** for IntelligenceConsole (31 existing
    vitest tests pass; console follows the JobsConsole pattern).
18. **Firefox Playwright limitation unchanged** — OS-blocked, documented since Stage 3.
