# Remediation Roadmap

## Before any non-localhost deployment
1. Set `UGA_API_KEY` (currently optional-open).
2. Review `UGA_CORS_ORIGINS`; restrict to dashboard origin.
3. Put backend+worker behind a process supervisor or the documented Task Scheduler/Docker option.

## Tooling gaps (need approval to install)
4. `pytest-cov` for coverage measurement; frontend test runner (Vitest) if desired.
5. Load-test harness before claiming production-scale readiness.

## Future hardening (optional)
6. API rate limiting middleware.
7. Per-project ops scoping if multi-tenant.
8. Worker liveness history/metrics endpoint.

## Process
9. Fix documented pitfall: test-DB Alembic runs MUST set `UGA_DATABASE_URL` (env.py ignores `DATABASE_URL`). Consider making env.py honor `DATABASE_URL` override or documenting in AGENTS.md.
