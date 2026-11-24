#!/usr/bin/env bash
# UGA PostgreSQL backup — custom-format pg_dump into ./backups/.
#
# Usage:
#   POSTGRES_PASSWORD=... ./scripts/backup_postgres.sh [output_dir]
#
# Credentials come from the environment (POSTGRES_PASSWORD) or from the
# running container's env — never from command-line arguments, so they do
# not land in shell history. The dump is written as
#   <output_dir>/uga-<UTC-timestamp>.dump
#
# Restore is a separate, deliberate operation — see
# docs/STAGE_5_BACKUP_AND_RESTORE.md. This script never restores.
set -euo pipefail

CONTAINER="${UGA_POSTGRES_CONTAINER:-uga-postgres}"
DB="${POSTGRES_DB:-universal_growth}"
USER="${POSTGRES_USER:-uga}"
OUT_DIR="${1:-backups}"

if ! docker ps --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  echo "error: container '$CONTAINER' is not running" >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
FILE="$OUT_DIR/uga-$TS.dump"

echo "Backing up database '$DB' from container '$CONTAINER' -> $FILE"

# MSYS_NO_PATHCONV stops Git Bash from rewriting the container's /tmp path
# into a Windows path before docker exec sees it.
export MSYS_NO_PATHCONV=1

# PGPASSWORD is injected into the container environment, not the command
# line, so it does not appear in `docker inspect` Cmd or process args of
# the backup file itself. pg_dump runs inside the container.
docker exec -e PGPASSWORD="${POSTGRES_PASSWORD:-}" "$CONTAINER" \
  pg_dump -U "$USER" -d "$DB" -Fc -f "/tmp/uga-backup-$TS.dump"

# Validate the archive inside the container before copying it out.
if ! docker exec "$CONTAINER" pg_restore --list "/tmp/uga-backup-$TS.dump" > /dev/null; then
  docker exec "$CONTAINER" rm -f "/tmp/uga-backup-$TS.dump"
  echo "error: pg_restore could not parse the backup archive" >&2
  exit 1
fi

docker cp "$CONTAINER:/tmp/uga-backup-$TS.dump" "$FILE"
docker exec "$CONTAINER" rm -f "/tmp/uga-backup-$TS.dump"

SIZE=$(stat -c%s "$FILE" 2>/dev/null || stat -f%z "$FILE")
if [ "$SIZE" -lt 1024 ]; then
  echo "error: backup file suspiciously small ($SIZE bytes)" >&2
  exit 1
fi
echo "Backup written and validated: $FILE ($SIZE bytes)"
