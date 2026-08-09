from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from quantsim.market_data.models import QuoteEvent
from quantsim.persistence.models import CashLedgerEntry
from quantsim.trading.errors import (
    AccountMarketMismatch,
    DuplicateRequest,
    InsufficientCash,
)
from quantsim.trading.models import (
    Market,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    SubmitOrder,
)
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService

NOW = datetime(2026, 7, 20, 10, tzinfo=UTC)


def service() -> TradingService:
    return TradingService(InMemoryTradingRepository())


def limit_buy(
    *,
    account_id: str = "paper-usd",
    market: Market = Market.US,
    quantity: str = "10",
    price: str = "100",
    request_id: str = "request-1",
) -> SubmitOrder:
    return SubmitOrder(
        client_request_id=request_id,
        account_id=account_id,
        market=market,
        symbol="AAPL" if market is Market.US else "600000",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal(quantity),
        limit_price=Decimal(price),
    )


def quote(*, ask_size: str, sequence: int = 1) -> QuoteEvent:
    timestamp = NOW + timedelta(seconds=sequence)
    return QuoteEvent(
        event_id=f"quote-{sequence}",
        source_id="primary",
        market="US",
        symbol="AAPL",
        source_timestamp=timestamp,
        received_timestamp=timestamp,
        sequence=sequence,
        bid_price=Decimal("89"),
        bid_size=Decimal("10"),
        ask_price=Decimal("90"),
        ask_size=Decimal(ask_size),
    )


def assert_buy_ledger_reconciles_available_cash(
    entries: list[CashLedgerEntry],
    *,
    initial_cash: Decimal,
    trading: TradingService,
) -> None:
    available_cash = initial_cash
    for entry in entries:
        if entry.entry_type in {"FREEZE", "UNFREEZE"}:
            available_cash += entry.amount
        assert entry.balance_after == available_cash

    account = trading.get_account("paper-usd")
    settlements = sum(
        (
            entry.amount
            for entry in entries
            if entry.entry_type == "BUY_SETTLEMENT"
        ),
        Decimal("0"),
    )
    assert account.cash_balance == initial_cash + settlements
    assert account.available_cash == available_cash
    assert account.frozen_cash == account.cash_balance - available_cash


@pytest.mark.asyncio
async def test_limit_buy_freezes_cash_and_cancel_releases_it() -> None:
    trading = service()

    order = await trading.submit_order(limit_buy(), now=NOW)

    assert order.status is OrderStatus.OPEN
    assert trading.get_account("paper-usd").frozen_cash == Decimal("1001")

    cancelled = await trading.cancel_order(order.order_id, now=NOW)

    assert cancelled.status is OrderStatus.CANCELLED
    assert trading.get_account("paper-usd").frozen_cash == Decimal("0")
    entries = [
        item
        for item in trading.repository.cash_ledger
        if item.order_id == order.order_id
    ]
    assert [
        (item.entry_type, item.amount, item.balance_after) for item in entries
    ] == [
        ("FREEZE", Decimal("-1001"), Decimal("98999")),
        ("UNFREEZE", Decimal("1001"), Decimal("100000")),
    ]


@pytest.mark.asyncio
async def test_buy_price_improvement_unfreezes_partial_and_final_fill_surplus(
) -> None:
    trading = service()
    initial_cash = trading.get_account("paper-usd").cash_balance
    order = await trading.submit_order(limit_buy(), now=NOW)

    partial_fills = await trading.process_quote(quote(ask_size="4"))

    assert len(partial_fills) == 1
    assert trading.get_order(order.order_id).status is OrderStatus.PARTIALLY_FILLED
    entries = [
        item
        for item in trading.repository.cash_ledger
        if item.order_id == order.order_id
    ]
    assert [item.entry_type for item in entries] == [
        "FREEZE",
        "BUY_SETTLEMENT",
        "UNFREEZE",
    ]
    assert entries[-1].amount > 0
    assert_buy_ledger_reconciles_available_cash(
        entries,
        initial_cash=initial_cash,
        trading=trading,
    )

    final_fills = await trading.process_quote(quote(ask_size="6", sequence=2))

    assert len(final_fills) == 1
    assert trading.get_order(order.order_id).status is OrderStatus.FILLED
    entries = [
        item
        for item in trading.repository.cash_ledger
        if item.order_id == order.order_id
    ]
    assert [item.entry_type for item in entries] == [
        "FREEZE",
        "BUY_SETTLEMENT",
        "UNFREEZE",
        "BUY_SETTLEMENT",
        "UNFREEZE",
    ]
    assert entries[-1].amount > 0
    assert_buy_ledger_reconciles_available_cash(
        entries,
        initial_cash=initial_cash,
        trading=trading,
    )


