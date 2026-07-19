# QuantSim Data Platform Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a locally operated QuantSim v1 that generates deterministic mock market data, transports and stores it, measures its quality, and exposes an interactive Web UI.

**Architecture:** Use a FastAPI modular monolith with explicit `market_data`, `streaming`, `storage`, `monitoring`, `api`, and `shared` boundaries. Redpanda carries normalized events, ClickHouse stores history and audit events, Redis stores reconstructible hot state, and Vue 3 consumes REST and WebSocket APIs.

**Tech Stack:** Python 3.12, FastAPI, Pydantic 2, pytest, Redpanda/Kafka API, ClickHouse, Redis, Vue 3, TypeScript, Vite, Pinia, Naive UI, Vitest, Playwright, Docker Compose.

## Global Constraints

- The product is for one local user; do not add authentication, multitenancy, or Kubernetes.
- V1 uses only deterministic mock market data; no external market-data API or credentials.
- Persist timestamps in UTC and display them in the browser's local timezone.
- Persist prices and quantities with decimal fixed-point semantics.
- Keep infrastructure adapters replaceable and keep third-party SDK types out of domain models.
- Build behavior with TDD and keep unit tests independent of running infrastructure.
- Do not implement trading, accounts, orders, strategies, replay, or AI.

---

## File Structure

```text
QuantSim/
├── .env.example
├── .gitignore
├── README.md
├── compose.yaml
├── Makefile
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── src/quantsim/
│   │   ├── main.py
│   │   ├── shared/{config.py,errors.py,logging.py}
│   │   ├── market_data/{models.py,ports.py,simulator.py,service.py}
│   │   ├── streaming/{ports.py,kafka.py,topics.py}
│   │   ├── storage/{ports.py,memory.py,redis.py,clickhouse.py}
│   │   ├── monitoring/{models.py,quality.py}
│   │   └── api/{dependencies.py,errors.py,router.py,schemas.py,websocket.py}
│   └── tests/
│       ├── unit/
│       └── integration/
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   ├── vite.config.ts
│   ├── src/
│   │   ├── api/{client.ts,types.ts}
│   │   ├── stores/platform.ts
│   │   ├── router/index.ts
│   │   ├── views/{OverviewView.vue,MarketView.vue,SourcesView.vue,QualityView.vue,EventsView.vue}
│   │   ├── App.vue
│   │   └── main.ts
│   └── tests/
└── e2e/
    ├── package.json
    ├── playwright.config.ts
    └── platform.spec.ts
```

The domain and application behavior live in `backend/src/quantsim`; concrete Redpanda, Redis, and ClickHouse clients implement ports at the outer edge. The in-memory adapters are first-class test and development fallbacks, not a second domain implementation.

---

### Task 1: Repository and Application Skeleton

**Files:**
- Create: `.gitignore`
- Create: `.env.example`
- Create: `README.md`
- Create: `backend/pyproject.toml`
- Create: `backend/src/quantsim/__init__.py`
- Create: `backend/src/quantsim/main.py`
- Create: `backend/src/quantsim/shared/config.py`
- Create: `backend/tests/unit/test_health.py`

**Interfaces:**
- Produces: `create_app(settings: Settings | None = None) -> FastAPI`
- Produces: `Settings` containing application and infrastructure connection settings.

- [ ] **Step 1: Write the failing health test**

```python
from fastapi.testclient import TestClient
from quantsim.main import create_app


def test_health_reports_application_ready() -> None:
    response = TestClient(create_app()).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "quantsim-api"}
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `cd backend && uv run pytest tests/unit/test_health.py -v`

Expected: FAIL because `quantsim.main` does not exist.

- [ ] **Step 3: Add the minimal Python project and application factory**

```toml
# backend/pyproject.toml
[project]
name = "quantsim"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "fastapi>=0.116,<1",
  "pydantic-settings>=2.10,<3",
  "uvicorn[standard]>=0.35,<1",
]

[dependency-groups]
dev = ["httpx>=0.28,<1", "pytest>=8.4,<9", "pytest-asyncio>=1.1,<2", "ruff>=0.12,<1"]

[tool.pytest.ini_options]
pythonpath = ["src"]
asyncio_mode = "auto"

