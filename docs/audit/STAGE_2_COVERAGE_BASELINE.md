# Stage 2 — Coverage Baseline

## Tooling

- `pytest-cov 6.3.0` added to the `dev` optional-dependencies in
  `apps/backend/pyproject.toml` (not a runtime dependency).
- Coverage configured in `pyproject.toml`: `branch = true`,
  `source = ["app"]`, omit `app/database/migrations/*` (Alembic-generated
  migration scripts — schema DDL, not runtime logic).
- Pytest `addopts` now emit term-missing + HTML + XML reports.
- Reports written to `apps/backend/coverage-reports/` — added to
  `.gitignore`; artifacts never enter Git.

## Commands

```bash
cd apps/backend
export UGA_TEST_DATABASE_URL=<postgres test url>   # universal_growth_test
export UGA_REDIS_URL=<redis url>                    # rewritten to db /1 by tests
.venv/Scripts/python.exe -m pytest tests/ -q
```

Reports: `coverage-reports/html/index.html`,
`coverage-reports/coverage.xml`, terminal summary above.

## Baseline result (before Stage 2 tests)

- **321 tests passed**, 0 failed.
- **Total: 87% line+branch coverage** (4192 stmts, 479 missed; 684 branches,
  100 partial).

## Baseline gaps identified (pre-improvement)

| Area | Coverage | Notes |
|---|---|---|
| `api/routes/learnings.py` | 49% | No API-level tests — service tests only |
| `jobs/queue.py` | 59% | Redis error paths, UnavailableJobQueue, health check untested |
| `workers/__main__.py` | 0% | Worker entry point never imported by tests |
| `services/goal.py` | 74% | Delete guards, progress status branches |
| `services/opportunity.py` | 73% | List filters, slug conflict, unlink-404 |
| `services/strategy.py` | 73% | Slug dedup/conflict, association guards |
| `api/routes/jobs.py` | 75% | Schedule CRUD + stats endpoints untested |
| `api/routes/ops.py` | 71% | Overview endpoint dependency branches |
| `services/integration.py` | 81% | Adapter exception, codec-less execute, error paths |
| `database/redis_connection.py` | 72% | Real-Redis health branches |
| `main.py` | 83% | Exception handlers (422/409/500) |

## Environment

Python 3.11.9, pytest 8.x, pytest-cov 6.3.0, SQLAlchemy 2.x,
FastAPI, real PostgreSQL (`universal_growth_test`) + Redis logical DB 1
for E2E/infra tests; SQLite in-memory for service/API unit tests.
