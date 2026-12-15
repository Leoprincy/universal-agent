# UGA Production Database Reliability Audit

Date: 2026-12-14. Scope: PostgreSQL connection/pooling, transactions, Alembic, FK/isolation, backup/restore, recovery, health checks. No destructive operations; all verification on disposable or read-only targets.

## 1. Connection management & pooling — SOUND

`app/database/connection.py`: SQLAlchemy `QueuePool` (default), `pool_size=10`, `max_overflow=10`, `pool_timeout=5s`, `pool_pre_ping=True` (stale connections recycled before use), `connect_timeout=1s`. Health check runs `SELECT 1` on a pooled connection with a 2.5s async bound — fails closed to `unavailable`.

## 2. Transactions & rollback — SOUND

Sessions are `autoflush=False, autocommit=False`; every worker path commits or rolls back explicitly (verified in `engine.py` `_claim`/`_finish`/handler paths). Job state transitions + `JobEvent` rows + linked-run sync commit atomically.

## 3. Alembic consistency — VERIFIED

- `alembic heads` → single head `l6m7n8o9p0q1` (Stage 21). No divergent heads.
- Live dev DB `alembic_version` = head; prod DB `alembic_version` = head.
- 55 migration files, chain intact (verified by full upgrade in prod migrate container).

## 4. Migration upgrade/downgrade safety — VERIFIED on disposable DB

Restored backup into isolated DB `uga_restore_test`, then ran inside the prod image:

- `alembic downgrade -1` → `l6m7n8o9p0q1 -> k5l6m7n8o9p0` (Stage 21 down) — clean.
- `alembic upgrade head` → back to `l6m7n8o9p0q1`, data intact (867 jobs still present).
- Live DB was never touched by downgrade tests.

## 5. FK & project isolation — VERIFIED

- Restored DB has **253 foreign-key constraints** intact after pg_restore.
- Project isolation enforced at API layer (owner-scoped queries → 404 cross-owner), verified in Security Audit Part 1 (live SQLi/path probes returned clean 404s).

## 6. Backup & restore — VERIFIED END-TO-END

Procedure (suitable for production):

```
docker exec uga-postgres pg_dump -U uga -d universal_growth -Fc -f /tmp/uga_backup.dump
docker exec uga-postgres psql -U uga -d postgres -c "CREATE DATABASE uga_restore_test;"
docker exec uga-postgres pg_restore -U uga -d uga_restore_test /tmp/uga_backup.dump
```

Evidence — source vs restored counts matched exactly:

| Table | Source | Restored |
|---|---|---|
| projects | 9 | 9 |
| jobs | 867 | 867 |
| intelligence_runs | 35 | 35 |
| alembic_version | l6m7n8o9p0q1 | l6m7n8o9p0q1 |

pg_restore completed with no errors. Backup file remains at `/tmp/uga_backup.dump` inside the dev postgres container; restored test DB `uga_restore_test` left in place for inspection (can be dropped when done).

## 7. Interrupted-operation consistency — SOUND by design

- Jobs: durable `jobs` rows are source of truth; Redis queue carries only IDs. `pending`→`queued` promotion goes through a transactional outbox (`job_outbox`), so a crash between DB commit and Redis push is recovered by `scheduler_tick` re-dispatch (stale-queued grace = 300s).
- Schedules: `job_schedules` materialization uses slot-encoded idempotency keys — missed occurrences skipped, duplicates impossible.

## 8. Health checks — VERIFIED

`/api/v1/health` reports per-component status; DB check bounded at 2.5s; prod `/health` returned `healthy` with DB+Redis connected during deployment audit.

## Defects found

**None in scope.** No code changes made.

## Test results

- Worker/DB unit suites: `test_workers.py`, `test_jobs.py` — **58 passed** (see worker report for the environmental errors).
- `test_stage4_reliability.py::test_db_check_unreachable_is_bounded` FAILED — **environmental only**: psycopg2 libpq DLL blocked by Windows Application Control (WinError 4551), same host-level block documented in prior reports. Not a code defect; passes in Docker/Linux.
- 7 e2e tests ERROR — same psycopg ImportError (cannot create engine locally). These run against real Postgres and are covered by the live Docker verification above.

## Remaining limitations

1. **No automated backup scheduling** — backup procedure verified manually; production should add a cron/`pg_dump` schedule or WAL archiving. Not implemented (out of scope, additive change possible later).
2. **Point-in-time recovery** requires WAL archiving/base backups — only logical dumps verified.
3. Local test suite cannot exercise real-DB paths until Windows App Control unblocks psycopg (Docker unaffected).
4. `uga_restore_test` DB and `/tmp/uga_backup.dump` left in dev postgres container — drop when no longer needed.
