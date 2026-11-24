# Stage 2 — Coverage Improvements

## Result

- **350 tests passed, 0 failed, 0 skipped-required** (2 Redis tests skip only
  when `UGA_REDIS_URL` is unset; they ran in the verified environment).
- **Total coverage: 91%** (was 87%) — 4198 stmts, 311 missed; 688 branches,
  97 partial.
- All API route modules now ≥89%; most are 100%.

## Tests added (29 new)

| File | Tests | What they cover |
|---|---|---|
| `tests/test_stage2_api_coverage.py` (6) | learnings all 7 endpoints; job create/list/get/stats + schedule create/list/toggle/404; ops overview; integrations provider delete/credential/actions filters/reject/cancel/execute-409; research+opportunity delete guards | API routes: learnings 49%→100%, jobs 75%→100%, ops 71%→100%, integrations 85%→100%, research 91%→100% |
| `tests/test_stage2_services.py` (12) | goal status filter, status-history delete guard, achieved/on_track/behind/at_risk progress branches; opportunity list filters+pagination, explicit-slug conflict, transition+priority recalc, unlink-404; research source filter, update merge, linked-delete guard; strategy slug dedup + explicit conflict | services/goal, opportunity, research, strategy branches |
| `tests/test_stage2_infra.py` (8) | queue push/pop/depth RedisError→QueueUnavailableError, UnavailableJobQueue fail-closed, health check unavailable; real-Redis DB1 FIFO roundtrip + connected health; worker `_amain` no-DB → exit 2 | `jobs/queue.py` 59%→96%, `workers/__main__.py` 0%→37% |
| `tests/test_e2e_workers.py` (+1) | maintenance loop invokes publisher/scheduler/heartbeat callbacks; clean `run()`/`stop()` | `workers/engine.py` 83%→89% |
| `tests/test_integrations.py` (+2) | adapter exception → action `failed` + call-log error; execute without codec uses no credentials | `services/integration.py` 81%→87% |

## Defect found and fixed

**`app/services/goal.py:234` — naive/aware datetime comparison crash.**
`record_progress` compared `datetime.now(timezone.utc) > goal.deadline`
directly. `deadline` is `DateTime(timezone=True)`; PostgreSQL returns
aware datetimes, but SQLite (and any driver returning naive values) returns
naive → `TypeError: can't compare offset-naive and offset-aware datetimes`,
crashing every progress update on a deadline-bearing goal.

Fix: added `_aware()` normalizer (same pattern already used in
`services/experiment.py` and `services/integration.py`) and applied it to
the comparison. Regression test:
`test_progress_behind_on_deadline`. This is the only production-code change
in Stage 2; no logic was altered to inflate coverage.

## Remaining uncovered high-risk code (honest assessment)

- `workers/__main__.py` (37%): process wiring — signal handlers, heartbeat
  payload serialization, engine construction. The engine itself is 89%;
  remaining misses are lease-renewal internals requiring multi-minute
  timings and rare error branches.
- `services/goal.py` (76%), `strategy.py` (79%), `opportunity.py` (84%),
  `project.py` (86%), `learning.py` (89%): remaining misses are mostly
  IntegrityError→ConflictError translation branches, rollback paths, and
  deeply nested link-resolution sentinels — low-likelihood error paths,
  partially exercised by PostgreSQL concurrency tests.
- `services/integration.py` (87%): remaining are rare race/idempotency
  retry loops and provider-missing branches.
- `main.py` (83%): generic exception-handler branches (500 path) —
  intentionally hard to trigger deterministically.
- `database/redis_connection.py` (72%): real-Redis connect/disconnect
  branches partially covered by E2E.

## Verification commands

```bash
cd apps/backend
UGA_TEST_DATABASE_URL=<test-db> UGA_REDIS_URL=<redis> \
  .venv/Scripts/python.exe -m pytest tests/ -q
# → 350 passed; coverage HTML/XML under coverage-reports/ (git-ignored)
```

Phase 8 E2E (`test_e2e_workers`, `test_e2e_f3`, `test_e2e_shutdown`)
included in the 350. Security/auth suites (`test_auth_hardening`,
`test_integrations*`) all pass.
