from __future__ import annotations

import sqlite3

import pytest

from quantsim.persistence.database import Database
from quantsim.persistence.migrations import LATEST_SCHEMA_VERSION


class CountingBusyDatabase(Database):
    busy_retries = 2
    busy_retry_delay = 0

    def __init__(self, path, backup_dir):
        super().__init__(path, backup_dir)
        self.begin_attempts = 0

    def connect(self):
        connection = super().connect()
        connection.execute("PRAGMA busy_timeout = 0")
        return connection

    def _begin_immediate(self, connection):
        self.begin_attempts += 1
        return super()._begin_immediate(connection)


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


def test_busy_transaction_retries_are_bounded_and_translated(tmp_path):
    database = CountingBusyDatabase(
        tmp_path / "busy.db", tmp_path / "backups"
    )
    database.migrate()
    locker = database.connect()
    locker.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(Exception) as caught:
            with database.transaction():
                pass
    finally:
        locker.rollback()
        locker.close()

    assert getattr(caught.value, "code", None) == "PERSISTENCE_BUSY"
    assert database.begin_attempts == 3
