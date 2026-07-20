# Trading Rules, Fees, and Risk Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add configurable US/CN market policies, deterministic fees and slippage, explainable order preview, and basic portfolio risk controls to the simulated-trading loop.

**Architecture:** Introduce a typed policy registry and a pure preview pipeline before order creation, then bind each accepted order to an immutable config snapshot used during fills. Keep rule evaluation, fee calculation, and risk calculation independent from FastAPI and the matching engine; the trading service coordinates them under its existing repository lock.

**Tech Stack:** Python 3.12, Pydantic 2, FastAPI, pytest, Vue 3, TypeScript, Pinia, Vitest, Playwright.

## Global Constraints

- All rules and fee values are simulation defaults, not claims about current broker or exchange schedules.
- Global defaults plus US/CN market overrides must be configurable at runtime.
- Existing orders bind to their creation-time config version; new config applies only to new orders.
- Every monetary, quantity, percentage, and fee calculation uses `Decimal`.
- Preview is read-only; formal submission repeats the same checks under the repository lock.
- CN is long-only, T+1, and 100-share buy lots; US is long-only and T+0.
- No real market-data adapter, broker integration, shorting, margin, PDT, calendar, or board-specific CN rules.
- Docker is not required for local unit, frontend, and build verification.

---

### Task 1: Policy Configuration and Versioned Registry

**Files:**
- Create: `backend/src/quantsim/trading/policy_config.py`
- Create: `backend/tests/unit/trading/test_policy_config.py`
- Modify: `backend/src/quantsim/trading/repository.py`

**Interfaces:**
- Produces: `FeeConfig`, `RiskConfig`, `MarketPolicyConfig`, `TradingPolicyConfig`, `TradingConfigAudit`, and `TradingPolicyRegistry`.
- Produces: `registry.effective(market) -> EffectiveMarketPolicy` and immutable `registry.snapshot(version, market)`.

- [ ] Write failing tests asserting version 1 CN/US defaults, market override merging, invalid exposure/cash-buffer sum rejection, audit creation, and retrieval of an old snapshot after version increment.
- [ ] Run `cd backend && uv run pytest tests/unit/trading/test_policy_config.py -q`; expect import failure for `policy_config`.
- [ ] Implement Pydantic configs with the exact defaults from the design, percentage bounds, deep-copy snapshots keyed by version, and audit entries containing before/after JSON-compatible dictionaries.
- [ ] Run the focused test and `uv run ruff check src/quantsim/trading tests/unit/trading`; expect all pass.
- [ ] Commit with `git commit -m "feat: add versioned trading policy config"`.

Core test:

```python
def test_existing_config_snapshot_survives_update() -> None:
    registry = TradingPolicyRegistry()
    original = registry.snapshot(1, Market.CN)
    registry.update_market(Market.CN, {"slippage_bps": "5"})
    assert original.slippage_bps == Decimal("2")
    assert registry.effective(Market.CN).slippage_bps == Decimal("5")
```

### Task 2: Market Rules and Settlement Rollover

**Files:**
- Create: `backend/src/quantsim/trading/policies.py`
- Create: `backend/tests/unit/trading/test_market_policies.py`
- Modify: `backend/src/quantsim/trading/models.py`
- Modify: `backend/src/quantsim/trading/service.py`
- Modify: `backend/src/quantsim/trading/errors.py`

**Interfaces:**
- Produces: `PolicyCheck`, `PolicyStatus`, `OrderPolicyContext`, and `MarketRulePipeline.evaluate(context)`.
- Produces: `TradingService.rollover(market, settlement_date, request_id)`.

