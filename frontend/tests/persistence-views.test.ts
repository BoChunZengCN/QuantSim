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
})
