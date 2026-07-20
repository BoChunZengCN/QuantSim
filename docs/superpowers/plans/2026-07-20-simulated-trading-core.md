# Simulated Trading Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local USD/CNY simulated-trading loop from Web order entry through selected-quote matching, fills, positions, cash settlement, and cancellation.

**Architecture:** Add a framework-independent `quantsim.trading` domain inside the existing modular monolith. A coordinator consumes only routed `QuoteEvent` objects from `selected_bus`; an in-memory repository provides an atomic single-process transaction boundary and publishes typed trading events for REST/WebSocket consumers.

**Tech Stack:** Python 3.12, Pydantic 2, FastAPI, pytest, Vue 3, TypeScript, Pinia, Naive UI, Vitest, Playwright.

## Global Constraints

- Local single-user operation; no authentication or multi-tenancy.
- No real broker integration and no real orders.
- Provide one default `US/USD` account and one default `CN/CNY` account.
- Keep market/currency balances isolated; no FX conversion.
- Use `Decimal` for every price, quantity, balance, and P&L calculation.
- Matching consumes routed `selected_market_event` Quote data only.
- First version supports long-only MARKET and LIMIT orders with partial fills and cancellation.
- A-share T+1, lot size, price limit, fees, slippage, shorting, margin, and PDT remain out of scope.
- In-memory mode must run without Docker; storage ports and ClickHouse schema remain replaceable.

---

## File Map

- `backend/src/quantsim/trading/models.py`: immutable account, order, fill, position, ledger, quote, and event models.
- `backend/src/quantsim/trading/errors.py`: stable trading exception hierarchy and codes.
- `backend/src/quantsim/trading/repository.py`: in-memory aggregate store and atomic lock.
- `backend/src/quantsim/trading/matching.py`: executable-price rules and price/time priority.
- `backend/src/quantsim/trading/service.py`: account creation, order submission, cancellation, settlement, and queries.
- `backend/src/quantsim/trading/coordinator.py`: selected Quote consumer and event publisher.
- `backend/src/quantsim/api/trading_router.py`: trading REST endpoints.
- `backend/src/quantsim/api/trading_schemas.py`: trading request schemas.
- `frontend/src/views/TradingView.vue`: account switcher, quote, order ticket, balances, positions, orders, and fills.
- `frontend/src/api/trading-types.ts`: Web trading contracts.

### Task 1: Trading Models and State Machine

**Files:**
- Create: `backend/src/quantsim/trading/__init__.py`
- Create: `backend/src/quantsim/trading/models.py`
- Create: `backend/src/quantsim/trading/errors.py`
- Test: `backend/tests/unit/trading/test_models.py`

**Interfaces:**
- Produces: `Account`, `Order`, `Fill`, `Position`, `LedgerEntry`, `TradingEvent`, `Market`, `Currency`, `OrderSide`, `OrderType`, `OrderStatus`.
- Produces: `Order.open()`, `Order.apply_fill(quantity, price, now)`, and `Order.cancel(now)`.

- [ ] **Step 1: Write failing model tests**

```python
def test_order_moves_open_partial_filled() -> None:
    order = pending_limit_buy(quantity="10", limit_price="100")
    opened = order.open(NOW)
    partial = opened.apply_fill(Decimal("4"), Decimal("99"), NOW)
    filled = partial.apply_fill(Decimal("6"), Decimal("98"), NOW)
    assert [opened.status, partial.status, filled.status] == [
        OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED, OrderStatus.FILLED
    ]
    assert filled.average_fill_price == Decimal("98.4")

def test_terminal_order_cannot_be_cancelled() -> None:
    with pytest.raises(InvalidOrderTransition):
        filled_order().cancel(NOW)
```

- [ ] **Step 2: Verify the tests fail**

Run: `cd backend && uv run pytest tests/unit/trading/test_models.py -q`  
Expected: collection fails because `quantsim.trading.models` does not exist.

- [ ] **Step 3: Implement immutable Pydantic models and legal transitions**

Use string enums with exact values `US`, `CN`, `USD`, `CNY`, `BUY`, `SELL`, `MARKET`, `LIMIT`, `PENDING`, `OPEN`, `PARTIALLY_FILLED`, `FILLED`, `CANCELLED`, and `REJECTED`. Validate positive quantities, require a positive limit price only for LIMIT orders, normalize symbols to uppercase, and compute weighted average fill price in `apply_fill`.

