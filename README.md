# Universal Autonomous Growth Agent

> **Agents/Devin: read `READMEDEVIN.md` first** — it is the maintained handoff
> document with environment setup, current state, conventions, and pending work.

A self-hosted foundation and project workspace for a modular growth platform. The current implementation provides a FastAPI backend, a React dashboard, local PostgreSQL and Redis infrastructure, and full project management capabilities (SQLAlchemy domain model, Alembic migrations, paginated CRUD APIs, and dashboard integration). It does not yet include campaign execution, AI providers, or background task queues (planned for future phases).

## Requirements

- Windows 10/11 with PowerShell
- Python 3.11 or newer
- Node.js 22.12 or newer (npm is included)
- Docker Desktop with Docker Compose

## Windows setup

Run these commands from the repository root in PowerShell:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and replace `POSTGRES_PASSWORD` and the matching password in `UGA_DATABASE_URL` with a local password. Use a URL-safe password, or percent-encode reserved URL characters in `UGA_DATABASE_URL`. Keep `.env` private; it is ignored by Git.

Use IPv4 loopback for Redis on Windows. This avoids a slow initial IPv6 `localhost` connection attempt when Docker publishes Redis only on IPv4:

```env
UGA_REDIS_URL=redis://127.0.0.1:16379/0
```

Use the Redis port configured by `REDIS_PORT`; the value above matches the default local project configuration when Redis is published on port `16379`.

Start PostgreSQL and Redis:

```powershell
docker compose up -d postgres redis
docker compose ps
```

Set up the backend virtual environment and install its dependencies (including test tools):

```powershell
cd apps/backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m uvicorn app.main:app --reload --port 8000
```

If PowerShell blocks activation, use the environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

The virtual environment is created in `apps/backend`.

In a second PowerShell window, start the dashboard:

```powershell
cd apps/dashboard
npm install
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). The dashboard calls the backend health endpoint and shows the returned database and Redis states. If the backend is stopped, it reports the API as unavailable.

## Verify the foundation

From `apps/backend` with its virtual environment active:

```powershell
python -m pytest
```

The database connectivity test runs when `UGA_TEST_DATABASE_URL` is set; otherwise it is skipped. The API health endpoint still checks the configured runtime connection URLs from the root `.env`.

### Dedicated PostgreSQL test database

`UGA_TEST_DATABASE_URL` must always target a database that is separate from `universal_growth`. The integration tests run inside an outer transaction that is always rolled back, but keeping a dedicated database guarantees test data can never affect development records.

The test database must be migrated to the current Alembic head before running the PostgreSQL integration tests (`tests/test_database.py` and `tests/test_postgres_integrity.py`). Point `UGA_DATABASE_URL` at the test database only for the migration command, for example:

```powershell
$env:UGA_DATABASE_URL = "postgresql+psycopg://uga:<url-encoded-password>@127.0.0.1:15432/universal_growth_test"
cd apps/backend
.\.venv\Scripts\python.exe -m alembic upgrade head
Remove-Item Env:UGA_DATABASE_URL
```

After reviewing the operation, create the dedicated database once using the local PostgreSQL administrator account:

```powershell
docker exec uga-postgres psql -U uga -d postgres -c "CREATE DATABASE universal_growth_test OWNER uga;"
```

Before running the integration test, set the URL only in the current PowerShell session. Replace `<url-encoded-password>` with the local password from `.env`; do not commit it or add it to `.env.example`.

```powershell
$env:UGA_TEST_DATABASE_URL = "postgresql+psycopg://uga:<url-encoded-password>@127.0.0.1:15432/universal_growth_test"
cd apps/backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_database.py
Remove-Item Env:UGA_TEST_DATABASE_URL
```

Confirm the URL database name is `universal_growth_test` before running the test. Never use `universal_growth` for `UGA_TEST_DATABASE_URL`.

### Frontend and browser tests (Stage 3)

From `apps/dashboard` (Node.js required; Chromium installed once via `npx playwright install chromium`):

```powershell
npm run typecheck   # TypeScript check
npm run lint        # ESLint
npm run build       # production build
npm test            # Vitest unit/component tests (13 tests)
npm run test:coverage
npm run test:e2e    # Playwright browser E2E (8 tests)
```

`npm run test:e2e` starts its own backend (port 8010, database `universal_growth_e2e`, Redis DB `/1`) and Vite dev server (port 5174) automatically. The E2E database must exist and be migrated once:

```powershell
# create universal_growth_e2e, then from apps/backend:
$env:UGA_DATABASE_URL = "postgresql+psycopg://uga:<url-encoded-password>@127.0.0.1:15432/universal_growth_e2e"
.\.venv\Scripts\python.exe -m alembic upgrade head
Remove-Item Env:UGA_DATABASE_URL
```

The dashboard sends `X-API-Key` when `VITE_API_KEY` is set (root `.env` or environment). Backend authentication is mandatory outside `development`/`test`-less environments — see `.env.example`.

> **Deployment restriction:** `VITE_API_KEY` is embedded in the browser bundle, so it is **not a secret boundary**. The dashboard is designed for a **single-operator, self-hosted** deployment where the operator already holds the key. Do **not** expose the dashboard publicly or to untrusted users under this model — any visitor can extract the key from the bundle. A public or multi-user deployment requires a server-side session/proxy auth architecture (documented as future work in `docs/STAGE_5_DEPLOYMENT_GUIDE.md`).

### Health verification

With Docker and the backend running, verify the live dependency state:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:8000/api/v1/system/info
```

- `/health/live` — liveness probe; always 200 while the process serves.
- `/health` — readiness/dependency health; `healthy` only when PostgreSQL
  and Redis respond (each check bounded at 2.5s).