[tool.ruff]
line-length = 100
```

```python
# backend/src/quantsim/shared/config.py
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "quantsim-api"
    environment: str = "development"
    kafka_bootstrap_servers: str = "redpanda:9092"
    clickhouse_url: str = "http://clickhouse:8123"
    redis_url: str = "redis://redis:6379/0"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
```

```python
# backend/src/quantsim/main.py
from fastapi import FastAPI
from quantsim.shared.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    active = settings or get_settings()
    app = FastAPI(title="QuantSim API", version="0.1.0")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": active.app_name}

    return app


app = create_app()
```

- [ ] **Step 4: Add repository defaults**

`.env.example` must declare `KAFKA_BOOTSTRAP_SERVERS`, `CLICKHOUSE_URL`, and `REDIS_URL`. `.gitignore` must exclude `.env`, Python/Node caches, coverage output, build output, and persistent Docker data. `README.md` must state that V1 is local-only and mock-data-only.

- [ ] **Step 5: Verify the skeleton**

Run: `cd backend && uv run pytest tests/unit/test_health.py -v && uv run ruff check .`

Expected: one passing test and no lint errors.

- [ ] **Step 6: Commit**

```bash
git add .gitignore .env.example README.md backend
git commit -m "chore: scaffold QuantSim backend"
```

---

### Task 2: Market Event Models and Validation

**Files:**
- Create: `backend/src/quantsim/market_data/models.py`
- Create: `backend/src/quantsim/monitoring/models.py`
- Create: `backend/tests/unit/market_data/test_models.py`

**Interfaces:**
- Produces: `QuoteEvent`, `TradeEvent`, `MarketEvent`, `RejectReason`, `ValidationResult`.
- Uses `Decimal` for price and quantity and timezone-aware UTC datetimes.

- [ ] **Step 1: Write failing model tests**

```python
from datetime import UTC, datetime
from decimal import Decimal
import pytest
from pydantic import ValidationError
from quantsim.market_data.models import QuoteEvent


def test_quote_requires_positive_prices_and_utc_time() -> None:
    event = QuoteEvent(
        event_id="evt-1", source_id="sim-1", market="US", symbol="AAPL",
        source_timestamp=datetime(2026, 7, 19, tzinfo=UTC),
        received_timestamp=datetime(2026, 7, 19, tzinfo=UTC),
        sequence=1, bid_price=Decimal("199.10"), bid_size=Decimal("10"),
        ask_price=Decimal("199.20"), ask_size=Decimal("12"),
    )
    assert event.event_type == "quote"
    assert event.schema_version == 1


def test_quote_rejects_crossed_book() -> None:
    with pytest.raises(ValidationError):
        QuoteEvent(
            event_id="evt-2", source_id="sim-1", market="US", symbol="AAPL",
            source_timestamp=datetime.now(UTC), received_timestamp=datetime.now(UTC),
            sequence=2, bid_price=Decimal("200"), bid_size=Decimal("1"),
            ask_price=Decimal("199"), ask_size=Decimal("1"),
        )
```

- [ ] **Step 2: Verify the tests fail**

Run: `cd backend && uv run pytest tests/unit/market_data/test_models.py -v`

Expected: FAIL because the event models do not exist.

- [ ] **Step 3: Implement strict discriminated event models**

Define an immutable Pydantic base model with shared identifiers, `schema_version=1`, uppercase symbol normalization, aware datetime validation, non-negative sequence validation, and JSON decimal serialization as strings. Implement `QuoteEvent` with `event_type: Literal["quote"]`, positive bid/ask prices and sizes, plus `bid_price <= ask_price`. Implement `TradeEvent` with `event_type: Literal["trade"]`, positive price and quantity.

- [ ] **Step 4: Add validation result types**

```python
from enum import StrEnum
from pydantic import BaseModel, ConfigDict


class RejectReason(StrEnum):
    DUPLICATE = "duplicate"
    OUT_OF_ORDER = "out_of_order"
    INVALID_PAYLOAD = "invalid_payload"
    INVALID_TIMESTAMP = "invalid_timestamp"


class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    accepted: bool
    reason: RejectReason | None = None
```

- [ ] **Step 5: Run focused and full unit tests**

Run: `cd backend && uv run pytest tests/unit -v && uv run ruff check .`

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add backend/src/quantsim/market_data backend/src/quantsim/monitoring backend/tests
git commit -m "feat: define normalized market events"
```

