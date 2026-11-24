# Stage 4 — Performance Baseline

Measured on the isolated E2E stack: FastAPI/uvicorn (single worker,
`127.0.0.1:8010`) → `universal_growth_e2e` PostgreSQL (Docker,
`uga-postgres:15432`) → Redis logical DB `/1` (`uga-redis:16379`).
Local Windows dev hardware; numbers are **local measurements, not
production capacity claims**.

## Method

`scripts/stage4_load.py` (httpx.AsyncClient, 10s request timeout) drives a
weighted mix of 11 real endpoints — health, system info, project CRUD
reads, jobs list/stats/create, research, opportunities, strategies,
ops overview — with N virtual users for 15s per level. Auth via
`X-API-Key`. Raw results: `docs/audit/stage4_load_results.json`.

## Baseline (before fixes, pool_size=5+5, pool_timeout=1s)

| Users | Requests | RPS | Errors | p50 | p95 | p99 | max |
|---|---|---|---|---|---|---|---|
| 1  | 891  | 59.4  | 0   | 16ms  | 31ms   | 32ms    | 78ms   |
| 5  | 1894 | 126.3 | 0   | 32ms  | 63ms   | 78ms    | 94ms   |
| 10 | 1591 | 106.1 | 0   | 78ms  | 219ms  | 375ms   | 547ms  |
| 25 | 1145 | 76.3  | **6 (5×500, 1×timeout, 0.52%)** | 188ms | 1094ms | 1407ms | 2547ms |

Root cause of 500s (from server log):
`sqlalchemy.exc.TimeoutError: QueuePool limit of size 5 overflow 5
reached, connection timed out, timeout 1.00`. The hardcoded 10-connection
pool with a 1-second checkout timeout was exhausted under burst; excess
requests failed with HTTP 500 instead of queueing.

## Post-fix (pool_size=10, max_overflow=10, pool_timeout=5s)

| Users | Requests | RPS | Errors | p50 | p95 | p99 | max |
|---|---|---|---|---|---|---|---|
| 1  | 863  | 57.5  | 0 | 16ms  | 32ms   | 47ms    | 78ms   |
| 5  | 1879 | 125.3 | 0 | 32ms  | 63ms   | 79ms    | 110ms  |
| 10 | 1637 | 109.1 | 0 | 63ms  | 219ms  | 375ms   | 750ms  |
| 25 | 1197 | 79.8  | **0** | 203ms | 860ms  | 1531ms  | 3218ms  |

Errors eliminated at the tested ceiling. Throughput plateaus ~80–125 RPS
and p99 degrades beyond ~10 concurrent users — consistent with a
single-process uvicorn serving sync endpoints via the anyio threadpool
against a Dockerized PostgreSQL. This is a **capacity ceiling of the
local single-process deployment**, not a correctness defect; scaling
out (multiple workers / production DB host) is a Stage 5 concern.

## Other baseline observations

- **Queue/worker:** LPUSH+BRPOP FIFO; claims via `SELECT ... FOR UPDATE`
  — verified atomic under real PostgreSQL concurrency (see
  STAGE_4_RELIABILITY_TESTING.md).
- **Outbox:** pending rows retried up to 25 attempts then marked `failed`
  (bounded, no infinite spin).
- **Health checks:** DB bounded at 2.5s; Redis ping previously unbounded —
  fixed (see reliability doc).
- **DB indexes** already cover hot paths (`ix_jobs_dispatch`,
  `ix_job_outbox_status_created`, project/status composites); no
  evidence of missing indexes at tested volumes — none added.
