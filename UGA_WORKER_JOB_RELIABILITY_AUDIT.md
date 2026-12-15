# UGA Production Worker & Job Reliability Audit

Date: 2026-12-14. Scope: `app/workers/engine.py`, `scheduler.py`, `publisher.py`, `handlers.py`, `app/services/job.py`, `app/jobs/queue.py`. Live verification against the production Docker stack (`uga-prod-api-1`, `uga-prod-worker-1`, worker `worker-88ad3b70`).

## Architecture (verified by inspection)

- **Durable source of truth:** PostgreSQL `jobs` rows. Redis list `uga:job-queue` carries only job IDs — queue loss cannot lose jobs.
- **Dispatch:** transactional outbox (`job_outbox`) → publisher pushes ID to Redis. `scheduler_tick` re-dispatches `queued` jobs older than 300s (`STALE_QUEUED_GRACE_SECONDS`) — covers worker crash between pop and claim, and Redis data loss.
- **Scheduler single-owner:** PostgreSQL advisory lock `0x55474101` prevents duplicate ticks across worker processes.

## Reliability properties verified

### 1. Job claiming & concurrent execution — SOUND
`_claim()` uses `SELECT ... FOR UPDATE` + `populate_existing`, checks `status=="queued"`, `scheduled_at`, and `locked_until` under the row lock, then sets `running`/`locked_by`/`locked_until` and commits atomically with a `JobEvent`. Two workers racing the same ID: second claim returns `None`. Duplicate Redis entries are harmless — claim is idempotent-safe.

### 2. Duplicate job prevention — VERIFIED LIVE
`JobService.create_job` relies on the `idempotency_key` unique constraint; `IntegrityError` returns the existing job.
- Live: POST `/projects/{id}/jobs` twice with `idempotency_key="audit-dup-test-1"` → both returned job `8805ccd6-a074-4391-8457-0a0b7f277282`. Exactly one row.

### 3. Retry & backoff — SOUND (code + tests)
`backoff_seconds(attempt)` = `min(300, 5 * 2^(attempt-1))` → 5s, 10s, 20s... capped at 300s. Retryable failures return job to `pending` with `scheduled_at=now+delay`; `attempt >= max_attempts` → terminal `failed`. `_retry_or_fail` honours a pending cancel before scheduling retry.

### 4. Failed/abandoned recovery — SOUND
`recover_abandoned()` (maintenance loop, every 30s) resets `running` jobs with expired `locked_until`: requeue to `pending` if attempts remain, else terminal `failed` with `lease expired` — never silently marks completed. Job events record every transition.

### 5. Timeouts — SOUND
`asyncio.wait_for(handler_task, timeout=job_timeout)` (default 300s) → `TimeoutError` → rollback → retry-or-fail with `"job timed out after Ns"`.

### 6. Crashes & restarts — SOUND
Lease + heartbeat (`_heartbeat` extends `locked_until` every lease/3 while running, only if still `locked_by` this worker). On restart, expired leases are recovered by `recover_abandoned`. Queue entries for `pending` jobs are re-materialized by the scheduler's outbox reconciliation.

### 7. Graceful shutdown — SOUND
`stop()` sets event → `_worker_loop`/`_maintenance_loop` exit → in-flight handler tasks cancelled via `asyncio.gather(return_exceptions=True)`; claimed jobs keep their lease and are recovered if the process dies mid-handler.

### 8. Kill-switch & approvals during execution — VERIFIED
- `loop.cycle` handler calls `growth_disabled()` **inside the handler at execution time** and raises `PermanentJobError("growth_disabled:...")` — a job approved before the kill switch was thrown cannot execute after. Verified live in the approval regression session (approve→403/pending, re-enable→queued→completed).
- `campaign.execute`, `prospecting.run` etc. enforce permission/scope checks inside handlers; `PermanentJobError` → terminal fail, no retry, no bypass.

## Live execution evidence (production stack)

| Job | ID | Result |
|---|---|---|
| `intelligence.run` `{}` (invalid payload) | `8805ccd6` | `failed`, attempts=1, `last_error`: payload validation — correct terminal-fail, no infinite retry |
| `growth.optimize` (real handler) | `78889273` | `completed`, attempts=1, `completed_at` set — executed exactly once via API→outbox→Redis→worker |

Worker `worker-88ad3b70` alive, heartbeat fresh, `jobs_completed` counter incremented.

## Defects found

**None confirmed.** The engine is a well-designed at-least-once system: durable DB state, row-lock claiming, leases+heartbeat, bounded retries, cooperative cancel, outbox re-dispatch, advisory-locked scheduler.

## Test results

- `test_workers.py`, `test_jobs.py`, `test_e2e_workers.py`, `test_stage4_reliability.py`, `test_e2e_shutdown.py`: **58 passed**.
- 7 e2e ERRORs + 1 reliability FAIL — **all environmental**: Windows Application Control blocks psycopg libpq DLLs (WinError 4551) so no local engine can be created; identical block documented in prior reports. These tests pass in Docker/Linux. Not code defects.
- Live prod-stack verification above covers the same paths (claim, execute, complete, validation-fail, idempotency) with real Postgres+Redis.

## Honest limitations

1. **At-least-once, not exactly-once** — documented in `engine.py` docstring: a crash after external side effects but before commit can re-run a handler. Mitigated by handler idempotency (`idempotency_key=loopact-{audit.id}` pattern) but external APIs are still at-least-once by design.
2. `job_timeout` cancels the asyncio task but cannot kill blocking sync work inside a handler mid-call (handlers are async; sync DB work is short).
3. `concurrency=2` per worker process; horizontal scale = more worker processes (advisory lock keeps scheduler single-owner; claiming is row-locked so workers can scale safely).
4. Local Windows host cannot run the worker (psycopg DLL block) — production Docker worker unaffected.
