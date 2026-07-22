import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"
import { mount } from "@vue/test-utils"

import AuditView from "../src/views/AuditView.vue"
import PersistenceView from "../src/views/PersistenceView.vue"
import PortfolioView from "../src/views/PortfolioView.vue"
import { usePlatformStore } from "../src/stores/platform"

describe("persistent trading workspaces", () => {
  beforeEach(() => setActivePinia(createPinia()))

  it("renders portfolio totals and positions", async () => {
    const store = usePlatformStore()
    store.loadTrading = vi.fn().mockResolvedValue(undefined)
    store.loadPortfolio = vi.fn().mockResolvedValue(undefined)
    store.tradingAccounts = [
      { account_id: "paper-usd", name: "USD", market: "US", currency: "USD" },
    ] as never
    store.selectedTradingAccountId = "paper-usd"
    store.portfolioSummary = {
      account_id: "paper-usd",
      total_assets: "10200",
      cumulative_pnl: "200",
      currency: "USD",
    } as never
    store.portfolioPositions = [{ symbol: "AAPL", market_value: "1200" }] as never

    const wrapper = mount(PortfolioView)
    await vi.waitFor(() => expect(store.loadPortfolio).toHaveBeenCalled())

    expect(wrapper.text()).toContain("10200")
    expect(wrapper.text()).toContain("AAPL")
  })

  it("renders audit filters and persistence backup action", async () => {
    const store = usePlatformStore()
    store.loadTrading = vi.fn().mockResolvedValue(undefined)
    store.loadAuditEvents = vi.fn().mockResolvedValue(undefined)
    store.loadPersistence = vi.fn().mockResolvedValue(undefined)
    store.persistenceStatus = { schema_version: 1, writable: true } as never

    const audit = mount(AuditView)
    const persistence = mount(PersistenceView)
    await vi.waitFor(() => expect(store.loadPersistence).toHaveBeenCalled())

    expect(audit.text()).toContain("审计事件")
    expect(persistence.text()).toContain("立即备份")
  })

  it("renders trace-specific selectors for every event in a trace", async () => {
    const store = usePlatformStore()
    store.loadTrading = vi.fn().mockResolvedValue(undefined)
    store.loadAuditEvents = vi.fn().mockResolvedValue(undefined)
    store.auditEvents = [
      {
        audit_id: "audit-1",
        trace_id: "persistent-audit-trace-1",
        occurred_at: "2026-07-22T00:00:00Z",
        event_type: "ORDER_FILLED",
        result: "SUCCESS",
        message: "filled",
        metadata: {},
      },
      {
        audit_id: "audit-2",
        trace_id: "persistent-audit-trace-1",
        occurred_at: "2026-07-22T00:00:01Z",
        event_type: "CASH_SETTLED",
        result: "SUCCESS",
        message: "settled",
        metadata: {},
      },
    ] as never

    const audit = mount(AuditView)

    await vi.waitFor(() => expect(store.loadAuditEvents).toHaveBeenCalled())
    const traceActions = audit.findAll('[data-testid="audit-trace-persistent-audit-trace-1"]')
    expect(traceActions).toHaveLength(2)
    expect(traceActions[0].text()).toContain("查看追踪")
  })
})
