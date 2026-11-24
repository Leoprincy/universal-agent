# Stage 5 — Operational Independence: Completion Report

**Verdict: PASS**

Base: `e32b38d` (Stage 3+4 remediation). Stage 6 was **not** started.

## 1. Initial repository state

`master` @ `e32b38d`, clean tree. Preflight confirmed Stage 1–4 commits,
reports, compose (infra-only), FastAPI lifespan, worker engine,
scheduler, Alembic (single head `b2d4f6a8c1e3`), ops endpoint, bounded
health checks. Plan: `docs/STAGE_5_IMPLEMENTATION_PLAN.md`.

## 2. Architecture inspected

API (stateless FastAPI + lifespan-owned DB/Redis), worker
(`python -m app.workers`: N claim loops + maintenance loop doing
recover → publish → schedule → heartbeat), PostgreSQL (authoritative),
Redis (queue IDs + heartbeats only). Full map:
`docs/STAGE_5_OPERATIONAL_ARCHITECTURE.md`.

## 3. Implementation by workstream

- **A — Lifecycle/supervision:** verified startup ordering, graceful
  shutdown (lifespan close; engine.stop on SIGINT/SIGTERM), dependency-
  down startup behavior; documented supervisor options; **no new
  orchestration infra** (no Dockerfile justified).
- **B — Health/monitoring:** added `GET /health/live` (dependency-free
  liveness); `/health` remains bounded readiness (2.5s/component);
  `/ops/overview` gained `scheduler` (last tick, age, alive≤300s,
  counters) and `stale_queued_jobs`.
- **C — Recovery:** all Stage 4 outage/recovery tests re-verified green;
  scheduler restart dedup now guaranteed by advisory lock; repeated-
  restart safety already covered by idempotency keys + atomic claims.
- **D — Backup/DR:** `scripts/backup_postgres.sh` (in-container
  `pg_dump -Fc`, `pg_restore --list` validation, timestamped output,
  password via env not argv). **Restore verified** into disposable
  `universal_growth_restore_test` (schema + rows confirmed, then dropped).
- **E — Migrations/config:** clean-DB `alembic upgrade head` verified
  (all revisions on empty DB); upgrade `b2d4f6a8c1e3 → c4e6a8b0d2f4`
  applied to test + dev DBs; `alembic current` documents position;
  startup does not auto-migrate (documented procedure instead).
- **F — Logging:** `X-Request-ID` middleware (echoes/generates,
  CORS-allowed) + contextvar filter → `[request_id]` in every log line.
  No secrets logged (SecretStr throughout; verified endpoints expose
  only statuses/counts).
- **G — Deployment/capacity:** evidence-based guidance — single-process
  ~80–125 RPS ceiling restated as local measurement; multi-API pool
  math (`N × (pool+overflow)` vs `max_connections`); multi-worker safe
  (atomic claims + advisory-locked scheduler); TLS/reverse-proxy and
  single-operator boundary documented.
- **H — Running-job cancellation:** implemented cooperative cancellation
  (was a documented limitation): `jobs.cancel_requested_at/_by`
  (migration `c4e6a8b0d2f4`), API flag-set on running jobs, worker
  ~1s poll cancels the handler task, `running→cancelled` only when flag
  set, survives restarts, pre-claim flags honoured. Delivery guarantee
  remains at-least-once; a cancelled job can never be marked succeeded.
- **I — Security boundaries:** unchanged and re-verified — mandatory API
  key, project isolation, credential encryption, approval boundaries.
  `VITE_API_KEY` restriction stands; public-deploy auth architecture
  documented as future work, not implemented.

## 4. Defects discovered and fixed

