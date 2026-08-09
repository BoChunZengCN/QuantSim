# Persistent Trading and Audit Trail Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist the complete local simulated-trading lifecycle across restarts and expose portfolio valuation, audit traces, CSV export, recovery controls, and backup operations through the API and Web UI.

**Architecture:** Keep the existing trading domain service and introduce a SQLite-backed repository with explicit transaction boundaries. Store mutable current state separately from append-only fills, cash/position ledgers, market snapshots, and audit events; derive portfolio summaries and daily snapshots through a dedicated valuation service. All domain-facing persistence is hidden behind focused repository interfaces so ClickHouse can be added later as an analytical sink.

**Tech Stack:** Python 3.12, FastAPI, Pydantic v2, stdlib `sqlite3`, Vue 3, Pinia, TypeScript, Vitest, Playwright, pnpm.

## Global Constraints

- Personal local single-machine use; Docker must not be required for normal development.
- SQLite is the authoritative store, defaulting to `data/quantsim.db`; the path is configurable.
- Existing USD and RMB accounts are created only when the database has no accounts.
- Restart restores accounts, positions, orders, fills, policy state, latest quotes, and simulator continuity.
- Open orders restore as `RECOVERY_PENDING` and cannot match until the user resumes them.
- Audit, cash ledger, position ledger, fills, and market snapshots are append-only through business APIs.
- A single business mutation and all of its ledger/audit records commit or roll back together.
- USD and RMB remain isolated; no currency conversion is introduced.
- Daily valuation dates use `America/New_York` for US and `Asia/Shanghai` for CN.
- Web data deletion and one-click reset are out of scope.
- Tests must use temporary SQLite files and must never touch the personal database.

---

## File Structure

### Backend files to create

- `backend/src/quantsim/persistence/database.py` — connection factory, migration runner, retry policy, transaction context, online backup.
- `backend/src/quantsim/persistence/migrations.py` — ordered SQL migrations and schema version metadata.
- `backend/src/quantsim/persistence/models.py` — audit, cash/position ledger, daily snapshot, persistence status, and recovery models.
- `backend/src/quantsim/persistence/repository.py` — SQLite trading state hydration and atomic persistence operations.
- `backend/src/quantsim/persistence/audit.py` — filtered audit/trace reads and CSV row streaming.
- `backend/src/quantsim/portfolio/service.py` — mark-to-market calculations and daily snapshot upserts.
- `backend/src/quantsim/api/portfolio_router.py` — portfolio summary, positions, and daily snapshot endpoints.
- `backend/src/quantsim/api/audit_router.py` — audit query, trace, and CSV export endpoints.
- `backend/src/quantsim/api/system_router.py` — persistence status and backup endpoints.
- Focused tests under `backend/tests/unit/persistence/` and `backend/tests/unit/portfolio/`.

### Backend files to modify

- `backend/src/quantsim/shared/config.py` — configurable database and backup paths.
- `backend/src/quantsim/api/dependencies.py` — construct SQLite services and hydrate trading state.
- `backend/src/quantsim/main.py` — application lifecycle and new routers.
- `backend/src/quantsim/trading/models.py` — recovery status and trace fields.
- `backend/src/quantsim/trading/repository.py` — repository protocol plus in-memory test implementation compatibility.
- `backend/src/quantsim/trading/service.py` — atomic mutation calls, audit/ledger creation, recovery gating.
- `backend/src/quantsim/trading/coordinator.py` — persist quotes and invoke valuation after quote processing.
- `backend/src/quantsim/market_data/simulator.py` — export/import deterministic continuation state.
- `backend/src/quantsim/api/trading_router.py` and `trading_schemas.py` — recovery endpoint.

### Frontend files to create

- `frontend/src/api/persistence-types.ts` — portfolio, audit, trace, and persistence API types.
- `frontend/src/views/PortfolioView.vue` — account summary, holdings, and daily net-value table/curve.
- `frontend/src/views/AuditView.vue` — filters, event table, trace timeline, CSV action.
- `frontend/src/views/PersistenceView.vue` — database status, backup, and pending-order recovery.
- `frontend/tests/portfolio.test.ts`, `audit.test.ts`, `persistence.test.ts`.

