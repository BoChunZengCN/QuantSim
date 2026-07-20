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
}

export type TradingFill = {
  fill_id: string
  order_id: string
  account_id: string
  symbol: string
  side: "BUY" | "SELL"
  quantity: string
  price: string
  source_id: string
  created_at: string
}

export type TradingPosition = {
  account_id: string
  market: "US" | "CN"
  symbol: string
  quantity: string
  frozen_quantity: string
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
}
