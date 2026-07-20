CREATE DATABASE IF NOT EXISTS quantsim;

CREATE TABLE IF NOT EXISTS quantsim.market_events
(
    event_id String,
    event_type LowCardinality(String),
    source_id LowCardinality(String),
    market LowCardinality(String),
    symbol String,
    source_timestamp DateTime64(6, 'UTC'),
    received_timestamp DateTime64(6, 'UTC'),
    sequence UInt64,
    bid_price Nullable(Decimal64(8)),
    bid_size Nullable(Decimal64(8)),
    ask_price Nullable(Decimal64(8)),
    ask_size Nullable(Decimal64(8)),
    trade_price Nullable(Decimal64(8)),
    trade_quantity Nullable(Decimal64(8)),
    schema_version UInt16
)
ENGINE = ReplacingMergeTree
PARTITION BY toYYYYMMDD(source_timestamp)
ORDER BY (market, symbol, source_timestamp, event_id);

CREATE TABLE IF NOT EXISTS quantsim.quality_metrics
(
    source_id String,
    window_start DateTime64(3, 'UTC'),
    accepted UInt64,
    duplicates UInt64,
    out_of_order UInt64,
    invalid UInt64,
    latency_ms Nullable(UInt32)
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(window_start)
ORDER BY (source_id, window_start);

CREATE TABLE IF NOT EXISTS quantsim.status_events
(
    event_id String,
    source_id String,
    event_type LowCardinality(String),
    occurred_at DateTime64(6, 'UTC'),
    details_json String
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(occurred_at)
ORDER BY (source_id, occurred_at, event_id);

CREATE TABLE IF NOT EXISTS quantsim.source_quality_history
(
    market LowCardinality(String),
    symbol String,
    source_id String,
    measured_at DateTime64(6, 'UTC'),
    total_score Decimal32(2),
    availability_score Decimal32(2),
    latency_score Decimal32(2),
    completeness_score Decimal32(2),
    accuracy_score Decimal32(2),
    p95_latency_ms UInt32,
    deviation_percent Nullable(Decimal32(4)),
    state LowCardinality(String),
    confidence LowCardinality(String),
    config_version UInt64
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(measured_at)
ORDER BY (market, symbol, source_id, measured_at);

CREATE TABLE IF NOT EXISTS quantsim.routing_switches
(
    market LowCardinality(String),
    symbol String,
    previous_source_id Nullable(String),
    new_source_id Nullable(String),
    reason LowCardinality(String),
    previous_score Nullable(Decimal32(2)),
    new_score Nullable(Decimal32(2)),
    elapsed_ms UInt32,
    config_version UInt64,
    switched_at DateTime64(6, 'UTC')
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(switched_at)
ORDER BY (market, symbol, switched_at);

CREATE TABLE IF NOT EXISTS quantsim.quality_config_audit
(
    version UInt64,
    scope String,
    before_json String,
    after_json String,
    changed_at DateTime64(6, 'UTC')
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(changed_at)
ORDER BY (scope, changed_at, version);

CREATE TABLE IF NOT EXISTS quantsim.trading_accounts
(
    account_id String,
    name String,
    market LowCardinality(String),
    currency LowCardinality(String),
    cash_balance Decimal64(2),
    frozen_cash Decimal64(2),
    recorded_at DateTime64(6, 'UTC')
)
ENGINE = ReplacingMergeTree(recorded_at)
ORDER BY account_id;

CREATE TABLE IF NOT EXISTS quantsim.trading_orders
(
    order_id String,
    client_request_id String,
    account_id String,
    market LowCardinality(String),
    symbol String,
    side LowCardinality(String),
    order_type LowCardinality(String),
    quantity Decimal64(8),
    limit_price Nullable(Decimal64(4)),
    filled_quantity Decimal64(8),
    average_fill_price Nullable(Decimal64(4)),
    config_version UInt64,
    estimated_fees Decimal64(2),
    reserved_cash Decimal64(2),
    status LowCardinality(String),
    created_at DateTime64(6, 'UTC'),
    updated_at DateTime64(6, 'UTC')
)
ENGINE = ReplacingMergeTree(updated_at)
PARTITION BY toYYYYMM(created_at)
ORDER BY (account_id, market, symbol, order_id);

CREATE TABLE IF NOT EXISTS quantsim.trading_fills
(
    fill_id String,
    order_id String,
    account_id String,
    market LowCardinality(String),
    symbol String,
    side LowCardinality(String),
    quantity Decimal64(8),
    price Decimal64(4),
    raw_price Decimal64(4),
    slippage_bps Decimal32(4),
    commission Decimal64(2),
    stamp_duty Decimal64(2),
    transfer_fee Decimal64(2),
    total_fee Decimal64(2),
    config_version UInt64,
    source_id String,
    source_timestamp DateTime64(6, 'UTC'),
    received_timestamp DateTime64(6, 'UTC'),
    created_at DateTime64(6, 'UTC')
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(created_at)
ORDER BY (account_id, market, symbol, created_at, fill_id);

CREATE TABLE IF NOT EXISTS quantsim.position_snapshots
(
    account_id String,
    market LowCardinality(String),
    symbol String,
    quantity Decimal64(8),
    frozen_quantity Decimal64(8),
    average_cost Decimal64(4),
    latest_price Nullable(Decimal64(4)),
    realized_pnl Decimal64(2),
    recorded_at DateTime64(6, 'UTC')
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(recorded_at)
ORDER BY (account_id, market, symbol, recorded_at);

CREATE TABLE IF NOT EXISTS quantsim.cash_ledger
(
    entry_id String,
    account_id String,
    amount Decimal64(2),
    kind LowCardinality(String),
    reference_id String,
    created_at DateTime64(6, 'UTC')
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(created_at)
ORDER BY (account_id, created_at, entry_id);

CREATE TABLE IF NOT EXISTS quantsim.trading_audit_events
(
    event_type LowCardinality(String),
    account_id String,
    reference_id String,
    payload_json String,
    occurred_at DateTime64(6, 'UTC')
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(occurred_at)
ORDER BY (account_id, occurred_at, event_type);