### Frontend files to modify

- `frontend/src/stores/platform.ts` — state and actions for new endpoints.
- `frontend/src/router/index.ts` — new routes.
- `frontend/src/App.vue` — navigation entries.
- `frontend/src/styles.css` — reusable timeline, metric, status, and responsive table styles.
- `e2e/platform.spec.ts` — restart persistence, audit trace, and backup acceptance flow.

---

### Task 1: SQLite foundation and schema migrations

**Files:**
- Create: `backend/src/quantsim/persistence/__init__.py`
- Create: `backend/src/quantsim/persistence/models.py`
- Create: `backend/src/quantsim/persistence/migrations.py`
- Create: `backend/src/quantsim/persistence/database.py`
- Modify: `backend/src/quantsim/shared/config.py`
- Test: `backend/tests/unit/persistence/test_database.py`

**Interfaces:**
- Produces: `Database(path: Path, backup_dir: Path)`, `Database.transaction()`, `Database.connect()`, `Database.migrate() -> int`, `Database.backup() -> Path`, `Database.status() -> PersistenceStatus`.
- Produces: `Settings.database_path: Path`, `Settings.backup_dir: Path`.

- [ ] **Step 1: Write migration and backup tests**

```python
def test_migrate_is_idempotent(tmp_path):
    database = Database(tmp_path / "quantsim.db", tmp_path / "backups")
    assert database.migrate() == LATEST_SCHEMA_VERSION
    assert database.migrate() == LATEST_SCHEMA_VERSION
    with database.connect() as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert {"accounts", "orders", "fills", "audit_events", "daily_account_snapshots"} <= tables


def test_backup_creates_readable_copy(tmp_path):
    database = Database(tmp_path / "quantsim.db", tmp_path / "backups")
    database.migrate()
    backup = database.backup()
    with sqlite3.connect(backup) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
```

- [ ] **Step 2: Run the focused test and confirm it fails**

Run: `cd backend && uv run pytest tests/unit/persistence/test_database.py -q`  
Expected: FAIL because `quantsim.persistence.database` does not exist.

- [ ] **Step 3: Implement the ordered schema and database wrapper**

Define migrations as `tuple[Migration, ...]`, where `Migration` has `version: int` and `sql: str`. Version 1 creates `accounts`, `positions`, `orders`, `fills`, `cash_ledger`, `position_ledger`, `latest_quotes`, `simulator_states`, `market_snapshots`, `audit_events`, `daily_account_snapshots`, `policy_snapshots`, and indexes for account/date, order, symbol, trace, and event filters. Enable `foreign_keys`, WAL, a 5-second busy timeout, and use `BEGIN IMMEDIATE` for writes.

```python
@contextmanager
def transaction(self) -> Iterator[sqlite3.Connection]:
    connection = self.connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
```

Add settings:

```python
database_path: Path = Path("data/quantsim.db")
backup_dir: Path = Path("data/backups")
```

- [ ] **Step 4: Run focused tests and schema integrity checks**

Run: `cd backend && uv run pytest tests/unit/persistence/test_database.py -q`  
Expected: PASS.  
Run: `cd backend && uv run ruff check src/quantsim/persistence tests/unit/persistence`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/quantsim/persistence backend/src/quantsim/shared/config.py backend/tests/unit/persistence
git commit -m "feat: add SQLite persistence foundation"
```

### Task 2: Persistent trading repository and restart hydration

**Files:**
- Create: `backend/src/quantsim/persistence/repository.py`
- Create: `backend/src/quantsim/persistence/codec.py`
- Modify: `backend/src/quantsim/trading/repository.py`
- Modify: `backend/src/quantsim/trading/models.py`
- Modify: `backend/src/quantsim/api/dependencies.py`
- Test: `backend/tests/unit/persistence/test_trading_repository.py`
- Test: `backend/tests/unit/persistence/test_restart.py`

**Interfaces:**
- Consumes: `Database.transaction()` from Task 1.
- Produces: `TradingRepository` protocol and `SqliteTradingRepository(database)`.
- Produces: `SqliteTradingRepository.hydrate() -> TradingState`, `save_account`, `save_order`, `save_position`, `append_fill`, `save_quote`, and `transaction`.
- Produces: `OrderRecoveryStatus = ACTIVE | RECOVERY_PENDING` on orders.

- [ ] **Step 1: Write restart and default-account tests**

```python
def test_restart_restores_state_without_reseeding(tmp_path):
    first = build_services(Settings(database_path=tmp_path / "db.sqlite"))
    assert {item.account_id for item in first.trading.list_accounts()} == {
        "paper-usd", "paper-cny"
    }

    second = build_services(Settings(database_path=tmp_path / "db.sqlite"))
    assert {item.account_id for item in second.trading.list_accounts()} == {
        "paper-usd", "paper-cny"
    }
    assert len(second.trading.list_accounts()) == 2


