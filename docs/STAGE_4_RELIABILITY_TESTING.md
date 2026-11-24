# Stage 4 — Reliability & Concurrency Testing

Delivery guarantee (verified, not assumed): the queue is
**at-least-once**. `jobs` rows in PostgreSQL are the durable source of
truth; Redis carries only job-ID references via LPUSH/BRPOP plus a
transactional outbox (`job_outbox_events`). Claims are atomic
(`SELECT ... FOR UPDATE` + status/lease checks), so duplicate delivery
cannot double-execute — handlers performing external side effects must
still be idempotent (documented in `engine.py`).

## Defects found and fixed

### D1 — Stuck `queued` jobs were never reconciled (HIGH → fixed)

If a worker popped a job ID from Redis and crashed before `_claim`, or
the Redis list entry was otherwise lost (flush/eviction), the job stayed
`queued` forever: `recover_abandoned` only handles `running` leases and
`promote_due_pending` only handles `pending`. **No recovery path
existed.**

Fix: `JobService.redispatch_stale_queued(grace_seconds)` — `queued`
jobs older than the grace window (default 300s) with a due schedule and
no pending outbox row or recent (<grace) publish get a fresh pending
outbox row; the publisher re-pushes the ID. Duplicate pushes are
harmless (atomic claim). Audited via a `queued→queued` job event with
actor `scheduler`. Wired into `scheduler_tick`, which returns
`redispatched` count. Regression tests:
`test_stage4_reliability.py::TestStaleQueuedRedispatch` (6 tests).

### D2 — Unbounded Redis health check (MEDIUM → fixed)

`RedisConnection.check()` awaited `ping()` with no timeout — a hung
Redis could stall `/health` indefinitely. Now bounded by
`asyncio.wait_for(2.5s)`; client also gets `socket_connect_timeout=2s`.
Regression: `TestDependencyFailureBounds`.

### D3 — DB pool exhaustion → HTTP 500 under burst (MEDIUM → fixed)

Load test showed `QueuePool limit of size 5 overflow 5 reached,
timeout 1.00` producing 500s at 25 concurrent users. Pool is now
configurable (`UGA_DB_POOL_SIZE`/`UGA_DB_MAX_OVERFLOW`/
`UGA_DB_POOL_TIMEOUT`, defaults 10/10/5s) and wired through
`Settings` → `DatabaseConnection` in both API (`main.py`) and worker
(`workers/__main__.py`). Post-fix load run: 0 errors at 25 users.

## Tests added (19 total: 15 SQLite + 4 PostgreSQL)

`tests/test_stage4_reliability.py` (15):
- Stale-queued redispatch: recovery end-to-end (lost entry → scheduler →
  outbox → publish → worker completes), fresh-job skip, pending-outbox
  dedupe, recent-publish skip, future-schedule skip, audit event.
- Retry cycle: fail → pending+backoff → promote → requeue → succeed,
  with exact lifecycle event sequence asserted.
- Outbox retry cap: 25 failed pushes → row `failed`, then redispatch
  still recovers the job.
- Cancel queued job → stale queue entry consumed → never executes.
- Claim lock: second `_claim` on running job returns None.
- Worker loop survives repeated `QueueUnavailableError` (Redis down).
- Dependency failure bounds: dead-port Redis/DB health checks return
  `unavailable` in bounded time; unconfigured → `not_configured`.

`tests/test_stage4_postgres.py` (4, gated on `UGA_TEST_DATABASE_URL`,
verified `current_database()=universal_growth_test`):
- Two threads racing `_claim` on the same job → **exactly one winner**.
- 10 jobs × 2 workers → second worker claims nothing already running.
- 4 concurrent `create_job` with same idempotency key → 1 row, no errors.
- 2 concurrent `enqueue_job` → single outbox row.

## Failure-injection coverage vs. requirements

| Scenario | Coverage |
|---|---|
| Redis down during publish | outbox rows stay `pending`, attempts counted, capped at 25 → `failed` |
| Redis down during worker pop | `_worker_loop` survives, keeps polling |
| Redis entry lost after pop | **D1 fix** — scheduler redispatch recovers |
| Worker crash mid-claim window | same as above |
| DB down health check | bounded 2.5s → `unavailable` |
| Redis down health check | bounded → `unavailable` (was unbounded, fixed) |
| PG concurrent claims | FOR UPDATE → single winner (real PG) |
| PG concurrent idempotent create | unique constraint + IntegrityError path → single row |
| Cancel vs. stale queue entry | claim refuses non-`queued` status |
| Retry backoff/requeue | full cycle verified incl. promote_due_pending |
| Abandoned lease recovery | pre-existing tests (`test_workers.py`) still pass |
| Job timeout | pre-existing `test_timeout_retries` still passes |
| API pool exhaustion | load-tested; fixed via configurable pool |

## Data integrity

- All transitions guarded by `ALLOWED_TRANSITIONS` + row locks; illegal
  transitions → 409 (pre-existing, still green).
- Outbox/job/event writes are transactional (same session commit);
  publisher marks rows `published` only after successful `push`.
- Scheduler materializes recurring jobs with slot-encoded
  idempotency keys — duplicate occurrences impossible (pre-existing
  tests still pass).
- Project deletion remains RESTRICT-guarded by audit tables.

## Remaining unverified paths (see gap register)

- True multi-process worker deployments (tests use threads/in-process
  engines against real PG — claim atomicity proven, but not a
  multi-host setup).
- Redis eviction/`FLUSHDB` mid-run (simulated via lost-entry path only).
- PG failover mid-transaction (only unreachable-host checks).
- Long-running job cancellation (cancel of `running` is refused by
  design; no kill mechanism exists).
