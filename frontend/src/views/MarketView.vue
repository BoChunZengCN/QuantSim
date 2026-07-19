<script setup lang="ts">
import { computed } from "vue"
import { usePlatformStore } from "../stores/platform"
const store = usePlatformStore()
const rows = computed(() => Object.values(store.latest))
</script>

<template>
  <article class="card">
    <h2>实时 Quote / Trade</h2>
    <table v-if="rows.length">
      <thead><tr><th>市场</th><th>标的</th><th>类型</th><th>买价</th><th>卖价</th><th>成交价</th><th>数量</th></tr></thead>
      <tbody><tr v-for="event in rows" :key="event.event_id">
        <td>{{ event.market }}</td><td class="mono">{{ event.symbol }}</td><td>{{ event.event_type }}</td>
        <td class="positive mono">{{ event.bid_price ?? "—" }}</td><td class="mono">{{ event.ask_price ?? "—" }}</td>
        <td class="positive mono">{{ event.price ?? "—" }}</td><td class="mono">{{ event.quantity ?? event.bid_size ?? "—" }}</td>
      </tr></tbody>
    </table>
    <div v-else class="empty">暂无实时行情，请先创建数据源并添加订阅。</div>
  </article>
</template>