---

### Task 3: Deterministic Simulator and Source Lifecycle

**Files:**
- Create: `backend/src/quantsim/market_data/ports.py`
- Create: `backend/src/quantsim/market_data/simulator.py`
- Create: `backend/src/quantsim/market_data/service.py`
- Create: `backend/tests/unit/market_data/test_simulator.py`
- Create: `backend/tests/unit/market_data/test_source_service.py`

**Interfaces:**
- Produces: `DataSourceAdapter.events() -> AsyncIterator[MarketEvent]`.
- Produces: `SourceService.create/start/pause/resume/stop/add_subscription/remove_subscription`.
- Produces: `SourceState` values from the approved design.

- [ ] **Step 1: Write a failing deterministic-generation test**

```python
async def test_same_seed_produces_same_prices() -> None:
    left = MockDataSource(SourceConfig(id="one", seed=7, symbols=["AAPL"]))
    right = MockDataSource(SourceConfig(id="two", seed=7, symbols=["AAPL"]))
    left_events = [await anext(left.events()) for _ in range(4)]
    right_events = [await anext(right.events()) for _ in range(4)]
    assert [e.bid_price for e in left_events if e.event_type == "quote"] == [
        e.bid_price for e in right_events if e.event_type == "quote"
    ]
```

- [ ] **Step 2: Verify failure**

Run: `cd backend && uv run pytest tests/unit/market_data/test_simulator.py -v`

Expected: FAIL because `MockDataSource` is undefined.

- [ ] **Step 3: Implement the adapter protocol and simulator**

Use `random.Random(config.seed)`, a per-symbol sequence counter, and injected `Clock`/sleep callables. Alternate Quote and Trade events, quantize prices to `Decimal("0.01")`, and derive event IDs from source, symbol, sequence, and event type so replay is deterministic.

- [ ] **Step 4: Write state-machine tests**

Test valid transitions `created -> running -> paused -> running -> stopped`, subscription mutation, and rejection of invalid transitions such as `stopped -> running`.

- [ ] **Step 5: Implement `SourceService`**

Keep Adapter ownership inside the service, guard mutations with `asyncio.Lock`, expose serializable snapshots, and cancel/await the producer task during stop. Lifecycle methods must be idempotent where repeating the same requested state is harmless.

- [ ] **Step 6: Verify**

Run: `cd backend && uv run pytest tests/unit/market_data -v`

Expected: deterministic simulator and lifecycle tests pass.

- [ ] **Step 7: Commit**

```bash
git add backend/src/quantsim/market_data backend/tests/unit/market_data
git commit -m "feat: add deterministic mock data source"
```

---

### Task 4: Validation, Quality Metrics, and In-Memory Pipeline

**Files:**
- Create: `backend/src/quantsim/monitoring/quality.py`
- Create: `backend/src/quantsim/storage/ports.py`
- Create: `backend/src/quantsim/storage/memory.py`
- Create: `backend/src/quantsim/streaming/ports.py`
- Create: `backend/tests/unit/monitoring/test_quality.py`
- Create: `backend/tests/unit/test_pipeline.py`

**Interfaces:**
- Consumes: `MarketEvent`.
- Produces: `EventValidator.validate(event) -> ValidationResult`.
- Produces: `QualitySnapshot` with latency, accepted, duplicate, out-of-order, and invalid counts.
- Produces: async `EventBus`, `HotStateStore`, and `HistoryStore` protocols plus memory implementations.

- [ ] **Step 1: Write failing validation tests**

Create tests showing that a new sequence is accepted, repeated `event_id` is duplicate, a lower sequence is out of order, and a received/source timestamp gap outside the configured window is invalid.

- [ ] **Step 2: Run and confirm failure**

Run: `cd backend && uv run pytest tests/unit/monitoring/test_quality.py -v`

Expected: FAIL because validator and counters are missing.

- [ ] **Step 3: Implement validation and counters**

Track the last accepted sequence by `(source_id, symbol)` and a bounded event-ID cache. Only accepted events advance sequence state. Calculate latency in integer milliseconds and expose immutable snapshots.

- [ ] **Step 4: Write a failing in-memory pipeline test**

