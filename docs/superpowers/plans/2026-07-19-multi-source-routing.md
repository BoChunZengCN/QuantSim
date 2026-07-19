# QuantSim Multi-Source Routing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add configurable multi-source comparison, quality scoring, primary/backup routing, automatic failover, and operator Web controls to QuantSim.

**Architecture:** Extend the FastAPI modular monolith with pure `comparison`, `quality`, and `routing` domain modules. Keep real-time windows and decisions in memory, expose persistence ports for Redis/ClickHouse, and publish only the selected source's events to downstream WebSocket consumers.

**Tech Stack:** Python 3.12, Pydantic 2, FastAPI, pytest, Vue 3, TypeScript, Pinia, Vitest, Redis/ClickHouse adapter ports.

## Global Constraints

- Continue using mock data only.
- Preserve all V1 API behavior unless explicitly extended.
- All thresholds and weights are configurable with global defaults and source overrides.
- Store and compare timestamps in UTC and prices with `Decimal`.
- Real-time routing must not depend on ClickHouse queries.
- Docker integration verification remains deferred until Docker is available.

---

### Task 1: Configuration Domain

**Files:**
- Create: `backend/src/quantsim/quality/config.py`
- Create: `backend/tests/unit/quality/test_config.py`

**Interfaces:**
- Produces: immutable `QualityConfig`, `QualityWeights`, `ConfigRegistry`.
- Produces: `effective(source_id)`, `update_global`, `set_override`, `clear_override`.

- [ ] **Step 1: Write failing tests**

```python
def test_source_override_inherits_global_values() -> None:
    registry = ConfigRegistry()
    registry.set_override("sim-1", {"no_data_timeout_seconds": 20})
    effective = registry.effective("sim-1")
    assert effective.no_data_timeout_seconds == 20
    assert effective.window_seconds == 300


def test_weights_must_sum_to_100() -> None:
    with pytest.raises(ValidationError):
        QualityWeights(availability=40, latency=25, completeness=20, accuracy=20)
```

- [ ] **Step 2: Run and verify failure**

Run: `cd backend && uv run pytest tests/unit/quality/test_config.py -v`

Expected: FAIL because `quantsim.quality.config` does not exist.

- [ ] **Step 3: Implement configuration models and registry**

Use Pydantic validation for positive durations, score ordering, deviation bounds and weight total. Increment a configuration version after every accepted mutation and return an audit record with before/after values.

- [ ] **Step 4: Verify and commit**

Run: `cd backend && uv run pytest tests/unit/quality/test_config.py -v && uv run ruff check .`

Expected: tests pass and lint is clean.

---

### Task 2: Rolling Comparison and Quality Scoring

**Files:**
- Create: `backend/src/quantsim/comparison/window.py`
- Create: `backend/src/quantsim/quality/scoring.py`
- Create: `backend/tests/unit/comparison/test_window.py`
- Create: `backend/tests/unit/quality/test_scoring.py`

**Interfaces:**
- Consumes: accepted `MarketEvent`.
- Produces: `SourceMetrics`, `QualityScore`, `Benchmark`.
- Produces: `ComparisonEngine.record(event)` and `snapshot(market, symbol)`.

- [ ] **Step 1: Write failing tests for median and P95**

Test Quote midpoint extraction, healthy-source median, explicit benchmark preference, benchmark fallback, evidence-insufficient behavior, P95 latency, sequence gaps and window eviction.

- [ ] **Step 2: Verify failure**

Run: `cd backend && uv run pytest tests/unit/comparison tests/unit/quality/test_scoring.py -v`

Expected: FAIL because comparison and scoring modules do not exist.

- [ ] **Step 3: Implement bounded rolling windows**

Store compact samples keyed by `(market, symbol, source_id)`, evict samples older than `window_seconds`, and calculate metrics without float conversion.

- [ ] **Step 4: Implement weighted scoring**

Calculate all four component scores, total score, health state and confidence. Use effective per-source configuration from Task 1.

- [ ] **Step 5: Verify**

Run: `cd backend && uv run pytest tests/unit/comparison tests/unit/quality -v`

Expected: all comparison, scoring and configuration tests pass.

---

### Task 3: Routing State Machine

**Files:**
- Create: `backend/src/quantsim/routing/models.py`
- Create: `backend/src/quantsim/routing/service.py`
- Create: `backend/tests/unit/routing/test_service.py`

**Interfaces:**
- Consumes: market event plus current source scores.
- Produces: `RoutingSnapshot`, `SwitchRecord`, selected market events.
- Produces: initial assignment, manual switch, automatic evaluation and auto-switch pause/resume.

- [ ] **Step 1: Write failing routing tests**

Cover best healthy backup selection, score/latency tie-breaking, three low-score periods, no-data/offline failover, price hard limit, cooldown, single switch under concurrent triggers, suspension without backup, and no automatic switchback after recovery.

- [ ] **Step 2: Verify failure**

Run: `cd backend && uv run pytest tests/unit/routing/test_service.py -v`

Expected: FAIL because routing service does not exist.

- [ ] **Step 3: Implement the state machine**

Guard each symbol with an `asyncio.Lock`. Keep `unassigned`, `active`, `degraded`, `switching`, and `suspended` states. Emit a switch record containing source scores, reason, elapsed time and config version.

- [ ] **Step 4: Implement selected-event filtering**

