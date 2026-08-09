from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from quantsim.persistence.migrations import LATEST_SCHEMA_VERSION, MIGRATIONS
from quantsim.persistence.errors import (
    PersistenceBusy,
    PersistenceError,
    PersistenceMigrationFailed,
    PersistenceReadOnly,
)
from quantsim.persistence.models import PersistenceStatus


class Database:
    busy_retries = 2
    busy_retry_delay = 0.01

    def __init__(self, path: Path, backup_dir: Path) -> None:
        self.path = Path(path)
        self.backup_dir = Path(backup_dir)
        self._write_error: PersistenceError | None = None

    def connect(self) -> sqlite3.Connection:
        if self._write_error is not None and self.path.exists():
            connection = sqlite3.connect(
                f"{self.path.resolve().as_uri()}?mode=ro",
                uri=True,
                timeout=0,
            )
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        if self._write_error is None:
            connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 0")
        return connection

    def migrate(self) -> int:
        try:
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
        except sqlite3.Error as error:
            translated = PersistenceMigrationFailed(str(error))
            self.mark_degraded(translated)
            raise translated from error

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        if self._write_error is not None:
            raise self._write_error
        connection = self.connect()
        try:
            self._begin_with_retry(connection)
            yield connection
            connection.commit()
        except PersistenceError as error:
            connection.rollback()
            if isinstance(error, PersistenceReadOnly):
                self.mark_degraded(error)
            raise
        except sqlite3.Error as error:
            connection.rollback()
            translated = self._translate_write_error(error)
            if translated is None:
                raise
            if isinstance(translated, PersistenceReadOnly):
                self.mark_degraded(translated)
            raise translated from error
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
        error_code = self._write_error.code if self._write_error else None
        try:
            with self.connect() as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                writable = (
                    self._write_error is None
                    and connection.execute("PRAGMA query_only").fetchone()[0] == 0
                )
                if writable:
                    try:
                        self._begin_with_retry(connection)
                        connection.rollback()
                    except PersistenceError as error:
                        writable = False
                        error_code = error.code
                        if isinstance(error, PersistenceReadOnly):
                            self.mark_degraded(error)
        except (sqlite3.Error, PersistenceError):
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
            error_code=error_code,
        )

    @property
    def write_available(self) -> bool:
        return self._write_error is None

    @property
    def write_error(self) -> PersistenceError | None:
        return self._write_error

    def mark_degraded(self, error: PersistenceError) -> None:
        self._write_error = error

    def _begin_with_retry(self, connection: sqlite3.Connection) -> None:
        for attempt in range(self.busy_retries + 1):
            try:
                self._begin_immediate(connection)
                return
            except sqlite3.OperationalError as error:
                if not self._is_busy(error):
                    translated = self._translate_write_error(error)
                    if translated is not None:
                        raise translated from error
                    raise
                if attempt == self.busy_retries:
                    raise PersistenceBusy(str(error)) from error
                time.sleep(self.busy_retry_delay)

    def _begin_immediate(self, connection: sqlite3.Connection) -> None:
        connection.execute("BEGIN IMMEDIATE")

    @staticmethod
    def _is_busy(error: sqlite3.Error) -> bool:
        message = str(error).lower()
        return "locked" in message or "busy" in message

    @classmethod
    def _translate_write_error(
        cls, error: sqlite3.Error
    ) -> PersistenceError | None:
        if cls._is_busy(error):
            return PersistenceBusy(str(error))
        message = str(error).lower()
        if (
            "readonly" in message
            or "read-only" in message
            or "attempt to write" in message
        ):
            return PersistenceReadOnly(str(error))
        return None


__all__ = ["Database", "LATEST_SCHEMA_VERSION"]
