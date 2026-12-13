import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  timeout: 45_000,
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://127.0.0.1:8088",
    browserName: "chromium",
    timezoneId: "Europe/Warsaw",
    trace: "retain-on-failure",
  },
});
