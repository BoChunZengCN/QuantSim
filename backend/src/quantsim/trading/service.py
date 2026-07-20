from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from quantsim.trading.errors import (
    AccountMarketMismatch,
    AccountNotFound,
    DuplicateRequest,
    InsufficientCash,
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
    SubmitOrder,
)
from quantsim.trading.repository import InMemoryTradingRepository


class TradingService:
    def __init__(self, repository: InMemoryTradingRepository) -> None:
        self.repository = repository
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
            ).open(timestamp)
            if frozen_cash:
                self.repository.accounts[account.account_id] = account.model_copy(
                    update={"frozen_cash": account.frozen_cash + frozen_cash}
                )
            self.repository.orders[order.order_id] = order
            self.repository.request_ids[command.client_request_id] = order.order_id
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
            cancelled = order.cancel(timestamp)
            self.repository.orders[order_id] = cancelled
            return cancelled

    def list_orders(self) -> list[Order]:
        return list(self.repository.orders.values())

    def get_order(self, order_id: str) -> Order:
        try:
            return self.repository.orders[order_id]
        except KeyError as error:
            raise OrderNotFound(order_id) from error
