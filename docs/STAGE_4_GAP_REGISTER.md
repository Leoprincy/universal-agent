# Stage 4 — Gap Register

| # | Gap | Severity | Impact | Why not fixed in Stage 4 | Recommended owner |
|---|---|---|---|---|---|
| 1 | Single uvicorn worker; sync endpoints via threadpool cap throughput ~80–125 RPS locally; p99 ~1.5s at 25 users | Medium | Horizontal scaling needed for real load | Requires deployment architecture decision (workers, proxy, async routes) | Stage 5 (operational independence) |
| 2 | `VITE_API_KEY` embeds the API key in the browser bundle — anyone with dashboard access can extract it | High (deployment-model) | Key is not a secret boundary for public deployments | Stage 3 classified this; fixing properly = auth architecture change (session tokens/proxy), out of Stage 4 scope | Stage 5 — decide deployment model; do NOT expose dashboard publicly with this model |
| 3 | Worker engine performs synchronous SQLAlchemy calls inside the asyncio loop (`_claim`, `_finish`, heartbeat) | Low | Blocks the worker event loop briefly per job; fine at current concurrency | Refactor to `asyncio.to_thread`/async engine is a design change; no measured failure at tested load | Stage 5 if worker concurrency grows |
| 4 | No kill/cancel mechanism for `running` jobs (cancel refused by design) | Low | Long jobs can't be stopped remotely | Requires cooperative cancellation design in handlers | Stage 6 (job types) or Stage 5 |
| 5 | Load testing bounded at 25 users / 15s levels on local hardware | Low | No production-scale capacity evidence | Hardware-bound; documented ceiling, not a defect | Stage 5 with realistic infra |
| 6 | Redis `FLUSHDB`/eviction and PG failover mid-transaction not injected | Low | Recovery paths partially simulated | Requires container-level fault injection tooling | Stage 5 |
| 7 | No registered production job handlers exist to benchmark worker throughput | Info | Worker perf unmeasured end-to-end | No real job types implemented yet (Phase 8 ships infrastructure only) | Stage 6 |
| 8 | Stage 3 gaps remain open: Firefox/WebKit, axe automation, mobile layout, shallow console coverage, browser-level approval E2E | Low | Frontend assurance limits | Owned by Stage 3; explicitly preserved, not silently closed | Stage 3 follow-up / Stage 6 |

## Defects fixed in Stage 4

- **D1 (high):** stuck `queued` jobs had no reconciliation path — fixed
  via `redispatch_stale_queued` in the scheduler.
- **D2 (medium):** unbounded Redis health-check ping — now 2.5s bound.
- **D3 (medium):** DB pool exhaustion caused HTTP 500s under burst —
  pool now configurable (10+10, 5s timeout) and errors eliminated at
  tested load.

## Post-remediation status (see STAGE_3_4_REMEDIATION_REGISTER.md)

| # | Final status |
|---|---|
| 1 | Confirmed ceiling (~87–126 RPS local); Stage 5 deployment decision |
| 2 | Resolved for declared single-operator model; public-exposure restriction documented in README |
| 3 | Deferred — no measured failure; Stage 5/6 if worker concurrency grows |
| 4 | Deferred — cooperative cancellation is Stage 5/6 scope |
| 5 | Closed as far as hardware allows — added 60s sustained run (0 errors, p99 500ms) |
| 6 | Improved — combined PG+Redis outage + restore test added; container-level injection env-limited |
| 7 | N/A — no production job handlers exist yet (Stage 6) |
| 8 | Closed — all Stage 3 gaps remediated/classified above |
