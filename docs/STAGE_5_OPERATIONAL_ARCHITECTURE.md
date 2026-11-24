# Stage 5 — Operational Architecture

How UGA's processes, dependencies, and data fit together at runtime.

## Process map

```
┌─────────────────────┐   HTTP/JSON    ┌──────────────────────────┐
│  Dashboard (Vite)   │ ─────────────► │  FastAPI API             │
│  static build       │  X-API-Key     │  uvicorn, 1 process      │
└─────────────────────┘                │  lifespan: DB + Redis    │
                                       └──────┬───────────┬───────┘
                                              │           │
              ┌───────────────────────────────┘           │
              ▼                                           ▼
   ┌────────────────────┐   outbox (PG)   ┌──────────────────────┐
   │ PostgreSQL 15      │ ──────────────► │ Redis (queue + hb)    │
   │ port 15432         │                 │ port 16379            │
   └────────────────────┘                 └──────────┬───────────┘
                                                     │ job IDs
                                            ┌────────▼───────────┐
                                            │ Worker process     │
                                            │ python -m          │
                                            │ app.workers        │
                                            │ asyncio: N worker  │
                                            │ loops + 1 maint.   │
                                            └────────────────────┘
```

- **API** owns HTTP, auth, project scoping, and all reads/writes of
  business state. It never executes jobs.
- **Worker** (`python -m app.workers`) is a single asyncio process that
  multiplexes `UGA_WORKER_CONCURRENCY` job loops plus one maintenance loop
  (outbox publish → scheduler tick → heartbeat, every
  `recovery_interval`=30s).
- **PostgreSQL is the source of truth** for jobs, outbox, schedules,
  leases, audit events. Redis carries only job-ID queue entries and
  heartbeat hashes — it is rebuildable and never authoritative.
- **Scheduler** is not a separate process: `scheduler_tick()` runs inside
  the worker maintenance loop, guarded by a PostgreSQL advisory lock so
  only one worker process ticks at a time.

## Job lifecycle (authoritative)

```
pending ──enqueue──► queued ──claim(FOR UPDATE)──► running
   ▲                    │                            │
   │                    │ cancel                    ├─ success → completed
   │                    ▼                            ├─ error   → pending(retry)
   └─── retry/backoff ──┘                            │            or failed
   │                                                ├─ cancel flag → cancelled
   └── promote_due_pending / redispatch_stale_queued┘
```

- Delivery guarantee: **at-least-once**. Handlers with external side
  effects must be idempotent.
- Leases: `locked_by`/`locked_until` (120s) + heartbeat renewal every
  ~40s while running. Expired leases are reset by `recover_abandoned()`.
- Outbox: every dispatch writes a `job_outbox_events` row in the same
  transaction as the state change; `publish_pending()` pushes to Redis.
  Crash between commit and publish is recovered by the publisher.
- Stale `queued` jobs (>300s, no pending/recent dispatch) are re-dispatched
  by `redispatch_stale_queued()` — covers Redis entry loss.

## Cooperative cancellation (Stage 5)

`POST /jobs/{id}/cancel` on a `running` job no longer fails: it sets
`jobs.cancel_requested_at/_by` and records a `cancel_requested` event.
The worker polls the flag (~1s) while the handler runs and cancels the
handler task; the job transitions `running → cancelled` only when the
flag is set. Flags persist in PostgreSQL, so they survive worker restarts;
a re-claimed job with a pending flag is cancelled without re-running the
handler. Cancellation is cooperative — a handler blocked in uninterruptible
sync work finishes its current step first.

## Health surfaces

| Endpoint | Purpose | Dependencies |
|---|---|---|
| `GET /api/v1/health/live` | Liveness — process is serving | none (always 200) |
| `GET /api/v1/health` | Readiness/dependency health | DB + Redis + queue, each bounded at 2.5s → `healthy`/`degraded` |
| `GET /api/v1/ops/overview` | Ops detail (admin scope) | workers, scheduler, queue depth, job/outbox counts, expired leases, stale queued, schedules |

`/ops/overview` additionally reports `scheduler` (last tick, age, alive
≤300s, counters) from the `uga:scheduler` Redis hash written only by the
worker that actually held the advisory lock, and `stale_queued_jobs`.

## Persistence and rebuildability

| Store | Contents | Rebuildable? |
|---|---|---|
| `postgres_data` volume | All business state, jobs, outbox, schedules, audit | **No — back up** |
| `redis_data` volume (AOF) | Queue entries, `uga:workers`, `uga:scheduler` | Yes — queue entries re-derive from outbox/DB; heartbeats re-appear within 30s |

Redis loss degrades to: queue depth 0 while DB still shows `queued` jobs —
the stale-queued reconciler re-dispatches them. Documented, tested.
