<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const market = ref("US")
const symbol = ref("AAPL")
const rows = computed(() => Object.values(store.comparison?.scores ?? {}))
const load = () => store.loadComparison(market.value, symbol.value)
onMounted(load)
</script>

<template>
  <article class="card">
    <div class="form-row">
      <input v-model="market" class="input" aria-label="市场" />
      <input v-model="symbol" class="input" aria-label="标的" />
      <button class="button primary" @click="load">刷新对比</button>
    </div>
    <h2>基准价格</h2>
    <div class="metric-value accent">{{ store.comparison?.benchmark.price ?? "—" }}</div>
    <div class="metric-label">来源：{{ store.comparison?.benchmark.source_id ?? "健康源中位数" }}</div>
  </article>
  <article class="card" style="margin-top:16px">
    <h2>来源质量</h2>
    <table v-if="rows.length">
      <thead><tr><th>来源</th><th>总分</th><th>状态</th><th>P95延迟</th><th>价格偏差</th><th>分项</th></tr></thead>
      <tbody><tr v-for="row in rows" :key="row.source_id">
        <td class="mono">{{ row.source_id }}</td><td class="metric-value" style="font-size:20px">{{ row.total }}</td>
        <td><span class="status">{{ row.state }}</span></td><td>{{ row.p95_latency_ms ?? "—" }} ms</td>
        <td>{{ row.deviation_percent ?? "证据不足" }}%</td>
        <td class="mono">A {{ row.availability }} / L {{ row.latency }} / C {{ row.completeness }} / P {{ row.accuracy }}</td>
      </tr></tbody>
    </table>
    <div v-else class="empty">同一标的启动多个模拟源后，可在这里比较质量。</div>
  </article>
</template>
