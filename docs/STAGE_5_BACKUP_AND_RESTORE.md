# Stage 5 — Backup and Restore

PostgreSQL is the **only authoritative store**. Redis holds rebuildable
queue/heartbeat data (see Operational Architecture). Back up Postgres;
Redis needs no backup procedure beyond volume persistence.

## What to preserve

| Docker volume | Contents | Required? |
|---|---|---|
| `postgres_data` | All application data | **Yes — the only backup that matters** |
| `redis_data` | Queue entries, heartbeats (AOF) | Nice-to-have; loss is self-healing |

Never run `docker compose down -v` — it destroys `postgres_data`.

## Backup

Script: `scripts/backup_postgres.sh` (Git Bash / Linux).

```bash
export POSTGRES_PASSWORD='...'   # from .env / container env — never on the command line
de-backups 2>/dev/null || bash scripts/backup_postgres.sh backups
```

What it does:

1. Runs `pg_dump -Fc` **inside** the `uga-postgres` container to a temp
   file (default DB `universal_growth`, user `uga`; override with
   `POSTGRES_DB`/`POSTGRES_USER`/`UGA_POSTGRES_CONTAINER`).
2. Validates the archive with `pg_restore --list` before accepting it.
3. Copies it to `backups/uga-<UTC-timestamp>.dump` (git-ignored).
4. Removes the temp file from the container.

The password is passed via `docker exec -e PGPASSWORD=…` (container env),
never as a CLI argument, so it does not appear in shell history or the
`pg_dump` process args. Output observed: `uga-20261124T173021Z.dump`
(87,478 bytes, validated).

Manual equivalent:

```bash
docker exec -e PGPASSWORD="$POSTGRES_PASSWORD" uga-postgres \
  pg_dump -U uga -d universal_growth -Fc -f /tmp/backup.dump
docker cp uga-postgres:/tmp/backup.dump backups/manual-$(date -u +%Y%m%dT%H%M%SZ).dump
```

## Restore — verified procedure

**Restore is destructive to the target database.** Always restore into a
disposable database first when practicing, and take a fresh backup of the
current DB before any real restore.

Verified on 2026-11-24 against `uga-postgres` (evidence below):

```bash
# 1. Create a disposable target
docker exec -e PGPASSWORD=... uga-postgres psql -U uga -d postgres \
  -c "CREATE DATABASE restore_test OWNER uga;"

# 2. Copy the dump in and restore
docker cp backups/uga-<TS>.dump uga-postgres:/tmp/restore.dump
docker exec uga-postgres pg_restore -U uga -d restore_test --no-owner /tmp/restore.dump

# 3. Verify schema + data
docker exec uga-postgres psql -U uga -d restore_test -c \
  "select version_num from alembic_version;
   select count(*) from projects;"

# 4. Drop the disposable DB when done
docker exec uga-postgres psql -U uga -d postgres -c "DROP DATABASE restore_test;"
```

Observed result: `alembic_version = b2d4f6a8c1e3`, `projects = 1`,
`jobs`/`job_events` tables present and queryable. (The dev DB has since
been migrated to `c4e6a8b0d2f4`; new backups will carry that revision.)

### Restoring over the live database

Only when the current DB is confirmed lost/corrupt:

```bash
docker exec -e PGPASSWORD=... uga-postgres psql -U uga -d postgres \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
      WHERE datname='universal_growth' AND pid<>pg_backend_pid();"
docker exec -e PGPASSWORD=... uga-postgres psql -U uga -d postgres \
  -c "DROP DATABASE universal_growth;"
docker exec -e PGPASSWORD=... uga-postgres psql -U uga -d postgres \
  -c "CREATE DATABASE universal_growth OWNER uga;"
docker cp backups/uga-<TS>.dump uga-postgres:/tmp/restore.dump
docker exec uga-postgres pg_restore -U uga -d universal_growth --no-owner /tmp/restore.dump
cd apps/backend && .venv/Scripts/python -m alembic upgrade head   # if dump predates head
```

## Post-restore checklist

1. `alembic current` → if behind head, `alembic upgrade head`.
2. `GET /api/v1/health` → `healthy`.
3. `GET /api/v1/ops/overview` → workers re-appear within ~30s; outbox
   `pending` rows republish automatically; stale queued jobs
   re-dispatch within ~5min.
4. Verify a known project/job via the API.

## Retention

- Keep **7 daily + 4 weekly** dumps minimum for a single-operator deploy;
  store copies off-host (the dump is a single portable file).
- Dumps contain all data including encrypted credential blobs — treat
  `backups/` as sensitive; it is git-ignored but restrict filesystem ACLs.
- Test-restore quarterly: an unverified backup is not a backup.

## Limitations

- Point-in-time recovery is **not** configured (no WAL archiving). RPO =
  time since last manual backup. For lower RPO, enable
  `archive_mode`/`pg_basebackup` — out of scope for the current scale.
- Redis AOF (`appendonly yes`) gives queue durability across Redis
  restarts, but a full Redis volume loss is recoverable from Postgres
  outbox + job states by design.
