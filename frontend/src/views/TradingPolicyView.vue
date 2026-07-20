<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue"

import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const market = ref("CN")
const message = ref("")
const rolloverDate = ref(new Date().toISOString().slice(0, 10))
const form = reactive({
  commission_rate: "0", commission_per_share: "0", minimum_commission: "0",
  stamp_duty_rate: "0", transfer_fee_rate: "0", slippage_bps: "2",
  max_order_notional: "0", max_symbol_position_value: "0",
  max_total_position_percent: "80", min_cash_buffer_percent: "10",
  order_notional_enabled: true, symbol_position_enabled: true,
  total_exposure_enabled: true, cash_buffer_enabled: true,
  buy_lot_size: "0", price_limit_percent: "0", t_plus_one: false,
})
const current = computed(() => store.tradingPolicy?.markets[market.value])

function sync() {
  if (current.value) Object.assign(form, current.value)
}

async function save() {
  message.value = ""
  if (Number(form.max_total_position_percent) + Number(form.min_cash_buffer_percent) > 100) {
    message.value = "总持仓比例与最低现金缓冲之和不能超过 100%"
    return
  }
  try {
    await store.saveTradingPolicy(market.value, { ...form })
    message.value = `配置已保存，当前版本 ${store.tradingPolicy?.version}`
  } catch (caught) {
    message.value = caught instanceof Error ? caught.message : "保存失败"
  }
}

async function rollover() {
  await store.rolloverSettlement("CN", rolloverDate.value)
  message.value = `已执行 ${rolloverDate.value} A股结算滚动`
}

watch(market, sync)
watch(() => store.tradingPolicy, sync)
onMounted(() => store.loadTradingPolicy())
</script>

<template>
  <section class="trading-stack">
    <div class="simulation-warning">以下规则与费率仅用于本地模拟，不代表真实交易所或券商规则</div>
    <div v-if="message" class="card">{{ message }}</div>
    <article class="card">
      <div class="policy-header">
        <div>
          <h2>交易政策配置 · 版本 {{ store.tradingPolicy?.version ?? "--" }}</h2>
          <div class="side-switch">
            <button :class="{ active: market === 'CN' }" @click="market = 'CN'">A股 / RMB</button>
            <button :class="{ active: market === 'US' }" @click="market = 'US'">美股 / USD</button>
          </div>
        </div>
        <button class="button primary" @click="save">保存并生成新版本</button>
      </div>
      <h2>费用与滑点</h2>
      <div class="grid policy-grid">
        <label>佣金率<input v-model="form.commission_rate" class="input" /></label>
        <label>每股佣金<input v-model="form.commission_per_share" class="input" /></label>
        <label>最低佣金<input v-model="form.minimum_commission" class="input" /></label>
        <label>卖出印花税率<input v-model="form.stamp_duty_rate" class="input" /></label>
        <label>过户费率<input v-model="form.transfer_fee_rate" class="input" /></label>
        <label>滑点 bps<input v-model="form.slippage_bps" class="input" /></label>
      </div>
      <h2 style="margin-top:24px">市场规则</h2>
      <div class="grid policy-grid">
        <label>买入每手数量<input v-model="form.buy_lot_size" class="input" /></label>
        <label>涨跌停比例 %<input v-model="form.price_limit_percent" class="input" /></label>
        <label class="check-row"><input v-model="form.t_plus_one" type="checkbox" />启用 T+1</label>
      </div>
      <h2 style="margin-top:24px">基础风控</h2>
      <div class="grid policy-grid">
        <label>单笔最大金额<input v-model="form.max_order_notional" class="input" /></label>
        <label>单标的持仓上限<input v-model="form.max_symbol_position_value" class="input" /></label>
        <label>总持仓上限 %<input v-model="form.max_total_position_percent" class="input" /></label>
        <label>最低现金缓冲 %<input v-model="form.min_cash_buffer_percent" class="input" /></label>
        <label class="check-row"><input v-model="form.order_notional_enabled" type="checkbox" />启用单笔限制</label>
        <label class="check-row"><input v-model="form.symbol_position_enabled" type="checkbox" />启用单标的限制</label>
        <label class="check-row"><input v-model="form.total_exposure_enabled" type="checkbox" />启用总持仓限制</label>
        <label class="check-row"><input v-model="form.cash_buffer_enabled" type="checkbox" />启用现金缓冲</label>
      </div>
    </article>

    <article class="card">
      <h2>A 股 T+1 结算滚动</h2>
      <div class="actions">
        <input v-model="rolloverDate" class="input" style="width:220px" type="date" />
        <button class="button" @click="rollover">模拟进入下一交易日</button>
      </div>
    </article>

    <div class="grid two-column">
      <article class="card">
        <h2>配置审计</h2>
        <table><thead><tr><th>版本</th><th>市场</th><th>时间</th></tr></thead>
          <tbody><tr v-for="item in store.tradingPolicyAudits" :key="String(item.version)">
            <td>{{ item.version }}</td><td>{{ item.market }}</td><td>{{ item.changed_at }}</td>
          </tr></tbody>
        </table>
        <div v-if="!store.tradingPolicyAudits.length" class="empty">暂无配置变更</div>
      </article>
      <article class="card">
        <h2>拒单审计</h2>
        <table><thead><tr><th>请求</th><th>市场</th><th>标的</th><th>版本</th></tr></thead>
          <tbody><tr v-for="item in store.tradingRejections" :key="String(item.client_request_id)">
            <td class="mono">{{ item.client_request_id }}</td><td>{{ item.market }}</td><td>{{ item.symbol }}</td><td>{{ item.config_version }}</td>
          </tr></tbody>
        </table>
        <div v-if="!store.tradingRejections.length" class="empty">暂无拒单</div>
      </article>
    </div>
  </section>
</template>
