from fastapi.testclient import TestClient

from quantsim.main import create_app


def test_primary_assignment_and_auto_switch_control() -> None:
    with TestClient(create_app()) as client:
        assigned = client.put(
            "/api/routing/US/AAPL/primary",
            json={"source_id": "sim-1"},
        )
        assert assigned.status_code == 200
        assert assigned.json()["primary_source_id"] == "sim-1"

        paused = client.put("/api/routing/US/AAPL/auto-switch", json={"enabled": False})
        assert paused.json()["auto_switch_enabled"] is False

        snapshot = client.get("/api/routing/US/AAPL")
        assert snapshot.json()["state"] == "active"
