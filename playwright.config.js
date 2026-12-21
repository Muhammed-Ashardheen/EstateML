const { defineConfig } = require("@playwright/test");

module.exports = defineConfig({
  testDir: "./tests",
  testMatch: "browser_dom_injection.spec.js",
  timeout: 30_000,
  retries: 0,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.ESTATEML_BROWSER_BASE_URL || "http://127.0.0.1:5055",
    trace: "retain-on-failure",
  },
});