- `/ops/overview` (admin scope) — worker heartbeats, scheduler status,
  queue depth, job/outbox counts, stale-job indicators.

The healthy response reports both PostgreSQL and Redis as `connected`. The system information response reports only the application name, version, and environment.

### Operations

The worker process (`python -m app.workers` from `apps/backend`) runs job
execution, outbox publishing, scheduling, and heartbeats. Start order,
supervision, backup/restore, migrations, and recovery procedures are
documented in `docs/STAGE_5_*.md` — start with
`STAGE_5_DEPLOYMENT_GUIDE.md` and `STAGE_5_BACKUP_AND_RESTORE.md`.

### Intelligence (Stage 6)

UGA can run bounded intelligence workflows per project: register/select a
product, supply context and optional source URLs, and the worker executes a
research → findings → opportunities → strategy pipeline inside the existing
job infrastructure. Autonomy levels 0–2 are implemented (observe / recommend /
plan); nothing executes external actions — strategies are approval-gated plans.

- Model providers are replaceable via `UGA_MODEL_PROVIDER` (`mock` default —
  deterministic, offline, zero cost; `ollama`; `openai_compatible`). Mock output
  is always labelled simulated; real model output is labelled hypothesis.
- API: `GET/POST /api/v1/projects/{id}/intelligence`,
  `GET .../intelligence/{run_id}`, `POST .../intelligence/{run_id}/cancel`,
  `GET .../intelligence/knowledge`, `GET .../intelligence/usage`.
- Research fetching is SSRF-hardened (`app/intelligence/fetcher.py`): scheme/port
  allowlists, DNS+IP validation, per-redirect revalidation, size/time bounds.
- Research connectors (`UGA_RESEARCH_SEARCH_PROVIDER`) feed provenance-tagged
  external observations; `hn_algolia` is live-verified against the official HN
  Algolia API, `duckduckgo_lite` is implemented (bot-challenge blocked,
  documented). See `docs/STAGE_6_RESEARCH_CONNECTORS.md`.
- Runs enforce a hard deadline (`deadline_at`, `UGA_INTELLIGENCE_MAX_RUN_SECONDS`)
  with per-step monotonic checks and `timed_out` terminal status; cancellation
  is idempotent and race-safe.
- Every model call is accounted in `intelligence_usage_records` (provider, model,
  tokens, duration, status) with a project-level `/usage` summary — costs are
  never invented for local providers.
- Knowledge items carry freshness (`last_verified_at`, `expires_at`, `stale`)
  and cross-run supersession history.
- Dashboard: the **Intelligence** page creates runs, shows per-step progress,
  provenance-tagged findings, usage totals, stale badges, and linked
  opportunities/strategies.
- Docs: `docs/STAGE_6_*.md` (architecture, autonomy & safety, provider guide,
  research & evidence, first-product workflow, gap register).

From `apps/dashboard`:

```powershell
npm run typecheck
npm run lint
npm run build
```

Useful local URLs:

- Dashboard: `http://localhost:5173`
- Projects API: `http://localhost:8000/api/v1/projects`
- API health: `http://localhost:8000/api/v1/health`
- System metadata: `http://localhost:8000/api/v1/system/info`
- Interactive API docs: `http://localhost:8000/docs`

### Project management API and Product Workspace

The `/api/v1/projects` endpoints manage products and growth workspaces:

- `GET /api/v1/projects` — Paginated list with `limit` (default 50, max 200), `offset`, `status`, and `category` filters.
- `POST /api/v1/projects` — Create project with auto-slug generation, collision handling, and validation.
- `GET /api/v1/projects/{id_or_slug}` — Retrieve project by UUID or unique slug.
- `PATCH /api/v1/projects/{id_or_slug}` — Update project attributes (name, category, status, description, target audience, metadata).
- `DELETE /api/v1/projects/{id_or_slug}` — Delete project (returns 204 No Content).

### Authorization & Security Boundaries

UGA operates as a single-tenant, self-hosted deployment:
- **Default Local Mode**: Zero-configuration local development associating operations with the server-configured workspace owner (`UGA_WORKSPACE_OWNER=default`).
- **API Key Guard**: Setting `UGA_API_KEY` enforces bearer token (`Authorization: Bearer <key>`) or header (`X-API-Key: <key>`) verification across all endpoints. Missing or invalid keys return HTTP 401 Unauthorized.
- **Server-Derived Identity**: The workspace identity is determined strictly by the server's `UGA_WORKSPACE_OWNER` configuration. Client-supplied headers (e.g. `X-Workspace-Owner`) or payload fields (e.g. `owner` in creation body) cannot select, inject, or alter workspace ownership.

Stop local infrastructure with `docker compose down`. Named volumes keep the database and Redis data between runs.

## Configuration

Backend settings are read from `UGA_`-prefixed environment variables. See `.env.example`. CORS origins are a JSON array. `UGA_DATABASE_URL` and `UGA_REDIS_URL` are optional; an unconfigured or unreachable service is reported honestly as `not_configured` or `unavailable`, and the aggregate health state becomes `degraded`.

See [docs/MASTER_ARCHITECTURE.md](docs/MASTER_ARCHITECTURE.md), [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md), and [docs/TECH_STACK.md](docs/TECH_STACK.md) for architecture and upgrade guidance.

## Local artifacts

Screenshots, Playwright recordings (`*.webm`), trace zips and audit dumps are
local-only evidence. Store them under `apps/audit-shots/` or
`apps/dashboard/workspace-shots/` (or any path matched by `.gitignore`) and
never commit them — `.gitignore` excludes those directories. When sharing
results, attach files out-of-band instead of adding them to git.