- [ ] **Step 4: Run focused and backend regression tests**

Run: `cd backend && uv run pytest tests/unit/trading/test_models.py tests/unit/market_data/test_models.py -q`  
Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/quantsim/trading backend/tests/unit/trading/test_models.py
git commit -m "feat: add trading domain models"
```

### Task 2: Atomic Repository, Accounts, and Positions

**Files:**
- Create: `backend/src/quantsim/trading/repository.py`
- Create: `backend/tests/unit/trading/test_accounts.py`
- Modify: `backend/src/quantsim/trading/models.py`

**Interfaces:**
- Consumes: Task 1 models.
- Produces: `InMemoryTradingRepository`, `TradingService.create_account()`, default accounts, account snapshots, and position mutations used by Task 4.

- [ ] **Step 1: Write failing account tests**

```python
def test_bootstrap_creates_usd_and_cny_accounts() -> None:
    service = trading_service()
    accounts = service.list_accounts()
    assert {(item.market, item.currency) for item in accounts} == {
        (Market.US, Currency.USD), (Market.CN, Currency.CNY)
    }

def test_accounts_keep_balances_isolated() -> None:
    usd, cny = default_accounts()
    assert usd.available_cash == usd.cash_balance
    assert cny.available_cash == cny.cash_balance
    assert usd.account_id != cny.account_id
```

- [ ] **Step 2: Verify tests fail**

Run: `cd backend && uv run pytest tests/unit/trading/test_accounts.py -q`  
Expected: missing repository/service symbols.

- [ ] **Step 3: Implement repository and account service**

The repository owns dictionaries for accounts, orders, fills, positions, ledger entries, latest selected quotes, request IDs, and an `asyncio.Lock`. Bootstrap deterministic accounts `paper-usd` and `paper-cny`, each with configurable initial cash defaulting to `100000.00`.

- [ ] **Step 4: Verify account tests**

Run: `cd backend && uv run pytest tests/unit/trading/test_accounts.py -q`  
Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/quantsim/trading backend/tests/unit/trading/test_accounts.py
git commit -m "feat: add simulated accounts"
```

### Task 3: Order Submission, Freezing, and Cancellation

**Files:**
- Create: `backend/src/quantsim/trading/service.py`
- Test: `backend/tests/unit/trading/test_orders.py`
- Modify: `backend/src/quantsim/trading/errors.py`
- Modify: `backend/src/quantsim/trading/repository.py`

**Interfaces:**
- Produces: `TradingService.submit_order(command: SubmitOrder) -> Order`.
- Produces: `TradingService.cancel_order(order_id: str, now: datetime) -> Order`.
- Produces stable errors `ACCOUNT_MARKET_MISMATCH`, `QUOTE_UNAVAILABLE`, `INSUFFICIENT_CASH`, `INSUFFICIENT_POSITION`, `ORDER_NOT_CANCELLABLE`, and `DUPLICATE_REQUEST`.

- [ ] **Step 1: Write failing order-resource tests**

```python
async def test_limit_buy_freezes_cash_and_cancel_releases_it() -> None:
    service = trading_service()
    order = await service.submit_order(limit_buy("paper-usd", "AAPL", "10", "100"))
    assert service.get_account("paper-usd").frozen_cash == Decimal("1000")
    await service.cancel_order(order.order_id, NOW)
    assert service.get_account("paper-usd").frozen_cash == Decimal("0")

async def test_cn_order_rejects_usd_account() -> None:
    with pytest.raises(AccountMarketMismatch):
        await trading_service().submit_order(limit_buy("paper-usd", "600000", "100", "10", market="CN"))
```

- [ ] **Step 2: Verify tests fail**

Run: `cd backend && uv run pytest tests/unit/trading/test_orders.py -q`  
Expected: `TradingService.submit_order` is missing.

- [ ] **Step 3: Implement validation, idempotency, and resource freezing**

LIMIT buys freeze `limit_price * quantity`; MARKET buys require a fresh selected Quote and freeze `ask_price * quantity * 1.02`. SELL orders freeze available position quantity. Store the client request ID before returning the created order, and release only the unfilled resource on cancellation.

- [ ] **Step 4: Verify order tests**

