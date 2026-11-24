# Stage 5 — Deployment Guide

UGA is a self-hosted, single-operator platform. There is intentionally
**no Dockerfile and no app services in docker-compose** — the compose file
provisions only PostgreSQL and Redis. The API, worker, and dashboard run
as host processes. This keeps the deployment model simple and matches the
declared security boundary (see README → Security model).

## Prerequisites

- Docker Desktop (for `uga-postgres`, `uga-redis`)
- Python 3.11+ with `apps/backend/.venv`
- Node 20+ for the dashboard build
- `.env` at repo root (copy `.env.example`; never commit `.env`)

## Start order

```bash
# 1. Infrastructure
docker compose up -d            # postgres :15432, redis :16379

# 2. Database schema (idempotent; run on every deploy/upgrade)
cd apps/backend
.venv/Scripts/python -m alembic upgrade head   # Windows
# .venv/bin/python -m alembic upgrade head      # Linux/macOS

# 3. API
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 4. Worker (separate terminal/process)
.venv/Scripts/python -m app.workers

# 5. Dashboard (dev) or static build behind the API
cd ../dashboard && npm run dev    # http://localhost:5173
```

Startup behavior when a dependency is down:

- **Postgres down at API start**: the app still starts (engine creation is
  lazy); `/health` reports `degraded`, requests touching the DB return 500.
  Liveness `/health/live` stays 200 — correct for orchestrators.
- **Redis down at worker start**: worker logs a warning, runs with
  `UnavailableJobQueue`; DB-side reconciliation (outbox publish,
  promote_due_pending, stale-queued redispatch) still runs each tick.
  Queue pushes fail closed until Redis returns.
- **Worker down**: jobs remain `queued`/`running`; leases expire and
  `recover_abandoned()` requeues them on the next worker start. No job is
  lost, none is falsely completed.

## Stop / restart

- API: SIGINT/SIGTERM (Ctrl+C) → uvicorn drains, lifespan closes Redis then
  DB pool.
- Worker: SIGINT/SIGTERM → `engine.stop()` → in-flight handler tasks are
  cancelled; running jobs keep their leases and are recovered as
  abandoned on restart (at-least-once — handlers must be idempotent).
  Windows: Ctrl+C (KeyboardInterrupt fallback; `add_signal_handler`
  unavailable).
- Infra: `docker compose stop` (keeps volumes). **Never** `down -v`.

## Process supervision

No orchestrator is required, but for unattended operation wrap each
process in a supervisor that restarts on exit:

- **systemd** units: `Restart=always`, `RestartSec=5` for both
  `uga-api.service` and `uga-worker.service`; `After=docker.service`.
- **Windows**: NSSM or Task Scheduler "on failure" restart.
- **pm2**: `pm2 start "python -m uvicorn app.main:app --port 8000" --name uga-api`
  and `pm2 start "python -m app.workers" --name uga-worker` (Windows
  service mode via `pm2-windows-service`).

Health probes for supervisors:

- Liveness: `GET /api/v1/health/live` → 200
- Readiness: `GET /api/v1/health` → `status == "healthy"` before routing
  traffic; `degraded` means a dependency is down — do **not** restart-loop
  on this, the API is correctly reporting the outage.

## Scaling guidance (evidence-based)

Stage 4 measured a **single-process API ceiling of ~80–125 RPS**
(sustained 10-user test: 86.6 RPS, p99 500ms, 0 errors) on local hardware.
That number is a local measurement, not a production capacity claim.

- **Multiple API processes** (`uvicorn --workers N`): safe — the API is
  stateless; sessions/auth are per-request. **Pool math matters**:
  total PG connections ≈ `N × (db_pool_size + db_max_overflow)` plus the
  worker's pool. With defaults 10+10: 2 API workers + 1 worker ≈ 63
  connections. Keep the sum below `max_connections` (default 100) or raise
  `UGA_DB_POOL_SIZE`/`MAX_OVERFLOW` consciously. `UGA_DB_POOL_TIMEOUT`
  (default 5s) bounds wait time under saturation.
- **Multiple worker processes**: safe for job execution — claims are
  atomic (`SELECT … FOR UPDATE`) and leases prevent double-ownership.
  The scheduler is single-owner via `pg_try_advisory_xact_lock`, so extra
  workers skip ticks (`locked_out`) rather than duplicating schedules.
  Each worker writes its own `uga:workers` heartbeat.
- **Redis**: single instance is sufficient at this scale; the queue is a
  list of job IDs, not the data store.
- **Reverse proxy / TLS**: required before any non-loopback exposure.
  Terminate TLS at nginx/Caddy/Traefik and proxy to `127.0.0.1:8000`.
  **Do not expose the dashboard publicly** under the current
  `VITE_API_KEY` model — the key is embedded in the JS bundle.

## Environment variables (UGA_ prefix)

| Var | Default | Notes |
|---|---|---|
| `UGA_ENVIRONMENT` | development | `production` requires `UGA_API_KEY` (enforced at startup) |
| `UGA_DATABASE_URL` | — | required for API + worker |
| `UGA_REDIS_URL` | — | required for queue + heartbeats |
| `UGA_API_KEY` | — | mandatory outside development |
| `UGA_CREDENTIAL_ENCRYPTION_KEY` | — | encrypts stored integration credentials |
| `UGA_DB_POOL_SIZE` / `_MAX_OVERFLOW` / `_POOL_TIMEOUT` | 10 / 10 / 5.0 | per-process PG pool |
| `UGA_WORKER_CONCURRENCY` | 2 | async job loops per worker process |
| `UGA_WORKER_JOB_TIMEOUT` | 300 | per-job seconds |
| `UGA_WORKER_POLL_INTERVAL` | 2 | queue poll seconds |
| `UGA_LOG_LEVEL` | INFO | DEBUG/INFO/WARNING/ERROR/CRITICAL |

`Settings` validates at startup: missing `UGA_API_KEY` outside
`development` aborts boot — a misconfigured deploy cannot serve
unauthenticated traffic.
