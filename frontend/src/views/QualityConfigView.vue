<script setup lang="ts">
import { onMounted, reactive, ref, watch } from "vue"
import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const error = ref("")
const form = reactive({
  window_seconds: 300, refresh_seconds: 10, no_data_timeout_seconds: 10,
  degraded_score: 60, recovery_score: 70, cooldown_seconds: 30,
  price_deviation_limit_percent: 5,
  weights: { availability: 35, latency: 25, completeness: 20, accuracy: 20 },
})
onMounted(() => store.loadQualityConfig())
watch(() => store.qualityConfig, (value) => value && Object.assign(form, value))
async function save() {
  error.value = store.validateQualityConfig(form)
  if (!error.value) await store.saveQualityConfig(form)
}
</script>

<template>
  <article class="card">
    <h2>全局质量配置</h2>
    <div v-if="error" class="error-banner">{{ error }}</div>
    <div class="grid metrics">
      <label>窗口秒数<input v-model.number="form.window_seconds" class="input" type="number" /></label>
      <label>刷新秒数<input v-model.number="form.refresh_seconds" class="input" type="number" /></label>
      <label>无行情超时<input v-model.number="form.no_data_timeout_seconds" class="input" type="number" /></label>
      <label>冷却秒数<input v-model.number="form.cooldown_seconds" class="input" type="number" /></label>
      <label>异常评分<input v-model.number="form.degraded_score" class="input" type="number" /></label>
      <label>恢复评分<input v-model.number="form.recovery_score" class="input" type="number" /></label>
      <label>价格偏差阈值<input v-model.number="form.price_deviation_limit_percent" class="input" type="number" /></label>
    </div>
    <h2 style="margin-top:22px">评分权重</h2>
    <div class="grid metrics">
      <label>可用性<input v-model.number="form.weights.availability" class="input" type="number" /></label>
      <label>延迟<input v-model.number="form.weights.latency" class="input" type="number" /></label>
      <label>完整性<input v-model.number="form.weights.completeness" class="input" type="number" /></label>
      <label>准确性<input v-model.number="form.weights.accuracy" class="input" type="number" /></label>
    </div>
    <button class="button primary" style="margin-top:22px" @click="save">保存并立即生效</button>
  </article>
</template>
