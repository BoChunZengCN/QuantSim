import { expect, test } from "@playwright/test"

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
