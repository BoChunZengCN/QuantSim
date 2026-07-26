from pathlib import Path
import sqlite3
from decimal import Decimal

from fastapi.testclient import TestClient

from quantsim.api.dependencies import build_services
from quantsim.main import create_app
from quantsim.persistence.database import Database
from quantsim.persistence.migrations import LATEST_SCHEMA_VERSION
from quantsim.shared.config import Settings
from quantsim.trading.models import Account, Currency, Market


def test_persistence_status_and_online_backup(tmp_path):
    settings = Settings(
        database_path=tmp_path / "status.db",
        backup_dir=tmp_path / "backups",
    )
    services = build_services(settings, persistent=True)
    client = TestClient(create_app(settings, services=services))

    status_before = client.get("/api/system/persistence")
    backup = client.post(
        "/api/system/backup", headers={"x-request-id": "trace-backup-1"}
    )
    status_after = client.get("/api/system/persistence")

    assert status_before.status_code == 200
    assert status_before.json()["schema_version"] == LATEST_SCHEMA_VERSION
    assert status_before.json()["writable"] is True
    assert backup.status_code == 201
    assert Path(backup.json()["path"]).exists()
    assert status_after.json()["last_backup_at"] is not None
    assert services.trading.repository.get_trace("trace-backup-1")[0].event_type == (
        "DATABASE_BACKUP_CREATED"
    )