```python
async def test_accepted_event_updates_hot_state_and_history() -> None:
    pipeline = Pipeline(InMemoryEventBus(), InMemoryHotState(), InMemoryHistory())
    await pipeline.handle(valid_quote())
    assert (await pipeline.hot.latest("US", "AAPL")).event_id == "evt-1"
    assert [e.event_id for e in await pipeline.history.query("US", "AAPL")] == ["evt-1"]
```

- [ ] **Step 5: Implement port interfaces and in-memory adapters**

The pipeline validates before publishing. Accepted events update history/hot state and notify subscribers; rejected events update quality counters and emit a status event without entering normal history.

- [ ] **Step 6: Verify**

Run: `cd backend && uv run pytest tests/unit -v`

Expected: all unit tests pass without Docker.

- [ ] **Step 7: Commit**

```bash
git add backend/src/quantsim/monitoring backend/src/quantsim/storage backend/src/quantsim/streaming backend/tests
git commit -m "feat: validate events and measure data quality"
```

---

### Task 5: REST and WebSocket Application Surface

**Files:**
- Create: `backend/src/quantsim/api/schemas.py`
- Create: `backend/src/quantsim/api/dependencies.py`
- Create: `backend/src/quantsim/api/errors.py`
- Create: `backend/src/quantsim/api/router.py`
- Create: `backend/src/quantsim/api/websocket.py`
- Modify: `backend/src/quantsim/main.py`
- Create: `backend/tests/unit/api/test_sources.py`
- Create: `backend/tests/unit/api/test_market_data.py`
- Create: `backend/tests/unit/api/test_websocket.py`

**Interfaces:**
- Produces REST routes under `/api`.
- Produces WebSocket endpoint `/ws/events`.
- Consumes `SourceService`, hot state, history, quality metrics, and event subscriptions.

- [ ] **Step 1: Write failing source API tests**

Test `POST /api/sources`, subscription addition, start/pause/resume/stop, injection creation/recovery, invalid transition error structure, and `GET /api/sources`.

- [ ] **Step 2: Verify failure**

Run: `cd backend && uv run pytest tests/unit/api/test_sources.py -v`

Expected: FAIL with 404 responses.

- [ ] **Step 3: Implement REST schemas and routes**

Use explicit request/response models. Return errors as:

```json
{"error":{"code":"invalid_source_transition","message":"...","request_id":"..."}}
```

Expose health, sources, subscriptions, lifecycle actions, injections, latest events, historical events, quality snapshots, and status events. Limit and validate historical time ranges and page sizes.

- [ ] **Step 4: Write and implement WebSocket tests**

Connect with `TestClient.websocket_connect("/ws/events")`, publish one accepted event through the in-memory bus, and assert a versioned envelope:

```json
{"type":"market_event","version":1,"data":{"event_id":"evt-1"}}
```

- [ ] **Step 5: Wire application lifespan**

Create dependencies during application startup, store them in `app.state`, and gracefully stop all sources and clients during shutdown. Tests inject in-memory adapters through `create_app`.

- [ ] **Step 6: Verify**

Run: `cd backend && uv run pytest tests/unit -v && uv run ruff check .`

Expected: API and WebSocket tests pass.

- [ ] **Step 7: Commit**

```bash
git add backend/src/quantsim/api backend/src/quantsim/main.py backend/tests/unit/api
git commit -m "feat: expose data platform API"
```

---

### Task 6: Redpanda, Redis, ClickHouse, and Compose

**Files:**
- Create: `compose.yaml`
- Create: `backend/Dockerfile`
- Create: `backend/src/quantsim/streaming/topics.py`
- Create: `backend/src/quantsim/streaming/kafka.py`
- Create: `backend/src/quantsim/storage/redis.py`
- Create: `backend/src/quantsim/storage/clickhouse.py`
- Create: `backend/src/quantsim/storage/schema.sql`
- Modify: `backend/pyproject.toml`
- Create: `backend/tests/integration/test_event_flow.py`

**Interfaces:**
- Implements the Task 4 ports.
- Uses topic `market.events.v1`.
- ClickHouse query APIs return the same domain objects as memory history.

- [ ] **Step 1: Add a skipped-until-enabled integration test**

