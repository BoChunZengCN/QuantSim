<script setup lang="ts">
import { reactive, ref } from "vue"
import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const form = reactive({ id: "sim-us", name: "US Simulator", market: "US", seed: 7 })
const symbol = ref("AAPL")

async function create() {
  await store.createSource(form)
}
</script>

<template>
  <article class="card">
    <h2>创建模拟数据源</h2>
    <div class="form-row">
      <input v-model="form.id" class="input" aria-label="数据源 ID" placeholder="数据源 ID" />
      <input v-model="form.name" class="input" aria-label="名称" placeholder="名称" />
      <input v-model="form.market" class="input" aria-label="市场" placeholder="市场" />
      <input v-model.number="form.seed" class="input" aria-label="随机种子" type="number" />
      <button class="button primary" @click="create">新建模拟数据源</button>
    </div>
  </article>
  <article class="card" style="margin-top:16px">
    <h2>数据源</h2>
    <table v-if="store.sources.length">
      <thead><tr><th>名称</th><th>市场</th><th>状态</th><th>订阅</th><th>操作</th></tr></thead>
      <tbody><tr v-for="source in store.sources" :key="source.id">
        <td><b>{{ source.name }}</b><div class="metric-label mono">{{ source.id }}</div></td>
        <td>{{ source.market }}</td><td><span class="status" :class="source.state">{{ source.state }}</span></td>
        <td><div>{{ source.symbols.join(", ") || "—" }}</div>
          <div class="actions" style="margin-top:7px"><input v-model="symbol" class="input" aria-label="标的" style="width:90px" /><button class="button" @click="store.addSymbol(source.id, symbol)">添加</button></div>
        </td>
        <td><div class="actions">
          <button v-if="source.state === 'created'" class="button primary" @click="store.action(source.id, 'start')">启动</button>
          <button v-if="source.state === 'running'" class="button" @click="store.action(source.id, 'pause')">暂停</button>
          <button v-if="source.state === 'paused'" class="button primary" @click="store.action(source.id, 'resume')">恢复</button>
          <button v-if="source.state !== 'stopped'" class="button" @click="store.action(source.id, 'stop')">停止</button>
          <button v-if="source.state === 'running'" class="button" @click="store.inject(source.id, 'delay')">注入延迟</button>
          <button v-if="source.state === 'running'" class="button" @click="store.inject(source.id, 'duplicate')">注入重复</button>
          <button v-if="source.state === 'running'" class="button" @click="store.inject(source.id, 'out_of_order')">注入乱序</button>
        </div></td>
      </tr></tbody>
    </table>
    <div v-else class="empty">尚未创建数据源。</div>
  </article>
</template>
