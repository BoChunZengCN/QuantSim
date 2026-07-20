<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue"

import { usePlatformStore } from "../stores/platform"

const store = usePlatformStore()
const error = ref("")
const preview = ref()
const activeTab = ref("positions")
const form = reactive({
  symbol: "AAPL",
  side: "BUY",
  order_type: "LIMIT",
  quantity: "10",
  limit_price: "100",
  previous_close: "",
})
const account = computed(() =>
  store.tradingAccounts.find((item) => item.account_id === store.selectedTradingAccountId),
)
const quote = computed(() => {
  if (!account.value) return undefined
  return store.latest[`${account.value.market}:${form.symbol.trim().toUpperCase()}`]
})
const positions = computed(() =>
  store.tradingPositions.filter((item) => item.account_id === store.selectedTradingAccountId),
)
const orders = computed(() =>
  store.tradingOrders.filter((item) => item.account_id === store.selectedTradingAccountId),
)
const fills = computed(() =>
  store.tradingFills.filter((item) => item.account_id === store.selectedTradingAccountId),
)
const activeOrders = computed(() =>
  orders.value.filter((item) => ["OPEN", "PARTIALLY_FILLED"].includes(item.status)),
)
const marketValue = computed(() =>
  positions.value.reduce(
    (sum, item) => sum + Number(item.latest_price ?? 0) * Number(item.quantity),
    0,
  ),
)

async function submit() {
  error.value = ""
  if (!account.value) return
  if (form.order_type === "MARKET" && !quote.value?.ask_price) {
    error.value = "市价单需要有效的选定报价"
    return
  }
  try {
    const payload = {
      client_request_id: `${Date.now()}-${Math.random()}`,
      account_id: account.value.account_id,
      market: account.value.market,
      symbol: form.symbol.trim().toUpperCase(),
      side: form.side,
      order_type: form.order_type,
      quantity: form.quantity,
      ...(form.order_type === "LIMIT" ? { limit_price: form.limit_price } : {}),
      ...(form.previous_close ? { previous_close: form.previous_close } : {}),
    }
    preview.value = await store.previewOrder(payload)
    if (!preview.value.accepted) {
      error.value = "规则预检未通过，请查看检查结果"
      return
    }
    await store.submitOrder(payload)
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "下单失败"
  }
}

async function runPreview() {
  error.value = ""
  if (!account.value) return
  try {
    preview.value = await store.previewOrder({
      client_request_id: `preview-${Date.now()}`,
      account_id: account.value.account_id,
      market: account.value.market,
      symbol: form.symbol.trim().toUpperCase(),
      side: form.side,
      order_type: form.order_type,
      quantity: form.quantity,
      ...(form.order_type === "LIMIT" ? { limit_price: form.limit_price } : {}),
      ...(form.previous_close ? { previous_close: form.previous_close } : {}),
    })
  } catch (caught) {
    preview.value = null
    error.value = caught instanceof Error ? caught.message : "预检失败"
  }
}

async function cancel(orderId) {
  error.value = ""
  try {
    await store.cancelOrder(orderId)
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "撤单失败"
  }
}

onMounted(() => store.loadTrading())
</script>

