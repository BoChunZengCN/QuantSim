from fastapi.testclient import TestClient

from quantsim.main import create_app


def test_create_subscribe_and_control_source() -> None:
    with TestClient(create_app()) as client:
        created = client.post(
            "/api/sources",
            json={"id": "sim-1", "name": "US Simulator", "market": "US", "seed": 7},
        )
        assert created.status_code == 201
        assert created.json()["state"] == "created"

        subscribed = client.post("/api/sources/sim-1/subscriptions", json={"symbol": "aapl"})
        assert subscribed.status_code == 200
        assert subscribed.json()["symbols"] == ["AAPL"]

        started = client.post("/api/sources/sim-1/actions/start")
        assert started.status_code == 200
        assert started.json()["state"] == "running"

        paused = client.post("/api/sources/sim-1/actions/pause")
        assert paused.json()["state"] == "paused"

        resumed = client.post("/api/sources/sim-1/actions/resume")
        assert resumed.json()["state"] == "running"

        stopped = client.post("/api/sources/sim-1/actions/stop")
        assert stopped.json()["state"] == "stopped"


def test_invalid_transition_has_stable_error_shape() -> None:
    with TestClient(create_app()) as client:
        client.post("/api/sources", json={"id": "sim-1", "name": "Simulator"})
        client.post("/api/sources/sim-1/actions/stop")

        response = client.post("/api/sources/sim-1/actions/start")

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "invalid_source_transition"
        assert response.json()["error"]["request_id"]