```python
@pytest.mark.integration
async def test_event_flows_through_real_infrastructure(infra) -> None:
    await infra.bus.publish(valid_quote())
    await infra.wait_until_persisted("evt-1")
    assert (await infra.hot.latest("US", "AAPL")).event_id == "evt-1"
    assert (await infra.history.by_event_id("evt-1")).event_id == "evt-1"
```

Register the `integration` marker and require `RUN_INTEGRATION=1` so normal unit tests do not require Docker.

- [ ] **Step 2: Add infrastructure dependencies**

Add bounded versions of `aiokafka`, `redis`, and `clickhouse-connect` to `backend/pyproject.toml`. Keep imports inside concrete adapter modules.

- [ ] **Step 3: Create ClickHouse schema**

Create `market_events`, `quality_metrics`, and `status_events` tables. Use `DateTime64(6, 'UTC')`, `Decimal64` prices/quantities, daily partitions, and `(market, symbol, source_timestamp, event_id)` ordering. Use ReplacingMergeTree or query-time `FINAL`/`argMax` semantics to make retry duplicates invisible to product queries.

- [ ] **Step 4: Implement concrete adapters**

Serialize event envelopes with schema version. Configure manual Kafka offset commit after successful downstream handling. Use Redis hashes/JSON strings with TTL only for heartbeat and transient status, not persistent history. Batch ClickHouse inserts by maximum rows or maximum wait duration.

- [ ] **Step 5: Create Docker images and Compose**

Compose must define Redpanda, ClickHouse, Redis, backend, named volumes, dependency health checks, and published local ports. The backend health check calls `/api/health`.

- [ ] **Step 6: Run infrastructure and integration tests**

Run: `docker compose up -d --build`

Expected: `docker compose ps` reports all services healthy.

Run: `cd backend && RUN_INTEGRATION=1 uv run pytest tests/integration -v`

Expected: the real event-flow test passes.

- [ ] **Step 7: Verify restart persistence**

Publish a test event, restart the backend and ClickHouse containers without deleting volumes, then query the event through the REST API.

Expected: the event remains queryable.

- [ ] **Step 8: Commit**

```bash
git add compose.yaml backend
git commit -m "feat: connect platform infrastructure"
```

---

