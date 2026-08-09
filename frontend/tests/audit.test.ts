import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

import { usePlatformStore } from "../src/stores/platform"

describe("audit operations", () => {
  beforeEach(() => setActivePinia(createPinia()))

  it("loads filtered events and a trace timeline", async () => {
    const store = usePlatformStore()
    store.request = vi
      .fn()
      .mockResolvedValueOnce({ items: [{ trace_id: "trace-1" }], next_cursor: null })
      .mockResolvedValueOnce([
        { trace_id: "trace-1", sequence: 1, event_type: "ORDER_CREATED" },
      ])

    await store.loadAuditEvents({ account_id: "paper-usd", symbol: "AAPL" })
    await store.loadTrace("trace-1")

    expect(store.auditEvents).toHaveLength(1)
    expect(store.activeTrace[0].event_type).toBe("ORDER_CREATED")
    expect(store.request).toHaveBeenNthCalledWith(
      1,
      "/api/audit/events?account_id=paper-usd&symbol=AAPL",
    )
  })

  it("appends the next audit page with the server cursor", async () => {
    const store = usePlatformStore()
    store.request = vi
      .fn()
      .mockResolvedValueOnce({
        items: [{ audit_id: "audit-1", trace_id: "trace-1" }],
        next_cursor: "cursor-1",
      })
      .mockResolvedValueOnce({
        items: [{ audit_id: "audit-2", trace_id: "trace-2" }],
        next_cursor: null,
      })

    const filters = { account_id: "paper-usd", order_id: "order-1" }
    await store.loadAuditEvents(filters)
    await store.loadMoreAuditEvents(filters)

    expect(store.auditEvents.map((item) => item.audit_id)).toEqual([
      "audit-1",
      "audit-2",
    ])
    expect(store.auditNextCursor).toBeNull()
    expect(store.request).toHaveBeenNthCalledWith(
      2,
      "/api/audit/events?account_id=paper-usd&order_id=order-1&cursor=cursor-1",
    )
  })
})
