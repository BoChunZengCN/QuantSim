import { expect, test, type APIRequestContext, type APIResponse } from "@playwright/test"

async function expectSuccess(response: APIResponse) {
  expect(response.ok()).toBeTruthy()
}

async function seedAndFillUsdOrder(request: APIRequestContext): Promise<string> {
  const sourceId = `persistent-audit-${Date.now()}`
  const traceId = `persistent-audit-trace-${sourceId}`
  await expectSuccess(await request.post("/api/sources", {
    data: { id: sourceId, name: "Persistent Audit Simulator", market: "US", seed: 29 },
  }))
  await expectSuccess(await request.post(`/api/sources/${sourceId}/subscriptions`, {
    data: { symbol: "AAPL" },
  }))
  await expectSuccess(await request.put("/api/routing/US/AAPL/primary", {
    data: { source_id: sourceId },
  }))
  await expectSuccess(await request.post(`/api/sources/${sourceId}/actions/start`))

  await expect.poll(async () => {
    const response = await request.get("/api/trading/quotes/US/AAPL")
    return response.ok()
  }, { timeout: 10_000 }).toBeTruthy()

  const created = await request.post("/api/trading/orders", {
    headers: { "x-request-id": traceId },
    data: {
      client_request_id: `persistent-audit-order-${sourceId}`,
      account_id: "paper-usd",
      market: "US",
      symbol: "AAPL",
      side: "BUY",
      order_type: "MARKET",
      quantity: "1",
    },
  })
  await expectSuccess(created)
  const orderId = (await created.json()).order_id

  await expect.poll(async () => {
    const response = await request.get("/api/trading/fills?account_id=paper-usd")
    const fills = await response.json()
    return fills.some((fill: { order_id: string }) => fill.order_id === orderId)
  }, { timeout: 10_000 }).toBeTruthy()

  return traceId
}

test("persistent account exposes valuation and audit trace", async ({ page }) => {
  const traceId = await seedAndFillUsdOrder(page.request)
  await page.goto("/portfolio")
  await expect(page.getByText("AAPL")).toBeVisible()
  await page.goto("/audit")
  await page.getByLabel("标的").fill("AAPL")
  await page.getByRole("button", { name: "查询" }).click()
  await page.getByTestId(`audit-trace-${traceId}`).first().click()
  await expect(page.getByText("ORDER_FILLED")).toBeVisible()
})

test("operator creates a source and observes simulated market data", async ({ page }) => {
  await page.goto("/")
  await expect(page.getByText("模拟数据模式")).toBeVisible()

  await page.getByRole("link", { name: "数据源管理" }).click()
  await page.getByLabel("数据源 ID").fill(`sim-${Date.now()}`)
  await page.getByRole("button", { name: "新建模拟数据源" }).click()
  await page.getByRole("button", { name: "添加" }).click()
  await page.getByRole("button", { name: "启动" }).click()

  await page.getByRole("link", { name: "实时行情" }).click()
  await expect(page.getByText("AAPL")).toBeVisible({ timeout: 10_000 })

  await page.getByRole("link", { name: "数据源管理" }).click()
  await page.getByRole("button", { name: "注入乱序" }).click()
  await page.waitForTimeout(500)
  await page.getByRole("link", { name: "数据质量" }).click()
  await page.reload()
  await expect(page.getByTestId("out-of-order-count")).not.toHaveText("0")
})

test("operator configures multi-source routing", async ({ page }) => {
  await page.goto("/comparison")
  await expect(page.getByText("基准价格")).toBeVisible()
  await page.goto("/routing")
  await expect(page.getByText("当前路由")).toBeVisible()
  await page.goto("/quality-config")
  await expect(page.getByText("全局质量配置")).toBeVisible()
  await page.getByLabel("窗口秒数").fill("600")
  await page.getByRole("button", { name: "保存并立即生效" }).click()
})

test("operator uses USD and RMB simulated trading accounts", async ({ page }) => {
  const sourceId = `trade-sim-${Date.now()}`
  await page.request.post("/api/sources", {
    data: { id: sourceId, name: "Trading Simulator", market: "US", seed: 17 },
  })
  await page.request.post(`/api/sources/${sourceId}/subscriptions`, {
    data: { symbol: "AAPL" },
  })
  await page.request.put("/api/routing/US/AAPL/primary", {
    data: { source_id: sourceId },
  })
  await page.request.post(`/api/sources/${sourceId}/actions/start`)

  await page.goto("/trading")
  await expect(page.getByText("仅模拟交易")).toBeVisible()
  await expect(page.getByRole("option", { name: /USD/ })).toBeAttached()
  await expect(page.getByRole("option", { name: /RMB/ })).toBeAttached()
  await expect(page.getByText("AAPL")).toBeVisible()

  await page.getByLabel("订单类型").selectOption("MARKET")
  await page.getByLabel("数量").fill("1")
  await expect(page.locator(".quote-grid div").nth(1).locator("strong")).not.toHaveText(
    "--",
    { timeout: 10_000 },
  )
  await page.getByRole("button", { name: "提交买单" }).click()
  await page.getByRole("button", { name: "成交" }).click()
  await expect
    .poll(async () => {
      const response = await page.request.get("/api/trading/positions")
      return (await response.json()).length
    }, { timeout: 10_000 })
    .toBeGreaterThan(0)
  await page.reload()
  await expect(page.locator("tbody tr")).toHaveCount(1, { timeout: 10_000 })
})

test("operator previews CN rules and configures risk limits", async ({ page }) => {
  await page.goto("/trading")
  await page.getByLabel("模拟账户").selectOption("paper-cny")
  await page.getByLabel("标的代码").fill("600000")
  await page.getByLabel("数量").fill("150")
  await page.getByRole("spinbutton", { name: "限价", exact: true }).fill("10")
  await page.getByLabel("前收盘价（涨跌停检查）").fill("10")
  await page.getByRole("button", { name: "规则预检" }).click()
  await expect(page.getByText("CN_BUY_LOT_SIZE")).toBeVisible()
  await expect(page.getByText("禁止下单")).toBeVisible()

  await page.goto("/trading-policy")
  await expect(page.getByText(/交易政策配置/)).toBeVisible()
  await page.getByLabel("单笔最大金额").fill("80000")
  await page.getByRole("button", { name: "保存并生成新版本" }).click()
  await expect(page.getByText(/配置已保存/)).toBeVisible()
})
