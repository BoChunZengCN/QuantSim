from fastapi.testclient import TestClient

from quantsim.main import create_app


def test_global_and_source_configuration_endpoints() -> None:
    with TestClient(create_app()) as client:
        global_update = client.patch(
            "/api/quality/config/global",
            json={"window_seconds": 600},
        )
        assert global_update.status_code == 200
        assert global_update.json()["version"] == 2

        source_update = client.put(
            "/api/quality/config/sources/sim-1",
            json={"no_data_timeout_seconds": 20},
        )
        assert source_update.json()["effective"]["window_seconds"] == 600
        assert source_update.json()["effective"]["no_data_timeout_seconds"] == 20

        cleared = client.delete("/api/quality/config/sources/sim-1")
        assert cleared.json()["effective"]["no_data_timeout_seconds"] == 10


def test_invalid_configuration_returns_validation_error() -> None:
    with TestClient(create_app()) as client:
        response = client.patch(
            "/api/quality/config/global",
            json={"degraded_score": 80, "recovery_score": 70},
        )

    assert response.status_code == 422
