#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <path-to-dump-file>" >&2
  exit 1
fi

DUMP_FILE="$1"
RAW_URI="${DIRECT_DATABASE_URL:-${DATABASE_URL:-}}"

if [ -n "$RAW_URI" ]; then
  PG_URI="${RAW_URI/postgresql+asyncpg:\/\//postgresql:\/\/}"
  PG_URI="${PG_URI/postgresql+psycopg:\/\//postgresql:\/\/}"
  pg_restore --clean --if-exists --no-owner --dbname="$PG_URI" "$DUMP_FILE"
else
  PGUSER="${POSTGRES_USER:-nexus}"
  PGDATABASE="${POSTGRES_DB:-mcp_nexus}"
  PGHOST="${POSTGRES_HOST:-localhost}"
  PGPORT="${POSTGRES_PORT:-5432}"
  pg_restore --clean --if-exists --no-owner --host="$PGHOST" --port="$PGPORT" --username="$PGUSER" --dbname="$PGDATABASE" "$DUMP_FILE"
fi

echo "Database restored cleanly from: $DUMP_FILE"
