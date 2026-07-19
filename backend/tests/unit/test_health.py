from fastapi.testclient import TestClient

from quantsim.main import create_app


def test_health_reports_application_ready() -> None:
    response = TestClient(create_app()).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "quantsim-api"}
