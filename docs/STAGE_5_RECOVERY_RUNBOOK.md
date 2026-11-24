# Stage 5 — Recovery Runbook

Symptom → diagnosis → action. All commands assume repo root
`C:\skyweb projects\personal\agents` (Git Bash) and the `.env`-configured
local stack. Isolate destructive steps to disposable databases only.

## 1. API process terminated / not responding

**Diagnose:** `curl http://127.0.0.1:8000/api/v1/health/live`
- No response → process dead. Check supervisor logs / restart it.
- 200 but `/health` says `degraded` → dependency issue, see §4/§5.

**Recover:** restart `uvicorn app.main:app --port 8000`. Startup is
idempotent; in-flight requests are lost (clients retry). No state is
corrupted — jobs live in Postgres.

## 2. Worker process killed

**Diagnose:** `GET /api/v1/ops/overview` → `workers[].alive == false`
or `active_workers == 0` after ~3 min (stale threshold 180s).

**Recover:** restart `python -m app.workers`.
- Jobs it was running: leases expire (≤120s + heartbeat gap), then
  `recover_abandoned()` requeues them (attempts permitting) or fails them
  at `max_attempts`. **Never** marked completed by recovery.
- Queued jobs: unaffected; remaining workers keep consuming.
- Cancel flags on re-claimed jobs are honoured before the handler runs.

## 3. Scheduler appears stalled

**Diagnose:** `/ops/overview` → `scheduler.alive == false` or
`scheduler.age_seconds > 300`, or `scheduler == null` with
`scheduler_store == "unavailable"` (Redis down).

**Cause:** scheduler runs inside the worker maintenance loop — if all
workers are down, nothing ticks. There is intentionally no separate
scheduler process; the advisory lock makes multi-worker ticking safe.

**Recover:** restart a worker. Missed schedule occurrences are skipped to
the next future slot (by design — no catch-up storm). `promote_due_pending`
covers any `pending` jobs whose dispatch was missed.

## 4. PostgreSQL outage (temporary)

**During outage:** `/health` → `database.status = "unavailable"` (bounded
2.5s — never hangs). API requests needing DB return 500; `/health/live`
stays 200.

**Worker during outage:** maintenance ticks log exceptions and continue;
job claims fail; nothing is falsely completed (all state transitions are
DB transactions).

**Recover:** `docker compose start postgres` (or it self-heals with
`restart: unless-stopped`). Wait for `pg_isready`, then:
- API recovers on next request (pool reconnects).
- Worker recovers on next maintenance tick (≤30s) — outbox publish,
  scheduler tick, stale-queued redispatch all catch up.
- Verified by `test_f5_combined_outage_then_restore_completes`.

## 5. Redis outage (temporary)

**During outage:** `/health` → `redis`/`queue` unavailable → `degraded`.
Worker pops fail → loops sleep and retry; `UnavailableJobQueue` path keeps
DB reconciliation running.

**Recover:** `docker compose start redis`. Queue entries pushed during
the outage were never lost — they live in the Postgres outbox; the
publisher re-pushes them. Heartbeat hashes repopulate ≤30s. Stale `queued`
jobs (>300s) are re-dispatched by the scheduler.

## 6. Simultaneous PG + Redis outage

Worker survives (all dependencies fail closed, loops keep running). On
restore, the next maintenance tick republishes outbox → re-dispatches →
jobs execute exactly once (atomic claim). Covered by
`test_f5_combined_outage_then_restore_completes`.

## 7. Job stuck `queued` (>5 min)

`/ops/overview` → `stale_queued_jobs > 0`. The scheduler's
`redispatch_stale_queued()` re-publishes it automatically. If it persists:
check `outbox.pending > 0` (publisher stuck → Redis down?) and worker
heartbeats (no live worker → §2). Manual requeue: `POST
/api/v1/jobs/{id}/requeue` (failed jobs) or cancel + recreate.

## 8. Job stuck `running` past lease

Lease expiry is normal recovery (120s). If `expired_leases` stays >0 with
live workers: check worker logs for DB errors during heartbeat renewal.
A dead worker's jobs self-heal; a *live but broken* worker needs restart.

## 9. Graceful shutdown during active work

SIGTERM → worker stops claiming, cancels in-flight handler tasks. Running
jobs are **not** falsely completed — they keep `running` status with
expired leases → recovered as abandoned (§2). This is at-least-once by
design; handlers must be idempotent.

## 10. Repeated restarts / duplicate work

Safe by construction: atomic job claims, idempotency keys on schedules
(`schedule:{id}:{slot}`) and job creation, outbox dedup, advisory-locked
scheduler. Verified by `test_e2e_*` restart tests and Stage 4 concurrency
tests. If you see duplicate *external* effects, the handler is not
idempotent — fix the handler, not the platform.

## 11. Database migration failure

`alembic upgrade head` failed mid-way: Alembic runs transactional DDL on
Postgres — the failed revision rolls back; `alembic current` shows the
last good revision. Fix the cause and re-run. **Do not** `alembic stamp`
unless you have verified the schema manually. Downgrades: only
`c4e6a8b0d2f4` is safely reversible (drops two nullable columns + restores
the event-type check); earlier revisions are forward-only in practice —
restore from backup instead.

## 12. Health endpoint hangs

It cannot — every dependency check is bounded at 2.5s
(`HEALTH_CHECK_TIMEOUT_SECONDS`). If `/health` itself doesn't respond,
the event loop is wedged → restart the API (§1).

## Diagnostics cheat-sheet

```bash
# Live worker heartbeats
docker exec uga-redis redis-cli -n 0 HGETALL uga:workers
docker exec uga-redis redis-cli -n 0 HGET uga:scheduler tick

# Job states
docker exec -e PGPASSWORD=... uga-postgres psql -U uga -d universal_growth \
  -c "select status, count(*) from jobs group by status;"

# Pending outbox (undispatched work)
docker exec -e PGPASSWORD=... uga-postgres psql -U uga -d universal_growth \
  -c "select status, count(*) from job_outbox_events group by status;"

# Alembic position
cd apps/backend && .venv/Scripts/python -m alembic current
```
