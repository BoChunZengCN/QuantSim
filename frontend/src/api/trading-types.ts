export type TradingAccount = {
  account_id: string
  name: string
  market: "US" | "CN"
  currency: "USD" | "CNY"
  cash_balance: string
  frozen_cash: string
  available_cash: string
}

export type TradingOrder = {
  order_id: string
  client_request_id: string
  account_id: string
  market: "US" | "CN"
  symbol: string
  side: "BUY" | "SELL"
  order_type: "MARKET" | "LIMIT"
  quantity: string
  limit_price: string | null
  filled_quantity: string
  remaining_quantity: string
  average_fill_price: string | null
  status: string
  created_at: string
  recovery_status: "ACTIVE" | "RECOVERY_PENDING"
  trace_id: string | null
}

export type TradingFill = {
  fill_id: string
  order_id: string
  account_id: string
  symbol: string
  side: "BUY" | "SELL"
  quantity: string
  price: string
  raw_price: string
  commission: string
  stamp_duty: string
  transfer_fee: string
  total_fee: string
  slippage_bps: string
  source_id: string
  created_at: string
}

export type TradingPosition = {
  account_id: string
  market: "US" | "CN"
  symbol: string
  quantity: string
  frozen_quantity: string
  settled_quantity: string
  unsettled_quantity: string
  available_quantity: string
  average_cost: string
  latest_price: string | null
  unrealized_pnl: string
  realized_pnl: string
}

export type SubmitOrderPayload = {
  client_request_id: string
  account_id: string
  market: string
  symbol: string
  side: string
  order_type: string
  quantity: string
  limit_price?: string
  previous_close?: string
}

export type PolicyCheck = {
  rule_id: string
  status: "PASS" | "FAIL" | "SKIP"
  code: string
  message: string
  details?: Record<string, string>
}

export type OrderPreview = {
  accepted: boolean
  checks: PolicyCheck[]
  estimated_price: string
  estimated_fees: {
    commission: string
    stamp_duty: string
    transfer_fee: string
    total_fee: string
  }
  estimated_frozen_cash: string
  config_version: number
}

export type MarketPolicy = {
  commission_rate: string
  commission_per_share: string
  minimum_commission: string
  stamp_duty_rate: string
  transfer_fee_rate: string
  slippage_bps: string
  max_order_notional: string
  max_symbol_position_value: string
  max_total_position_percent: string
  min_cash_buffer_percent: string
  order_notional_enabled: boolean
  symbol_position_enabled: boolean
  total_exposure_enabled: boolean
  cash_buffer_enabled: boolean
  buy_lot_size: string
  price_limit_percent: string
  t_plus_one: boolean
}

export type TradingPolicy = {
  version: number
  markets: Record<"US" | "CN", MarketPolicy>
}
