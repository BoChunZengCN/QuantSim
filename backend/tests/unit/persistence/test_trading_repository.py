from datetime import UTC, datetime
from decimal import Decimal

import pytest

from quantsim.api.dependencies import build_services
from quantsim import main
from quantsim.persistence.database import Database
from quantsim.persistence.repository import SqliteTradingRepository
from quantsim.shared.config import Settings
from quantsim.trading.models import (
    Market,
    OrderRecoveryStatus,
    OrderSide,
    OrderType,
    SubmitOrder,
)
from quantsim.trading.service import TradingService

NOW = datetime(2026, 7, 22, 10, tzinfo=UTC)


def persistent_service(tmp_path) -> TradingService:
    database = Database(tmp_path / "quantsim.db", tmp_path / "backups")
    return TradingService(SqliteTradingRepository(database))


def limit_buy() -> SubmitOrder:
    return SubmitOrder(
        client_request_id="persistent-request-1",
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("10"),
        limit_price=Decimal("100"),
    )


def test_restart_restores_default_accounts_without_reseeding(tmp_path):
    first = persistent_service(tmp_path)
    first_account = first.get_account("paper-usd")
    first.repository.accounts["paper-usd"] = first_account.model_copy(
        update={"cash_balance": Decimal("76543.21")}
    )
    first.repository.flush()

    restarted = persistent_service(tmp_path)

    assert {item.account_id for item in restarted.list_accounts()} == {
        "paper-usd",
        "paper-cny",
    }
    assert restarted.get_account("paper-usd").cash_balance == Decimal("76543.21")
    assert len(restarted.list_accounts()) == 2


@pytest.mark.asyncio
async def test_restart_restores_open_order_as_recovery_pending(tmp_path):
    first = persistent_service(tmp_path)
    order = await first.submit_order(limit_buy(), now=NOW)

    restarted = persistent_service(tmp_path)
    restored = restarted.get_order(order.order_id)

    assert restored.client_request_id == order.client_request_id
    assert restored.recovery_status is OrderRecoveryStatus.RECOVERY_PENDING
    assert restarted.get_account("paper-usd").frozen_cash == Decimal("1001")


def test_application_services_can_select_persistent_repository(tmp_path):
    settings = Settings(
        database_path=tmp_path / "application.db",
        backup_dir=tmp_path / "backups",
    )

    first = build_services(settings, persistent=True)
    changed = first.trading.get_account("paper-cny").model_copy(
        update={"cash_balance": Decimal("88888")}
    )
    first.trading.repository.accounts["paper-cny"] = changed
    first.trading.repository.flush()

    restarted = build_services(settings, persistent=True)

    assert restarted.database is not None
    assert restarted.trading.get_account("paper-cny").cash_balance == Decimal("88888")


def test_production_app_factory_uses_configured_database(tmp_path, monkeypatch):
    settings = Settings(
        database_path=tmp_path / "production.db",
        backup_dir=tmp_path / "backups",
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)

    app = main.create_production_app()

    assert app.state.services.database.path == settings.database_path
