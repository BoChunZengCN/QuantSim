from datetime import UTC, datetime
from decimal import Decimal

import pytest

from quantsim.market_data.models import QuoteEvent
from quantsim.trading.errors import OrderPolicyRejected
from quantsim.trading.models import Market, OrderSide, OrderType, SubmitOrder
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService

NOW = datetime(2026, 7, 20, 10, tzinfo=UTC)


def latest_quote() -> QuoteEvent:
    return QuoteEvent(
        event_id="snapshot-latest-quote",
        source_id="sim-us-primary",
        market="US",
        symbol="AAPL",
        source_timestamp=NOW,
        received_timestamp=NOW,
        sequence=42,
        bid_price=Decimal("99"),
        bid_size=Decimal("11"),
        ask_price=Decimal("100"),
        ask_size=Decimal("12"),
    )


async def test_order_snapshot_includes_latest_quote_request_and_policy_context() -> None:
    repository = InMemoryTradingRepository()
    trading = TradingService(repository)
    quote = latest_quote()
    await trading.process_quote(quote)
    command = SubmitOrder(
        client_request_id="snapshot-context-order",
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("1"),
        limit_price=Decimal("100"),
    )
    preview = trading.preview_order(command)

    order = await trading.submit_order(
        command,
        now=NOW,
        trace_id="snapshot-context-trace",
    )

    snapshot = repository.market_snapshots[-1]
    assert snapshot.snapshot_type == "ORDER"
    assert snapshot.order_id == order.order_id
    assert snapshot.payload["quote_available"] is True
    assert snapshot.payload["quote"] == quote.model_dump(mode="json")
    assert snapshot.payload["request"] == command.model_dump(mode="json")
    assert snapshot.payload["policy_context"] == {
        "config_version": preview.config_version,
        "config": trading.policies.snapshot(
            preview.config_version,
            command.market,
        ).model_dump(mode="json"),
        "checks": [item.model_dump(mode="json") for item in preview.checks],
    }


async def test_rejection_snapshot_explicitly_marks_quote_absence() -> None:
    repository = InMemoryTradingRepository()
    trading = TradingService(repository)
    command = SubmitOrder(
        client_request_id="snapshot-context-rejection",
        account_id="paper-cny",
        market=Market.CN,
        symbol="600000",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("150"),
        limit_price=Decimal("10"),
        previous_close=Decimal("10"),
    )
    preview = trading.preview_order(command)

    with pytest.raises(OrderPolicyRejected):
        await trading.submit_order(
            command,
            now=NOW,
            trace_id="snapshot-context-rejection-trace",
        )

    snapshot = repository.market_snapshots[-1]
    assert snapshot.snapshot_type == "REJECTION"
    assert snapshot.payload["quote_available"] is False
    assert snapshot.payload["quote"] is None
    assert snapshot.payload["request"] == command.model_dump(mode="json")
    assert snapshot.payload["policy_context"] == {
        "config_version": preview.config_version,
        "config": trading.policies.snapshot(
            preview.config_version,
            command.market,
        ).model_dump(mode="json"),
        "checks": [item.model_dump(mode="json") for item in preview.checks],
    }


async def test_order_rejection_and_fill_append_market_snapshots() -> None:
    repository = InMemoryTradingRepository()
    trading = TradingService(repository)
    order = await trading.submit_order(
        SubmitOrder(
            client_request_id="snapshot-order",
            account_id="paper-usd",
            market=Market.US,
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1"),
            limit_price=Decimal("100"),
        ),
        now=NOW,
        trace_id="snapshot-order-trace",
    )
    with pytest.raises(OrderPolicyRejected):
        await trading.submit_order(
            SubmitOrder(
                client_request_id="snapshot-rejection",
                account_id="paper-cny",
                market=Market.CN,
                symbol="600000",
                side=OrderSide.BUY,
                order_type=OrderType.LIMIT,
                quantity=Decimal("150"),
                limit_price=Decimal("10"),
                previous_close=Decimal("10"),
            ),
            now=NOW,
            trace_id="snapshot-rejection-trace",
        )
    quote = QuoteEvent(
        event_id="snapshot-fill-quote",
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
    await trading.process_quote(quote)

    snapshots = repository.market_snapshots
    assert [item.snapshot_type for item in snapshots] == [
        "ORDER",
        "REJECTION",
        "FILL",
    ]
    assert snapshots[0].order_id == order.order_id
    assert snapshots[1].trace_id == "snapshot-rejection-trace"
    assert snapshots[2].payload["event_id"] == quote.event_id
