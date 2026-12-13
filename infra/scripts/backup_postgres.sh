#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${1:-./backups}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR"

OUT_FILE="$BACKUP_DIR/mcp_nexus_${TIMESTAMP}.dump"
RAW_URI="${DIRECT_DATABASE_URL:-${DATABASE_URL:-}}"

if [ -n "$RAW_URI" ]; then
  PG_URI="${RAW_URI/postgresql+asyncpg:\/\//postgresql:\/\/}"
  PG_URI="${PG_URI/postgresql+psycopg:\/\//postgresql:\/\/}"
  pg_dump --format=custom "$PG_URI" > "$OUT_FILE"
else
  PGUSER="${POSTGRES_USER:-nexus}"
  PGDATABASE="${POSTGRES_DB:-mcp_nexus}"
  PGHOST="${POSTGRES_HOST:-localhost}"
  PGPORT="${POSTGRES_PORT:-5432}"
  pg_dump --format=custom --host="$PGHOST" --port="$PGPORT" --username="$PGUSER" "$PGDATABASE" > "$OUT_FILE"
fi

echo "Backup created: $OUT_FILE"
