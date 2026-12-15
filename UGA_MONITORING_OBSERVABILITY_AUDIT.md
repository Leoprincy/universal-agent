# UGA Production Monitoring & Observability Audit

Date: 2026-12-14. Scope: logging, error/job/loop visibility, health endpoints, log rotation, secret leakage. Live-verified against the prod Docker stack.

## What exists (verified sound)

- **Structured API logging:** `app/core/logging.py` `dictConfig` — consistent format `%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s` with a `RequestIdFilter` injecting the per-request contextvar. Every API log line carries the request ID.
- **API error logging:** `main.py` handlers — unhandled exceptions → `logger.exception` with path; `IntegrityError` → logged (with a friendly 409 for slug conflicts); validation errors return sanitized `type/loc/msg` only.
- **Health endpoints:** `/api/v1/health` reports app + database + redis + queue component status; `/api/v1/health/live` is dependency-free liveness. Docker healthchecks on api (live endpoint) and postgres/redis (`pg_isready`/`redis-cli ping`).
- **Ops visibility:** `/api/v1/ops/overview` returns live worker heartbeats, scheduler tick state, queue depth, job counts by status, outbox state, expired leases — verified returning real data (`worker-b02b40e8` alive, heartbeat ~2s old).
- **Job/loop traceability:** every state transition writes a `JobEvent` row (seq-ordered, actor, from→to status, message); `last_error` persisted; growth cycles persist observation/decision/actions/measurement/learnings; `jobs_failed`/`jobs_completed` counters on the worker heartbeat.
- **Secret hygiene:** grep of full api+worker container logs for API key / `authorization` / `bearer` / `password` → **0 matches**. Credentials are `SecretStr`, write-only, encrypted at rest; Brave key travels in a header, never logged; fetcher records safe URL forms only (`_safe_url_for_record` strips userinfo/query).

## Defects fixed (2)

1. **Worker failures were invisible in logs** — `engine.py` recorded failures only in DB; worker stdout showed nothing. Added `logger.warning` on permanent failure, timeout, retryable exception (job id, job_type, attempt n/m, error) and on abandoned-lease recovery. Verified live: `WARNING app.workers.engine job 22387a50-... (bogus.type) permanently failed: No handler registered...`
2. **No container log rotation** — `docker-compose.prod.yml` had no `logging:` config; json-file driver grows unbounded. Added shared `x-logging` anchor (json-file, `max-size: 10m`, `max-file: 3`) applied to api, worker, dashboard. Verified: `docker inspect` shows `LogConfig {max-file:3 max-size:10m}`.

## Live verification

- Triggered real worker failure (`bogus.type` job `22387a50`) → terminal `failed`, WARNING log emitted, job event + `last_error` persisted.
- `/health` → `healthy` (db+redis+queue connected); `/health/live` → `alive`; `/ops/overview` → live worker/scheduler data.
- Triggered API validation path (201/422 responses) — access logs clean, no request bodies or headers logged.

## Test results

- `test_workers.py`, `test_jobs.py`, `test_stage6_fetcher.py`, `test_stage6_intelligence.py`: **128 passed**.
- Full suite previously 1149/0-fail; e2e psycopg errors remain environmental (Windows App Control), unaffected by these changes.

## Remaining gaps (honest)

1. **No metrics/alerting pipeline** — no Prometheus counters, no alert rules, no log aggregation (Loki/ELK). `docker logs` + `/ops/overview` are the visibility surface. Building one was out of scope.
2. **Worker log format** uses `basicConfig` (no request-id filter — correct, workers have no requests) but a slightly different format than the API; cosmetic only.
3. **Uvicorn access logs** record method/path/status only — sufficient, but no latency percentiles.
4. Log retention is per-container file cap; no centralized archive or audit-log shipping.

## Operational incident disclosure

During verification I initially ran `docker compose` without `-p uga-prod`; it created a stray `agents-*` stack that adopted the **dev** compose project name and recreated `uga-postgres`/`uga-redis` on the shared `agents_*` volumes. Detected immediately, torn down with `down`, dev containers restored via dev compose, and data verified intact (9 projects / 867 jobs). Prod `uga-prod-*` stack was never touched by the stray project. **Recommendation:** always use `docker compose -p uga-prod -f docker-compose.prod.yml --env-file .env.production` — consider renaming the prod project or adding a `.env.production`-scoped COMPOSE_PROJECT_NAME to prevent recurrence.
