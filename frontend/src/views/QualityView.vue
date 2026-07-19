<script setup lang="ts">
import { usePlatformStore } from "../stores/platform"
const store = usePlatformStore()
</script>

<template>
  <section class="grid metrics">
    <article class="card"><h2>有效事件</h2><div class="metric-value accent">{{ store.quality.accepted }}</div></article>
    <article class="card"><h2>重复事件</h2><div class="metric-value warning">{{ store.quality.duplicates }}</div></article>
    <article class="card"><h2>乱序事件</h2><div data-testid="out-of-order-count" class="metric-value warning">{{ store.quality.out_of_order }}</div></article>
    <article class="card"><h2>非法事件</h2><div class="metric-value danger">{{ store.quality.invalid }}</div></article>
  </section>
  <article class="card" style="margin-top:16px">
    <h2>延迟状态</h2>
    <div class="metric-value">{{ store.quality.latency_ms ?? "—" }} <small>ms</small></div>
    <p class="metric-label">从模拟源事件时间到平台接收时间的最新延迟。</p>
  </article>
</template>
