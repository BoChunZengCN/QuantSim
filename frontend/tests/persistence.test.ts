import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

import { usePlatformStore } from "../src/stores/platform"

describe("persistence operations", () => {
  beforeEach(() => setActivePinia(createPinia()))

  it("creates backup and resumes selected recovered orders", async () => {
    const store = usePlatformStore()
    store.request = vi
      .fn()
      .mockResolvedValueOnce({ path: "data/backups/quantsim.db", size: 1024 })
      .mockResolvedValueOnce({ schema_version: 1, writable: true })
      .mockResolvedValueOnce([])
    store.loadTrading = vi.fn().mockResolvedValue(undefined)

    await store.backupNow()
    await store.resumeRecoveredOrders(["order-1"])

    expect(store.lastBackup?.size).toBe(1024)
    expect(store.request).toHaveBeenCalledWith(
      "/api/trading/orders/recovery/resume",
      expect.objectContaining({ method: "POST" }),
    )
    expect(store.loadTrading).toHaveBeenCalled()
  })
})
