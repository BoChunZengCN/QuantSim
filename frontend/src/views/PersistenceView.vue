<script setup lang="ts">
import { computed, onMounted, ref } from "vue"

import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const selected = ref<string[]>([])
const pendingOrders = computed(() => store.tradingOrders.filter((item) => item.recovery_status === "RECOVERY_PENDING"))

async function backup() {
  await store.backupNow()
}

async function resume() {
  if (!selected.value.length) return
  await store.resumeRecoveredOrders(selected.value)
  selected.value = []
}

onMounted(async () => {
  await Promise.all([store.loadPersistence(), store.loadTrading()])
})
</script>

<template>
  <section class="workspace-stack">
    <div class="grid persistence-grid">
      <div class="card"><h2>本地数据库</h2><strong class="metric-value">SQLite v{{ store.persistenceStatus?.schema_version ?? "--" }}</strong><p class="mono path-text">{{ store.persistenceStatus?.database_path ?? "未连接" }}</p><span class="status" :class="{ paused: !store.persistenceStatus?.writable }">{{ store.persistenceStatus?.writable ? "可安全写入" : "只读 / 不可用" }}</span></div>
      <div class="card"><h2>备份</h2><p>最近备份：{{ store.persistenceStatus?.last_backup_at ? new Date(store.persistenceStatus.last_backup_at).toLocaleString() : "尚未备份" }}</p><button class="button primary" @click="backup">立即备份</button><p v-if="store.lastBackup" class="positive mono">已生成 {{ store.lastBackup.path }}</p></div>
      <div class="card"><h2>恢复保护</h2><strong class="metric-value">{{ store.persistenceStatus?.pending_recovery_orders ?? 0 }}</strong><p>未完成订单重启后不会自动成交，必须在此确认恢复。</p></div>
    </div>

    <div class="card">
      <div class="workspace-heading"><div><h2>待恢复订单</h2><p>仅选择确认后重新参与模拟撮合的订单。</p></div><button class="button primary" :disabled="!selected.length" @click="resume">恢复所选订单</button></div>
      <table>
        <thead><tr><th>选择</th><th>订单</th><th>账户</th><th>标的</th><th>方向</th><th>剩余数量</th><th>限价</th></tr></thead>
        <tbody><tr v-for="item in pendingOrders" :key="item.order_id"><td><input v-model="selected" type="checkbox" :value="item.order_id" /></td><td class="mono">{{ item.order_id.slice(0, 8) }}</td><td>{{ item.account_id }}</td><td>{{ item.symbol }}</td><td>{{ item.side }}</td><td>{{ item.remaining_quantity }}</td><td>{{ item.limit_price ?? "市价" }}</td></tr></tbody>
      </table>
      <div v-if="!pendingOrders.length" class="empty">没有待恢复订单</div>
    </div>
  </section>
</template>
