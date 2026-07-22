from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from quantsim.persistence.migrations import LATEST_SCHEMA_VERSION, MIGRATIONS
from quantsim.persistence.models import PersistenceStatus


class Database:
    def __init__(self, path: Path, backup_dir: Path) -> None:
        self.path = Path(path)
        self.backup_dir = Path(backup_dir)

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def migrate(self) -> int:
        with self.connect() as connection:
            current = connection.execute("PRAGMA user_version").fetchone()[0]
            for migration in MIGRATIONS:
                if migration.version <= current:
                    continue
                connection.executescript(migration.sql)
                connection.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, applied_at) "
                    "VALUES (?, ?)",
                    (migration.version, datetime.now(UTC).isoformat()),
                )
                connection.execute(f"PRAGMA user_version = {migration.version}")
                current = migration.version
            connection.commit()
        return current

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def backup(self) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        target = self.backup_dir / f"quantsim-{timestamp}.db"
        with self.connect() as source, sqlite3.connect(target) as destination:
            source.backup(destination)
        return target

    def status(self) -> PersistenceStatus:
        version = 0
        writable = False
        try:
            with self.connect() as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                writable = connection.execute("PRAGMA query_only").fetchone()[0] == 0
        except sqlite3.Error:
            writable = False
        backups = sorted(self.backup_dir.glob("quantsim-*.db"), reverse=True)
        last_backup = (
            datetime.fromtimestamp(backups[0].stat().st_mtime, UTC) if backups else None
        )
        return PersistenceStatus(
            database_path=self.path,
            schema_version=version,
            writable=writable and os.access(self.path.parent, os.W_OK),
            file_size=self.path.stat().st_size if self.path.exists() else 0,
            last_backup_at=last_backup,
        )


__all__ = ["Database", "LATEST_SCHEMA_VERSION"]
