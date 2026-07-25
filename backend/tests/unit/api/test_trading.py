from fastapi.testclient import TestClient

from quantsim.main import create_app


def test_default_accounts_and_order_lifecycle() -> None:
    with TestClient(create_app()) as client:
        accounts = client.get("/api/trading/accounts")

        assert accounts.status_code == 200
        assert {item["currency"] for item in accounts.json()} == {"USD", "CNY"}

        created = client.post(
            "/api/trading/orders",
            json={
                "client_request_id": "request-1",
                "account_id": "paper-usd",
                "market": "US",
                "symbol": "AAPL",
                "side": "BUY",
                "order_type": "LIMIT",
                "quantity": "10",
                "limit_price": "100",
            },
        )

        assert created.status_code == 201
        assert created.json()["status"] == "OPEN"

        cancelled = client.post(
            f"/api/trading/orders/{created.json()['order_id']}/cancel"
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "CANCELLED"


def test_trading_error_has_stable_code_and_does_not_mutate_account() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/trading/orders",
            json={
                "client_request_id": "request-cn",
                "account_id": "paper-usd",
                "market": "CN",
                "symbol": "600000",
                "side": "BUY",
                "order_type": "LIMIT",
                "quantity": "100",
                "limit_price": "10",
            },
        )

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "ACCOUNT_MARKET_MISMATCH"
        account = client.get("/api/trading/accounts/paper-usd").json()
        assert account["frozen_cash"] == "0"


def test_trading_collections_support_account_filter() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/trading/orders?account_id=paper-usd").json() == []
        assert client.get("/api/trading/fills?account_id=paper-usd").json() == []
        assert client.get("/api/trading/positions?account_id=paper-usd").json() == []


def test_duplicate_account_id_returns_conflict_without_overwriting_account() -> None:
    with TestClient(create_app()) as client:
        original = client.get("/api/trading/accounts/paper-usd").json()

        response = client.post(
            "/api/trading/accounts",
            json={
                "account_id": "paper-usd",
                "name": "replacement",
                "market": "US",
                "currency": "USD",
                "initial_cash": "1",
            },
        )

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "ACCOUNT_ALREADY_EXISTS"
        assert client.get("/api/trading/accounts/paper-usd").json() == original
