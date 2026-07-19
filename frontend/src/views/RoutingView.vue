<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const market = ref("US")
const symbol = ref("AAPL")
const selectedSource = ref("")
const routing = computed(() => store.comparison?.routing)
const sources = computed(() => Object.keys(store.comparison?.scores ?? {}))
const load = () => store.loadComparison(market.value, symbol.value)
onMounted(load)
</script>

<template>
  <section class="grid two-column">
    <article class="card">
      <h2>当前路由</h2>
      <div class="metric-value accent">{{ routing?.primary_source_id ?? "未分配" }}</div>
      <p>状态：<span class="status">{{ routing?.state ?? "unassigned" }}</span></p>
      <p class="metric-label">原因：{{ routing?.last_reason ?? "—" }}</p>
      <p class="metric-label">候选：{{ routing?.candidates?.join(", ") || "—" }}</p>
    </article>
    <article class="card">
      <h2>路由操作</h2>
      <div class="form-row" style="grid-template-columns:1fr auto">
        <select v-model="selectedSource" class="input" aria-label="数据源">
          <option value="">选择数据源</option>
          <option v-for="source in sources" :key="source" :value="source">{{ source }}</option>
        </select>
        <button class="button primary" @click="store.assignPrimary(market, symbol, selectedSource)">设为主源</button>
      </div>
      <div class="actions">
        <button class="button" @click="store.setBenchmark(market, symbol, selectedSource)">设为基准源</button>
        <button class="button" @click="store.setAutoSwitch(market, symbol, !(routing?.auto_switch_enabled ?? true))">
          {{ routing?.auto_switch_enabled === false ? "启用自动切换" : "暂停自动切换" }}
        </button>
        <button class="button" @click="load">刷新</button>
      </div>
    </article>
  </section>
</template>
