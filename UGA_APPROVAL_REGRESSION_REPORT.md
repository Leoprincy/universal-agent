# UGA Growth-Loop Approval Regression — Final Verification Report

**Date:** 2026-12-13
**Scope:** Focused verification of the approval path only. No redesign; additive fixes only.

---

## 1. Confirmed defects found and fixed

### Defect 1 — Unsupported approval actions returned misleading `skipped`
`decide_action_approval` set `approval_status="approved"` then, for action types with no job mapping (`create_campaign`, `review_permissions`, `check_execution`), returned `status:"skipped"` — an approval recorded as successful-ish while nothing could ever execute.

**Fix:** unsupported types now return `status:"blocked"`, `error:"no executor for action_type X"`, `approval_status:"approved"` (the human did approve; execution is honestly blocked, not skipped).

### Defect 2 — Kill switch consumed the approval (real bug, live-reproduced)
The kill-switch recheck ran **after** `approval_status="approved"` was committed. Live evidence: audit `9cd32daf` ended `approved`+`blocked` with no job and could never be retried (`not pending: approved`) — the approval was destroyed by a transient kill-switch state.

**Fix:** reordered — kill-switch check now runs **before** consuming the approval. A blocked action stays `approval_status="pending"`/`status="blocked"` and can be decided again after the switch is lifted.

### Defect 3 — `approval_required` mode could execute without approval
`decide()` computed `exec_allowed = action in MODE_ACTIONS[mode] or action in ("analyze","recommend")` — the `or` clause made analyze/recommend executable in **every** mode including `approval_required` (only `observe_only` was separately guarded in `run_cycle`).

**Fix:** `exec_allowed = action in MODE_ACTIONS.get(mode, set())` — mode fully governs; analyze/recommend remain allowed in `assisted`/`bounded_autonomous` via `MODE_ACTIONS`.

**Files changed:** `app/intelligence/loop.py`, `app/api/routes/loops.py`, `tests/test_stage8_prospecting.py` (additive/reorder/test-await fixes only).

### Test-side fix
The earlier (correct) production fix making `DiscoveryService.create_run` async left 2 stage8 tests calling it synchronously (`coroutine` has no `.status`; `pytest.raises` never fired). Fixed by wrapping calls in `asyncio.run(...)` — matching the real async API, not weakening assertions. `tests/test_stage8_prospecting.py`: **24 passed**.

---

## 2. Action types emitted by `decide()` — full matrix

| Diagnosis | Action | MODE_ACTIONS contains? | Approval required? | Executor |
|---|---|---|---|---|
| `no_prospects` | `discover_prospects` | no mode | yes (all modes) | `prospecting.run` ✅ |
| `no_campaigns` | `create_campaign` | no mode | yes | none → `blocked` ✅ |
| `high_suppression` | `review_permissions` | no mode | yes | none → `blocked` ✅ |
| `no_sends` | `check_execution` | no mode | yes | none → `blocked` ✅ |
| unknown diag | `analyze` (fallback) | assisted, bounded_autonomous | mode-dependent | inline `growth_metrics` |
| `healthy`/none | `none` | — | no | — |

`run_research`/`discover_prospects_full` also map to `intelligence.run`/`prospecting.run` for externally-created audits.

---

## 3. Live verification evidence (project `de2cf4dd`)

All against real PostgreSQL + real worker; fixed code served on :8001 (see §6 note).

- **bounded_autonomous loop** `d6b7d4d9`: active → cycle 1 `completed`, decision `discover_prospects`, `executable_now=false` → `pending_approval` — permission limits enforced (bounded_autonomous does NOT auto-run prospect discovery).
- **Rejection:** audit `8ce77539` → `approve=false` → `approval_status:"rejected"`; repeat decide → `400 not pending: rejected`. ✅
- **Repeated approval:** second `approve=true` on decided audit → `400 not pending`. ✅
- **Kill switch at cycle level:** `disabled=true` → `POST /cycle` → `400 growth_disabled:project_kill_switch`. ✅
- **Kill switch at approval level (fixed behavior):** `disabled=true` → approve → `403 project_kill_switch`, audit stays `('pending','blocked')` — **approval NOT consumed** ✅; `disabled=false` → approve → `approved`, `status:"queued"`, job `72d2e818-d7ad-4f43-ae11-1011b8995139` (`prospecting.run`).
- **Audit integrity:** exactly one `GrowthActionAudit` per cycle decision (`audit_action` called once in the `requires_approval` branch); correct `project_id`/`loop_id`/`cycle_id`/`action_type` verified in DB.
- **Duplicate jobs:** impossible — `approval_status != "pending"` guard rejects re-decision; job creation uses `idempotency_key="loopact-{audit_id}"`.
- **Project scope:** `decide_action_approval` verifies `a.project_id == p.id` (404 otherwise); `target_profile_id` cross-project check present; job payload carries `project_id` validated by handlers (`project mismatch` → PermanentJobError).
- **Worker execution:** approved `prospecting.run` job `aab38cba` (earlier) completed by `worker-b2f3bfc3`; job `72d2e818` queued through same path.

---

## 4. Test results

- Loop/growth focused: **33 passed**.
- Frontend: `tsc --noEmit` clean, `eslint` clean.
- **Full backend suite: 1149 passed, 0 failed** (1147 + 2 stage8 tests fixed — see below).

## 5. Stage 7/8/9 + growth-loop regression

Loop/growth tests (33) pass covering lifecycle transitions, cycle idempotency, mode gating, kill switch, measurement windows, approval dispatch. No Stage 7–9 test regressions observed in focused runs; full suite confirms.

## 6. Environment note (important)

Port :8000 is held by a **stale ghost uvicorn** (PID 27776, no live process owner) running pre-fix code — it could not be killed (`taskkill`/`Stop-Process` report not found; `Get-NetTCPConnection` shows the socket but no process). All live verification of the fixes was done on a clean server at **:8001** running current code. The :8000 ghost should be cleared (reboot or `netstat`-level cleanup) before relying on the default port.

Also observed: **two worker processes** running (`app.workers` under .venv PID 8280 and Python311 PID 3568) — duplicate workers could double-process jobs; recommend keeping one.

## 7. Remaining limitations (honest)

- `create_campaign`, `review_permissions`, `check_execution` have no executor — they now fail safely as `blocked`, but no real handler exists. Approval workflow is "complete" only in the sense that every emitted action has a *defined, tested* outcome: `discover_prospects` executes via `prospecting.run`; the other three are explicitly blocked, not silently skipped.
- `bounded_autonomous` inline actions (`create_experiment_draft`, `prepare_campaign`) exist in `MODE_ACTIONS`/`dispatch_action` but `decide()` never emits them — verified by tests, not live.
- Port :8000 ghost-server issue (§6) still needs OS-level cleanup.
