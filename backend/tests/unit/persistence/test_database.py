from __future__ import annotations

import sqlite3

from quantsim.persistence.database import Database
from quantsim.persistence.migrations import LATEST_SCHEMA_VERSION


def test_migrate_is_idempotent(tmp_path):
    database = Database(tmp_path / "quantsim.db", tmp_path / "backups")

    assert database.migrate() == LATEST_SCHEMA_VERSION
    assert database.migrate() == LATEST_SCHEMA_VERSION

    with database.connect() as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        version = connection.execute("PRAGMA user_version").fetchone()[0]

    assert version == LATEST_SCHEMA_VERSION
    assert {
        "accounts",
        "orders",
        "fills",
        "audit_events",
        "daily_account_snapshots",
    } <= tables


def test_transaction_rolls_back_all_writes(tmp_path):
    database = Database(tmp_path / "quantsim.db", tmp_path / "backups")
    database.migrate()

    try:
        with database.transaction() as connection:
            connection.execute(
                "INSERT INTO accounts "
                "(account_id, payload, created_at, updated_at) VALUES (?, ?, ?, ?)",
                ("paper-usd", "{}", "2026-07-22T00:00:00Z", "2026-07-22T00:00:00Z"),
            )
            raise RuntimeError("force rollback")
    except RuntimeError:
        pass

    with database.connect() as connection:
        count = connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
    assert count == 0


def test_backup_creates_readable_copy(tmp_path):
    database = Database(tmp_path / "quantsim.db", tmp_path / "backups")
    database.migrate()

    backup = database.backup()

    assert backup.parent == tmp_path / "backups"
    assert backup.name.startswith("quantsim-")
    with sqlite3.connect(backup) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == (
            LATEST_SCHEMA_VERSION
        )
