from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from quantsim.market_data.models import QuoteEvent
from quantsim.trading.costs import CostCalculator
from quantsim.trading.errors import (
    AccountMarketMismatch,
    AccountNotFound,
    DuplicateRequest,
    InsufficientCash,
    InsufficientPosition,
    OrderNotCancellable,
    OrderNotFound,
    QuoteUnavailable,
)
from quantsim.trading.models import (
    Account,
    Currency,
    Market,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Fill,
    Position,
    SubmitOrder,
)
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.matching import MatchingEngine
from quantsim.trading.events import InMemoryTradingEventBus
from quantsim.trading.policies import rollover_position
from quantsim.trading.policy_config import TradingPolicyRegistry


class TradingService:
    def __init__(
        self,
        repository: InMemoryTradingRepository,
        events: InMemoryTradingEventBus | None = None,
        policies: TradingPolicyRegistry | None = None,
    ) -> None:
        self.repository = repository
        self.events = events or InMemoryTradingEventBus()
        self.policies = policies or TradingPolicyRegistry()
        self.costs = CostCalculator()
        self._bootstrap()

    def _bootstrap(self) -> None:
        if self.repository.accounts:
            return
        self.create_account(
            account_id="paper-usd",
            name="美股模拟账户",
            market=Market.US,
            currency=Currency.USD,
            initial_cash=Decimal("100000.00"),
        )
        self.create_account(
            account_id="paper-cny",
            name="A股模拟账户",
            market=Market.CN,
            currency=Currency.CNY,
            initial_cash=Decimal("100000.00"),
        )

    def create_account(
        self,
        *,
        account_id: str,
        name: str,
        market: Market,
        currency: Currency,
        initial_cash: Decimal,
    ) -> Account:
        expected = Currency.USD if market is Market.US else Currency.CNY
        if currency is not expected:
            raise AccountMarketMismatch(f"{market} accounts require {expected}")
        account = Account(
            account_id=account_id,
            name=name,
            market=market,
            currency=currency,
            cash_balance=initial_cash,
        )
        self.repository.accounts[account_id] = account
        return account

    def list_accounts(self) -> list[Account]:
        return list(self.repository.accounts.values())

    def get_account(self, account_id: str) -> Account:
        try:
            return self.repository.accounts[account_id]
        except KeyError as error:
            raise AccountNotFound(account_id) from error

    async def submit_order(
        self, command: SubmitOrder, *, now: datetime | None = None
    ) -> Order:
        timestamp = now or datetime.now(UTC)
        async with self.repository.lock:
            if command.client_request_id in self.repository.request_ids:
                raise DuplicateRequest(command.client_request_id)
            account = self.get_account(command.account_id)
            if account.market is not command.market:
                raise AccountMarketMismatch(
                    f"{account.account_id} cannot trade {command.market}"
                )
            frozen_cash = Decimal("0")
            frozen_position: Position | None = None
            if command.side is OrderSide.BUY:
                if command.order_type is OrderType.LIMIT:
                    assert command.limit_price is not None
                    frozen_cash = command.limit_price * command.quantity
                else:
                    quote = self.repository.quotes.get(
                        (command.market.value, command.symbol)
                    )
                    if quote is None:
                        raise QuoteUnavailable(f"{command.market}:{command.symbol}")
                    frozen_cash = quote.ask_price * command.quantity * Decimal("1.02")
                if frozen_cash > account.available_cash:
                    raise InsufficientCash(command.account_id)
            else:
                position_key = (
                    command.account_id,
                    command.market.value,
                    command.symbol,
                )
                frozen_position = self.repository.positions.get(position_key)
                if (
                    frozen_position is None
                    or command.quantity > frozen_position.available_quantity
                ):
                    raise InsufficientPosition(command.account_id)
            order = Order(
                order_id=str(uuid4()),
                client_request_id=command.client_request_id,
                account_id=command.account_id,
                market=command.market,
                symbol=command.symbol,
                side=command.side,
                order_type=command.order_type,
                quantity=command.quantity,
                limit_price=command.limit_price,
                created_at=timestamp,
                updated_at=timestamp,
                config_version=self.policies.version,
            ).open(timestamp)
            if frozen_cash:
                self.repository.accounts[account.account_id] = account.model_copy(
                    update={"frozen_cash": account.frozen_cash + frozen_cash}
                )
            if frozen_position is not None:
                position_key = (
                    command.account_id,
                    command.market.value,
                    command.symbol,
                )
                self.repository.positions[position_key] = frozen_position.model_copy(
                    update={
                        "frozen_quantity": frozen_position.frozen_quantity
                        + command.quantity
                    }
                )
            self.repository.orders[order.order_id] = order
            self.repository.request_ids[command.client_request_id] = order.order_id
            self.events.publish("order_updated", order)
            self.events.publish(
                "account_updated", self.repository.accounts[account.account_id]
            )
            return order

    async def cancel_order(
        self, order_id: str, *, now: datetime | None = None
    ) -> Order:
        timestamp = now or datetime.now(UTC)
        async with self.repository.lock:
            try:
                order = self.repository.orders[order_id]
            except KeyError as error:
                raise OrderNotFound(order_id) from error
            if order.status not in {
                OrderStatus.OPEN,
                OrderStatus.PARTIALLY_FILLED,
            }:
                raise OrderNotCancellable(order_id)
            account = self.get_account(order.account_id)
            if order.side is OrderSide.BUY:
                release_price = order.limit_price
                if release_price is None:
                    quote = self.repository.quotes[(order.market.value, order.symbol)]
                    release_price = quote.ask_price * Decimal("1.02")
                release = release_price * order.remaining_quantity
                self.repository.accounts[account.account_id] = account.model_copy(
                    update={"frozen_cash": account.frozen_cash - release}
                )
            else:
                key = (order.account_id, order.market.value, order.symbol)
                position = self.repository.positions[key]
                self.repository.positions[key] = position.model_copy(
                    update={
                        "frozen_quantity": position.frozen_quantity
                        - order.remaining_quantity
                    }
                )
            cancelled = order.cancel(timestamp)
            self.repository.orders[order_id] = cancelled
            self.events.publish("order_updated", cancelled)
            self.events.publish(
                "account_updated", self.repository.accounts[account.account_id]
            )
            if order.side is OrderSide.SELL:
                self.events.publish(
                    "position_updated",
                    self.repository.positions[
                        (order.account_id, order.market.value, order.symbol)
                    ],
                )
            return cancelled

    def list_orders(self) -> list[Order]:
        return list(self.repository.orders.values())

    def get_order(self, order_id: str) -> Order:
        try:
            return self.repository.orders[order_id]
        except KeyError as error:
            raise OrderNotFound(order_id) from error

    async def process_quote(self, quote: QuoteEvent) -> list[Fill]:
        async with self.repository.lock:
            self.repository.quotes[(quote.market, quote.symbol)] = quote
            for key, position in tuple(self.repository.positions.items()):
                if key[1:] == (quote.market, quote.symbol):
                    midpoint = (quote.bid_price + quote.ask_price) / 2
                    self.repository.positions[key] = position.model_copy(
                        update={"latest_price": midpoint}
                    )
            eligible = [
                order
                for order in self.repository.orders.values()
                if order.market.value == quote.market and order.symbol == quote.symbol
            ]
            matches = MatchingEngine().match(quote, eligible)
            created: list[Fill] = []
            for match in matches:
                order = self.repository.orders[match.order_id]
                account = self.repository.accounts[order.account_id]
                config = self.policies.snapshot(order.config_version, order.market)
                execution_price = self.costs.execution_price(
                    match.price, order.side, config
                )
                if order.limit_price is not None:
                    execution_price = (
                        min(execution_price, order.limit_price)
                        if order.side is OrderSide.BUY
                        else max(execution_price, order.limit_price)
                    )
                fees = self.costs.fees(
                    order.market,
                    order.side,
                    match.quantity,
                    execution_price,
                    config,
                )
                updated_order = order.apply_fill(
                    match.quantity, execution_price, quote.received_timestamp
                )
                fill = Fill(
                    fill_id=str(uuid4()),
                    order_id=order.order_id,
                    account_id=order.account_id,
                    market=order.market,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=match.quantity,
                    price=execution_price,
                    raw_price=match.price,
                    slippage_bps=config.slippage_bps,
                    commission=fees.commission,
                    stamp_duty=fees.stamp_duty,
                    transfer_fee=fees.transfer_fee,
                    total_fee=fees.total_fee,
                    config_version=order.config_version,
                    source_id=quote.source_id,
                    source_timestamp=quote.source_timestamp,
                    received_timestamp=quote.received_timestamp,
                    created_at=quote.received_timestamp,
                )
                if order.side is OrderSide.BUY:
                    reserved_price = order.limit_price or (
                        quote.ask_price * Decimal("1.02")
                    )
                    self.repository.accounts[account.account_id] = account.model_copy(
                        update={
                            "cash_balance": account.cash_balance
                            - execution_price * match.quantity
                            - fees.total_fee,
                            "frozen_cash": account.frozen_cash
                            - reserved_price * match.quantity,
                        }
                    )
                    self._apply_buy_fill(order, match.quantity, execution_price)
                else:
                    self._apply_sell_fill(order, match.quantity, execution_price)
                    self.repository.accounts[account.account_id] = account.model_copy(
                        update={
                            "cash_balance": account.cash_balance
                            + execution_price * match.quantity
                            - fees.total_fee
                        }
                    )
                self.repository.orders[order.order_id] = updated_order
                self.repository.fills.append(fill)
                self.events.publish("order_updated", updated_order)
                self.events.publish("fill_created", fill)
                self.events.publish(
                    "account_updated", self.repository.accounts[account.account_id]
                )
                self.events.publish(
                    "position_updated",
                    self.repository.positions[
                        (order.account_id, order.market.value, order.symbol)
                    ],
                )
                created.append(fill)
            return created

    def _apply_buy_fill(
        self, order: Order, quantity: Decimal, price: Decimal
    ) -> None:
        key = (order.account_id, order.market.value, order.symbol)
        position = self.repository.positions.get(
            key,
            Position(account_id=order.account_id, market=order.market, symbol=order.symbol),
        )
        total_cost = position.average_cost * position.quantity + price * quantity
        new_quantity = position.quantity + quantity
        self.repository.positions[key] = position.model_copy(
            update={
                "quantity": new_quantity,
                "average_cost": total_cost / new_quantity,
                "latest_price": price,
                "unsettled_quantity": position.unsettled_quantity
                + (quantity if order.market is Market.CN else Decimal("0")),
            }
        )

    def _apply_sell_fill(
        self, order: Order, quantity: Decimal, price: Decimal
    ) -> None:
        key = (order.account_id, order.market.value, order.symbol)
        position = self.repository.positions[key]
        new_quantity = position.quantity - quantity
        self.repository.positions[key] = position.model_copy(
            update={
                "quantity": new_quantity,
                "frozen_quantity": position.frozen_quantity - quantity,
                "average_cost": position.average_cost
                if new_quantity
                else Decimal("0"),
                "latest_price": price,
                "realized_pnl": position.realized_pnl
                + (price - position.average_cost) * quantity,
            }
        )

    def list_fills(self) -> list[Fill]:
        return list(self.repository.fills)

    def list_positions(self) -> list[Position]:
        return list(self.repository.positions.values())

    def get_position(
        self, account_id: str, market: Market, symbol: str
    ) -> Position:
        return self.repository.positions[
            (account_id, market.value, symbol.strip().upper())
        ]

    def get_quote(self, market: Market, symbol: str) -> QuoteEvent:
        try:
            return self.repository.quotes[(market.value, symbol.strip().upper())]
        except KeyError as error:
            raise QuoteUnavailable(f"{market}:{symbol}") from error

    async def rollover(
        self, market: Market, settlement_date: date, *, request_id: str
    ) -> list[Position]:
        async with self.repository.lock:
            if request_id in self.repository.rollover_results:
                return self.repository.rollover_results[request_id]
            changed: list[Position] = []
            for key, position in tuple(self.repository.positions.items()):
                if position.market is market and position.unsettled_quantity:
                    rolled = rollover_position(position, settlement_date)
                    self.repository.positions[key] = rolled
                    changed.append(rolled)
                    self.events.publish("position_updated", rolled)
            self.repository.rollover_results[request_id] = changed
            return changed
