export interface Health {
  status: string
  service: string
}

export interface Source {
  id: string
  name: string
  market: string
  state: "created" | "running" | "paused" | "degraded" | "offline" | "stopped"
  symbols: string[]
}

export interface MarketEvent {
  event_id: string
  event_type: "quote" | "trade"
  source_id?: string
  market: string
  symbol: string
  source_timestamp?: string
  received_timestamp?: string
  sequence?: number
  bid_price?: string
  bid_size?: string
  ask_price?: string
  ask_size?: string
  price?: string
  quantity?: string
}

export interface Quality {
  accepted: number
  duplicates: number
  out_of_order: number
  invalid: number
  latency_ms?: number | null
}

export interface EventEnvelope {
  type:
    | "market_event"
    | "selected_market_event"
    | "order_updated"
    | "fill_created"
    | "account_updated"
    | "position_updated"
    | "trading_config_updated"
    | "order_rejected"
    | "settlement_rolled"
  version: 1
  data: MarketEvent
}

export interface SourceScore {
  source_id: string
  total: string
  availability?: string
  latency?: string
  completeness?: string
  accuracy?: string
  state: string
  confidence?: string
  p95_latency_ms?: number
  deviation_percent?: string | null
}

export interface RoutingSnapshot {
  market: string
  symbol: string
  state: string
  primary_source_id: string | null
  candidates?: string[]
  auto_switch_enabled?: boolean
  cooldown_until?: string | null
  last_reason?: string | null
}

export interface ComparisonSnapshot {
  market: string
  symbol: string
  benchmark: { price: string | null; source_id: string | null; confidence: string }
  sources: Record<string, unknown>
  scores: Record<string, SourceScore>
  routing: RoutingSnapshot
}

export interface QualityWeights {
  availability: number
  latency: number
  completeness: number
  accuracy: number
}

export interface QualityConfiguration {
  window_seconds?: number
  refresh_seconds?: number
  heartbeat_failures?: number
  no_data_timeout_seconds?: number
  latency_good_ms?: number
  latency_bad_ms?: number
  degraded_score?: number
  recovery_score?: number
  low_score_periods?: number
  price_deviation_limit_percent?: number
  cooldown_seconds?: number
  weights?: QualityWeights
}
