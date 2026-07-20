import { createRouter, createWebHistory } from "vue-router"

import EventsView from "../views/EventsView.vue"
import MarketView from "../views/MarketView.vue"
import OverviewView from "../views/OverviewView.vue"
import QualityView from "../views/QualityView.vue"
import QualityConfigView from "../views/QualityConfigView.vue"
import ComparisonView from "../views/ComparisonView.vue"
import RoutingView from "../views/RoutingView.vue"
import SourcesView from "../views/SourcesView.vue"
import TradingView from "../views/TradingView.vue"
import TradingPolicyView from "../views/TradingPolicyView.vue"

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", component: OverviewView, meta: { title: "平台总览" } },
    { path: "/market", component: MarketView, meta: { title: "实时行情" } },
    { path: "/sources", component: SourcesView, meta: { title: "数据源管理" } },
    { path: "/quality", component: QualityView, meta: { title: "数据质量" } },
    { path: "/events", component: EventsView, meta: { title: "系统事件" } },
    { path: "/comparison", component: ComparisonView, meta: { title: "多源对比" } },
    { path: "/routing", component: RoutingView, meta: { title: "主备路由" } },
    { path: "/quality-config", component: QualityConfigView, meta: { title: "质量配置" } },
    { path: "/trading", component: TradingView, meta: { title: "模拟交易" } },
    { path: "/trading-policy", component: TradingPolicyView, meta: { title: "交易规则" } },
  ],
})
