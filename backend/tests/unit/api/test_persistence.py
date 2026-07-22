from pathlib import Path

from fastapi.testclient import TestClient

from quantsim.api.dependencies import build_services
from quantsim.main import create_app
from quantsim.shared.config import Settings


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
    assert status_before.json()["schema_version"] == 1
    assert status_before.json()["writable"] is True
    assert backup.status_code == 201
    assert Path(backup.json()["path"]).exists()
    assert status_after.json()["last_backup_at"] is not None
    assert services.trading.repository.get_trace("trace-backup-1")[0].event_type == (
        "DATABASE_BACKUP_CREATED"
    )