### Task 7: Vue Web Application

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/tsconfig.json`
- Create: `frontend/index.html`
- Create: `frontend/src/main.ts`
- Create: `frontend/src/App.vue`
- Create: `frontend/src/router/index.ts`
- Create: `frontend/src/api/client.ts`
- Create: `frontend/src/api/types.ts`
- Create: `frontend/src/stores/platform.ts`
- Create: `frontend/src/views/OverviewView.vue`
- Create: `frontend/src/views/MarketView.vue`
- Create: `frontend/src/views/SourcesView.vue`
- Create: `frontend/src/views/QualityView.vue`
- Create: `frontend/src/views/EventsView.vue`
- Create: `frontend/tests/platform.test.ts`
- Create: `frontend/Dockerfile`
- Modify: `compose.yaml`

**Interfaces:**
- Consumes `/api/*` and `/ws/events`.
- Produces the six approved user-facing areas through five routes plus the shared shell.

- [ ] **Step 1: Write a failing store test**

Test that initial REST snapshots populate health/sources/latest/quality, a WebSocket event updates the latest quote, disconnect schedules reconnect, and reconnect invokes snapshot refresh before processing increments.

- [ ] **Step 2: Verify failure**

Run: `cd frontend && pnpm test`

Expected: FAIL because the store does not exist.

- [ ] **Step 3: Implement typed client and platform store**

Keep all wire types in `api/types.ts`. The store owns REST loading, WebSocket connection state, exponential reconnect capped at 30 seconds, and event-envelope dispatch.

- [ ] **Step 4: Implement the application shell**

Use Naive UI layout, side navigation, global component-health badges, local-time rendering, and a visible banner stating that V1 uses simulated data.

- [ ] **Step 5: Implement operational pages**

`SourcesView` must create sources, add/remove symbols, control lifecycle, and inject/recover anomalies. `MarketView` shows latest Quote/Trade and a bounded rolling price series. `QualityView` shows latency, throughput, rejects, duplicates, out-of-order counts, and last heartbeat. `EventsView` filters status and alert records. `OverviewView` summarizes platform state and recent alerts.

- [ ] **Step 6: Add frontend container and Compose service**

Build static assets in a Node stage and serve them through Nginx. Proxy `/api` and `/ws` to the backend so the browser uses one origin.

- [ ] **Step 7: Verify**

Run: `cd frontend && pnpm lint && pnpm test && pnpm build`

Expected: lint, tests, TypeScript checks, and production build pass.

Run: `docker compose up -d --build`

Expected: the Web UI loads and reports healthy services.

- [ ] **Step 8: Commit**

```bash
git add frontend compose.yaml
git commit -m "feat: add interactive data platform UI"
```

---

### Task 8: End-to-End Acceptance, CI, and Operator Documentation

**Files:**
- Create: `e2e/package.json`
- Create: `e2e/playwright.config.ts`
- Create: `e2e/platform.spec.ts`
- Create: `.github/workflows/ci.yml`
- Modify: `README.md`
- Create: `docs/operations.md`
- Create: `docs/adding-data-source.md`

**Interfaces:**
- Exercises the full public Web/API surface.
- Documents the `DataSourceAdapter` contract from Task 3.

- [ ] **Step 1: Write the end-to-end acceptance test**

```typescript
test("operator controls a simulated feed and observes quality alerts", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "数据源管理" }).click();
  await page.getByRole("button", { name: "新建模拟数据源" }).click();
  await page.getByLabel("名称").fill("US Simulator");
  await page.getByLabel("标的").fill("AAPL");
  await page.getByRole("button", { name: "创建" }).click();
  await page.getByRole("button", { name: "启动" }).click();
  await page.getByRole("link", { name: "实时行情" }).click();
  await expect(page.getByText("AAPL")).toBeVisible();
  await page.getByRole("link", { name: "数据源管理" }).click();
  await page.getByRole("button", { name: "注入乱序" }).click();
  await page.getByRole("link", { name: "数据质量" }).click();
  await expect(page.getByTestId("out-of-order-count")).not.toHaveText("0");
});
```

- [ ] **Step 2: Run it and confirm the missing-harness failure**

Run: `cd e2e && pnpm test`

Expected: FAIL until Playwright configuration and the full stack are wired.

- [ ] **Step 3: Configure Playwright**

Use the Compose Web URL, retain trace and screenshot on failure, and reset sources through a test-only fixture or deterministic API setup before each test.

- [ ] **Step 4: Add CI**

CI must run backend lint/unit tests, frontend lint/unit/build, build Compose images, start infrastructure, run integration tests, run the Playwright acceptance path, and always collect container logs on failure.

- [ ] **Step 5: Complete operator and extension documentation**

README must contain prerequisites, `.env` setup, one-command startup, URLs, test commands, shutdown without data loss, and full data deletion as an explicitly destructive operation. `docs/operations.md` covers health checks, logs, common recovery, volumes, and backup. `docs/adding-data-source.md` defines the Adapter methods, event mapping, timestamp/decimal rules, conformance tests, and registration process.

- [ ] **Step 6: Run final verification**

Run:

```bash
cd backend && uv run ruff check . && uv run pytest tests/unit -v
cd frontend && pnpm lint && pnpm test && pnpm build
docker compose up -d --build
cd backend && RUN_INTEGRATION=1 uv run pytest tests/integration -v
cd e2e && pnpm test
```

Expected: all checks pass and all Compose services are healthy.

- [ ] **Step 7: Perform manual acceptance**

Follow the eight-step workflow in the approved design: create source, subscribe, start, observe, inject, inspect, recover, query history. Restart the stack without removing volumes and verify history persists.

- [ ] **Step 8: Commit**

```bash
git add .github README.md docs e2e
git commit -m "test: verify QuantSim v1 workflow"
```

---

## Plan Self-Review

- Spec coverage: every V1 requirement maps to Tasks 1–8; excluded trading, auth, real API, AI, and Kubernetes work is not scheduled.
- Placeholder scan: the plan contains no deferred implementation markers.
- Interface consistency: `MarketEvent`, `DataSourceAdapter`, `SourceService`, storage/event ports, REST routes, and WebSocket envelopes are defined before their consumers.
- Scope: this plan produces one independently deployable local product. Real data-source adapters remain separate future plans.
