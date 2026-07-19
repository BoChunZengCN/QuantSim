import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

import { usePlatformStore } from "../src/stores/platform"

describe("multi-source operations", () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it("loads comparison and routing snapshots", async () => {
    const store = usePlatformStore()
    store.request = vi.fn().mockResolvedValue({
      market: "US",
      symbol: "AAPL",
      benchmark: { price: "100.00", source_id: null, confidence: "high" },
      sources: {},
      scores: { a: { source_id: "a", total: "85", state: "healthy" } },
      routing: { market: "US", symbol: "AAPL", state: "active", primary_source_id: "a" },
    })

    await store.loadComparison("US", "AAPL")

    expect(store.comparison?.scores.a.total).toBe("85")
    expect(store.comparison?.routing.primary_source_id).toBe("a")
  })

  it("validates quality weight totals before submitting", () => {
    const store = usePlatformStore()

    expect(
      store.validateQualityConfig({
        weights: { availability: 40, latency: 25, completeness: 20, accuracy: 20 },
      }),
    ).toBe("四项权重总和必须为 100")
  })
})