def test_restart_marks_open_order_recovery_pending(tmp_path):
    services = seeded_services(tmp_path)
    order = submit_limit_order_that_stays_open(services)
    restarted = build_services(Settings(database_path=tmp_path / "db.sqlite"))
    restored = restarted.trading.get_order(order.order_id)
    assert restored.recovery_status is OrderRecoveryStatus.RECOVERY_PENDING
```

- [ ] **Step 2: Run tests to verify missing repository behavior**

Run: `cd backend && uv run pytest tests/unit/persistence/test_trading_repository.py tests/unit/persistence/test_restart.py -q`  
Expected: FAIL because SQLite hydration is not implemented.

- [ ] **Step 3: Introduce repository protocol and codecs**

Use JSON mode Pydantic serialization and explicit enum/Decimal/datetime decoding. The protocol exposes domain collections through methods rather than public dictionaries:

```python
class TradingRepository(Protocol):
    lock: asyncio.Lock
    def load_state(self) -> TradingState: ...
    def transaction(self) -> AbstractContextManager[TradingUnitOfWork]: ...
    def get_order_by_request_id(self, request_id: str) -> Order | None: ...
```

Keep `InMemoryTradingRepository` implementing the same protocol for focused domain unit tests.

- [ ] **Step 4: Implement SQLite hydration and default seeding guard**

`build_services(settings)` migrates the database, loads persisted state, creates both default accounts only when `accounts` is empty, and converts open/partially-filled orders to `RECOVERY_PENDING` in one transaction. Do not overwrite existing cash or positions.

- [ ] **Step 5: Verify repository and existing domain tests**

Run: `cd backend && uv run pytest tests/unit/persistence tests/unit/trading -q`  
Expected: PASS.  
Run: `cd backend && uv run ruff check .`  
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/quantsim/persistence backend/src/quantsim/trading backend/src/quantsim/api/dependencies.py backend/tests/unit/persistence
git commit -m "feat: restore simulated trading state from SQLite"
```

### Task 3: Atomic ledger and audit trail

**Files:**
- Create: `backend/src/quantsim/persistence/models.py`
- Create: `backend/src/quantsim/persistence/audit.py`
- Modify: `backend/src/quantsim/trading/service.py`
- Modify: `backend/src/quantsim/trading/policy_config.py`
- Modify: `backend/src/quantsim/api/trading_router.py`
- Test: `backend/tests/unit/persistence/test_atomic_trading.py`
- Test: `backend/tests/unit/persistence/test_audit.py`

**Interfaces:**
- Produces: `AuditEvent`, `CashLedgerEntry`, `PositionLedgerEntry`, `MarketSnapshot`, `AuditFilter`.
- Produces: `AuditRepository.list_events(filter, cursor, limit)`, `get_trace(trace_id)`, `stream_csv_rows(filter)`.
- Consumes: `request.state.request_id` as the trace seed for user-initiated mutations.

- [ ] **Step 1: Write audit completeness and rollback tests**

