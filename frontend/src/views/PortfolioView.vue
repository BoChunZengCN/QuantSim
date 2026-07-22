<script setup lang="ts">
import { computed, onMounted, watch } from "vue"

import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const summary = computed(() => store.portfolioSummary)

const chartPoints = computed(() => {
  const values = store.dailySnapshots.map((item) => Number(item.total_assets))
  if (!values.length) return ""
  const min = Math.min(...values)
  const max = Math.max(...values)
  const span = max - min || 1
  return values
    .map((value, index) => {
      const x = values.length === 1 ? 0 : (index / (values.length - 1)) * 600
      const y = 130 - ((value - min) / span) * 110
      return `${x},${y}`
    })
    .join(" ")
})

async function load() {
  if (store.selectedTradingAccountId) {
    await store.loadPortfolio(store.selectedTradingAccountId)
  }
}

onMounted(async () => {
  if (!store.tradingAccounts.length) await store.loadTrading()
  await load()
})

watch(() => store.selectedTradingAccountId, load)
</script>

<template>
  <section class="workspace-stack">
    <div class="card workspace-toolbar">
      <div>
        <h2>长期模拟资产</h2>
        <p>账户、持仓与收益数据在本地持续保存，重启后自动恢复。</p>
      </div>
      <label>
        模拟账户
        <select v-model="store.selectedTradingAccountId" class="input">
          <option v-for="account in store.tradingAccounts" :key="account.account_id" :value="account.account_id">
            {{ account.name }} · {{ account.currency }}
          </option>
        </select>
      </label>
    </div>

    <div v-if="summary" class="grid portfolio-metrics">
      <div class="card"><span>总资产</span><strong>{{ summary.total_assets }}</strong><small>{{ summary.currency }}</small></div>
      <div class="card"><span>持仓市值</span><strong>{{ summary.market_value }}</strong><small>现金 {{ summary.cash }}</small></div>
      <div class="card"><span>当日盈亏</span><strong :class="Number(summary.daily_pnl) >= 0 ? 'positive' : 'danger'">{{ summary.daily_pnl }}</strong><small>按市场交易日</small></div>
      <div class="card"><span>累计盈亏</span><strong :class="Number(summary.cumulative_pnl) >= 0 ? 'positive' : 'danger'">{{ summary.cumulative_pnl }}</strong><small>{{ summary.cumulative_return_percent }}%</small></div>
      <div class="card"><span>已实现 / 浮动</span><strong>{{ summary.realized_pnl }} / {{ summary.unrealized_pnl }}</strong><small>累计费用 {{ summary.cumulative_fees }}</small></div>
    </div>

    <div class="card">
      <h2>持仓盯市</h2>
      <table>
        <thead><tr><th>标的</th><th>数量</th><th>可卖 / 冻结</th><th>平均成本</th><th>当前价</th><th>市值</th><th>浮动盈亏</th><th>收益率</th></tr></thead>
        <tbody>
          <tr v-for="item in store.portfolioPositions" :key="`${item.market}:${item.symbol}`">
            <td class="mono">{{ item.symbol }}</td><td>{{ item.quantity }}</td><td>{{ item.available_quantity }} / {{ item.frozen_quantity }}</td>
            <td>{{ item.average_cost }}</td><td>{{ item.current_price ?? "--" }}</td><td>{{ item.market_value }}</td>
            <td :class="Number(item.unrealized_pnl) >= 0 ? 'positive' : 'danger'">{{ item.unrealized_pnl }}</td>
            <td>{{ item.return_percent }}%</td>
          </tr>
        </tbody>
      </table>
      <div v-if="!store.portfolioPositions.length" class="empty">暂无持仓</div>
    </div>

    <div class="grid two-column">
      <div class="card net-value-card">
        <h2>资产曲线</h2>
        <svg viewBox="0 0 600 150" role="img" aria-label="每日净值曲线">
          <polyline v-if="chartPoints" :points="chartPoints" fill="none" stroke="#20d6a3" stroke-width="3" />
        </svg>
      </div>
      <div class="card">
        <h2>每日资产快照</h2>
        <table>
          <thead><tr><th>市场日期</th><th>总资产</th><th>当日盈亏</th><th>状态</th></tr></thead>
          <tbody><tr v-for="item in store.dailySnapshots" :key="item.market_date"><td>{{ item.market_date }}</td><td>{{ item.total_assets }}</td><td>{{ item.daily_pnl }}</td><td><span class="status" :class="{ paused: !item.valuation_complete }">{{ item.valuation_complete ? "完整" : "待行情" }}</span></td></tr></tbody>
        </table>
      </div>
    </div>
  </section>
</template>
