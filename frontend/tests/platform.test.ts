import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

import { usePlatformStore } from "../src/stores/platform"

describe("platform store", () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.restoreAllMocks()
  })

  it("loads platform snapshots", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce({ status: "ok", service: "quantsim-api" })
      .mockResolvedValueOnce([{ id: "sim-1", state: "running", symbols: ["AAPL"] }])
      .mockResolvedValueOnce({ accepted: 3, duplicates: 0, out_of_order: 0, invalid: 0 })
    const store = usePlatformStore()
    store.request = request

    await store.refresh()

    expect(store.health?.status).toBe("ok")
    expect(store.sources[0].id).toBe("sim-1")
    expect(store.quality.accepted).toBe(3)
  })

  it("applies websocket market events", () => {
    const store = usePlatformStore()

    store.applyEnvelope({
      type: "market_event",
      version: 1,
      data: { event_id: "evt-1", market: "US", symbol: "AAPL", event_type: "quote" },
    })

    expect(store.latest["US:AAPL"].event_id).toBe("evt-1")
  })
})
