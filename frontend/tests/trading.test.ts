import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

import { usePlatformStore } from "../src/stores/platform"

describe("simulated trading operations", () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it("loads both currency accounts and account collections", async () => {
    const store = usePlatformStore()
    store.request = vi
      .fn()
      .mockResolvedValueOnce([
        { account_id: "paper-usd", market: "US", currency: "USD" },
        { account_id: "paper-cny", market: "CN", currency: "CNY" },
      ])
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([])

    await store.loadTrading()

    expect(store.tradingAccounts.map((item) => item.currency)).toEqual(["USD", "CNY"])
    expect(store.selectedTradingAccountId).toBe("paper-usd")
  })

  it("submits order then reloads trading data", async () => {
    const store = usePlatformStore()
    store.loadTrading = vi.fn().mockResolvedValue(undefined)
    store.request = vi.fn().mockResolvedValue({ order_id: "order-1" })

    await store.submitOrder({
      client_request_id: "request-1",
      account_id: "paper-usd",
      market: "US",
      symbol: "AAPL",
      side: "BUY",
      order_type: "LIMIT",
      quantity: "10",
      limit_price: "100",
    })

    expect(store.request).toHaveBeenCalledWith(
      "/api/trading/orders",
      expect.objectContaining({ method: "POST" }),
    )
    expect(store.loadTrading).toHaveBeenCalled()
  })
})
