# Stage 5 — Monitoring and Troubleshooting

## What exists (no external stack required)

| Surface | What it tells you |
|---|---|
| `GET /api/v1/health/live` | Process is serving (liveness probe) |
| `GET /api/v1/health` | `healthy`/`degraded` + per-component status (DB, Redis, queue), each bounded at 2.5s |
| `GET /api/v1/ops/overview` (admin) | Worker heartbeats + staleness, scheduler last-tick + staleness, queue depth, job/outbox counts, expired leases, stale queued jobs, retry stats, schedules |
| `GET /api/v1/system/info` | name/version/environment (non-sensitive) |
| Logs (stdout) | `%(asctime)s %(levelname)s %(name)s [request_id] msg` — request IDs correlate API calls; worker logs carry job IDs |

Example `/ops/overview` excerpt:

```json
{
  "active_workers": 1,
  "workers": [{"worker_id": "worker-ab12cd34", "age_seconds": 12.3,
               "alive": true, "jobs_completed": 41, "jobs_failed": 2}],
  "scheduler": {"worker_id": "worker-ab12cd34", "age_seconds": 8.1,
                "alive": true, "promoted": 0, "materialized": 0,
                "redispatched": 0},
  "scheduler_store": "available",
  "queue_depth": 3,
  "jobs": {"pending": 1, "queued": 3, "running": 1, "completed": 40,
           "failed": 2, "cancelled": 0},
  "outbox": {"pending": 0, "published": 44, "failed": 0},
  "expired_leases": 0,
  "stale_queued_jobs": 0
}
```

## Reading the signals

- `worker_heartbeat_store: "unavailable"` → Redis down or never
  configured; heartbeats can't be reported (queue is also down).
- `workers[].alive == false` (>180s since `last_seen`) → worker dead or
  partitioned; its running jobs will be lease-recovered.
- `scheduler == null` + `scheduler_store: "available"` → no worker has
  completed a tick yet (fresh start) — normal for <5min uptime.
- `scheduler.alive == false` → no successful tick in >300s → all workers
  down or scheduler erroring (check worker logs for "maintenance tick").
- `queue_depth` vs `jobs.queued`: depth < queued count is normal
  (workers pop IDs quickly); depth ≫ queued means phantom entries —
  harmless, claims no-op on non-queued jobs.
- `stale_queued_jobs > 0` persisting → reconciler can't help; see
  Recovery Runbook §7.
- `outbox.failed > 0` → dispatch rows exhausted retries; investigate
  Redis connectivity history.
- `expired_leases > 0` with live workers → heartbeat renewal failing
  (DB connectivity from worker).

## Logging

Format: `2026-11-24 23:01:25,123 INFO app.main [a1b2c3d4] message`

- `[request_id]` correlates all log lines for one HTTP request;
  clients may send `X-Request-ID` to stamp their own correlation ID
  (echoed back on the response).
- Worker process logs use the same console format; job-scoped lines
  include the job ID (claim/finish events are also in `job_events`).
- Expected retries log at INFO/WARNING with `last_error` on the job;
  unexpected failures log `logger.exception` with tracebacks.
- **Secret hygiene**: settings use `SecretStr`; connection strings and
  keys are never logged. Health/ops endpoints expose statuses and counts
  only — no DSNs, credentials, or env values.

## Common failures → first check

| Symptom | First check |
|---|---|
| Dashboard loads, API calls 401 | `VITE_API_KEY` matches `UGA_API_KEY` |
| API 500 on DB routes | `/health` → database component; PG container up? |
| Jobs never run | worker process alive? `ops/overview` workers/scheduler |
| Jobs stuck queued | `stale_queued_jobs`, `outbox.pending`, Redis up? |
| Duplicate schedule jobs | should be impossible (idempotency keys); check `jobs.idempotency_key` |
| Slow API | `/health` latency; PG pool exhaustion → raise `UGA_DB_POOL_*` |

## What is deliberately NOT here

No Prometheus/Grafana/ELK stack — the ops endpoint + bounded health +
structured logs cover single-operator scale. If UGA ever serves multiple
operators, that's the Stage 6+ auth/architecture work; monitoring can be
added then without changing these endpoints (they're plain JSON).
