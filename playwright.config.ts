import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  globalSetup: "./e2e/setup.ts",
  use: { baseURL: "http://127.0.0.1:5174" },
});