- [ ] Write failing tests for CN 100-share buys, complete odd-lot liquidation, T+1 rejection, rollover availability, CN price-limit boundaries/skip-without-reference, and US T+0.
- [ ] Run `cd backend && uv run pytest tests/unit/trading/test_market_policies.py -q`; expect missing policy types.
- [ ] Add `settled_quantity`, `unsettled_quantity`, and `last_settlement_date` to Position while preserving computed available quantity compatibility.
- [ ] Implement independent rules returning PASS/FAIL/SKIP with stable codes `CN_BUY_LOT_SIZE`, `CN_SELL_LOT_SIZE`, `CN_T_PLUS_ONE`, and `CN_PRICE_LIMIT`.
- [ ] Make CN buy fills increase unsettled quantity, US fills settled quantity, and rollover atomically move unsettled to settled with request-id idempotency.
- [ ] Run all trading tests and Ruff; expect all pass.
- [ ] Commit with `git commit -m "feat: add market trading rules"`.

Core test:

```python
def test_cn_same_day_buy_is_not_sellable_until_rollover() -> None:
    position = cn_position(settled="0", unsettled="100")
    assert evaluate_sell(position, "100").code == "CN_T_PLUS_ONE"
    rolled = rollover_position(position, date(2026, 7, 21))
    assert rolled.available_quantity == Decimal("100")
```

### Task 3: Fee, Slippage, and Fill Settlement

**Files:**
- Create: `backend/src/quantsim/trading/costs.py`
- Create: `backend/tests/unit/trading/test_costs.py`
- Modify: `backend/src/quantsim/trading/models.py`
- Modify: `backend/src/quantsim/trading/service.py`
- Modify: `backend/src/quantsim/storage/schema.sql`

**Interfaces:**
- Produces: `FeeBreakdown`, `CostCalculator.execution_price()`, and `CostCalculator.fees()`.
- Extends Fill with `raw_price`, fee fields, slippage, and config version.

- [ ] Write failing tests for two-bps buy/sell slippage, CN minimum commission, sell-only stamp duty, bilateral transfer fee, US per-share minimum commission, and net cash settlement.
- [ ] Run `cd backend && uv run pytest tests/unit/trading/test_costs.py -q`; expect missing costs module.
- [ ] Implement `ROUND_HALF_UP` price/fee quantization and pure fee formulas from the design.
- [ ] Bind orders to config version/snapshot and use it for every partial fill; reserve configured fees and release the unused difference on fill/cancel.
- [ ] Extend ClickHouse order/fill/ledger columns without renaming existing tables.
- [ ] Run all trading tests and Ruff; expect all pass.
- [ ] Commit with `git commit -m "feat: settle simulated trading costs"`.

Core test:

```python
def test_cn_sell_fee_breakdown() -> None:
    fees = calculator.cn_fees(side=OrderSide.SELL, quantity=D("1000"), price=D("10"))
    assert fees.commission == D("5.00")
    assert fees.stamp_duty == D("5.00")
    assert fees.transfer_fee == D("0.10")
    assert fees.total_fee == D("10.10")
```

### Task 4: Risk Pipeline, Preview, and Rejection Audit

**Files:**
- Create: `backend/src/quantsim/trading/risk.py`
- Create: `backend/tests/unit/trading/test_risk.py`
- Create: `backend/tests/unit/trading/test_preview.py`
- Modify: `backend/src/quantsim/trading/models.py`
- Modify: `backend/src/quantsim/trading/repository.py`
- Modify: `backend/src/quantsim/trading/service.py`

**Interfaces:**
- Produces: `OrderPreview`, `TradingService.preview_order(command)`, and `RejectedOrderAudit`.
- Produces stable failures `ORDER_NOTIONAL_LIMIT`, `SYMBOL_POSITION_LIMIT`, `TOTAL_EXPOSURE_LIMIT`, and `CASH_BUFFER_LIMIT`.

- [ ] Write failing boundary tests for all four risk limits, disabled rules, sell exemptions, and preview with estimated price/fees/frozen cash.
- [ ] Write a failing equivalence test proving preview and formal submit expose identical failed checks and rejected submit does not mutate account/orders/positions.
- [ ] Run focused tests; expect missing risk and preview interfaces.
- [ ] Implement pure projected-portfolio calculations and compose common, market, and risk checks into one preview.
- [ ] Formal submit reruns preview while locked; failures append rejection audit and raise `OrderPolicyRejected` carrying all checks.
- [ ] Run all trading tests and Ruff; expect all pass.
- [ ] Commit with `git commit -m "feat: add order preview and risk controls"`.

