from datetime import UTC, datetime
from decimal import Decimal
from contextlib import contextmanager

import pytest

from quantsim.api.dependencies import build_services
from quantsim import main
from quantsim.market_data.models import QuoteEvent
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


class RecordingDatabase(Database):
    def __init__(self, path, backup_dir):
        super().__init__(path, backup_dir)
        self.statements: list[str] = []
        self.fail_next_transaction = False

    @contextmanager
    def transaction(self):
        with super().transaction() as connection:
            connection.set_trace_callback(self.statements.append)
            yield connection
            if self.fail_next_transaction:
                self.fail_next_transaction = False
                raise RuntimeError("forced transaction failure")

    def count_inserts(self, table: str) -> int:
        marker = f"INTO {table.upper()}"
        return sum(
            marker in statement.upper()
            for statement in self.statements
            if statement.lstrip().upper().startswith("INSERT")
        )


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


@pytest.mark.asyncio
async def test_policy_version_survives_restart_for_recovered_order(tmp_path):
    first = persistent_service(tmp_path)
    first.update_policy(Market.US, {"slippage_bps": "100"})
    order = await first.submit_order(limit_buy(), now=NOW)

    restarted = persistent_service(tmp_path)
    assert restarted.policies.version == 2

    await restarted.resume_recovered_orders(
        [order.order_id],
        trace_id="resume-policy-order",
        now=NOW,
    )
    fills = await restarted.process_quote(
        QuoteEvent(
            event_id="policy-restart-quote",
            source_id="sim-us",
            market="US",
            symbol="AAPL",
            source_timestamp=NOW,
            received_timestamp=NOW,
            sequence=1,
            bid_price=Decimal("89"),
            bid_size=Decimal("10"),
            ask_price=Decimal("90"),
            ask_size=Decimal("10"),
        )
    )

    assert fills[0].config_version == 2
    assert fills[0].price == Decimal("90.90")


def test_policy_config_audit_survives_repository_restart(tmp_path):
    first = persistent_service(tmp_path)
    created = first.update_policy(
        Market.US,
        {"slippage_bps": "25", "max_order_notional": "45000"},
    )

    restarted = persistent_service(tmp_path)

    assert len(restarted.policies.audits) == 1
    restored = restarted.policies.audits[0]
    assert restored.version == created.version == 2
    assert restored.market is created.market is Market.US
    assert restored.before == created.before
    assert restored.after == created.after
    assert restored.actor_id == "local-user"
    assert restored.changed_at == created.changed_at


@pytest.mark.asyncio
async def test_mutation_flush_inserts_only_new_append_history(tmp_path):
    database = RecordingDatabase(
        tmp_path / "incremental.db", tmp_path / "backups"
    )
    trading = TradingService(SqliteTradingRepository(database))
    order = await trading.submit_order(limit_buy(), now=NOW)
    database.statements.clear()

    await trading.cancel_order(order.order_id, now=NOW)

    assert database.count_inserts("cash_ledger") == 1
    assert database.count_inserts("audit_events") == 1


@pytest.mark.asyncio
async def test_failed_flush_keeps_append_rows_dirty_for_retry(tmp_path):
    database = RecordingDatabase(
        tmp_path / "incremental-rollback.db", tmp_path / "backups"
    )
    trading = TradingService(SqliteTradingRepository(database))
    order = await trading.submit_order(limit_buy(), now=NOW)
    database.fail_next_transaction = True

    with pytest.raises(RuntimeError, match="forced transaction failure"):
        await trading.cancel_order(order.order_id, now=NOW)

    assert trading.get_order(order.order_id).status.value == "OPEN"
    assert [item.entry_type for item in trading.repository.cash_ledger] == ["FREEZE"]
    database.statements.clear()

    await trading.cancel_order(order.order_id, now=NOW)

    assert database.count_inserts("cash_ledger") == 1
    assert database.count_inserts("audit_events") == 1
    with database.connect() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM cash_ledger WHERE entry_type = 'UNFREEZE'"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_events "
            "WHERE event_type = 'ORDER_CANCELLED'"
        ).fetchone()[0] == 1