<template>
  <section class="trading-stack">
    <div class="simulation-warning">仅模拟交易，不会向任何真实券商或交易所发送订单</div>
    <div v-if="error" class="error-banner">{{ error }}</div>

    <article class="card trading-toolbar">
      <label>
        模拟账户
        <select v-model="store.selectedTradingAccountId" class="input">
          <option v-for="item in store.tradingAccounts" :key="item.account_id" :value="item.account_id">
            {{ item.name }} · {{ item.market }} · {{ item.currency === "CNY" ? "RMB" : "USD" }}
          </option>
        </select>
      </label>
      <div><span>当前市场</span><strong>{{ account?.market ?? "--" }}</strong></div>
      <div><span>结算币种</span><strong>{{ account?.currency === "CNY" ? "RMB" : "USD" }}</strong></div>
      <div><span>实时链路</span><strong class="accent">{{ store.socketState }}</strong></div>
    </article>

    <div class="grid trading-main">
      <article class="card">
        <h2>下单面板</h2>
        <div class="side-switch">
          <button :class="{ active: form.side === 'BUY' }" @click="form.side = 'BUY'">买入</button>
          <button :class="{ active: form.side === 'SELL' }" @click="form.side = 'SELL'">卖出</button>
        </div>
        <label>标的代码<input v-model="form.symbol" class="input mono" /></label>
        <label>
          订单类型
          <select v-model="form.order_type" class="input">
            <option value="LIMIT">限价单</option>
            <option value="MARKET">市价单</option>
          </select>
        </label>
        <label v-if="form.order_type === 'LIMIT'">
          限价<input v-model="form.limit_price" class="input mono" type="number" min="0.01" step="0.01" />
        </label>
        <label>数量<input v-model="form.quantity" class="input mono" type="number" min="0.0001" /></label>
        <label v-if="account?.market === 'CN'">前收盘价（涨跌停检查）<input v-model="form.previous_close" class="input mono" type="number" min="0.01" /></label>
        <button class="button" style="width:100%;margin-top:8px" @click="runPreview">规则预检</button>
        <button class="button primary submit-order" @click="submit">
          {{ form.side === "BUY" ? "提交买单" : "提交卖单" }}
        </button>
      </article>

      <article class="card policy-preview">
        <h2>规则预检</h2>
        <div v-if="preview" class="preview-summary">
          <span :class="preview.accepted ? 'positive' : 'danger'">{{ preview.accepted ? "可以下单" : "禁止下单" }}</span>
          <p>预计成交价 <b>{{ preview.estimated_price }}</b></p>
          <p>预计费用 <b>{{ preview.estimated_fees.total_fee }}</b></p>
          <p>预计冻结 <b>{{ preview.estimated_frozen_cash }}</b></p>
          <ul class="policy-checks">
            <li v-for="item in preview.checks" :key="item.rule_id" :class="item.status === 'FAIL' ? 'danger' : item.status === 'SKIP' ? 'warning' : 'positive'">
              {{ item.status }} · {{ item.message }} <small>{{ item.code }}</small>
            </li>
          </ul>
        </div>
        <div v-else class="empty">填写订单后执行规则预检</div>
      </article>

      <article class="card quote-card">
        <h2>平台选定行情</h2>
        <div class="quote-symbol">{{ form.symbol.toUpperCase() }}</div>
        <div class="quote-grid">
          <div><span>买一</span><strong class="positive">{{ quote?.bid_price ?? "--" }}</strong></div>
          <div><span>卖一</span><strong class="danger">{{ quote?.ask_price ?? "--" }}</strong></div>
          <div><span>买量</span><strong>{{ quote?.bid_size ?? "--" }}</strong></div>
          <div><span>卖量</span><strong>{{ quote?.ask_size ?? "--" }}</strong></div>
        </div>
        <p>数据源：<span class="mono">{{ quote?.source_id ?? "等待路由行情" }}</span></p>
      </article>

      <article class="card">
        <h2>账户资金</h2>
        <div class="fund-grid">
          <div><span>现金余额</span><strong>{{ account?.cash_balance ?? "--" }}</strong></div>
          <div><span>可用资金</span><strong>{{ account?.available_cash ?? "--" }}</strong></div>
          <div><span>冻结资金</span><strong class="warning">{{ account?.frozen_cash ?? "--" }}</strong></div>
          <div><span>持仓市值</span><strong>{{ marketValue.toFixed(2) }}</strong></div>
        </div>
      </article>
    </div>

    <article class="card">
      <div class="trading-tabs">
        <button :class="{ active: activeTab === 'positions' }" @click="activeTab = 'positions'">持仓</button>
        <button :class="{ active: activeTab === 'orders' }" @click="activeTab = 'orders'">委托 ({{ activeOrders.length }})</button>
        <button :class="{ active: activeTab === 'fills' }" @click="activeTab = 'fills'">成交</button>
      </div>

      <table v-if="activeTab === 'positions'">
        <thead><tr><th>标的</th><th>数量</th><th>可用</th><th>当日未结算</th><th>成本</th><th>最新价</th><th>浮动盈亏</th><th>已实现盈亏</th></tr></thead>
        <tbody>
          <tr v-for="item in positions" :key="`${item.market}:${item.symbol}`">
            <td class="mono">{{ item.symbol }}</td><td>{{ item.quantity }}</td><td>{{ item.available_quantity }}</td><td>{{ item.unsettled_quantity }}</td>
            <td>{{ item.average_cost }}</td><td>{{ item.latest_price ?? "--" }}</td>
            <td :class="Number(item.unrealized_pnl) >= 0 ? 'positive' : 'danger'">{{ item.unrealized_pnl }}</td>
            <td>{{ item.realized_pnl }}</td>
          </tr>
        </tbody>
      </table>

      <table v-else-if="activeTab === 'orders'">
        <thead><tr><th>标的</th><th>方向</th><th>类型</th><th>数量</th><th>成交</th><th>价格</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="item in orders" :key="item.order_id">
            <td class="mono">{{ item.symbol }}</td><td>{{ item.side }}</td><td>{{ item.order_type }}</td>
            <td>{{ item.quantity }}</td><td>{{ item.filled_quantity }}</td><td>{{ item.limit_price ?? "市价" }}</td>
            <td><span class="status">{{ item.status }}</span></td>
            <td><button v-if="['OPEN', 'PARTIALLY_FILLED'].includes(item.status)" class="button" @click="cancel(item.order_id)">撤单</button></td>
          </tr>
        </tbody>
      </table>

      <table v-else>
        <thead><tr><th>时间</th><th>标的</th><th>方向</th><th>数量</th><th>原始价</th><th>成交价</th><th>费用</th><th>行情源</th></tr></thead>
        <tbody>
          <tr v-for="item in fills" :key="item.fill_id">
            <td>{{ new Date(item.created_at).toLocaleString() }}</td><td class="mono">{{ item.symbol }}</td>
            <td>{{ item.side }}</td><td>{{ item.quantity }}</td><td>{{ item.raw_price }}</td><td>{{ item.price }}</td><td>{{ item.total_fee }}</td><td class="mono">{{ item.source_id }}</td>
          </tr>
        </tbody>
      </table>
      <div v-if="activeTab === 'positions' && !positions.length" class="empty">暂无持仓</div>
      <div v-if="activeTab === 'orders' && !orders.length" class="empty">暂无委托</div>
      <div v-if="activeTab === 'fills' && !fills.length" class="empty">暂无成交</div>
    </article>
  </section>
</template>
