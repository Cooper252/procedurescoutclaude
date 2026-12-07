"""The live database's disk: size report and the stop-before-full guard (2026-12-07)."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine

from procedurescout_ingest import db_space
from procedurescout_ingest.price_files import check_price_files
from tests.test_price_files import _copying, _two_hospitals


def test_space_report_shows_where_the_disk_goes(conn: Connection) -> None:
    report = db_space.space_report(conn)
    assert report["dataset"] == "database_space"
    assert report["database_mb"] > 0
    assert report["limit_mb"] == 30_000
    assert report["stop_at_mb"] == 25_500
    assert report["not_owned_by_any_table_mb"] >= 0
    assert isinstance(report["schemas_mb"], dict)
    biggest = report["largest_tables"][0]
    assert set(biggest) == {"table", "mb", "index_mb", "live_rows", "dead_rows"}


def test_limits_come_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_DISK_LIMIT_GB", "40")
    monkeypatch.setenv("DB_STOP_AT_PERCENT", "80")
    assert db_space.limit_bytes() == 40 * 10**9
    assert db_space.stop_at_bytes() == 32 * 10**9
    monkeypatch.setenv("DB_DISK_LIMIT_GB", "not a number")
    assert db_space.limit_bytes() == 30 * 10**9


def test_too_full_only_past_the_line(conn: Connection) -> None:
    assert db_space.too_full(conn, stop_at=10**15) is None
    message = db_space.too_full(conn, stop_at=0)
    assert message is not None and message.startswith("live database nearly full:")
    assert "of 30.0 GB" in message


def test_a_full_database_stops_new_price_files(conn: Connection, tmp_path: Path) -> None:
    """2026-12-01: the monthly refresh filled the disk and the site went down.
    A nearly full database starts no new file; the state is left unfinished."""
    files = _two_hospitals(conn)
    calls: list[str] = []
    stats = check_price_files(
        conn,
        "NV",
        _copying(files, calls),
        tmp_path / "w",
        today=date(2026, 12, 7),
        space_check=lambda: db_space.too_full(conn, stop_at=0),
    )
    assert calls == []
    assert stats.summary["stopped_database_full"] == 1
    assert stats.summary["stopped_early"].startswith("live database nearly full")


def test_room_left_reads_every_file(conn: Connection, tmp_path: Path) -> None:
    files = _two_hospitals(conn)
    calls: list[str] = []
    stats = check_price_files(
        conn,
        "NV",
        _copying(files, calls),
        tmp_path / "w",
        today=date(2026, 12, 7),
        space_check=lambda: db_space.too_full(conn),
    )
    # other tests' hospitals may also be in the shared test database (CI)
    assert set(files) <= set(calls)
    assert "stopped_database_full" not in stats.summary


def test_vacuum_frees_old_rows_without_full_locks(engine: Engine) -> None:
    out = db_space.vacuum(engine, ("ref.code_index_next", "ref.code_index"))
    assert set(out) == {"ref.code_index_next", "ref.code_index"}
    assert all(v.startswith("done in") for v in out.values())
