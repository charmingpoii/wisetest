"""Regression coverage for the SQLite application-test schema bootstrap."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[3]


def _run_alembic(database_url: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url
    environment["AUTO_CREATE_DB"] = "false"
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", *arguments],
        cwd=BACKEND_DIR,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )


def test_sqlite_application_schema_bootstraps_from_empty_database(tmp_path: Path):
    database_path = tmp_path / "migration.sqlite"
    database_url = f"sqlite:///{database_path.as_posix()}"

    result = _run_alembic(database_url, "upgrade", "head")

    assert result.returncode == 0, result.stdout + result.stderr

    with sqlite3.connect(database_path) as connection:
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        foreign_keys = connection.execute("PRAGMA foreign_key_list(llm_usages)").fetchall()
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}

    # The bootstrap must finish at the current migration head, including
    # model connections, protocol headers, and outline confirmation fields.
    assert version == ("20261123_0023",)
    assert {"auto_test_executions", "automation_memories"}.issubset(tables)
    assert any(row[2] == "test_case_outlines" and row[6] == "SET NULL" for row in foreign_keys)

    downgrade = _run_alembic(database_url, "downgrade", "20260910_0015")
    assert downgrade.returncode == 0, downgrade.stdout + downgrade.stderr
    upgrade_again = _run_alembic(database_url, "upgrade", "head")
    assert upgrade_again.returncode == 0, upgrade_again.stdout + upgrade_again.stderr