def test_read_only_database_disables_mutations_but_keeps_safe_reads(
    tmp_path, monkeypatch
):
    settings = Settings(
        database_path=tmp_path / "read-only.db",
        backup_dir=tmp_path / "backups",
    )
    services = build_services(settings, persistent=True)
    assert services.database is not None
    normal_connect = services.database.connect

    def read_only_connect():
        connection = normal_connect()
        connection.execute("PRAGMA query_only = ON")
        return connection

    monkeypatch.setattr(services.database, "connect", read_only_connect)
    client = TestClient(
        create_app(settings, services=services),
        raise_server_exceptions=False,
    )

    response = client.post(
        "/api/trading/accounts",
        json={
            "account_id": "blocked-account",
            "name": "blocked",
            "market": "US",
            "currency": "USD",
            "initial_cash": "100",
        },
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PERSISTENCE_READ_ONLY"
    accounts = client.get("/api/trading/accounts")
    assert accounts.status_code == 200
    assert {item["account_id"] for item in accounts.json()} == {
        "paper-usd",
        "paper-cny",
    }
    status = client.get("/api/system/persistence")
    assert status.status_code == 200
    assert status.json()["writable"] is False


def test_existing_database_migration_failure_enters_safe_read_mode(
    tmp_path, monkeypatch
):
    settings = Settings(
        database_path=tmp_path / "migration-failure.db",
        backup_dir=tmp_path / "backups",
    )
    first = build_services(settings, persistent=True)
    account = first.trading.get_account("paper-usd")
    first.trading.repository.accounts["paper-usd"] = account.model_copy(
        update={"cash_balance": Decimal("87654.32")}
    )
    first.trading.repository.flush()

    def fail_migration(self):
        raise sqlite3.DatabaseError("forced migration failure")

    monkeypatch.setattr(Database, "migrate", fail_migration)
    degraded = build_services(settings, persistent=True)
    client = TestClient(
        create_app(settings, services=degraded),
        raise_server_exceptions=False,
    )

    restored = client.get("/api/trading/accounts/paper-usd")
    mutation = client.post(
        "/api/trading/accounts",
        json={
            "account_id": "must-not-bootstrap",
            "name": "blocked",
            "market": "US",
            "currency": "USD",
            "initial_cash": "100",
        },
    )
    status = client.get("/api/system/persistence")

    assert restored.status_code == 200
    assert restored.json()["cash_balance"] == "87654.32"
    assert len(client.get("/api/trading/accounts").json()) == 2
    assert mutation.status_code == 503
    assert mutation.json()["error"]["code"] == "PERSISTENCE_MIGRATION_FAILED"
    assert status.json()["writable"] is False
    assert status.json()["error_code"] == "PERSISTENCE_MIGRATION_FAILED"


def test_incomplete_existing_schema_enters_minimal_degraded_safe_read_mode(
    tmp_path, monkeypatch
):
    settings = Settings(
        database_path=tmp_path / "incomplete-migration-failure.db",
        backup_dir=tmp_path / "backups",
    )
    legacy_account = Account(
        account_id="legacy-usd",
        name="Legacy USD",
        market=Market.US,
        currency=Currency.USD,
        cash_balance=Decimal("54321.09"),
        initial_cash=Decimal("54321.09"),
    )
    with sqlite3.connect(settings.database_path) as connection:
        connection.execute(
            "CREATE TABLE accounts ("
            "account_id TEXT PRIMARY KEY, payload TEXT NOT NULL"
            ")"
        )
        connection.execute(
            "INSERT INTO accounts(account_id, payload) VALUES (?, ?)",
            (legacy_account.account_id, legacy_account.model_dump_json()),
        )
        connection.execute(
            "CREATE TABLE positions (account_id TEXT PRIMARY KEY)"
        )
        connection.execute("PRAGMA user_version = 1")
        connection.commit()
    original_size = settings.database_path.stat().st_size

    def fail_migration(self):
        raise sqlite3.DatabaseError("forced migration failure")

    monkeypatch.setattr(Database, "migrate", fail_migration)

    degraded = build_services(settings, persistent=True)
    client = TestClient(
        create_app(settings, services=degraded),
        raise_server_exceptions=False,
    )

    restored = client.get("/api/trading/accounts/legacy-usd")
    accounts = client.get("/api/trading/accounts")
    mutation = client.post(
        "/api/trading/accounts",
        json={
            "account_id": "must-not-bootstrap",
            "name": "blocked",
            "market": "US",
            "currency": "USD",
            "initial_cash": "100",
        },
    )
    status = client.get("/api/system/persistence")

    assert restored.status_code == 200
    assert restored.json()["cash_balance"] == "54321.09"
    assert [item["account_id"] for item in accounts.json()] == ["legacy-usd"]
    assert mutation.status_code == 503
    assert mutation.json()["error"]["code"] == "PERSISTENCE_MIGRATION_FAILED"
    assert status.status_code == 200
    assert status.json()["schema_version"] == 1
    assert status.json()["writable"] is False
    assert status.json()["error_code"] == "PERSISTENCE_MIGRATION_FAILED"
    assert settings.database_path.stat().st_size == original_size
    with sqlite3.connect(settings.database_path) as connection:
        stored_ids = connection.execute(
            "SELECT account_id FROM accounts"
        ).fetchall()
    assert stored_ids == [("legacy-usd",)]


def test_backup_copy_failure_is_audited_and_returns_stable_error(
    tmp_path, monkeypatch
):
    settings = Settings(
        database_path=tmp_path / "backup-failure.db",
        backup_dir=tmp_path / "backups",
    )
    services = build_services(settings, persistent=True)
    assert services.database is not None

    def fail_backup():
        raise OSError("forced backup copy failure")

    monkeypatch.setattr(services.database, "backup", fail_backup)
    client = TestClient(
        create_app(settings, services=services),
        raise_server_exceptions=False,
    )

    response = client.post(
        "/api/system/backup",
        headers={"x-request-id": "trace-backup-failed"},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PERSISTENCE_BACKUP_FAILED"
    events = services.trading.repository.get_trace("trace-backup-failed")
    assert events[-1].event_type == "DATABASE_BACKUP_FAILED"
    assert events[-1].result.value == "FAILED"


def test_backup_copy_success_returns_path_when_audit_write_fails(
    tmp_path, monkeypatch
):
    settings = Settings(
        database_path=tmp_path / "backup-audit-failure.db",
        backup_dir=tmp_path / "backups",
    )
    services = build_services(settings, persistent=True)

    def fail_flush():
        raise RuntimeError("forced backup audit failure")

    monkeypatch.setattr(services.trading.repository, "flush", fail_flush)
    client = TestClient(
        create_app(settings, services=services),
        raise_server_exceptions=False,
    )

    response = client.post("/api/system/backup")

    assert response.status_code == 201
    assert Path(response.json()["path"]).exists()
    assert response.json()["audit_persisted"] is False
    assert response.json()["warning_code"] == "BACKUP_AUDIT_FAILED"
