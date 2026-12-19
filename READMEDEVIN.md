# READMEDEVIN.md — READ THIS FIRST (IMPORTANT)

> **This file is the handoff document for Devin/any agent continuing work on
> this repo on another machine. Read it before doing anything.** It records
> the full state of the project as of 2026-12-19, everything that was done,
> how to reproduce the environment, and what is still pending.

Repo: `https://github.com/Leoprincy/universal-agent.git` (local clone:
`/Users/leo/Personal/UGA` on the original machine).

---

## 1. What this project is

UGA = Universal Growth Agent. FastAPI backend (`apps/backend`) + React/Vite
dashboard (`apps/dashboard`) + workers, Postgres, Redis, SearXNG search,
GreenMail test mail. Staged build: Stage 22 = Conversational Outreach
(email send/reply/classify/draft with guardrails), Stage 23 = Agent Workspace
(chat UI over UGA services). All docs were consolidated into `information.md`
(11k+ lines) — the only docs file besides `README.md` and this file.

## 2. Current state (as of 2026-12-19)

- `main` = `feature/agent-workspace` merged via PR #1 (`e8b7185`).
- Migrations: single Alembic head `n8o9p0q1r2s3` (Stage 23). Always verify
  `alembic heads` shows exactly one head before merging migration branches.
- Backend tests: **1196 passed, 0 failed** on real Postgres+Redis.
- Dashboard: tsc clean, eslint clean, vitest 34/34, vite build OK.
- Prod stack verified in Docker (Colima): health 200, 401 without API key,
  200 with key, migrations at head.
- Live test report: `LIVE_TEST_REPORT_2026-12-19.md` (repo root).

## 3. Environment setup on a NEW machine (macOS)

```bash
# 1. Clone
cd ~/Personal && git clone https://github.com/Leoprincy/universal-agent.git UGA && cd UGA

# 2. System deps (Homebrew required)
brew install postgresql@17 redis colima docker docker-compose
brew services start postgresql@17 redis
createdb universal_growth && createdb universal_growth_test   # owner = your user

# 3. Docker runtime (needed for prod stack / GreenMail)
colima start        # docker context 'colima' is auto-configured
# `docker compose` plugin may be missing; use `docker-compose` (v5 binary) instead

# 4. Backend venv + deps
cd apps/backend && python3 -m venv .venv && .venv/bin/pip install -e .
# REQUIRED extra for tests: several failure-path tests use postgresql+psycopg2:// URLs
.venv/bin/pip install "psycopg2-binary>=2.9,<3"

# 5. Migrations (dev + test DBs)
export UGA_DATABASE_URL="postgresql+psycopg://<user>:<pw>@127.0.0.1:5432/universal_growth"
.venv/bin/python -m alembic upgrade head
# repeat with universal_growth_test
```

Root `.env` (gitignored) must contain at least:
```
UGA_DATABASE_URL=postgresql+psycopg://<user>:<pw>@127.0.0.1:5432/universal_growth
UGA_TEST_DATABASE_URL=postgresql+psycopg://<user>:<pw>@127.0.0.1:5432/universal_growth_test
UGA_REDIS_URL=redis://127.0.0.1:6379/0
UGA_TEST_REDIS_URL=redis://127.0.0.1:6379/1
UGA_MODEL_PROVIDER=mock        # no Ollama/API key on this machine
```

## 4. Daily commands

```bash
# Backend tests (needs real PG+Redis running)
cd apps/backend && .venv/bin/python -m pytest tests/ -q

# Dashboard
cd apps/dashboard && npm install && npm run typecheck && npm run lint && npm test && npm run build

# Run API + worker locally (dev)
cd apps/backend
UGA_SEARXNG_BASE_URL=http://127.0.0.1:8888 \
UGA_RESEARCH_SEARCH_PROVIDER=searxng \
UGA_PROSPECTING_SEARCH_PROVIDERS=searxng \
.venv/bin/python -m uvicorn app.main:app --port 8000 &
.venv/bin/python -m app.workers &        # same env vars

# API is at http://127.0.0.1:8000/api/v1 — health: /api/v1/health
# No UGA_API_KEY in dev => unauthenticated 'default' owner; set UGA_API_KEY for prod mode.
```

