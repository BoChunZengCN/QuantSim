from datetime import UTC, date, datetime
from decimal import Decimal
from functools import wraps
from uuid import uuid4

from quantsim.market_data.models import QuoteEvent
from pydantic import BaseModel, ConfigDict
from quantsim.persistence.models import (
    AuditActorType,
    AuditEvent,
    AuditResult,
    CashLedgerEntry,
    MarketSnapshot,
    PositionLedgerEntry,
)

from quantsim.trading.costs import CostCalculator, FeeBreakdown
from quantsim.trading.errors import (
    AccountAlreadyExists,
    AccountMarketMismatch,
    AccountNotFound,
    DuplicateRequest,
    InsufficientCash,
    InsufficientPosition,
    OrderNotCancellable,
    OrderNotFound,
    OrderPolicyRejected,
    QuoteUnavailable,
)
from quantsim.trading.models import (
    Account,
    Currency,
    Market,
    Order,
    OrderRecoveryStatus,
    OrderSide,
    OrderStatus,
    OrderType,
    Fill,
    Position,
    SubmitOrder,
    TradingEvent,
)
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.matching import MatchingEngine
from quantsim.trading.events import InMemoryTradingEventBus
from quantsim.trading.policies import (
    OrderPolicyContext,
    PolicyCheck,
    PolicyStatus,
    evaluate_market_rules,
    rollover_position,
)
from quantsim.trading.policy_config import TradingPolicyRegistry
from quantsim.trading.policy_config import TradingConfigAudit
from quantsim.trading.risk import RiskContext, evaluate_risk


def atomic_sync(operation):
    @wraps(operation)
    def wrapper(self, *args, **kwargs):
        with self.repository.atomic():
            return operation(self, *args, **kwargs)

    return wrapper


def atomic_async(operation):
    @wraps(operation)
    async def wrapper(self, *args, **kwargs):
        with self.repository.atomic(commit_on=(OrderPolicyRejected,)):
            return await operation(self, *args, **kwargs)

    return wrapper


class OrderPreview(BaseModel):
    model_config = ConfigDict(frozen=True)

    accepted: bool
    checks: list[PolicyCheck]
    estimated_price: Decimal
    estimated_fees: FeeBreakdown
    estimated_frozen_cash: Decimal
    config_version: int

    @property
    def failed_checks(self) -> list[PolicyCheck]:
        return [item for item in self.checks if item.status is PolicyStatus.FAIL]


