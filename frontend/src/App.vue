<script setup lang="ts">
import { computed, onMounted } from "vue"
import { RouterLink, RouterView, useRoute } from "vue-router"
import { NConfigProvider, NMessageProvider, darkTheme } from "naive-ui"

import { usePlatformStore } from "./stores/platform"

const route = useRoute()
const store = usePlatformStore()
const title = computed(() => String(route.meta.title ?? "QuantSim"))
const navigation = [
  ["/", "总览", "01"],
  ["/market", "实时行情", "02"],
  ["/sources", "数据源管理", "03"],
  ["/quality", "数据质量", "04"],
  ["/events", "系统事件", "05"],
  ["/comparison", "多源对比", "06"],
  ["/routing", "主备路由", "07"],
  ["/quality-config", "质量配置", "08"],
  ["/trading", "模拟交易", "09"],
  ["/trading-policy", "交易规则", "10"],
  ["/portfolio", "资产与收益", "11"],
  ["/audit", "审计与追踪", "12"],
  ["/persistence", "本地持久化", "13"],
]

onMounted(async () => {
  await store.refresh()
  store.connect()
})
</script>

<template>
  <n-config-provider :theme="darkTheme">
    <n-message-provider>
      <div class="shell">
        <aside class="sidebar">
          <div class="brand">
            <span class="brand-mark">Q</span>
            <div><strong>QuantSim</strong><small>DATA PLATFORM</small></div>
          </div>
          <nav>
            <router-link v-for="[path, label, index] in navigation" :key="path" :to="path">
              <span>{{ index }}</span>{{ label }}
            </router-link>
          </nav>
          <div class="sidebar-footer">
            <span class="pulse" :class="{ live: store.socketState === 'connected' }" />
            {{ store.socketState === "connected" ? "实时链路已连接" : "实时链路连接中" }}
          </div>
        </aside>

        <main>
          <header>
            <div><p class="eyebrow">LOCAL WORKSPACE / V1</p><h1>{{ title }}</h1></div>
            <div class="header-status">
              <span>模拟数据模式</span>
              <b>{{ store.health?.status === "ok" ? "SYSTEM ONLINE" : "SYSTEM OFFLINE" }}</b>
            </div>
          </header>
          <div v-if="store.error" class="error-banner">{{ store.error }}</div>
          <router-view />
        </main>
      </div>
    </n-message-provider>
  </n-config-provider>
</template>
