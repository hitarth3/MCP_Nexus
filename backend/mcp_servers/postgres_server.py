import os
import re
import sqlite3
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_servers.common import run_fastmcp

mcp = FastMCP(name="nexus-postgres-mcp")

READ_ONLY_SQL_RE = re.compile(r"^\s*(SELECT|WITH|EXPLAIN)\b", re.IGNORECASE)
FORBIDDEN_SQL_RE = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|ATTACH|PRAGMA)\b", re.IGNORECASE)


def _normalize_pg_uri(uri: str) -> str:
    clean = uri.strip()
    for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://", "postgres://"):
        if clean.startswith(prefix):
            clean = "postgresql://" + clean[len(prefix) :]
            break
    parsed = urlparse(clean)
    host = (parsed.hostname or "").lower()
    query = parse_qs(parsed.query, keep_blank_values=True)
    if (host.endswith(".supabase.co") or host.endswith(".supabase.com")) and "sslmode" not in query:
        query["sslmode"] = ["require"]
    query.pop("pgbouncer", None)
    return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))


def _get_live_pg_conn() -> Any | None:
    uri = os.getenv("PG_CONNECTION_URI", "").strip()
    if not uri:
        return None
    import psycopg  # type: ignore[import-not-found]
    from psycopg.rows import dict_row  # type: ignore[import-not-found]

    return psycopg.connect(
        _normalize_pg_uri(uri),
        row_factory=dict_row,
        prepare_threshold=None,
        connect_timeout=10,
    )


def _get_sandbox_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE mcp_events (
            id TEXT PRIMARY KEY,
            server_namespace TEXT NOT NULL,
            tool_name TEXT NOT NULL,
            status TEXT NOT NULL,
            duration_ms INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        INSERT INTO mcp_events VALUES
            ('ev-1', 'pg-core', 'query_readonly', 'succeeded', 38, '2026-12-13T10:00:00Z'),
            ('ev-2', 'gh-enterprise', 'search_code', 'succeeded', 112, '2026-12-13T10:05:00Z'),
            ('ev-3', 'cluster-ops', 'list_pods', 'succeeded', 194, '2026-12-13T10:12:00Z'),
            ('ev-4', 'cluster-ops', 'restart_deployment', 'awaiting_approval', 0, '2026-12-13T10:18:00Z');
        """
    )
    return conn


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True))
def inspect_schema(schema_name: str = "public") -> dict[str, Any]:
    """Discover tables and column definitions in the target PostgreSQL / Supabase schema."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema_name):
        raise ValueError("Invalid schema identifier")

    pg_conn = _get_live_pg_conn()
    if pg_conn is not None:
        try:
            with pg_conn.transaction():
                pg_conn.execute("SET TRANSACTION READ ONLY")
                pg_conn.execute("SET LOCAL statement_timeout = 5000")
                rows = pg_conn.execute(
                    """
                    SELECT table_name, column_name, data_type, is_nullable
                    FROM information_schema.columns
                    WHERE table_schema = %s
                    ORDER BY table_name, ordinal_position
                    LIMIT 500
                    """,
                    (schema_name,),
                ).fetchall()
            grouped: dict[str, list[dict[str, Any]]] = {}
            for r in rows:
                grouped.setdefault(str(r["table_name"]), []).append(
                    {"name": r["column_name"], "type": r["data_type"], "nullable": r["is_nullable"] == "YES"}
                )
            return {
                "schema": schema_name,
                "engine": "postgresql",
                "tables": [{"name": tname, "columns": cols} for tname, cols in grouped.items()],
            }
        finally:
            pg_conn.close()

    conn = _get_sandbox_conn()
    try:
        rows = [dict(r) for r in conn.execute("PRAGMA table_info(mcp_events)").fetchall()]
        return {
            "schema": schema_name,
            "engine": "postgres-compatible-local-sandbox",
            "tables": [{"name": "mcp_events", "columns": rows}],
        }
    finally:
        conn.close()


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True))
def query_readonly(sql: str, limit: int = 50) -> dict[str, Any]:
    """Execute a validated read-only SELECT analytical query with bounded row limit."""
    if not READ_ONLY_SQL_RE.match(sql) or FORBIDDEN_SQL_RE.search(sql):
        raise ValueError("Only read-only SELECT/WITH/EXPLAIN queries are permitted.")
    bounded_limit = max(1, min(limit, 500))

    pg_conn = _get_live_pg_conn()
    if pg_conn is not None:
        try:
            with pg_conn.transaction():
                pg_conn.execute("SET TRANSACTION READ ONLY")
                pg_conn.execute("SET LOCAL statement_timeout = 5000")
                cur = pg_conn.execute(sql.rstrip(";"))  # type: ignore[arg-type]
                rows = cur.fetchmany(bounded_limit)
            return {"rowCount": len(rows), "limitApplied": bounded_limit, "rows": rows}
        finally:
            pg_conn.close()

    conn = _get_sandbox_conn()
    try:
        cur_local = conn.execute(sql.rstrip(";"))
        rows_local = [dict(r) for r in cur_local.fetchmany(bounded_limit)]
        return {"rowCount": len(rows_local), "limitApplied": bounded_limit, "rows": rows_local}
    finally:
        conn.close()


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
def analyze_table_stats(table_name: str = "mcp_events") -> dict[str, Any]:
    """Collect row counts and table statistics for an approved table."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table_name):
        raise ValueError("Invalid SQL identifier")

    pg_conn = _get_live_pg_conn()
    if pg_conn is not None:
        try:
            with pg_conn.transaction():
                pg_conn.execute("SET TRANSACTION READ ONLY")
                pg_conn.execute("SET LOCAL statement_timeout = 5000")
                stat_row = pg_conn.execute(
                    """
                    SELECT n_live_tup, n_dead_tup, seq_scan, idx_scan
                    FROM pg_stat_user_tables
                    WHERE relname = %s
                    LIMIT 1
                    """,
                    (table_name,),
                ).fetchone()
            return {
                "table": table_name,
                "liveRowsEstimate": int(stat_row["n_live_tup"]) if stat_row else 0,
                "deadRowsEstimate": int(stat_row["n_dead_tup"]) if stat_row else 0,
                "seqScans": int(stat_row["seq_scan"]) if stat_row else 0,
                "idxScans": int(stat_row["idx_scan"]) if stat_row else 0,
            }
        finally:
            pg_conn.close()

    conn = _get_sandbox_conn()
    try:
        row = conn.execute(f"SELECT COUNT(*) AS total_rows, AVG(duration_ms) AS avg_duration_ms FROM {table_name}").fetchone()
        return {"table": table_name, "totalRows": row["total_rows"], "avgDurationMs": round(row["avg_duration_ms"] or 0, 2)}
    finally:
        conn.close()


@mcp.resource("postgres://prod-replica/public/schema.sql", mime_type="application/sql")
def public_schema_ddl() -> str:
    """Read-only DDL snapshot of the analytics schema."""
    return "CREATE TABLE mcp_events (id TEXT PRIMARY KEY, server_namespace TEXT, tool_name TEXT, status TEXT, duration_ms INTEGER, created_at TEXT);"


@mcp.prompt()
def optimize_postgres_query(table_name: str = "mcp_events", sql_statement: str = "SELECT * FROM mcp_events;") -> str:
    """Generate a structured SQL optimization review prompt."""
    return f"Review table '{table_name}' and recommend non-locking index improvements for:\n{sql_statement}"


if __name__ == "__main__":
    run_fastmcp(mcp, default_port=8101)
