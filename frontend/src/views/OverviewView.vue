<script setup lang="ts">
import { computed } from "vue"
import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const latestRows = computed(() => Object.values(store.latest).slice(0, 8))
</script>

<template>
  <section class="grid metrics">
    <article class="card"><h2>运行数据源</h2><div class="metric-value accent">{{ store.runningSources }}</div><div class="metric-label">ACTIVE SOURCES</div></article>
    <article class="card"><h2>订阅标的</h2><div class="metric-value">{{ store.subscribedSymbols }}</div><div class="metric-label">SYMBOLS</div></article>
    <article class="card"><h2>已接收事件</h2><div class="metric-value">{{ store.quality.accepted }}</div><div class="metric-label">ACCEPTED EVENTS</div></article>
    <article class="card"><h2>最新延迟</h2><div class="metric-value">{{ store.quality.latency_ms ?? "—" }}<small> ms</small></div><div class="metric-label">END-TO-END</div></article>
  </section>
  <section class="grid two-column">
    <article class="card">
      <h2>最新市场活动</h2>
      <table v-if="latestRows.length">
        <thead><tr><th>标的</th><th>类型</th><th>买价 / 成交价</th><th>序号</th></tr></thead>
        <tbody><tr v-for="event in latestRows" :key="event.event_id">
          <td class="mono">{{ event.market }}:{{ event.symbol }}</td><td>{{ event.event_type }}</td>
          <td class="positive mono">{{ event.bid_price ?? event.price ?? "—" }}</td><td class="mono">{{ event.sequence ?? "—" }}</td>
        </tr></tbody>
      </table>
      <div v-else class="empty">启动一个模拟数据源后，实时行情会显示在这里。</div>
    </article>
    <article class="card">
      <h2>平台说明</h2>
      <p>当前版本运行于本地模拟模式，不连接任何真实交易或行情 API。</p>
      <p class="metric-label">数据通过标准化事件模型进入实时管线，为后续 Alpaca 与 A 股 Adapter 保留稳定边界。</p>
    </article>
  </section>
</template>
