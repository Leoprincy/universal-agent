# File-by-File Review (classified)

## Backend `app/` (~83 .py files)
- `main.py` — app factory, CORS from settings (localhost defaults), lifespan owns DB/Redis. Clean.
- `core/config.py` — `UGA_` env prefix, `SecretStr` for URLs/API key, sane defaults. Clean.
- `core/errors.py` — `ApplicationError` envelope hierarchy → consistent 4xx/5xx. Clean.
- `database/connection.py` — sync engine, pool_pre_ping, timeouts. Clean.
- `database/redis_connection.py` — lazy async client, `check()`, `close()`. Clean.
- `database/models.py` — all domain models; composite FKs, RESTRICT audit tables, CHECK constraints, indexes. Reviewed across phases; consistent.
- `migrations/versions/*` — 15 migrations, single head, additive discipline verified.
- `api/dependencies.py` — `get_current_identity`: API-key check when configured; project-scoped service factories. Clean.
- `api/routes/*.py` (11 routers) — thin handlers, project slug/ID resolution, standard envelopes. Clean.
- `services/*.py` (12 services) — business logic, row-lock transitions, append-only events, project isolation everywhere. Reviewed in depth during Phases 4–8.
- `integrations/*` — adapter protocol, Fernet codec (fails closed), sandbox adapter, rate limiting, audit ledgers. Clean.
- `jobs/queue.py` — JobQueue protocol, RedisJobQueue (LPUSH/BRPOP), UnavailableJobQueue fail-closed, QueueHealthCheck. Clean.
- `workers/*` — engine (claim/lease/heartbeat/retry/backoff/timeout/recovery), publisher (outbox drain), scheduler (interval schedules + dedup), handlers registry, `__main__` entry point. Two real defects found & fixed during Stage F (SecretStr unwrap, stale-lease on retry, missing ownership guard on `_finish`).
- `schemas/*.py` — Pydantic contracts, validated inputs. Clean.

## Frontend `apps/dashboard/src` (21 files, ~9.5k LOC)
- `App.tsx` — page router/nav; `lib/api.ts` typed client; `types.ts` contracts; consoles per domain (Projects, Research, Opportunities, Strategy, Experiments, Learnings, Integrations, Jobs, Admin, Settings). JobsConsole verified F4. No fake/hardcoded metrics found — all data from API; empty states explicit.

## Infra/config
- `docker-compose.yml` — postgres:16 + redis:7, loopback ports, named volumes, healthchecks. No backend/worker service (documented limitation).
- `pyproject.toml`, `package.json`+lockfile — pinned deps.

## Dead code / TODOs
- No TODO/FIXME markers found in `app/` or `src/`. No unreachable modules detected. `queue_eligible_jobs` retained as read-only helper (used by tests).
