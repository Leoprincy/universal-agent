# Stage 4 — Load Testing

## Tooling decision

Chose a purpose-built `httpx.AsyncClient` script
(`apps/backend/scripts/stage4_load.py`) over Locust/k6: it fits the
existing Python stack, adds zero new dependencies (httpx already a dev
dependency), is deterministic and CI-friendly, and produces machine-
readable JSON. No new runtime or dev dependency was introduced.

## Environment isolation

- Backend: uvicorn on `127.0.0.1:8010`, `UGA_ENVIRONMENT=development`,
  `UGA_API_KEY=stage4-load-key` (auth enforced; 401 verified).
- Database: `universal_growth_e2e` (scratch DB created in Stage 3,
  migrated to head `b2d4f6a8c1e3`). Developer DB `universal_growth` and
  pytest DB `universal_growth_test` untouched.
- Redis: logical DB `/1` on `uga-redis` — never DB `/0`.
- Load data: one synthetic project `load-<hex>` per run; job creates use
  unique idempotency keys. Load projects cannot be deleted afterwards
  (jobs restrict deletion by design) — they remain only in the scratch
  E2E database.

## Workload

Weighted mix of 11 implemented endpoints (weights in script):
health 10, system/info 5, projects list 15, project get 15,
jobs list 15, jobs stats 10, research 8, opportunities 8, strategies 5,
ops overview 4, job create 5. Virtual users run request loops for a
fixed 15s; levels 1 → 5 → 10 → 25. Per-request timeout 10s.

## Results

See `docs/STAGE_4_PERFORMANCE_BASELINE.md` for the full tables and
`docs/audit/stage4_load_results.json` for raw post-fix numbers.

Summary: **0 errors at all levels after the pool fix** (was 6 errors /
0.52% at 25 users before). RPS 57→126→109→80 across levels; p99 grows
from ~50ms (1 user) to ~1.5s (25 users). Single uvicorn worker + sync
routes + Dockerized PG on local hardware caps throughput around
~80–125 RPS; latency degrades gracefully (queueing) rather than
failing once the pool is adequately sized.

## Reproduce

```powershell
# backend (isolated env; see Stage 3 docs for DB setup)
cd apps/backend
$env:UGA_DATABASE_URL = "<universal_growth_e2e url>"
$env:UGA_REDIS_URL = "<redis url>/1"
$env:UGA_ENVIRONMENT = "development"
$env:UGA_API_KEY = "stage4-load-key"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8010

# load test (separate shell)
cd apps/backend
.\.venv\Scripts\python.exe scripts/stage4_load.py `
  --base http://127.0.0.1:8010 --api-key stage4-load-key `
  --levels 1,5,10,25 --duration 15
```

## Not tested / limitations

- Levels above 25 users (local hardware bound; documented ceiling).
- Sustained load beyond 15s/level, slowloris, TLS, multi-worker
  deployments — out of scope for local verification.
- Worker-side throughput under load (job execution rate) — the worker
  engine is tested for correctness, not benchmarked; no registered
  production handlers exist to benchmark meaningfully.