Only events from the active primary pass to selected-event subscribers. Suspended routes publish no selected events.

- [ ] **Step 5: Verify**

Run: `cd backend && uv run pytest tests/unit/routing -v`

Expected: all routing tests pass.

---

### Task 4: Coordinator and API

**Files:**
- Create: `backend/src/quantsim/comparison/service.py`
- Modify: `backend/src/quantsim/api/dependencies.py`
- Modify: `backend/src/quantsim/api/router.py`
- Modify: `backend/src/quantsim/api/schemas.py`
- Modify: `backend/src/quantsim/api/websocket.py`
- Create: `backend/tests/unit/api/test_comparison.py`
- Create: `backend/tests/unit/api/test_routing.py`
- Create: `backend/tests/unit/api/test_quality_config.py`

**Interfaces:**
- Adds `/api/comparison`, `/api/routing`, `/api/quality/config`, benchmark and switch endpoints.
- Extends WebSocket envelope types with quality, routing and selected-event events.

- [ ] **Step 1: Write failing API tests**

Test querying comparison snapshots, setting benchmark/primary, manual switching, pausing auto-switching, reading effective config, updating global config, setting and clearing source overrides, and stable validation errors.

- [ ] **Step 2: Verify 404 failures**

Run: `cd backend && uv run pytest tests/unit/api/test_comparison.py tests/unit/api/test_routing.py tests/unit/api/test_quality_config.py -v`

Expected: FAIL with missing routes.

- [ ] **Step 3: Implement coordinator wiring**

Accepted raw events update comparison first, refresh scores when due, evaluate routing, persist current snapshots through ports, and publish selected events.

- [ ] **Step 4: Implement REST and WebSocket surfaces**

Use explicit request/response schemas and retain the V1 request-ID error envelope.

- [ ] **Step 5: Verify full backend**

Run: `cd backend && uv run ruff check . && uv run pytest tests/unit -q`

Expected: all V1 and V2 unit tests pass.

---

### Task 5: Multi-Source Web Operations

**Files:**
- Modify: `frontend/src/api/types.ts`
- Modify: `frontend/src/stores/platform.ts`
- Modify: `frontend/src/router/index.ts`
- Modify: `frontend/src/App.vue`
- Create: `frontend/src/views/ComparisonView.vue`
- Create: `frontend/src/views/RoutingView.vue`
- Create: `frontend/src/views/QualityConfigView.vue`
- Modify: `frontend/src/views/OverviewView.vue`
- Modify: `frontend/src/views/EventsView.vue`
- Create: `frontend/tests/multi-source.test.ts`

**Interfaces:**
- Consumes new V2 REST and WebSocket endpoints.
- Produces comparison, routing and configuration operator workflows.

- [ ] **Step 1: Write failing Pinia tests**

Test loading multi-source snapshots, applying quality/routing WebSocket envelopes, editing valid configuration, rejecting invalid weight totals, and manual switch confirmation.

- [ ] **Step 2: Verify failure**

Run: `cd frontend && pnpm test`

Expected: FAIL because V2 store behavior and views do not exist.

- [ ] **Step 3: Implement types, store and routes**

Keep network calls in the Pinia store and present API validation messages in the form.

- [ ] **Step 4: Implement three operational views**

Comparison shows component scores and benchmark. Routing shows primary/candidates/state/cooldown and controls. Configuration shows global values, source overrides, inheritance and validation.

- [ ] **Step 5: Verify frontend**

Run: `cd frontend && pnpm lint && pnpm test && pnpm build`

Expected: lint, unit tests, TypeScript and production build pass.

---

### Task 6: Persistence Schema, Acceptance Test, and Documentation

**Files:**
- Modify: `backend/src/quantsim/storage/schema.sql`
- Modify: `backend/src/quantsim/storage/redis.py`
- Modify: `backend/src/quantsim/storage/clickhouse.py`
- Modify: `e2e/platform.spec.ts`
- Modify: `README.md`
- Create: `docs/multi-source-routing.md`

**Interfaces:**
- Persists quality history, routing history and configuration audit.
- Adds complete multi-source operator acceptance path.

- [ ] **Step 1: Add schema and adapter tests**

Use fake Redis/ClickHouse clients to assert keys, rows and field mappings without Docker.

- [ ] **Step 2: Implement schema and adapters**

Add `source_quality_history`, `routing_switches`, and `quality_config_audit` tables plus Redis current-state keys.

- [ ] **Step 3: Extend Playwright acceptance**

Create three sources for AAPL, assign primary/benchmark, inject primary failure, observe the best backup, inspect switch history, update a threshold and suspend when all backups fail.

- [ ] **Step 4: Document operation**

Describe scoring, configuration inheritance, automatic/manual switching, suspension, recovery, and deferred Docker verification.

- [ ] **Step 5: Run non-Docker final verification**

Run:

```bash
cd backend && uv run ruff check . && uv run pytest tests/unit -q
cd frontend && pnpm lint && pnpm test && pnpm build
cd e2e && pnpm test --list
```

Expected: all available checks pass and Playwright lists the multi-source scenario.

---

## Plan Self-Review

- All approved scoring, configuration, routing, UI and audit requirements map to Tasks 1–6.
- V1 behavior remains covered by its existing tests.
- Real APIs, trading and distributed stream processing remain excluded.
- Docker persistence and live E2E execution remain explicitly deferred.
