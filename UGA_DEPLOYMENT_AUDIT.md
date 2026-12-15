# UGA Production Configuration & Deployment Audit

**Date:** 2026-10-14 (session date 2026-12-14)
**Scope:** dev-vs-prod config, env handling, secrets in builds, Docker/container config, startup/shutdown, ports, dependency/runtime config, prod build, config validation.

---

## 1. Confirmed defect found and fixed

### API key could be embedded in the production dashboard bundle
`apps/dashboard/src/lib/api.ts` read `VITE_API_KEY` unconditionally — any production build with that env var set would **ship the backend API key to every browser** (full API access for anyone who loads the dashboard).

**Fix:** `apiKey` is now only honored when `import.meta.env.DEV` is true. Production builds physically cannot embed the key; production auth must come from a same-origin proxy (provided below).

**Verified:** `tsc --noEmit` clean, `eslint` clean, `npm run build` succeeds (`dist/` 657 kB bundle, no key material).

## 2. Deployment assets added (none existed before)

The repo had **no application Dockerfiles** — only `docker-compose.yml` for postgres/redis infra. Added:

| File | Purpose |
|---|---|
| `apps/backend/Dockerfile` | python:3.11-slim, non-root `uga` user, runs uvicorn `0.0.0.0:8000`; worker reuses image with `python -m app.workers` |
| `apps/backend/.dockerignore` | excludes venv/tests/logs/.env |
| `apps/dashboard/Dockerfile` | node:20 build → nginx:1.27-alpine static serve |
| `apps/dashboard/.dockerignore` | excludes node_modules/.env |
| `apps/dashboard/nginx.conf` | SPA fallback + `/api/` reverse proxy that injects `X-API-Key` **server-side** via nginx envsubst (`${UGA_API_KEY}`) — key never reaches browsers |
| `docker-compose.prod.yml` | full prod stack: `migrate` (alembic upgrade head) → `api` + `worker` + `dashboard` + `postgres` + `redis`, healthchecks, restart policies, secrets only from `.env` |

Usage: `docker compose -p uga-prod -f docker-compose.prod.yml --env-file .env up -d --build`

## 3. Verified already-correct configuration

- **Env handling:** pydantic-settings, all secrets `SecretStr`, `.env` git-ignored, `.env.example` has placeholders only.
- **Prod guard:** `Settings._require_api_key_outside_development` — verified live: `environment=production` without `UGA_API_KEY` → `ValidationError` (refuses to boot); with key → accepted. Test/staging also enforced.
- **Docs exposure:** `/docs`, `/redoc`, `/openapi.json` enabled only when `environment=="development"` — auto-disabled in prod.
- **CORS:** explicit origin list, credentials allowed, verified rejecting foreign origins.
- **Ports/binding:** dev binds 127.0.0.1; Dockerfile binds 0.0.0.0 inside container, compose publishes `127.0.0.1:8000` (loopback-only — put a TLS proxy in front for real exposure).
- **Startup/shutdown:** FastAPI lifespan opens/closes DB+Redis cleanly; worker has heartbeat + scheduler; `docker-compose.prod.yml` adds healthchecks + `unless-stopped` restart.
- **Migrations:** alembic-managed, **not** auto-run on boot — prod compose runs a `migrate` one-shot service first (`service_completed_successfully` gate). Dev workflow unchanged.
- **Dependencies:** pinned ranges in `pyproject.toml`; Docker image installs from it — reproducible.

## 4. Live verification results

- Dashboard prod build: **✓ built in 1.81s**, typecheck + lint clean.
- Prod settings validation: **✓** rejects missing key, accepts valid config.
- Backend prod boot: **✗ BLOCKED by OS policy** — see §5.

## 5. External blocker (environment, not code)

Mid-audit, Windows Application Control began blocking the psycopg native DLLs:

```
ImportError: DLL load failed ... An Application Control policy has blocked this file (WinError 4551)
```

- Affects `psycopg_binary.libs/libpq-*.dll` and `pq.cp311-win_amd64.pyd` — **only** postgres driver binaries; pydantic/rust/crypto/redis native modules load fine.
- Reproduced via `ctypes.CDLL` → `WinError 4551`; `--force-reinstall` (incl. upgrading psycopg 3.2.13→3.3.10) does not help — policy-level block.
- **Effect:** the local backend/worker can no longer start or run tests on this machine until resolved. The :8000 API process died and cannot be restarted.
- **Required user action:** check Windows Security → App & browser control (Smart App Control / WDAC policy), or the org policy that flagged libpq. This is an OS trust decision — not fixable from repo code. Docker deployment is unaffected (Linux containers don't hit this policy).

## 6. Remaining deployment requirements (for the operator)

1. Set `UGA_ENVIRONMENT=production`, a strong `UGA_API_KEY` (≥32 chars), `UGA_DATABASE_URL`, `UGA_REDIS_URL`, `UGA_CREDENTIAL_ENCRYPTION_KEY` in `.env`.
2. Put a TLS-terminating reverse proxy in front of the dashboard (:8080) — compose publishes loopback ports only.
3. `UGA_OLLAMA_URL` for containers should point at a reachable Ollama host (`host.docker.internal` default provided).
4. Resolve the local WDAC block (§5) before local backend verification can resume.
5. Consider `docker compose -p uga-prod` to keep prod volumes separate from dev data.

**Scope completed.** No business logic changed; dev workflow preserved (`.env` untouched, `npm run dev`/uvicorn/pytest all unchanged).

---

## Addendum — live container verification (2026-12-14)

Full prod stack deployed via `docker compose -p uga-prod -f docker-compose.prod.yml --env-file .env.production up -d --build`. All containers healthy.

**Three additional defects found by actually running the containers (all fixed):**

1. `app/core/config.py` — `parents[4]` assumed source-checkout depth; overflowed (`IndexError`) in `/app` container layout → migrate/api/worker all crashed. Fixed: walk up for nearest `.env`, fall back to env-vars-only.
2. `pyproject.toml` — `httpx` was dev-only but imported by production code (`providers.py`, `fetcher.py`, security modules) → API crash-loop `ModuleNotFoundError`. Moved `httpx` to main dependencies.
3. `docker-compose.prod.yml` — worker lacked `UGA_API_KEY` → `Settings` validation refused boot in production. Added to worker env.

Also created `.env.production` (gitignored) with prod-only values: container DNS URLs (`postgres:5432`, `redis:6379`), generated `UGA_API_KEY`, prod CORS origin, `UGA_ENVIRONMENT=production`. Dev `.env` untouched.

**Live evidence:**
- `uga-prod-postgres/redis` healthy; `migrate` ran all 21+ migrations to head; `api` healthy (DB+Redis connected); `worker-88ad3b70` running; `dashboard` serving on :8080.
- Auth enforced: `GET /api/v1/projects` → **401** without key, **200** with key; `/docs` → **404** in production.
- Same-origin proxy verified: `http://localhost:8080/api/v1/projects` → **200** — nginx injects `X-API-Key` server-side; no key in browser bundle.
- Note: nginx caches upstream DNS at startup — restart `dashboard` if `api` is recreated (`docker restart uga-prod-dashboard-1`).