class RejectedOrderAudit(BaseModel):
    model_config = ConfigDict(frozen=True)

    client_request_id: str
    account_id: str
    market: Market
    symbol: str
    checks: list[PolicyCheck]
    config_version: int
    rejected_at: datetime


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
        if self.repository.policy_snapshots:
            self.policies.hydrate(
                self.repository.policy_snapshots,
                audits=self.repository.policy_audits,
            )
        else:
            self.repository.policy_snapshots = self.policies.snapshots()
        self.costs = CostCalculator()
        self._bootstrap()

    def _bootstrap(self) -> None:
        if self.repository.accounts or not self.repository.is_writable:
            return
        with self.repository.atomic():
            self._create_account(
                account_id="paper-usd",
                name="美股模拟账户",
                market=Market.US,
                currency=Currency.USD,
                initial_cash=Decimal("100000.00"),
            )
            self._create_account(
                account_id="paper-cny",
                name="A股模拟账户",
                market=Market.CN,
                currency=Currency.CNY,
                initial_cash=Decimal("100000.00"),
            )

    @atomic_sync
    def create_account(
        self,
        *,
        account_id: str,
        name: str,
        market: Market,
        currency: Currency,
        initial_cash: Decimal,
    ) -> Account:
        return self._create_account(
            account_id=account_id,
            name=name,
            market=market,
            currency=currency,
            initial_cash=initial_cash,
        )

    def _create_account(
        self,
        *,
        account_id: str,
        name: str,
        market: Market,
        currency: Currency,
        initial_cash: Decimal,
    ) -> Account:
        if account_id in self.repository.accounts:
            raise AccountAlreadyExists(account_id)
        expected = Currency.USD if market is Market.US else Currency.CNY
        if currency is not expected:
            raise AccountMarketMismatch(f"{market} accounts require {expected}")
        account = Account(
            account_id=account_id,
            name=name,
            market=market,
            currency=currency,
            cash_balance=initial_cash,
            initial_cash=initial_cash,
        )
        self.repository.accounts[account_id] = account
        trace_id = str(uuid4())
        self._audit(
            trace_id=trace_id,
            event_type="ACCOUNT_CREATED",
            occurred_at=datetime.now(UTC),
            account_id=account.account_id,
            market=account.market,
            message=f"created simulated account {account.account_id}",
            after_state=account.model_dump(mode="json"),
        )
        return account

    def list_accounts(self) -> list[Account]:
        return list(self.repository.accounts.values())

    def get_account(self, account_id: str) -> Account:
        try:
            return self.repository.accounts[account_id]
        except KeyError as error:
            raise AccountNotFound(account_id) from error

    def preview_order(self, command: SubmitOrder) -> OrderPreview:
        account = self.get_account(command.account_id)
        if account.market is not command.market:
            raise AccountMarketMismatch(
                f"{account.account_id} cannot trade {command.market}"
            )
        config = self.policies.effective(command.market)
        if command.order_type is OrderType.LIMIT:
            assert command.limit_price is not None
            raw_price = command.limit_price
        else:
            quote = self.repository.quotes.get((command.market.value, command.symbol))
            if quote is None:
                raise QuoteUnavailable(f"{command.market}:{command.symbol}")
            raw_price = (
                quote.ask_price
                if command.side is OrderSide.BUY
                else quote.bid_price
            )
        estimated_price = self.costs.execution_price(raw_price, command.side, config)
        if command.limit_price is not None:
            estimated_price = (
                min(estimated_price, command.limit_price)
                if command.side is OrderSide.BUY
                else max(estimated_price, command.limit_price)
            )
        fees = self.costs.fees(
            command.market,
            command.side,
            command.quantity,
            estimated_price,
            config,
        )
        key = (command.account_id, command.market.value, command.symbol)
        position = self.repository.positions.get(key)
        market_checks = evaluate_market_rules(
            OrderPolicyContext(
                command=command,
                position=position,
                estimated_price=estimated_price,
                previous_close=command.previous_close,
                config=config,
            )
        )
        account_positions = [
            item
            for item in self.repository.positions.values()
            if item.account_id == command.account_id
        ]
        position_values = {
            item.symbol: (item.latest_price or item.average_cost) * item.quantity
            for item in account_positions
        }
        current_total = sum(position_values.values(), Decimal("0"))
        total_equity = account.cash_balance + current_total
        notional = estimated_price * command.quantity
        risk_checks = evaluate_risk(
            RiskContext(
                side=command.side,
                order_notional=notional,
                current_symbol_value=position_values.get(command.symbol, Decimal("0")),
                current_total_position_value=current_total,
                cash_balance=account.cash_balance,
                total_equity=total_equity,
                estimated_fees=fees.total_fee,
                config=config,
            )
        )
        checks = market_checks + risk_checks
        return OrderPreview(
            accepted=all(item.status is not PolicyStatus.FAIL for item in checks),
            checks=checks,
            estimated_price=estimated_price,
            estimated_fees=fees,
            estimated_frozen_cash=(
                notional + fees.total_fee
                if command.side is OrderSide.BUY
                else Decimal("0")
            ),
            config_version=self.policies.version,
        )

    @atomic_async
    async def submit_order(
        self,
        command: SubmitOrder,
        *,
        now: datetime | None = None,
        trace_id: str | None = None,
    ) -> Order:
        timestamp = now or datetime.now(UTC)
        active_trace = trace_id or str(uuid4())
        async with self.repository.lock:
            if command.client_request_id in self.repository.request_ids:
                existing = self.repository.orders[
                    self.repository.request_ids[command.client_request_id]
                ]
                if self._same_order_request(existing, command):
                    return existing
                raise DuplicateRequest(command.client_request_id)
            account = self.get_account(command.account_id)
            if account.market is not command.market:
                raise AccountMarketMismatch(
                    f"{account.account_id} cannot trade {command.market}"
                )
            preview = self.preview_order(command)
            if not preview.accepted:
                audit = RejectedOrderAudit(
                    client_request_id=command.client_request_id,
                    account_id=command.account_id,
                    market=command.market,
                    symbol=command.symbol,
                    checks=preview.failed_checks,
                    config_version=preview.config_version,
                    rejected_at=timestamp,
                )
                self.repository.rejections.append(audit)
                self._market_snapshot(
                    trace_id=active_trace,
                    snapshot_type="REJECTION",
                    occurred_at=timestamp,
                    account_id=command.account_id,
                    market=command.market,
                    symbol=command.symbol,
                    payload=self._order_snapshot_payload(command, preview),
                )
                self._audit(
                    trace_id=active_trace,
                    event_type="ORDER_REJECTED",
                    occurred_at=timestamp,
                    account_id=command.account_id,
                    market=command.market,
                    symbol=command.symbol,
                    result=AuditResult.REJECTED,
                    reason_code=preview.failed_checks[0].code,
                    message="order rejected by trading policy",
                    metadata={
                        "checks": [
                            item.model_dump(mode="json")
                            for item in preview.failed_checks
                        ]
                    },
                )
                self.events.publish("order_rejected", audit)
                raise OrderPolicyRejected(preview.failed_checks)
            frozen_cash = Decimal("0")
            frozen_position: Position | None = None
            if command.side is OrderSide.BUY:
                frozen_cash = preview.estimated_frozen_cash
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
                previous_close=command.previous_close,
                created_at=timestamp,
                updated_at=timestamp,
                config_version=preview.config_version,
                estimated_fees=preview.estimated_fees.total_fee,
                reserved_cash=frozen_cash,
                trace_id=active_trace,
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
                updated_position = frozen_position.model_copy(
                    update={
                        "frozen_quantity": frozen_position.frozen_quantity
                        + command.quantity
                    }
                )
                self.repository.positions[position_key] = updated_position
                self.repository.position_ledger.append(
                    PositionLedgerEntry(
                        entry_id=str(uuid4()),
                        trace_id=active_trace,
                        account_id=order.account_id,
                        market=order.market.value,
                        symbol=order.symbol,
                        order_id=order.order_id,
                        entry_type="FREEZE",
                        quantity=-command.quantity,
                        quantity_after=updated_position.available_quantity,
                        occurred_at=timestamp,
                    )
                )
            self.repository.orders[order.order_id] = order
            self.repository.request_ids[command.client_request_id] = order.order_id
            self._market_snapshot(
                trace_id=active_trace,
                snapshot_type="ORDER",
                occurred_at=timestamp,
                account_id=order.account_id,
                order_id=order.order_id,
                market=order.market,
                symbol=order.symbol,
                payload=self._order_snapshot_payload(command, preview),
            )
            self._audit(
                trace_id=active_trace,
                event_type="ORDER_PREVIEWED",
                occurred_at=timestamp,
                account_id=order.account_id,
                market=order.market,
                symbol=order.symbol,
                order_id=order.order_id,
                message="order policy and risk checks passed",
                metadata={"config_version": preview.config_version},
            )
            if frozen_cash:
                current_account = self.repository.accounts[account.account_id]
                self.repository.cash_ledger.append(
                    CashLedgerEntry(
                        entry_id=str(uuid4()),
                        trace_id=active_trace,
                        account_id=account.account_id,
                        order_id=order.order_id,
                        entry_type="FREEZE",
                        amount=-frozen_cash,
                        balance_after=current_account.available_cash,
                        occurred_at=timestamp,
                    )
                )
                self._audit(
                    trace_id=active_trace,
                    event_type="CASH_FROZEN",
                    occurred_at=timestamp,
                    account_id=order.account_id,
                    market=order.market,
                    symbol=order.symbol,
                    order_id=order.order_id,
                    message="cash reserved for buy order",
                    metadata={"amount": str(frozen_cash)},
                )
            self._audit(
                trace_id=active_trace,
                event_type="ORDER_CREATED",
                occurred_at=timestamp,
                account_id=order.account_id,
                market=order.market,
                symbol=order.symbol,
                order_id=order.order_id,
                message="simulated order created",
                after_state=order.model_dump(mode="json"),
            )
            self.events.publish("order_updated", order)
            self.events.publish(
                "account_updated", self.repository.accounts[account.account_id]
            )
            return order

    @atomic_async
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
                self.repository.accounts[account.account_id] = account.model_copy(
                    update={"frozen_cash": account.frozen_cash - order.reserved_cash}
                )
                updated_account = self.repository.accounts[account.account_id]
                self.repository.cash_ledger.append(
                    CashLedgerEntry(
                        entry_id=str(uuid4()),
                        trace_id=order.trace_id or order.order_id,
                        account_id=order.account_id,
                        order_id=order.order_id,
                        entry_type="UNFREEZE",
                        amount=order.reserved_cash,
                        balance_after=updated_account.available_cash,
                        occurred_at=timestamp,
                    )
                )
            else:
                key = (order.account_id, order.market.value, order.symbol)
                position = self.repository.positions[key]
                updated_position = position.model_copy(
                    update={
                        "frozen_quantity": position.frozen_quantity
                        - order.remaining_quantity
                    }
                )
                self.repository.positions[key] = updated_position
                self.repository.position_ledger.append(
                    PositionLedgerEntry(
                        entry_id=str(uuid4()),
                        trace_id=order.trace_id or order.order_id,
                        account_id=order.account_id,
                        market=order.market.value,
                        symbol=order.symbol,
                        order_id=order.order_id,
                        entry_type="UNFREEZE",
                        quantity=order.remaining_quantity,
                        quantity_after=updated_position.available_quantity,
                        occurred_at=timestamp,
                    )
                )
            cancelled = order.cancel(timestamp)
            self.repository.orders[order_id] = cancelled
            self._audit(
                trace_id=order.trace_id or order.order_id,
                event_type="ORDER_CANCELLED",
                occurred_at=timestamp,
                account_id=order.account_id,
                market=order.market,
                symbol=order.symbol,
                order_id=order.order_id,
                message="simulated order cancelled",
                before_state=order.model_dump(mode="json"),
                after_state=cancelled.model_dump(mode="json"),
            )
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

    @atomic_async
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
                and order.recovery_status is OrderRecoveryStatus.ACTIVE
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
                execution_cost = execution_price * match.quantity + fees.total_fee
                proportional_reservation = (
                    order.reserved_cash * match.quantity / order.remaining_quantity
                )
                reservation_used = min(
                    order.reserved_cash,
                    max(proportional_reservation, execution_cost),
                )
                if updated_order.status is OrderStatus.FILLED:
                    reservation_used = order.reserved_cash
                reservation_surplus = (
                    max(reservation_used - execution_cost, Decimal("0"))
                    if order.side is OrderSide.BUY
                    else Decimal("0")
                )
                updated_order = updated_order.model_copy(
                    update={"reserved_cash": order.reserved_cash - reservation_used}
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
                    self.repository.accounts[account.account_id] = account.model_copy(
                        update={
                            "cash_balance": account.cash_balance
                            - execution_price * match.quantity
                            - fees.total_fee,
                            "frozen_cash": account.frozen_cash - reservation_used,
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
                trace = order.trace_id or order.order_id
                self._market_snapshot(
                    trace_id=trace,
                    snapshot_type="FILL",
                    occurred_at=quote.received_timestamp,
                    account_id=order.account_id,
                    order_id=order.order_id,
                    market=order.market,
                    symbol=order.symbol,
                    payload=quote.model_dump(mode="json"),
                )
                updated_account = self.repository.accounts[account.account_id]
                updated_position = self.repository.positions[
                    (order.account_id, order.market.value, order.symbol)
                ]
                self.repository.cash_ledger.append(
                    CashLedgerEntry(
                        entry_id=str(uuid4()),
                        trace_id=trace,
                        account_id=order.account_id,
                        order_id=order.order_id,
                        entry_type="BUY_SETTLEMENT"
                        if order.side is OrderSide.BUY
                        else "SELL_SETTLEMENT",
                        amount=(-execution_cost)
                        if order.side is OrderSide.BUY
                        else execution_price * match.quantity - fees.total_fee,
                        balance_after=(
                            updated_account.available_cash - reservation_surplus
                            if order.side is OrderSide.BUY
                            else updated_account.available_cash
                        ),
                        occurred_at=quote.received_timestamp,
                        metadata={"fees": str(fees.total_fee)},
                    )
                )
                if reservation_surplus:
                    self.repository.cash_ledger.append(
                        CashLedgerEntry(
                            entry_id=str(uuid4()),
                            trace_id=trace,
                            account_id=order.account_id,
                            order_id=order.order_id,
                            entry_type="UNFREEZE",
                            amount=reservation_surplus,
                            balance_after=updated_account.available_cash,
                            occurred_at=quote.received_timestamp,
                            metadata={"reason": "PRICE_IMPROVEMENT"},
                        )
                    )
                self.repository.position_ledger.append(
                    PositionLedgerEntry(
                        entry_id=str(uuid4()),
                        trace_id=trace,
                        account_id=order.account_id,
                        market=order.market.value,
                        symbol=order.symbol,
                        order_id=order.order_id,
                        entry_type="BUY_FILL"
                        if order.side is OrderSide.BUY
                        else "SELL_FILL",
                        quantity=match.quantity
                        if order.side is OrderSide.BUY
                        else -match.quantity,
                        quantity_after=updated_position.quantity,
                        occurred_at=quote.received_timestamp,
                    )
                )
                for event_type, message in (
                    ("ORDER_FILLED", "order received a simulated fill"),
                    ("CASH_SETTLED", "cash balance settled for fill"),
                    ("POSITION_CHANGED", "position updated for fill"),
                ):
                    self._audit(
                        trace_id=trace,
                        event_type=event_type,
                        occurred_at=quote.received_timestamp,
                        account_id=order.account_id,
                        market=order.market,
                        symbol=order.symbol,
                        order_id=order.order_id,
                        message=message,
                        metadata={"fill_id": fill.fill_id},
                    )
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

    def list_rejections(self) -> list[RejectedOrderAudit]:
        return list(self.repository.rejections)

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

    @atomic_async
    async def resume_recovered_orders(
        self,
        order_ids: list[str],
        *,
        trace_id: str,
        now: datetime | None = None,
    ) -> list[Order]:
        timestamp = now or datetime.now(UTC)
        async with self.repository.lock:
            resumed: list[Order] = []
            for order_id in order_ids:
                try:
                    order = self.repository.orders[order_id]
                except KeyError as error:
                    raise OrderNotFound(order_id) from error
                if order.recovery_status is not OrderRecoveryStatus.RECOVERY_PENDING:
                    continue
                active = order.model_copy(
                    update={
                        "recovery_status": OrderRecoveryStatus.ACTIVE,
                        "updated_at": timestamp,
                    }
                )
                self.repository.orders[order_id] = active
                self._audit(
                    trace_id=trace_id,
                    event_type="ORDER_RECOVERY_RESUMED",
                    occurred_at=timestamp,
                    account_id=order.account_id,
                    market=order.market,
                    symbol=order.symbol,
                    order_id=order.order_id,
                    message="recovered order resumed by local user",
                    before_state=order.model_dump(mode="json"),
                    after_state=active.model_dump(mode="json"),
                )
                resumed.append(active)
            return resumed

    @atomic_async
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
            self.events.publish(
                "settlement_rolled",
                TradingEvent(
                    event_type="settlement_rolled",
                    occurred_at=datetime.now(UTC),
                    data={
                        "market": market.value,
                        "settlement_date": settlement_date.isoformat(),
                        "request_id": request_id,
                    },
                ),
            )
            return changed

    def update_policy(
        self, market: Market, changes: dict[str, object]
    ) -> TradingConfigAudit:
        previous_snapshots = self.policies.snapshots()
        previous_audits = list(self.policies.audits)
        try:
            with self.repository.atomic():
                audit = self.policies.update_market(market, changes)
                self.repository.policy_snapshots = self.policies.snapshots()
                self.repository.policy_audits.append(audit)
        except Exception:
            self.policies.hydrate(
                previous_snapshots,
                audits=previous_audits,
            )
            raise
        self.events.publish("trading_config_updated", audit)
        return audit

    def _audit(
        self,
        *,
        trace_id: str,
        event_type: str,
        occurred_at: datetime,
        message: str,
        account_id: str | None = None,
        market: Market | None = None,
        symbol: str | None = None,
        order_id: str | None = None,
        result: AuditResult = AuditResult.SUCCESS,
        reason_code: str | None = None,
        before_state: dict[str, object] | None = None,
        after_state: dict[str, object] | None = None,
        metadata: dict[str, object] | None = None,
    ) -> None:
        sequence = 1 + sum(
            item.trace_id == trace_id for item in self.repository.audit_events
        )
        self.repository.audit_events.append(
            AuditEvent(
                audit_id=str(uuid4()),
                trace_id=trace_id,
                sequence=sequence,
                event_type=event_type,
                occurred_at=occurred_at,
                actor_type=AuditActorType.SYSTEM,
                actor_id="local-user",
                account_id=account_id,
                market=market.value if market is not None else None,
                symbol=symbol,
                order_id=order_id,
                result=result,
                reason_code=reason_code,
                message=message,
                before_state=before_state,
                after_state=after_state,
                metadata=metadata or {},
            )
        )

    @staticmethod
    def _same_order_request(order: Order, command: SubmitOrder) -> bool:
        return (
            order.account_id == command.account_id
            and order.market is command.market
            and order.symbol == command.symbol
            and order.side is command.side
            and order.order_type is command.order_type
            and order.quantity == command.quantity
            and order.limit_price == command.limit_price
            and order.previous_close == command.previous_close
        )

    def _market_snapshot(
        self,
        *,
        trace_id: str,
        snapshot_type: str,
        occurred_at: datetime,
        account_id: str,
        market: Market,
        symbol: str,
        payload: dict[str, object],
        order_id: str | None = None,
    ) -> None:
        self.repository.market_snapshots.append(
            MarketSnapshot(
                snapshot_id=str(uuid4()),
                trace_id=trace_id,
                account_id=account_id,
                order_id=order_id,
                market=market.value,
                symbol=symbol,
                snapshot_type=snapshot_type,
                payload=payload,
                occurred_at=occurred_at,
            )
        )

    def _order_snapshot_payload(
        self,
        command: SubmitOrder,
        preview: OrderPreview,
    ) -> dict[str, object]:
        quote = self.repository.quotes.get(
            (command.market.value, command.symbol),
        )
        return {
            "request": command.model_dump(mode="json"),
            "policy_context": {
                "config_version": preview.config_version,
                "config": self.policies.snapshot(
                    preview.config_version,
                    command.market,
                ).model_dump(mode="json"),
                "checks": [
                    item.model_dump(mode="json")
                    for item in preview.checks
                ],
            },
            "quote_available": quote is not None,
            "quote": quote.model_dump(mode="json") if quote is not None else None,
        }
