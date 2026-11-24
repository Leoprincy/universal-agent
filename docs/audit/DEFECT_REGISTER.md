# Defect Register

| # | Sev | File | Defect | Status |
|---|---|---|---|---|
| 1 | High | `app/workers/__main__.py` | `SecretStr` passed unwrapped to `DatabaseConnection`/`RedisConnection` → worker crashed on startup | FIXED (Stage E) |
| 2 | High | `app/workers/__main__.py` | Called nonexistent `redis.connect()` → crash | FIXED (Stage E) |
| 3 | High | `app/workers/engine.py` `_finish` | Retry path left `locked_by`/`locked_until` set → retried job unclaimable ~120s | FIXED (F3) |
| 4 | Medium | `app/workers/engine.py` `_finish` | No ownership check — stale worker could overwrite a re-claimed job | FIXED (F3 review) |
| 5 | Medium | `app/services/job.py` enqueue (M1) | Redis push before commit → orphan queue IDs | FIXED via transactional outbox (M2) |
| 6 | Medium | `app/services/project.py` | `job_events`/`job_outbox_events` RESTRICT → project delete would 500 | FIXED (explicit blockers) |
| 7 | Low | `app/jobs/queue.py` | Health message implied worker status from queue reachability | FIXED (F5) |
| 8 | Low | `tests/test_health.py`, `test_app.py` | Expected health payload lacked `queue` field | FIXED (contract update) |
| 9 | Info | `app/workers/engine.py` | Unregistered job_type initially escaped guard → stuck `running` | FIXED (M2 review) |
| 10 | Info | `app/workers/engine.py` | `_last_claimed` shared across concurrent executions → race | FIXED (M2 review) |

Process defects (not code): Phase 8 migrations accidentally applied to main DB during M1/M2 (env.py ignores `DATABASE_URL`); test DB lagged one revision — remediated in activation Steps 1–2.

Open defects: none known.