```python
async def test_fill_persists_one_atomic_trace(services):
    order = await services.trading.submit_order(valid_market_order(), trace_id="trace-1")
    await services.trading.process_quote(crossing_quote(), trace_id="trace-1")
    trace = services.audit.get_trace("trace-1")
    assert [event.event_type for event in trace] == [
        "ORDER_PREVIEWED", "CASH_FROZEN", "ORDER_CREATED",
        "ORDER_FILLED", "CASH_SETTLED", "POSITION_CHANGED",
    ]


async def test_ledger_failure_rolls_back_fill(services, monkeypatch):
    before = services.trading.get_account("paper-usd")
    monkeypatch.setattr(services.repository, "append_cash_ledger", failing_append)
    with pytest.raises(PersistenceWriteError):
        await services.trading.process_quote(crossing_quote())
    assert services.trading.get_account("paper-usd") == before
    assert services.trading.list_fills() == []
```

- [ ] **Step 2: Run tests and confirm atomicity is absent**

Run: `cd backend && uv run pytest tests/unit/persistence/test_atomic_trading.py tests/unit/persistence/test_audit.py -q`  
Expected: FAIL because audit/ledger persistence and transaction rollback are missing.

- [ ] **Step 3: Add immutable persistence models**

Define actor/result enums and frozen Pydantic models. Monetary fields remain `Decimal`; state diffs are `dict[str, JsonValue]`; timestamps are UTC-aware. Add database constraints preventing duplicate ledger IDs and duplicate fills.

- [ ] **Step 4: Refactor trading mutations around one unit of work**

Each mutating service method accepts `trace_id: str | None = None`, creates one if absent, and writes state plus ledgers/audit before committing. Policy updates, rejections, rollovers, order cancellation, and recovery actions use the same mechanism. Idempotent duplicate order submission returns the stored order without adding new ledger rows.

- [ ] **Step 5: Run persistence, trading, and API tests**

Run: `cd backend && uv run pytest tests/unit/persistence tests/unit/trading tests/unit/api/test_trading.py tests/unit/api/test_trading_policy.py -q`  
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/quantsim/persistence backend/src/quantsim/trading backend/src/quantsim/api/trading_router.py backend/tests/unit
git commit -m "feat: record atomic trading audit trails"
```

### Task 4: Continuous simulated quotes and recovery controls

**Files:**
- Modify: `backend/src/quantsim/market_data/simulator.py`
- Modify: `backend/src/quantsim/market_data/service.py`
- Modify: `backend/src/quantsim/trading/coordinator.py`
- Modify: `backend/src/quantsim/trading/service.py`
- Modify: `backend/src/quantsim/api/trading_router.py`
- Modify: `backend/src/quantsim/api/trading_schemas.py`
- Test: `backend/tests/unit/market_data/test_simulator_recovery.py`
- Test: `backend/tests/unit/trading/test_order_recovery.py`

**Interfaces:**
- Produces: `SimulatorState(source_id, config, symbols, source_status, sequence, last_prices, random_state, last_event_at)`.
- Produces: `MarketSimulator.export_state() -> SimulatorState`, `MarketSimulator.restore_state(state) -> None`.
- Produces: `TradingService.resume_recovered_orders(order_ids, trace_id) -> list[Order]`.

- [ ] **Step 1: Write deterministic continuation and recovery-gate tests**

```python
async def test_simulator_continues_same_sequence_after_restart():
    original = simulator(seed=17)
    await take_quotes(original, 3)
    state = original.export_state()
    expected = await take_quotes(original, 2)
    restored = simulator(seed=17)
    restored.restore_state(state)
    assert await take_quotes(restored, 2) == expected


async def test_pending_order_does_not_match_until_resumed(services):
    order = recovered_open_order(services)
    await services.trading.process_quote(crossing_quote())
    assert services.trading.get_order(order.order_id).filled_quantity == 0
    await services.trading.resume_recovered_orders([order.order_id], trace_id="resume-1")
    await services.trading.process_quote(crossing_quote())
    assert services.trading.get_order(order.order_id).status is OrderStatus.FILLED
```

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `cd backend && uv run pytest tests/unit/market_data/test_simulator_recovery.py tests/unit/trading/test_order_recovery.py -q`  
Expected: FAIL because simulator/recovery state is not persisted.

- [ ] **Step 3: Persist simulator state and latest quotes**

Serialize Python random state using JSON-safe nested lists, validate the source ID and seed on restore, and persist source configuration, subscriptions, lifecycle status, sequence, and prices after every emitted quote. `SourceService` recreates saved simulators and subscriptions during startup, but restores previously running sources in a paused state until normal startup completes. Invalid state pauses the source and appends `SIMULATOR_RECOVERY_FAILED`.

- [ ] **Step 4: Add order recovery endpoint**

```python
class OrderRecoveryResume(BaseModel):
    order_ids: list[str] = Field(min_length=1, max_length=100)


