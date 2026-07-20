import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

import { usePlatformStore } from "../src/stores/platform"

describe("trading policy operations", () => {
  beforeEach(() => setActivePinia(createPinia()))

  it("loads policy config, audit, and rejections", async () => {
    const store = usePlatformStore()
    store.request = vi
      .fn()
      .mockResolvedValueOnce({ version: 1, markets: { CN: {}, US: {} } })
      .mockResolvedValueOnce([{ version: 1 }])
      .mockResolvedValueOnce([{ client_request_id: "rejected-1" }])

    await store.loadTradingPolicy()

    expect(store.tradingPolicy?.version).toBe(1)
    expect(store.tradingPolicyAudits).toHaveLength(1)
    expect(store.tradingRejections).toHaveLength(1)
  })

  it("previews an order and rolls settlement", async () => {
    const store = usePlatformStore()
    store.request = vi
      .fn()
      .mockResolvedValueOnce({ accepted: false, checks: [{ code: "CN_BUY_LOT_SIZE" }] })
      .mockResolvedValueOnce([])
    store.loadTrading = vi.fn().mockResolvedValue(undefined)

    const preview = await store.previewOrder({ market: "CN" })
    await store.rolloverSettlement("CN", "2026-07-21")

    expect(preview.accepted).toBe(false)
    expect(store.request).toHaveBeenLastCalledWith(
      "/api/trading/settlement/rollover",
      expect.objectContaining({ method: "POST" }),
    )
    expect(store.loadTrading).toHaveBeenCalled()
  })
})
