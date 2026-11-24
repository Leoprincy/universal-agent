# Stage 5 — Operational Independence: Implementation Plan

Base commit: `e32b38d` (Stage 3+4 remediation). Scope: operational
reliability only — no new intelligence features (Stage 6 not started).

## Verified current state (from preflight)

- **API**: single FastAPI process; `main.py` lifespan owns
  `DatabaseConnection` + `RedisConnection`; closes both on shutdown.
  `/api/v1/health` does bounded (2.5s) DB/Redis/queue checks → `healthy`/
  `degraded`. `/api/v1/system/info` exists. No dedicated liveness endpoint.
- **Worker**: `python -m app.workers` — one asyncio process running
  `concurrency` worker loops + one maintenance loop
  (`recover_abandoned` + outbox publish + `scheduler_tick` + Redis
  heartbeat hash `uga:workers`). SIGINT/SIGTERM → graceful stop.
- **Scheduler**: `scheduler_tick()` runs **inside every worker process**
  maintenance loop. Materialization is protected by
  `schedule:{id}:{slot}` idempotency keys + `FOR UPDATE SKIP LOCKED`,
  but `promote_due_pending` and the tick itself have no single-owner
  guard — N workers = N redundant ticks (safe but wasteful; document).
- **Ops**: `/api/v1/ops/overview` (admin scope) reports workers
  (stale >180s), queue depth, job/outbox counts, expired leases,
  retries, schedules. No scheduler last-activity, no stale-queued count.
- **Cancel**: running jobs cannot be cancelled (`ConflictError`).
  No cooperative cancellation exists.
- **Compose**: infra only (postgres + redis, healthchecks,
  `unless-stopped`). No app/worker services; **no Dockerfile exists**.
- **Logging**: plain `dictConfig` stdout formatter; no request IDs.
- **Migrations**: Alembic, single head `b2d4f6a8c1e3`; `alembic.ini`
  present; startup does not auto-migrate.
- **Jobs**: at-least-once; atomic claim `FOR UPDATE`; leases +
  heartbeat renewal; stale-queued redispatch (S4); outbox pattern.

## Implementation increments

| # | Workstream | Change |
|---|-----------|--------|
| 1 | A/B | `GET /health/live` liveness (no deps, always 200); document readiness vs liveness |
| 2 | A | `pg_try_advisory_lock` single-owner guard around `scheduler_tick` — makes multi-worker scheduling safe |
| 3 | B | Scheduler last-activity heartbeat → Redis `uga:scheduler`; OpsService reports it + `stale_queued_jobs` count |
| 4 | H | Cooperative running-job cancellation: `jobs.cancel_requested_at` column (migration), API flag-set on running jobs, worker monitor task cancels handler, `running→cancelled` only when flag set |
| 5 | F | Request-ID middleware + logging filter (X-Request-ID in/out, injected into log records) |
| 6 | D | `scripts/backup_postgres.sh` + restore procedure; restore verified into disposable DB |
| 7 | E | Alembic clean-DB upgrade + `current` verification on disposable DB |
| 8 | G | Deployment guide: process supervision (no Dockerfile → scripts/systemd), pool math, scheduler lock |
| 9 | — | Tests: `test_stage5_ops.py` (liveness, scheduler lock, ops fields, cancel lifecycle, races) |
| 10 | — | Docs: 8 stage docs + README/MASTER_ARCHITECTURE/ROADMAP updates; gap register; commit |

## Explicit non-goals

- No Dockerfile/orchestration stack (not justified; infra-only compose
  stays, app services documented as host processes).
- No remote kill of running handlers — cooperative flag only.
- No public/multi-user auth architecture — documented as Stage 6+ scope
  (single-operator model preserved, `VITE_API_KEY` restriction stands).
- Firefox Playwright remains environment-blocked (carried from S3).
