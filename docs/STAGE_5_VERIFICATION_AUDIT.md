# Stage 5 — Independent Verification & Certification Audit

Audited commit: `3bb1356` on `master` (verified: HEAD == `3bb1356`,
clean tree at audit start). Scope: correctness re-verification of the
Stage 5 implementation, adversarial testing of running-job cancellation,
and regression confirmation. Stage 6 not started; no history rewritten.

**Certification: PASS (with one defect found and fixed during audit).**

## 1. Preflight

- `git log`: `3bb1356` → `e32b38d` → `1a9d8d6` … history intact.
- `git status`: clean before audit changes.
- All `docs/STAGE_5_*.md` read; implementation inspected directly
  (engine, scheduler, job service, ops service, routes, migration,
  `__main__.py`, middleware, logging).

## 2. Audit A — Running-job cancellation (primary focus)

### Implementation verified

- Migration `c4e6a8b0d2f4`: adds `jobs.cancel_requested_at/_by`, widens
  `ck_job_events_type` to include `cancel_requested` (batch_alter_table —
  verified upgrade **and downgrade** round-trip on real PostgreSQL).
- `JobService.cancel_job`: running → sets flag + `cancel_requested`
  event (no status change); second request → `ConflictError
  (cancel_already_requested)`; pending/queued → direct `cancelled`
  transition; completed/failed/cancelled → `ConflictError` via
  `ALLOWED_TRANSITIONS`. `transition_job` cannot reach `cancelled` from
  `running` — flag path is the only route.
- `WorkerEngine`: pre-claim flag check (re-claimed flagged jobs cancel
  without running handler), ~1s `_watch_cancel` poll cancels the handler
  task, post-handler flag check before commit, `_retry_or_fail` consults
  flag, `_finish_cancelled` requires flag + ownership under row lock.

### Scenario matrix — all executed (`tests/test_stage5_audit_cancel.py`, 15 tests)

| Scenario | Result |
|---|---|
| Cancel a running job | flag set, status stays `running` until worker ack ✓ |
| Cancel immediately after claim | pre-claim check → cancelled, handler never runs ✓ |
| Cancel ×2 on running | `ConflictError` ✓ |
| Cancel after succeeded | `ConflictError` ✓ |
| Cancel after failed | `ConflictError` ✓ |
| Cancel after cancelled | `ConflictError` ✓ |
| Cancel on pending (never claimed) | direct `cancelled`, no flag ✓ |
| Worker crash after flag; restart → lease recovery → re-claim | `recover_abandoned` → `promote_due_pending`/`scheduler_tick` → claim → cancelled without handler run ✓ |
| Cancel during long handler | monitor cancels handler task ≤~1s poll → `cancelled` ✓ |
| Cancel during failing handler | exception path honours flag → `cancelled`, not retry ✓ |
| Cancelled job late `_finish` | no-op; cannot become `completed`/`failed` ✓ |
| **Cancel racing `_finish` (completion/failure/retry)** | **DEFECT FOUND → FIXED** |

### Defect found and fixed (audit-blocking, now resolved)

**A1 — cancel/finish race.** `_finish()` transitioned `running →
completed|failed|pending` without consulting `cancel_requested_at`. A
cancel request committing in the window between the post-handler flag
check and the `_finish` row-lock acquisition was overwritten — a
cancel-requested job could end `completed`. Reproduced deterministically
(`test_audit_cancel_race_with_finish_completed` failed pre-fix:
`completed` instead of `cancelled`).

**Fix:** `_finish` now checks `job.cancel_requested_at` under the same
`FOR UPDATE` row lock before any outcome branch; a pending cancel always
wins (`running → cancelled`, event `cancelled`). This also subsumes the
retry-path check. Post-fix: all three race tests pass
(completed/failed/retry variants).

## 3. Regression verification

Full backend suite re-run with real PostgreSQL + Redis:

- **396 passed, 0 failed** (381 Stage-5 + 15 new audit tests).
- One transient failure observed: `test_e2e_job_lifecycle_isolated`
  asserted empty `uga:workers` — caused by heartbeat keys left in Redis
  `/1` from a manual worker smoke test, **not a code defect**; keys
  flushed, test passes. (Noted: the test's isolation assumption is
  sensitive to stray keys — environmental, documented.)
- Alembic downgrade+upgrade round-trip on `universal_growth_test`:
  `c4e6a8b0d2f4 → b2d4f6a8c1e3 → c4e6a8b0d2f4` clean.
- Coverage maintained ~91%.

## 4. Other audit areas (spot-verified)

- **Health boundedness:** `HealthService` wraps each dependency check in
  `asyncio.wait_for(2.5s)`; `/health/live` performs no I/O. Verified by
  existing `test_health.py` + new liveness test.
- **Ops endpoint:** `get_current_identity` auth dependency present;
  response exposes statuses/counts only — no DSNs, credentials, or env
  values.
- **Scheduler lock:** `pg_try_advisory_xact_lock` is transaction-scoped —
  released on commit/rollback; cannot leak across pool checkins (the
  session-level variant's defect was caught pre-merge). Lock-holder-only
  scheduler heartbeat prevents locked-out workers masquerading as the
  scheduler.
- **Backup script:** re-verified this session — validated dump produced;
  restore into disposable DB verified (schema + rows), disposable DB
  dropped. Password never on argv.
- **Secrets:** `SecretStr` throughout; audit diff contains no secrets;
  `backups/` git-ignored.
- **Docs accuracy:** gap-register item 8 updated to reflect the audit
  fix; completion report's claims re-verified against code.

## 5. Remaining observations (non-blocking)

- `scheduler.py` retains an unused `locked` local after the xact-lock
  refactor — cosmetic only.
- Cooperative cancellation cannot interrupt a handler blocked in
  synchronous CPU work — documented limitation, unchanged.
- `__main__.py` entrypoint coverage remains ~33% (process lifecycle is
  exercised via e2e shutdown tests, not unit tests).
- Playwright/load suites not re-run — audit changes are backend-internal;
  API surface unchanged (additive fields only).

## 6. Verdict

**Stage 5 certification: PASS.**

The implementation is correct after one audit-found race fix. All
acceptance criteria retain evidence; the cancellation state machine is
now provably safe against completion/failure/retry races under the row
lock. Gap register updated; audit tests committed.