| # | Defect | Fix |
|---|--------|-----|
| D1 | Scheduler tick ran redundantly in every worker (no single-owner guard) | `pg_try_advisory_xact_lock`; `locked_out` result |
| D2 | First lock draft used session-level advisory lock → would leak across pool checkins (rollback doesn't release session locks) | Caught in self-review; switched to xact-scoped lock before commit |
| D3 | Running jobs could not be cancelled at all | Cooperative flag + worker-side cancellation (above) |
| D4 | No liveness/readiness distinction | `/health/live` added |
| D5 | Ops blind to scheduler health and stuck queued jobs | `uga:scheduler` heartbeat + new overview fields |
| D6 | No request correlation in logs | Request-ID middleware + log filter |

## 5. Commands executed (key)

```
.venv/Scripts/python -m alembic upgrade head          # clean DB + dev DB + test DB
scripts/backup_postgres.sh backups                    # → uga-20261124T173021Z.dump (87,478 B, validated)
docker exec uga-postgres pg_restore -U uga -d universal_growth_restore_test --no-owner /tmp/restore.dump
UGA_TEST_DATABASE_URL=... UGA_REDIS_URL=redis://127.0.0.1:16379/1 .venv/Scripts/python -m pytest tests/ -q
python -m app.workers   # 40s smoke → uga:workers + uga:scheduler heartbeats verified in Redis /1
```

## 6. Test results

| Suite | Result |
|---|---|
| Backend pytest | **381 passed, 0 failed** (was 370; +11 Stage 5 tests) — incl. real-PG advisory-lock test and all Stage 4 PG/Redis-gated tests |
| Coverage | 91% total (backend) |
| Vitest | 31 passed / 8 files (unchanged surface) |
| Playwright | not re-run — no frontend or API-contract-breaking changes (all API changes additive); Stage 3 evidence stands |
| Load | not re-run — no hot-path changes; Stage 4 numbers stand |

New tests (`tests/test_stage5_ops.py`, 11): liveness, request-ID,
advisory-lock single-owner (real PG), ops scheduler/stale fields,
cancel flag semantics, double-cancel conflict, queued cancel unchanged,
engine cancels running handler (real thread+sqlite), pre-claim flag,
retry-path honours flag. Updated: `test_jobs.py` cancel-running test
(now asserts flag semantics — behavior intentionally changed),
`test_e2e_f3.py`/`test_e2e_workers.py` pinned alembic head →
`c4e6a8b0d2f4`.

## 7. Backup/restore evidence

- Backup: `backups/uga-20261124T173021Z.dump`, 87,478 bytes,
  `pg_restore --list` validated inside container before copy-out.
- Restore: into disposable `universal_growth_restore_test` —
  `alembic_version=b2d4f6a8c1e3`, `projects=1`, jobs tables intact;
  disposable DB dropped afterwards. Live DB untouched.

## 8. Failure/recovery evidence

Re-verified green: API kill/restart, worker kill mid-lease,
scheduler restart dedup (advisory lock + idempotency keys), PG outage,
Redis outage, combined outage→restore (exactly-once completion),
stale-queued redispatch, outbox recovery, repeated restarts. Live
worker smoke confirmed heartbeat + scheduler-tick writes.

## 9. Performance

No hot-path regressions expected or measured: cancel polling is one
indexed `SELECT` per second per running job; scheduler lock is one
`pg_try_advisory_xact_lock` per 30s tick per worker. Stage 4 load
numbers remain the baseline.

## 10. Security assessment

PASS — auth mandatory outside development (config-enforced), project
isolation intact, `SecretStr` everywhere, no secrets in logs/health/
ops responses, backup script keeps password out of argv/history,
`backups/` git-ignored, single-operator boundary explicitly preserved.

## 11. Remaining gaps/risks

See `STAGE_5_GAP_REGISTER.md` — 15 items, all classified; none blocking.
Headline: cooperative (not forced) cancellation; no PITR; single-
operator auth model unchanged; Firefox E2E still OS-blocked.

## 12. Files created/changed

Created: `app/api/middleware.py`, migration
`c4e6a8b0d2f4_stage5_job_cancel_request.py`, `tests/test_stage5_ops.py`,
`scripts/backup_postgres.sh`, `docs/STAGE_5_*.md` (8 files).
Changed: `models.py` (+2 cols, +1 event type), `scheduler.py` (advisory
lock), `engine.py` (cooperative cancel), `job.py` (flag-set cancel),
`ops.py`/`schemas/ops.py` (scheduler + stale fields), `health.py`
(liveness), `main.py`/`logging.py`/`middleware.py` (request ID),
`schemas/job.py` (cancel fields), `__main__.py` (scheduler heartbeat),
`test_jobs.py`, `test_e2e_f3.py`, `test_e2e_workers.py`, `README.md`,
`MASTER_ARCHITECTURE.md`, `DEVELOPMENT_ROADMAP.md`, `.gitignore`.

## 13. Commit

Stage 5 commit on `master` (hash recorded in git log / final message).
Working tree clean after commit; nothing pushed.

## 14. Verdict

**PASS** — all acceptance criteria have evidence: lifecycle documented
and tested, health/readiness bounded, recovery paths tested, backup +
isolated restore demonstrated, migrations verified, logging useful and
secret-free, deployment limits documented, security boundaries intact,
Stage 1–4 regressions green (381 tests), gaps classified.

## 15. Stage 6

**Not started.** Awaiting explicit authorisation.
