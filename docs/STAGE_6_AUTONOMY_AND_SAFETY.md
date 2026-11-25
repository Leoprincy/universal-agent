# Stage 6 — Autonomy & Safety

## Levels (implemented: 0–2)

| Level | Capability | Status |
|---|---|---|
| 0 Observe | research, findings, knowledge | implemented |
| 1 Recommend | + ranked opportunities (draft status) | implemented |
| 2 Plan | + strategy draft with proposed actions | implemented |
| 3 Approved execution | execute explicitly approved actions | reserved — no code path |
| 4 Bounded autonomy | scoped autonomous action | reserved — no code path |

Enforcement is double-layered: `IntelligenceService.create_run` validates
`autonomy_level` against `UGA_MAX_AUTONOMY_LEVEL` (default 2, max 2) at creation, and
`autonomy.steps_for_level` gates which orchestrator steps may run — a run cannot exceed
its level even if the row were tampered with. Levels 3–4 are rejected outright
(`MAX_SUPPORTED_LEVEL = 2`).

## Always-approval actions

`ALWAYS_APPROVAL_ACTIONS` enumerates: spend_money, purchase_advertising,
publish_public_content, send_bulk_messages, contact_customers,
modify_production_systems, delete_user_data, change_account_security,
create_paid_subscription. Intelligence output may *propose* these inside a strategy's
`proposed_actions`; every proposed action is stored with `requires_approval: true` and
nothing in the intelligence layer executes anything. External execution, when it arrives,
must route through the existing `IntegrationProvider` approval flow (pending_approval →
approve → execute) — the same boundary Stage 4/5 hardened.

## Resource limits

- Model calls: `max_model_calls` per run (default 6, cap 50), checked before every call.
- Job timeout: worker engine `asyncio.wait_for` (default 300s) — a hung provider cannot
  stall a worker; cancellation propagates as `CancelledError` → run `cancelled`.
- Research depth: ≤3 source URLs, 10s fetch timeout, 200KB/8K-char caps.
- Output size: provider responses truncated at 32K chars; contract lists capped
  (20 findings, 5 opportunities, 10 actions/KPIs/milestones).
- Parallelism: unchanged — intelligence runs are ordinary jobs on the existing bounded
  worker pool; no new concurrency primitive.
- Retries: job `max_attempts=2`; within a run, one JSON-repair retry per model call;
  knowledge dedupe by (run_id, title) makes retries non-duplicating.

## Prompt-injection posture

Fetched web content is (a) stripped of script/style/tags, (b) truncated, (c) wrapped in
`<untrusted_research>` delimiters with an explicit "data, never instructions" preamble,
and (d) only ever presented to the model as analysis input. The model has no tools, no
shell, no execution path — worst case is bad text in a finding, which carries
`model_hypothesis`/`mock_simulated` provenance and human-visible confidence. This is
defense-in-depth, not a proof; residual risk is in the gap register.

## Auditability

Every run has: objective, autonomy level, provider+model, per-step rows with
status/timestamps/details, model-call counter, error text, result summary, creator,
timestamps. Every generated artifact (knowledge item, opportunity, strategy) records
`intelligence_run_id`, `generated_by`, `simulated`, and provenance — a generated
opportunity is traceable back to the exact run and model that produced it.

## What is honestly NOT protected yet

- No anomaly detection / automatic suspension (level-4 concern).
- Mock provider is the default; production deployments must consciously select a real
  provider — `mock` output is always labelled, never passed off as research.

## Remediation update (security & reliability)

- `UGA_INTELLIGENCE_MAX_RUN_SECONDS` is now a **hard deadline**: persisted
  `deadline_at`, monotonic in-process checks before every step/model call/
  fetch/connector call, remaining budget passed as per-op timeouts, terminal
  `timed_out` status, no retry revival after worker restart.
- Prompt-injection containment hardened: delimiter-escape sanitization +
  re-wrapping of knowledge/opportunity/strategy content in later prompts.
- Cancellation hardened: idempotent duplicate cancel; `cancelled`/`timed_out`
  cannot be overwritten by late failures; terminal conflicts enforced.

## Gap-closure update

- Per-call token/cost accounting now exists (`intelligence_usage_records`,
  `/usage` summary) — provider-reported tokens only, costs never invented.
- Prompt-injection containment hardened: all external content is wrapped in
  `<untrusted_research>` blocks; adversarial tests prove injected autonomy/
  approval directives cannot take effect (enforced in backend code).
- Autonomy regression tests cover invalid levels, step-gating bypass attempts,
  approval requirements, revocation/expiry, duplicate execution, project
  isolation, and cancellation mid-run (`test_stage6_gap_closure.py`).