Core test:

```python
async def test_rejected_submit_has_no_financial_side_effects() -> None:
    before = service.get_account("paper-cny")
    preview = service.preview_order(over_limit_order())
    with pytest.raises(OrderPolicyRejected) as caught:
        await service.submit_order(over_limit_order())
    assert caught.value.checks == preview.failed_checks
    assert service.get_account("paper-cny") == before
    assert service.list_orders() == []
```

### Task 5: Trading Policy API and WebSocket

**Files:**
- Modify: `backend/src/quantsim/api/trading_router.py`
- Modify: `backend/src/quantsim/api/trading_schemas.py`
- Modify: `backend/src/quantsim/api/dependencies.py`
- Modify: `backend/src/quantsim/api/errors.py`
- Modify: `backend/src/quantsim/api/websocket.py`
- Create: `backend/tests/unit/api/test_trading_policy.py`

**Interfaces:**
- Produces the preview, rollover, config, audit, and rejection endpoints from design section 10.
- Produces `trading_config_updated`, `order_rejected`, and `settlement_rolled` WebSocket envelopes.

- [ ] Write failing API tests for preview, CN rejected lot, config patch/version, audit, rollover, and rejection list.
- [ ] Write failing WebSocket tests for rejection and configuration events.
- [ ] Run focused API tests; expect 404 responses.
- [ ] Wire registry into application services, add typed request schemas, map policy rejection to HTTP 422 with `checks` in the error payload, and publish all new events.
- [ ] Run the complete backend suite and Ruff; expect all pass.
- [ ] Commit with `git commit -m "feat: expose trading policy API"`.

### Task 6: Trading Preview and Policy Configuration Web UI

**Files:**
- Modify: `frontend/src/api/trading-types.ts`
- Modify: `frontend/src/stores/platform.ts`
- Modify: `frontend/src/views/TradingView.vue`
- Create: `frontend/src/views/TradingPolicyView.vue`
- Modify: `frontend/src/router/index.ts`
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/styles.css`
- Create: `frontend/tests/trading-policy.test.ts`

**Interfaces:**
- Produces store actions `previewOrder()`, `loadTradingPolicy()`, `saveTradingPolicy()`, and `rolloverSettlement()`.
- Produces `/trading-policy`.

- [ ] Write failing store tests for preview, config validation/save, and rollover reload.
- [ ] Run `cd frontend && pnpm test`; expect missing actions.
- [ ] Add API types/state/actions and refresh trading state for new WebSocket event types.
- [ ] Add debounced preview to the order form, show each check and cost field, disable submit on failures, and show settled/unsettled positions plus fill fees.
- [ ] Build the US/CN policy page with fee, slippage, lot/T+1, price-limit, four risk controls, version, audit, rejection table, and simulation disclaimer.
- [ ] Run `pnpm lint && pnpm test && pnpm build`; expect all pass.
- [ ] Commit with `git commit -m "feat: add trading policy controls"`.

### Task 7: Acceptance and Documentation

**Files:**
- Modify: `e2e/platform.spec.ts`
- Create: `docs/trading-rules-fees-risk.md`
- Modify: `README.md`

**Interfaces:**
- Produces the complete fourth-stage operator guide and browser acceptance path.

- [ ] Add a Playwright test covering CN odd-lot rejection, valid lot fill, T+1 rejection, rollover, fee display, changed risk threshold, and US T+0.
- [ ] Document simulation defaults, formulas, config version behavior, rollover, error codes, and non-equivalence to real exchange/broker rules.
- [ ] Run:

```powershell
cd backend
uv run ruff check .
uv run pytest tests/unit -q
cd ..\frontend
pnpm lint
pnpm test
pnpm build
cd ..\e2e
pnpm test --list
cd ..
git diff --check
```

- [ ] Confirm every command exits 0; if Docker/services remain unavailable, report full browser execution as deferred rather than passed.
- [ ] Commit with `git commit -m "docs: add trading policy operations"`.
