import { defineStore } from "pinia"

import { apiRequest } from "../api/client"
import type {
  ComparisonSnapshot,
  EventEnvelope,
  Health,
  MarketEvent,
  Quality,
  QualityConfiguration,
  Source,
} from "../api/types"
import type {
  SubmitOrderPayload,
  OrderPreview,
  TradingPolicy,
  TradingAccount,
  TradingFill,
  TradingOrder,
  TradingPosition,
} from "../api/trading-types"
import type {
  AuditEvent,
  AuditPage,
  BackupResult,
  DailyAccountSnapshot,
  PersistenceStatus,
  PortfolioSummary,
  ValuedPosition,
} from "../api/persistence-types"

const emptyQuality = (): Quality => ({
  accepted: 0,
  duplicates: 0,
  out_of_order: 0,
  invalid: 0,
  latency_ms: null,
})

export const usePlatformStore = defineStore("platform", {
  state: () => ({
    health: null as Health | null,
    sources: [] as Source[],
    quality: emptyQuality(),
    latest: {} as Record<string, MarketEvent>,
    socketState: "disconnected" as "connected" | "connecting" | "disconnected",
    error: "",
    socket: null as WebSocket | null,
    reconnectAttempts: 0,
    comparison: null as ComparisonSnapshot | null,
    qualityConfig: null as QualityConfiguration | null,
    tradingAccounts: [] as TradingAccount[],
    tradingOrders: [] as TradingOrder[],
    tradingFills: [] as TradingFill[],
    tradingPositions: [] as TradingPosition[],
    selectedTradingAccountId: "",
    tradingPolicy: null as TradingPolicy | null,
    tradingPolicyAudits: [] as Record<string, unknown>[],
    tradingRejections: [] as Record<string, unknown>[],
    portfolioSummary: null as PortfolioSummary | null,
    portfolioPositions: [] as ValuedPosition[],
    dailySnapshots: [] as DailyAccountSnapshot[],
    auditEvents: [] as AuditEvent[],
    auditNextCursor: null as string | null,
    activeTrace: [] as AuditEvent[],
    persistenceStatus: null as PersistenceStatus | null,
    lastBackup: null as BackupResult | null,
  }),
  getters: {
    runningSources: (state) => state.sources.filter((source) => source.state === "running").length,
    subscribedSymbols: (state) =>
      new Set(state.sources.flatMap((source) => source.symbols)).size,
  },
  actions: {
    request<T>(path: string, init?: RequestInit): Promise<T> {
      return apiRequest<T>(path, init)
    },
    async refresh() {
      try {
        const [health, sources, quality] = await Promise.all([
          this.request<Health>("/api/health"),
          this.request<Source[]>("/api/sources"),
          this.request<Quality>("/api/quality"),
        ])
        this.health = health
        this.sources = sources
        this.quality = quality
        this.error = ""
      } catch (error) {
        this.error = error instanceof Error ? error.message : "无法连接后端"
      }
    },
    applyEnvelope(envelope: EventEnvelope) {
      if (envelope.version !== 1) return
      if (envelope.type === "market_event" || envelope.type === "selected_market_event") {
        this.latest[`${envelope.data.market}:${envelope.data.symbol}`] = envelope.data
      }
      if (
        [
          "order_updated",
          "fill_created",
          "account_updated",
          "position_updated",
          "order_rejected",
          "settlement_rolled",
        ].includes(envelope.type)
      ) {
        void this.loadTrading()
      }
      if (envelope.type === "trading_config_updated") void this.loadTradingPolicy()
    },
    connect() {
      if (this.socket?.readyState === WebSocket.OPEN) return
      this.socketState = "connecting"
      const protocol = location.protocol === "https:" ? "wss" : "ws"
      this.socket = new WebSocket(`${protocol}://${location.host}/ws/events`)
      this.socket.onopen = async () => {
        this.socketState = "connected"
        this.reconnectAttempts = 0
        await this.refresh()
      }
      this.socket.onmessage = (message) => this.applyEnvelope(JSON.parse(message.data))
      this.socket.onclose = () => {
        this.socketState = "disconnected"
        const delay = Math.min(30_000, 1000 * 2 ** this.reconnectAttempts++)
        window.setTimeout(() => this.connect(), delay)
      }
    },
    async createSource(payload: Record<string, unknown>) {
      await this.request<Source>("/api/sources", {
        method: "POST",
        body: JSON.stringify(payload),
      })
      await this.refresh()
    },
    async addSymbol(sourceId: string, symbol: string) {
      await this.request(`/api/sources/${sourceId}/subscriptions`, {
        method: "POST",
        body: JSON.stringify({ symbol }),
      })
      await this.refresh()
    },
    async action(sourceId: string, action: string) {
      await this.request(`/api/sources/${sourceId}/actions/${action}`, { method: "POST" })
      await this.refresh()
    },
    async inject(sourceId: string, type: "duplicate" | "out_of_order" | "delay") {
      await this.request(`/api/sources/${sourceId}/injections`, {
        method: "POST",
        body: JSON.stringify({ type }),
      })
    },
    async loadComparison(market: string, symbol: string) {
      this.comparison = await this.request<ComparisonSnapshot>(
        `/api/comparison/${market}/${symbol}`,
      )
    },
    async setBenchmark(market: string, symbol: string, sourceId: string) {
      await this.request(`/api/comparison/${market}/${symbol}/benchmark`, {
        method: "PUT",
        body: JSON.stringify({ source_id: sourceId }),
      })
      await this.loadComparison(market, symbol)
    },
    async assignPrimary(market: string, symbol: string, sourceId: string) {
      await this.request(`/api/routing/${market}/${symbol}/primary`, {
        method: "PUT",
        body: JSON.stringify({ source_id: sourceId }),
      })
      await this.loadComparison(market, symbol)
    },
    async setAutoSwitch(market: string, symbol: string, enabled: boolean) {
      await this.request(`/api/routing/${market}/${symbol}/auto-switch`, {
        method: "PUT",
        body: JSON.stringify({ enabled }),
      })
      await this.loadComparison(market, symbol)
    },
    validateQualityConfig(config: QualityConfiguration): string {
      if (config.weights) {
        const total = Object.values(config.weights).reduce((sum, value) => sum + value, 0)
        if (total !== 100) return "四项权重总和必须为 100"
      }
      if (
        config.degraded_score !== undefined &&
        config.recovery_score !== undefined &&
        config.recovery_score <= config.degraded_score
      ) {
        return "恢复评分必须高于异常评分"
      }
      return ""
    },
    async loadQualityConfig() {
      const response = await this.request<{ global: QualityConfiguration }>(
        "/api/quality/config",
      )
      this.qualityConfig = response.global
    },
    async saveQualityConfig(config: QualityConfiguration) {
      const validation = this.validateQualityConfig(config)
      if (validation) throw new Error(validation)
      await this.request("/api/quality/config/global", {
        method: "PATCH",
        body: JSON.stringify(config),
      })
      await this.loadQualityConfig()
    },
    async loadTrading() {
      const [accounts, orders, fills, positions] = await Promise.all([
        this.request<TradingAccount[]>("/api/trading/accounts"),
        this.request<TradingOrder[]>("/api/trading/orders"),
        this.request<TradingFill[]>("/api/trading/fills"),
        this.request<TradingPosition[]>("/api/trading/positions"),
      ])
      this.tradingAccounts = accounts
      this.tradingOrders = orders
      this.tradingFills = fills
      this.tradingPositions = positions
      if (
        !this.selectedTradingAccountId ||
        !accounts.some((item) => item.account_id === this.selectedTradingAccountId)
      ) {
        this.selectedTradingAccountId = accounts[0]?.account_id ?? ""
      }
    },
    async submitOrder(payload: SubmitOrderPayload) {
      await this.request<TradingOrder>("/api/trading/orders", {
        method: "POST",
        body: JSON.stringify(payload),
      })
      await this.loadTrading()
    },
    async cancelOrder(orderId: string) {
      await this.request<TradingOrder>(`/api/trading/orders/${orderId}/cancel`, {
        method: "POST",
      })
      await this.loadTrading()
    },
    async previewOrder(payload: Record<string, unknown>) {
      return this.request<OrderPreview>("/api/trading/orders/preview", {
        method: "POST",
        body: JSON.stringify(payload),
      })
    },
    async loadTradingPolicy() {
      const [policy, audits, rejections] = await Promise.all([
        this.request<TradingPolicy>("/api/trading/config"),
        this.request<Record<string, unknown>[]>("/api/trading/config/audit"),
        this.request<Record<string, unknown>[]>("/api/trading/rejections"),
      ])
      this.tradingPolicy = policy
      this.tradingPolicyAudits = audits
      this.tradingRejections = rejections
    },
    async saveTradingPolicy(market: string, changes: Record<string, unknown>) {
      await this.request(`/api/trading/config/markets/${market}`, {
        method: "PATCH",
        body: JSON.stringify(changes),
      })
      await this.loadTradingPolicy()
    },
    async rolloverSettlement(market: string, settlementDate: string) {
      await this.request("/api/trading/settlement/rollover", {
        method: "POST",
        body: JSON.stringify({
          market,
          settlement_date: settlementDate,
          request_id: `${Date.now()}-${Math.random()}`,
        }),
      })
      await this.loadTrading()
    },
    async loadPortfolio(accountId: string) {
      const query = encodeURIComponent(accountId)
      const [summary, positions, snapshots] = await Promise.all([
        this.request<PortfolioSummary>(`/api/portfolio/summary?account_id=${query}`),
        this.request<ValuedPosition[]>(`/api/portfolio/positions?account_id=${query}`),
        this.request<DailyAccountSnapshot[]>(
          `/api/portfolio/daily-snapshots?account_id=${query}`,
        ),
      ])
      this.portfolioSummary = summary
      this.portfolioPositions = positions
      this.dailySnapshots = snapshots
    },
    async loadAuditEvents(filters: Record<string, string>) {
      const params = new URLSearchParams()
      Object.entries(filters).forEach(([key, value]) => {
        if (value) params.set(key, value)
      })
      const suffix = params.size ? `?${params.toString()}` : ""
      const page = await this.request<AuditPage>(`/api/audit/events${suffix}`)
      this.auditEvents = page.items
      this.auditNextCursor = page.next_cursor
    },
    async loadMoreAuditEvents(filters: Record<string, string>) {
      if (!this.auditNextCursor) return
      const params = new URLSearchParams()
      Object.entries(filters).forEach(([key, value]) => {
        if (value) params.set(key, value)
      })
      params.set("cursor", this.auditNextCursor)
      const page = await this.request<AuditPage>(
        `/api/audit/events?${params.toString()}`,
      )
      this.auditEvents.push(...page.items)
      this.auditNextCursor = page.next_cursor
    },
    async loadTrace(traceId: string) {
      this.activeTrace = await this.request<AuditEvent[]>(
        `/api/audit/traces/${encodeURIComponent(traceId)}`,
      )
    },
    async loadPersistence() {
      this.persistenceStatus = await this.request<PersistenceStatus>(
        "/api/system/persistence",
      )
    },
    async backupNow() {
      this.lastBackup = await this.request<BackupResult>("/api/system/backup", {
        method: "POST",
      })
      await this.loadPersistence()
    },
    async resumeRecoveredOrders(orderIds: string[]) {
      await this.request("/api/trading/orders/recovery/resume", {
        method: "POST",
        body: JSON.stringify({ order_ids: orderIds }),
      })
      await this.loadTrading()
    },
  },
})