@router.post("/orders/recovery/resume")
async def resume_orders(body: OrderRecoveryResume, request: Request, app=Depends(services)):
    return await app.trading.resume_recovered_orders(
        body.order_ids, trace_id=request.state.request_id
    )
```

- [ ] **Step 5: Verify all market-data and trading tests**

Run: `cd backend && uv run pytest tests/unit/market_data tests/unit/trading -q`  
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/quantsim/market_data backend/src/quantsim/trading backend/src/quantsim/api backend/tests/unit
git commit -m "feat: continue simulated markets across restarts"
```

### Task 5: Portfolio valuation and daily snapshots

**Files:**
- Create: `backend/src/quantsim/portfolio/__init__.py`
- Create: `backend/src/quantsim/portfolio/models.py`
- Create: `backend/src/quantsim/portfolio/service.py`
- Create: `backend/src/quantsim/api/portfolio_router.py`
- Modify: `backend/src/quantsim/trading/coordinator.py`
- Modify: `backend/src/quantsim/main.py`
- Test: `backend/tests/unit/portfolio/test_valuation.py`
- Test: `backend/tests/unit/api/test_portfolio.py`

**Interfaces:**
- Produces: `PortfolioService.mark_to_market(quote) -> list[DailyAccountSnapshot]`.
- Produces: `PortfolioService.summary(account_id) -> PortfolioSummary`.
- Produces: `PortfolioService.positions(account_id) -> list[ValuedPosition]`.
- Produces: `PortfolioService.daily_snapshots(account_id, start, end) -> list[DailyAccountSnapshot]`.

- [ ] **Step 1: Write valuation, timezone, and API tests**

```python
def test_summary_separates_realized_and_unrealized_pnl(portfolio):
    summary = portfolio.summary("paper-usd")
    assert summary.cash == Decimal("9000")
    assert summary.market_value == Decimal("1200")
    assert summary.total_assets == Decimal("10200")
    assert summary.unrealized_pnl == Decimal("200")


def test_daily_snapshot_uses_market_local_date(portfolio):
    instant = datetime(2026, 7, 22, 1, 0, tzinfo=UTC)
    portfolio.mark_to_market(us_quote(instant))
    assert portfolio.daily_snapshots("paper-usd")[0].market_date == date(2026, 7, 21)
```

- [ ] **Step 2: Run tests and confirm missing valuation service**

Run: `cd backend && uv run pytest tests/unit/portfolio tests/unit/api/test_portfolio.py -q`  
Expected: FAIL because portfolio modules and routes do not exist.

- [ ] **Step 3: Implement Decimal valuation and snapshot upsert**

Calculate market value, unrealized P&L, realized P&L, fees, total assets, daily P&L, and cumulative return without converting through float. Upsert on `(account_id, market_date)` and retain a `valuation_complete` flag when any held symbol lacks a current quote.

- [ ] **Step 4: Add portfolio routes**

```python
router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

@router.get("/summary")
def summary(account_id: str, app=Depends(services)) -> PortfolioSummary:
    return app.portfolio.summary(account_id)
```

Add equivalent typed endpoints for positions and daily snapshots with inclusive optional date filters.

- [ ] **Step 5: Run portfolio and regression tests**

