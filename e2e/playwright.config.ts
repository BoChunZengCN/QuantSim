import { defineConfig } from "@playwright/test"

export default defineConfig({
  testDir: ".",
  testMatch: "platform.spec.ts",
  timeout: 30_000,
  use: {
    baseURL: process.env.QUANTSIM_WEB_URL ?? "http://localhost:18080",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
})
