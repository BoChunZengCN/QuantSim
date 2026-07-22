import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

import { usePlatformStore } from "../src/stores/platform"

describe("portfolio operations", () => {
  beforeEach(() => setActivePinia(createPinia()))

  it("loads summary positions and daily snapshots", async () => {
    const store = usePlatformStore()
    store.request = vi
      .fn()
      .mockResolvedValueOnce({ account_id: "paper-usd", total_assets: "10200" })
      .mockResolvedValueOnce([{ symbol: "AAPL", unrealized_pnl: "200" }])
      .mockResolvedValueOnce([{ market_date: "2026-07-22", total_assets: "10200" }])

    await store.loadPortfolio("paper-usd")

    expect(store.portfolioSummary?.total_assets).toBe("10200")
    expect(store.portfolioPositions[0].symbol).toBe("AAPL")
    expect(store.dailySnapshots).toHaveLength(1)
  })
})
