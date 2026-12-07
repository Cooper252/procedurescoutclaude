"""How full the live database is, and a guard so loads stop before it fills.

2026-12-01: the live database reached its 20 GB disk during the monthly
refresh (Alabama); Render suspended it and the site went down. The loads
reported the database's size but nothing acted on it. Now every load step
checks first and stops starting new work when the disk is nearly full, and
the size report shows where the space goes, including space no table owns
(files left behind when the database crashed on a full disk).

The limit is the disk Render gives the database (DB_DISK_LIMIT_GB, 30 since
2026-12-07); loads stop at DB_STOP_AT_PERCENT of it (85 by default).
"""

from __future__ import annotations

import os
import time
from typing import Any

from sqlalchemy import Connection, Engine, text

DEFAULT_LIMIT_GB = 30
DEFAULT_STOP_AT_PERCENT = 85
_GB = 10**9
_MB = 10**6


def limit_bytes() -> int:
    raw = os.environ.get("DB_DISK_LIMIT_GB", "").strip()
    return int(raw) * _GB if raw.isdigit() else DEFAULT_LIMIT_GB * _GB


def stop_at_bytes() -> int:
    raw = os.environ.get("DB_STOP_AT_PERCENT", "").strip()
    percent = int(raw) if raw.isdigit() else DEFAULT_STOP_AT_PERCENT
    return limit_bytes() * percent // 100


def database_bytes(conn: Connection) -> int:
    return int(conn.execute(text("SELECT pg_database_size(current_database())")).scalar_one())


def _gb(n: int) -> str:
    """Bytes as GB with one decimal, without floats (12.3)."""
    tenths = n * 10 // _GB
    return f"{tenths // 10}.{tenths % 10}"


def too_full(conn: Connection, stop_at: int | None = None) -> str | None:
    """A plain sentence when the database is past the stop line, else None."""
    used = database_bytes(conn)
    line = stop_at_bytes() if stop_at is None else stop_at
    if used < line:
        return None
    return (
        f"live database nearly full: {_gb(used)} GB used of {_gb(limit_bytes())} GB "
        f"(loads stop at {_gb(line)} GB); no new work started"
    )


def space_report(conn: Connection, top: int = 12) -> dict[str, Any]:
    """Where the database's disk goes, in MB."""
    used = database_bytes(conn)
    # every file a table, index or toast table owns (all forks)
    owned = int(
        conn.execute(
            text(
                """
                SELECT coalesce(sum(pg_relation_size(c.oid, 'main') + pg_relation_size(c.oid, 'fsm')
                                    + pg_relation_size(c.oid, 'vm')
                                    + pg_relation_size(c.oid, 'init')), 0)
                FROM pg_class c WHERE c.relkind IN ('r', 'i', 't', 'm', 'S', 'p', 'I')
                """
            )
        ).scalar_one()
    )
    schemas = {
        str(r[0]): int(r[1]) // _MB
        for r in conn.execute(
            text(
                """
                SELECT n.nspname, sum(pg_total_relation_size(c.oid))
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE c.relkind IN ('r', 'm')
                GROUP BY 1 ORDER BY 2 DESC
                """
            )
        ).all()
        if int(r[1]) >= _MB
    }
    tables = []
    for r in conn.execute(
        text(
            """
            SELECT n.nspname || '.' || c.relname, pg_total_relation_size(c.oid),
                   pg_indexes_size(c.oid), s.n_live_tup, s.n_dead_tup
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            LEFT JOIN pg_stat_all_tables s ON s.relid = c.oid
            WHERE c.relkind IN ('r', 'm')
            ORDER BY 2 DESC LIMIT :n
            """
        ),
        {"n": top},
    ).all():
        tables.append(
            {
                "table": str(r[0]),
                "mb": int(r[1]) // _MB,
                "index_mb": int(r[2]) // _MB,
                "live_rows": None if r[3] is None else int(r[3]),
                "dead_rows": None if r[4] is None else int(r[4]),
            }
        )
    return {
        "dataset": "database_space",
        "database_mb": used // _MB,
        "limit_mb": limit_bytes() // _MB,
        "stop_at_mb": stop_at_bytes() // _MB,
        "percent_used": 100 * used // limit_bytes(),
        # space no table owns: files left behind by crashes on a full disk
        "not_owned_by_any_table_mb": max(used - owned, 0) // _MB,
        "schemas_mb": schemas,
        "largest_tables": tables,
    }


def vacuum(engine: Engine, tables: tuple[str, ...], minutes: int = 4) -> dict[str, str]:
    """Plain VACUUM (never VACUUM FULL): frees old row copies for reuse without
    locking out readers. Each table gets at most `minutes`; one that runs out
    is left to the database's own autovacuum."""
    out: dict[str, str] = {}
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"SET statement_timeout = '{int(minutes)}min'"))
        for table in tables:
            started = time.monotonic()
            try:
                conn.execute(text(f"VACUUM (ANALYZE) {table}"))
                out[table] = f"done in {round(time.monotonic() - started)} s"
            except Exception as exc:  # timed out or busy: autovacuum will do it
                out[table] = f"left to autovacuum ({type(exc).__name__})"
    return out