Run: `cd backend && uv run pytest tests/unit/portfolio tests/unit/api -q`  
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/quantsim/portfolio backend/src/quantsim/api backend/src/quantsim/main.py backend/tests/unit
git commit -m "feat: add persistent portfolio valuation"
```

### Task 6: Audit queries, CSV exports, persistence status, and backup API

**Files:**
- Create: `backend/src/quantsim/api/audit_router.py`
- Create: `backend/src/quantsim/api/system_router.py`
- Create: `backend/src/quantsim/api/export_router.py`
- Modify: `backend/src/quantsim/main.py`
- Test: `backend/tests/unit/api/test_audit.py`
- Test: `backend/tests/unit/api/test_exports.py`
- Test: `backend/tests/unit/api/test_persistence.py`

**Interfaces:**
- Consumes: `AuditRepository` and `Database`.
- Produces: filtered `/api/audit/events`, `/api/audit/traces/{trace_id}`, `/api/exports/audit.csv`, `/api/exports/ledger.csv`, `/api/system/persistence`, `/api/system/backup`.

- [ ] **Step 1: Write query, streaming, and backup endpoint tests**

```python
def test_audit_filters_by_account_symbol_and_result(client):
    response = client.get(
        "/api/audit/events?account_id=paper-usd&symbol=AAPL&result=SUCCESS&limit=50"
    )
    assert response.status_code == 200
    assert all(item["account_id"] == "paper-usd" for item in response.json()["items"])


def test_audit_export_is_csv(client):
    response = client.get("/api/exports/audit.csv?account_id=paper-usd")
    assert response.headers["content-type"].startswith("text/csv")
    assert response.text.splitlines()[0].startswith("occurred_at,trace_id,event_type")
```

- [ ] **Step 2: Run API tests and confirm routes are absent**

Run: `cd backend && uv run pytest tests/unit/api/test_audit.py tests/unit/api/test_exports.py tests/unit/api/test_persistence.py -q`  
Expected: FAIL with 404 responses.

- [ ] **Step 3: Implement stable filtered queries and streaming CSV**

Use `(occurred_at DESC, audit_id DESC)` ordering and an opaque base64 cursor containing both fields. Reject limits outside 1–500. Build CSV using a generator and `StreamingResponse`; quote JSON fields with Python's `csv.writer` and never load the full result set.

- [ ] **Step 4: Implement persistence status and online backup**

Return database path, schema version, write availability, file size, last backup timestamp, and pending recovery order count. `POST /api/system/backup` calls SQLite online backup, writes a success/failure audit event, and returns the generated path and size.

- [ ] **Step 5: Run API and full backend verification**

Run: `cd backend && uv run pytest tests/unit/api tests/unit/persistence tests/unit/portfolio -q`  
Expected: PASS.  
Run: `cd backend && uv run ruff check .`  
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/quantsim/api backend/src/quantsim/persistence backend/src/quantsim/main.py backend/tests/unit/api
git commit -m "feat: expose audit export and backup APIs"
```

### Task 7: Portfolio, audit, and persistence Web pages

**Files:**
- Create: `frontend/src/api/persistence-types.ts`
- Create: `frontend/src/views/PortfolioView.vue`
- Create: `frontend/src/views/AuditView.vue`
- Create: `frontend/src/views/PersistenceView.vue`
- Modify: `frontend/src/stores/platform.ts`
- Modify: `frontend/src/router/index.ts`
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/styles.css`
- Test: `frontend/tests/portfolio.test.ts`
- Test: `frontend/tests/audit.test.ts`
- Test: `frontend/tests/persistence.test.ts`

**Interfaces:**
- Consumes: Task 5 and 6 JSON APIs.
- Produces: Pinia actions `loadPortfolio`, `loadAuditEvents`, `loadTrace`, `loadPersistence`, `backupNow`, `resumeRecoveredOrders`.
- Produces: routes `/portfolio`, `/audit`, `/persistence`.

- [ ] **Step 1: Write page behavior tests with mocked API responses**

```ts
it("renders account valuation and holding pnl", async () => {
  mockApi({ total_assets: "10200", cumulative_pnl: "200", positions: [aaplPosition] })
  const wrapper = mount(PortfolioView, appOptions())
  await flushPromises()
  expect(wrapper.text()).toContain("10,200")
  expect(wrapper.text()).toContain("AAPL")
  expect(wrapper.text()).toContain("+200")
})

