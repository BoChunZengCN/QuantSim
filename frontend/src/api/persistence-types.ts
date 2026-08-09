export type PortfolioSummary = {
  account_id: string
  market: "US" | "CN"
  currency: "USD" | "CNY"
  cash: string
  available_cash: string
  frozen_cash: string
  market_value: string
  total_assets: string
  daily_pnl: string
  unrealized_pnl: string
  realized_pnl: string
  cumulative_fees: string
  cumulative_pnl: string
  cumulative_return_percent: string
  valuation_complete: boolean
}

export type ValuedPosition = {
  account_id: string
  market: "US" | "CN"
  symbol: string
  quantity: string
  available_quantity: string
  frozen_quantity: string
  unsettled_quantity: string
  average_cost: string
  current_price: string | null
  market_value: string
  unrealized_pnl: string
  realized_pnl: string
  return_percent: string
}

export type DailyAccountSnapshot = PortfolioSummary & {
  market_date: string
  valued_at: string
}

export type AuditEvent = {
  audit_id: string
  trace_id: string
  sequence: number
  event_type: string
  occurred_at: string
  actor_type: "USER" | "SYSTEM" | "STRATEGY"
  actor_id: string
  account_id: string | null
  market: string | null
  symbol: string | null
  order_id: string | null
  result: "SUCCESS" | "REJECTED" | "FAILED"
  reason_code: string | null
  message: string
  before_state: Record<string, unknown> | null
  after_state: Record<string, unknown> | null
  metadata: Record<string, unknown>
}

export type AuditPage = {
  items: AuditEvent[]
  next_cursor: string | null
}

export type PersistenceStatus = {
  database_path: string
  schema_version: number
  writable: boolean
  file_size: number
  last_backup_at: string | null
  pending_recovery_orders: number
}

export type BackupResult = { path: string; size: number }