Run: `cd backend && uv run pytest tests/unit/trading/test_orders.py -q`  
Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/quantsim/trading backend/tests/unit/trading/test_orders.py
git commit -m "feat: add order submission and cancellation"
```

### Task 4: Quote Matching and Atomic Settlement

**Files:**
- Create: `backend/src/quantsim/trading/matching.py`
- Create: `backend/src/quantsim/trading/coordinator.py`
- Test: `backend/tests/unit/trading/test_matching.py`
- Test: `backend/tests/unit/trading/test_settlement.py`
- Modify: `backend/src/quantsim/trading/service.py`

**Interfaces:**
- Consumes: `QuoteEvent` from `selected_bus`.
- Produces: `MatchingEngine.match(quote, orders) -> list[Match]`.
- Produces: `TradingCoordinator.handle(event: MarketEvent) -> None`.
- Produces: fills preserving `source_id`, source timestamp, and received timestamp.

- [ ] **Step 1: Write failing matching tests**

```python
def test_limit_orders_use_price_time_priority_and_share_liquidity() -> None:
    matches = engine.match(quote(ask="100", ask_size="6"), [
        buy_limit("101", created_at=T1, quantity="4"),
        buy_limit("100", created_at=T0, quantity="4"),
    ])
    assert [(item.order_id, item.quantity, item.price) for item in matches] == [
        ("better-price", Decimal("4"), Decimal("100")),
        ("earlier-at-100", Decimal("2"), Decimal("100")),
    ]
```

- [ ] **Step 2: Write failing settlement tests**

```python
async def test_partial_then_full_fill_updates_cash_position_and_source() -> None:
    await coordinator.handle(quote(source_id="primary-a", ask_size="4"))
    await coordinator.handle(quote(source_id="backup-b", ask_size="6"))
    order = service.get_order(ORDER_ID)
    position = service.get_position("paper-usd", "US", "AAPL")
    assert order.status is OrderStatus.FILLED
    assert position.quantity == Decimal("10")
    assert [fill.source_id for fill in service.list_fills()] == ["primary-a", "backup-b"]
```

- [ ] **Step 3: Verify matching tests fail**

Run: `cd backend && uv run pytest tests/unit/trading/test_matching.py tests/unit/trading/test_settlement.py -q`  
Expected: missing matching/coordinator symbols.

- [ ] **Step 4: Implement matching and settlement**

Only Quote events update tradable prices. Sort buys by descending limit price then creation time; sort sells by ascending limit price then creation time. Deduct matched quantity from the Quote side once across all eligible orders. Under the repository lock, create fills, apply order fills, settle cash/frozen cash or position/frozen quantity, append ledger entries, and update average cost and realized P&L.

- [ ] **Step 5: Verify trading domain regression**

Run: `cd backend && uv run pytest tests/unit/trading -q`  
Expected: all trading tests pass.

- [ ] **Step 6: Commit**

```bash
git add backend/src/quantsim/trading backend/tests/unit/trading
git commit -m "feat: match and settle simulated orders"
```

### Task 5: REST, WebSocket, and Storage Schema

**Files:**
- Create: `backend/src/quantsim/api/trading_router.py`
- Create: `backend/src/quantsim/api/trading_schemas.py`
- Create: `backend/tests/unit/api/test_trading.py`
- Modify: `backend/src/quantsim/api/dependencies.py`
- Modify: `backend/src/quantsim/api/errors.py`
- Modify: `backend/src/quantsim/api/websocket.py`
- Modify: `backend/src/quantsim/main.py`
- Modify: `backend/src/quantsim/storage/schema.sql`

**Interfaces:**
- Consumes: `TradingService`, `TradingCoordinator`, and `TradingEvent`.
- Produces: all REST and WebSocket contracts in design sections 11 and 12.

- [ ] **Step 1: Write failing API tests**

```python
def test_default_accounts_and_order_lifecycle(client) -> None:
    accounts = client.get("/api/trading/accounts").json()
    assert {item["currency"] for item in accounts} == {"USD", "CNY"}
    created = client.post("/api/trading/orders", json={
        "client_request_id": "request-1", "account_id": "paper-usd",
        "market": "US", "symbol": "AAPL", "side": "BUY",
        "order_type": "LIMIT", "quantity": "10", "limit_price": "100"
    })
    assert created.status_code == 201
    assert client.post(f"/api/trading/orders/{created.json()['order_id']}/cancel").status_code == 200