## 5. SearXNG without Docker (how it was run)

```bash
mkdir -p /tmp/uga-tools && cd /tmp/uga-tools
git clone --depth 1 https://github.com/searxng/searxng.git && cd searxng
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
# settings: use_default_settings + search.formats: [html, json], limiter off
SEARXNG_SETTINGS_PATH=/tmp/uga-tools/searxng-config/settings.yml .venv/bin/python -m searx.webapp
# serves JSON at http://127.0.0.1:8888/search?q=...&format=json
```

The prod compose stack also runs `searxng/searxng` internally at
`http://searxng:8080` (no host port) — see `docker-compose.prod.yml`.

## 6. Prod stack (Docker)

```bash
# .env.production is gitignored — recreate it (see LIVE_TEST_REPORT for the
# exact working template; needs POSTGRES_*, UGA_DATABASE_URL@postgres,
# UGA_REDIS_URL@redis, UGA_API_KEY, UGA_API_PORT, UGA_DASH_PORT,
# UGA_SEARXNG_BASE_URL=http://searxng:8080, UGA_MODEL_PROVIDER=mock)
docker-compose -p uga-prod -f docker-compose.prod.yml --env-file .env.production up -d --build
# mailtest profile (GreenMail SMTP:3025 / IMAP:3143) adds --profile mailtest
```

## 7. Conventions / rules learned

- **Screenshots/audit PNGs are NEVER committed** — gitignored; they live only
  locally (`apps/audit-shots/`, `apps/dashboard/workspace-shots/`).
- **Docs live in `information.md`** — all .md files were merged into it; add
  new documentation there or as dated report files at root.
- **No real credentials in code/tests/git/logs.** All channel creds via
  `UGA_*` env vars (SecretStr in `app/core/config.py`).
- **Kill switch** = `projects.metadata.execution_disabled` (see
  `set_kill_switch` in `app/services/campaigns.py`). Check before any send.
- **reply_mode** per project: `draft_only` (default) / `auto_low_risk` / `off`.
  Keep `draft_only` for all supervised tests.
- Worker = `python -m app.workers` (Redis queue, concurrency 2). Intelligence
  and discovery runs are async jobs — API returns `queued`, worker executes.
- Model provider options: `mock` | `ollama` | `openai_compatible`. Only `mock`
  is available without extra installs/keys.

## 8. Pending work (as of this writing)

- **Part 3 of the live test NOT done**: needs throwaway mailbox creds
  (`UGA_SMTP_*`, `UGA_IMAP_*`) + `UGA_OUTREACH_TEST_ALLOWLIST` + 2–3 test
  addresses in `.env.production`. User will add them later. GreenMail
  `mailtest` profile is the no-credentials fallback.
- Known defects found in live run (see report §Part 2): discovery query
  generation ignores run objective; page fetcher fails on bot-walls/large
  pages; prospect classifier persists job-board/glossary pages as prospects.
- Old branch `feature/conversational-outreach` still exists locally+remote
  with an alternative Stage-22 implementation — superseded by merged
  `feature/agent-workspace`; safe to delete after user confirms.

## 9. If something breaks

- `column ... does not exist` in tests → DB schema drift; drop/recreate
  `universal_growth{,_test}` and re-run alembic (see §3 step 5).
- `ModuleNotFoundError: psycopg2` → install `psycopg2-binary` (§3 step 4).
- Jobs stuck `queued` → worker not running or Redis down (`brew services`).
- Docker/compose issues → `colima status`, `colima start`; use
  `docker-compose` not `docker compose`.
