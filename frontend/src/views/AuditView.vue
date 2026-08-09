<script setup lang="ts">
import { computed, onMounted, reactive } from "vue"

import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const filters = reactive({
  account_id: "",
  market: "",
  symbol: "",
  order_id: "",
  event_type: "",
  result: "",
  start: "",
  end: "",
})
function apiFilters() {
  return {
    ...filters,
    start: filters.start ? new Date(filters.start).toISOString() : "",
    end: filters.end ? new Date(filters.end).toISOString() : "",
  }
}
const exportUrl = computed(() => {
  const params = new URLSearchParams()
  Object.entries(apiFilters()).forEach(([key, value]) => { if (value) params.set(key, value) })
  return `/api/exports/audit.csv${params.size ? `?${params.toString()}` : ""}`
})

async function search() {
  await store.loadAuditEvents(apiFilters())
}

async function loadMore() {
  await store.loadMoreAuditEvents(apiFilters())
}

onMounted(async () => {
  if (!store.tradingAccounts.length) await store.loadTrading()
  await search()
})
</script>

<template>
  <section class="workspace-stack">
    <div class="card">
      <div class="workspace-heading"><div><h2>审计事件</h2><p>查询下单、风控、成交、资金、持仓、配置与系统操作。</p></div><a class="button" :href="exportUrl" download>导出当前筛选 CSV</a></div>
      <div class="audit-filters">
        <label>账户<select v-model="filters.account_id" class="input"><option value="">全部</option><option v-for="account in store.tradingAccounts" :key="account.account_id" :value="account.account_id">{{ account.name }}</option></select></label>
        <label>市场<select v-model="filters.market" class="input"><option value="">全部</option><option value="US">美股</option><option value="CN">A股</option></select></label>
        <label>标的<input v-model="filters.symbol" class="input" placeholder="AAPL / 600000" /></label>
        <label>订单<input v-model="filters.order_id" data-testid="audit-filter-order-id" class="input" placeholder="订单 ID" /></label>
        <label>事件<input v-model="filters.event_type" class="input" placeholder="ORDER_CREATED" /></label>
        <label>结果<select v-model="filters.result" class="input"><option value="">全部</option><option value="SUCCESS">成功</option><option value="REJECTED">拒绝</option><option value="FAILED">失败</option></select></label>
        <label>开始时间<input v-model="filters.start" data-testid="audit-filter-start" class="input" type="datetime-local" /></label>
        <label>结束时间<input v-model="filters.end" data-testid="audit-filter-end" class="input" type="datetime-local" /></label>
        <button class="button primary" @click="search">查询</button>
      </div>
      <table>
        <thead><tr><th>时间</th><th>事件</th><th>账户</th><th>标的</th><th>结果</th><th>说明</th><th>追踪</th></tr></thead>
        <tbody><tr v-for="item in store.auditEvents" :key="item.audit_id"><td class="mono">{{ new Date(item.occurred_at).toLocaleString() }}</td><td>{{ item.event_type }}</td><td>{{ item.account_id ?? "--" }}</td><td>{{ item.symbol ?? "--" }}</td><td><span class="status" :class="{ paused: item.result !== 'SUCCESS' }">{{ item.result }}</span></td><td>{{ item.message }}</td><td><button class="button" :data-testid="`audit-trace-${item.trace_id}`" @click="store.loadTrace(item.trace_id)">查看追踪</button></td></tr></tbody>
      </table>
      <div v-if="!store.auditEvents.length" class="empty">暂无审计事件</div>
      <button v-if="store.auditNextCursor" data-testid="audit-load-more" class="button" @click="loadMore">加载更多</button>
    </div>

    <div class="card">
      <h2>交易生命周期</h2>
      <div v-if="store.activeTrace.length" class="timeline">
        <article v-for="item in store.activeTrace" :key="item.audit_id"><span>{{ item.sequence }}</span><div><b>{{ item.event_type }}</b><small>{{ item.message }} · {{ new Date(item.occurred_at).toLocaleString() }}</small><pre v-if="item.reason_code || Object.keys(item.metadata).length">{{ JSON.stringify({ reason_code: item.reason_code, ...item.metadata }, null, 2) }}</pre><div v-if="item.before_state || item.after_state" class="audit-state-diff"><div v-if="item.before_state"><b>变更前</b><pre>{{ JSON.stringify(item.before_state, null, 2) }}</pre></div><div v-if="item.after_state"><b>变更后</b><pre>{{ JSON.stringify(item.after_state, null, 2) }}</pre></div></div></div></article>
      </div>
      <div v-else class="empty">选择一条记录查看完整追踪链</div>
    </div>
  </section>
</template>