@pytest.mark.asyncio
async def test_cn_order_rejects_usd_account_without_mutation() -> None:
    trading = service()

    with pytest.raises(AccountMarketMismatch):
        await trading.submit_order(limit_buy(market=Market.CN), now=NOW)

    assert trading.list_orders() == []
    assert trading.get_account("paper-usd").frozen_cash == Decimal("0")


@pytest.mark.asyncio
async def test_insufficient_cash_rejects_order() -> None:
    trading = service()
    account = trading.get_account("paper-usd")
    trading.repository.accounts["paper-usd"] = account.model_copy(
        update={"cash_balance": Decimal("100")}
    )
    trading.policies.update_market(
        Market.US,
        {
            "order_notional_enabled": False,
            "symbol_position_enabled": False,
            "total_exposure_enabled": False,
            "cash_buffer_enabled": False,
        },
    )

    with pytest.raises(InsufficientCash):
        await trading.submit_order(limit_buy(quantity="2", price="100"), now=NOW)


@pytest.mark.asyncio
async def test_client_request_id_is_idempotent() -> None:
    trading = service()
    created = await trading.submit_order(limit_buy(), now=NOW)
    before = (
        len(trading.list_orders()),
        len(trading.repository.audit_events),
        len(trading.repository.cash_ledger),
        trading.get_account("paper-usd"),
    )

    retried = await trading.submit_order(limit_buy(), now=NOW)

    assert retried == created
    assert (
        len(trading.list_orders()),
        len(trading.repository.audit_events),
        len(trading.repository.cash_ledger),
        trading.get_account("paper-usd"),
    ) == before


@pytest.mark.asyncio
async def test_client_request_id_rejects_conflicting_payload() -> None:
    trading = service()
    created = await trading.submit_order(limit_buy(), now=NOW)
    before = (
        len(trading.repository.audit_events),
        len(trading.repository.cash_ledger),
        trading.get_account("paper-usd"),
    )

    with pytest.raises(DuplicateRequest):
        await trading.submit_order(limit_buy(quantity="9"), now=NOW)

    assert trading.list_orders() == [created]
    assert (
        len(trading.repository.audit_events),
        len(trading.repository.cash_ledger),
        trading.get_account("paper-usd"),
    ) == before


@pytest.mark.asyncio
async def test_client_request_id_rejects_conflicting_previous_close() -> None:
    trading = service()
    original = limit_buy().model_copy(
        update={"previous_close": Decimal("95")},
    )
    created = await trading.submit_order(original, now=NOW)
    before = (
        len(trading.repository.audit_events),
        len(trading.repository.cash_ledger),
        trading.get_account("paper-usd"),
    )

    with pytest.raises(DuplicateRequest):
        await trading.submit_order(
            original.model_copy(update={"previous_close": Decimal("96")}),
            now=NOW,
        )

    assert trading.list_orders() == [created]
    assert (
        len(trading.repository.audit_events),
        len(trading.repository.cash_ledger),
        trading.get_account("paper-usd"),
    ) == before


@pytest.mark.asyncio
async def test_sell_order_freezes_position_and_cancel_releases_it() -> None:
    trading = service()
    key = ("paper-usd", "US", "AAPL")
    trading.repository.positions[key] = Position(
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        quantity=Decimal("10"),
        average_cost=Decimal("90"),
    )
    order = await trading.submit_order(
        SubmitOrder(
            client_request_id="sell-1",
            account_id="paper-usd",
            market=Market.US,
            symbol="AAPL",
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=Decimal("4"),
            limit_price=Decimal("110"),
        ),
        now=NOW,
    )

    assert trading.get_position("paper-usd", Market.US, "AAPL").frozen_quantity == 4

    await trading.cancel_order(order.order_id, now=NOW)

    assert trading.get_position("paper-usd", Market.US, "AAPL").frozen_quantity == 0
    entries = [
        item
        for item in trading.repository.position_ledger
        if item.order_id == order.order_id
    ]
    assert [
        (item.entry_type, item.quantity, item.quantity_after) for item in entries
    ] == [
        ("FREEZE", Decimal("-4"), Decimal("6")),
        ("UNFREEZE", Decimal("4"), Decimal("10")),
    ]