```

- [ ] **Step 2: Verify API tests fail**

Run: `cd backend && uv run pytest tests/unit/api/test_trading.py -q`  
Expected: trading endpoints return 404.

- [ ] **Step 3: Wire services and endpoints**

Build one trading repository/service/coordinator in `build_services()`, subscribe the coordinator to `selected_bus`, include the trading router, map `TradingError` to its status and stable uppercase code, and let WebSocket queue generic Pydantic event envelopes.

- [ ] **Step 4: Add ClickHouse tables**

Add the six tables named in the design with UTC timestamps, Decimal monetary columns, account/market/symbol ordering keys, and `source_id` plus source timestamps on fills.

- [ ] **Step 5: Verify backend**

Run: `cd backend && uv run ruff check . && uv run pytest tests/unit -q`  
Expected: lint passes and all backend tests pass.

- [ ] **Step 6: Commit**

```bash
git add backend
git commit -m "feat: expose simulated trading API"
```

### Task 6: Web Trading Workbench

**Files:**
- Create: `frontend/src/api/trading-types.ts`
- Create: `frontend/src/views/TradingView.vue`
- Create: `frontend/tests/trading.test.ts`
- Modify: `frontend/src/stores/platform.ts`
- Modify: `frontend/src/router/index.ts`
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/styles.css`

**Interfaces:**
- Consumes: Task 5 REST and WebSocket contracts.
- Produces: `/trading` workbench and store actions `loadTrading()`, `submitOrder()`, and `cancelOrder()`.

- [ ] **Step 1: Write failing store tests**

```typescript
it("loads both currency accounts and submits a limit order", async () => {
  const store = usePlatformStore()
  store.request = vi.fn()
    .mockResolvedValueOnce([{ account_id: "paper-usd", currency: "USD" }, { account_id: "paper-cny", currency: "CNY" }])
    .mockResolvedValueOnce([])
    .mockResolvedValueOnce([])
    .mockResolvedValueOnce([])
  await store.loadTrading()
  expect(store.tradingAccounts.map((item) => item.currency)).toEqual(["USD", "CNY"])
})
```

- [ ] **Step 2: Verify frontend tests fail**

Run: `cd frontend && pnpm test -- trading.test.ts`  
Expected: trading store state/actions do not exist.

- [ ] **Step 3: Implement types and store actions**

Add typed account/order/fill/position state. `loadTrading()` fetches the four collections in parallel; `submitOrder()` and `cancelOrder()` call REST then reload. Trading WebSocket event types trigger a debounced reload while market envelopes continue updating quotes.

- [ ] **Step 4: Implement the workbench**

Render account switcher, warning banner, selected quote/source, BUY/SELL and MARKET/LIMIT controls, balances, and tabbed positions/orders/fills. Disable submission without a quote for MARKET orders, hide limit price for MARKET, confirm cancellation, and display API errors through Naive UI messages.

- [ ] **Step 5: Verify frontend**

Run: `cd frontend && pnpm lint && pnpm test && pnpm build`  
Expected: lint, all Vitest tests, type checking, and Vite production build pass.

- [ ] **Step 6: Commit**

```bash
git add frontend
git commit -m "feat: add simulated trading workbench"
```

### Task 7: Acceptance Path and Documentation

**Files:**
- Modify: `e2e/platform.spec.ts`
- Create: `docs/simulated-trading.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: complete backend and frontend trading loop.
- Produces: operator documentation and browser acceptance coverage.

- [ ] **Step 1: Add Playwright acceptance test**

The test creates/starts a routed mock source, opens `/trading`, verifies USD and RMB account options, submits a limit buy, waits for an order/fill row, verifies balance and position changes, submits a non-marketable order, cancels it, and verifies `CANCELLED`.

- [ ] **Step 2: Write operator documentation**

Document local backend/frontend startup, default account balances, source/routing prerequisites, order types, partial fills, cancellation, error codes, and the explicit absence of real order routing.

- [ ] **Step 3: Run final verification**

Run:

```bash
cd backend && uv run ruff check . && uv run pytest tests/unit -q
cd ../frontend && pnpm lint && pnpm test && pnpm build
cd ../e2e && pnpm test --list
git diff --check
```

Expected: all executable checks pass; Playwright lists the original platform tests plus the trading workflow. Full Playwright execution remains deferred when Docker/services are unavailable.

- [ ] **Step 4: Commit**

```bash
git add README.md docs/simulated-trading.md e2e/platform.spec.ts
git commit -m "docs: add simulated trading acceptance flow"
```