it("opens an audit trace timeline", async () => {
  const wrapper = mount(AuditView, appOptions())
  await wrapper.get("[data-testid='trace-row-trace-1']").trigger("click")
  await flushPromises()
  expect(wrapper.findAll("[data-testid='trace-event']")).toHaveLength(6)
})
```

- [ ] **Step 2: Run tests and confirm views are missing**

Run: `cd frontend && pnpm test -- portfolio.test.ts audit.test.ts persistence.test.ts`  
Expected: FAIL because the new views/types/actions do not exist.

- [ ] **Step 3: Add typed store state and actions**

Keep filter state local to `AuditView`; store only loaded items and active trace. Download CSV through an object URL and revoke it after triggering the browser download. After backup or recovery, reload persistence and trading state.

- [ ] **Step 4: Implement responsive pages and navigation**

`PortfolioView` provides account tabs, five metric cards, holdings table, and daily net-value table with a lightweight SVG polyline derived from snapshot values. `AuditView` provides filters, a paged table, trace timeline, and CSV action. `PersistenceView` shows health/status, backup action, and explicit-checkbox selection for pending orders before resume.

- [ ] **Step 5: Run frontend checks**

Run: `cd frontend && pnpm test`  
Expected: PASS.  
Run: `cd frontend && pnpm lint && pnpm build`  
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add frontend/src frontend/tests
git commit -m "feat: add portfolio and audit workspaces"
```

### Task 8: Restart acceptance flow and operating documentation

**Files:**
- Modify: `e2e/platform.spec.ts`
- Create: `docs/trading-persistence-audit.md`
- Modify: `README.md`
- Modify: `.env.example`
- Modify: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: all prior tasks.
- Produces: reproducible user operations and CI acceptance coverage.

- [ ] **Step 1: Add API-backed and Web E2E scenarios**

```ts
test("persistent account exposes valuation and audit trace", async ({ page }) => {
  await seedAndFillUsdOrder(page.request)
  await page.goto("/portfolio")
  await expect(page.getByText("AAPL")).toBeVisible()
  await page.goto("/audit")
  await page.getByLabel("标的").fill("AAPL")
  await page.getByRole("button", { name: "查询" }).click()
  await page.getByRole("button", { name: "查看追踪" }).first().click()
  await expect(page.getByText("ORDER_FILLED")).toBeVisible()
})
```

Add a backend restart integration test in CI: start API against a temporary database, seed/fill an order, stop API, restart with the same database, and assert the account/position/trace endpoints return the same IDs and values.

- [ ] **Step 2: Run Playwright discovery and local non-Docker checks**

Run: `cd e2e && pnpm test --list`  
Expected: all existing and new scenarios are listed.  
Run: `cd backend && uv run pytest tests/unit -q`  
Expected: PASS.  
Run: `cd frontend && pnpm test && pnpm lint && pnpm build`  
Expected: PASS.

- [ ] **Step 3: Document daily use, backup, recovery, and paths**

Document first start, existing-database start, daily portfolio review, add/sell after multiple days, pending-order recovery, audit filters, CSV export, manual backup, environment variables, and the rule that deleting `data/quantsim.db` permanently loses unbacked-up history.

- [ ] **Step 4: Run complete CI-equivalent verification**

Run: `git diff --check`  
Expected: no output.  
Run: `cd backend && uv run ruff check . && uv run pytest tests/unit -q`  
Expected: PASS.  
Run: `cd frontend && pnpm lint && pnpm test && pnpm build`  
Expected: PASS.  
When Docker is available, run: `docker compose up -d --build && cd e2e && pnpm test`  
Expected: PASS, including restart persistence and Web audit flow.

- [ ] **Step 5: Commit**

```bash
git add README.md .env.example .github/workflows/ci.yml docs/trading-persistence-audit.md e2e/platform.spec.ts
git commit -m "docs: add persistent trading operations"
```

## Final Verification

- [ ] Run `git status --short` and confirm only intended changes exist.
- [ ] Run backend Ruff and the full backend unit suite.
- [ ] Run frontend lint, unit tests, type-aware production build.
- [ ] Run Playwright discovery locally; run full Playwright through GitHub CI or Docker when available.
- [ ] Confirm a clean restart preserves account IDs, balances, positions, orders, fills, trace IDs, latest simulated prices, and daily snapshots.
- [ ] Confirm all commits are pushed and the GitHub Actions workflow completes successfully.
