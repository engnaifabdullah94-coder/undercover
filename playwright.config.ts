import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "@playwright/test";

const directory = mkdtempSync(join(tmpdir(), "undercover-e2e-"));
process.once("exit", () => {
  rmSync(directory, { recursive: true, force: true });
});

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:5174" },
  webServer: [
    {
      command: "uv run -m uvicorn backend.main:app --port 8001",
      url: "http://127.0.0.1:8001/api/health",
      env: { UNDERCOVER_DB: join(directory, "claims.db") },
    },
    {
      command: "npx vite dashboard --host 127.0.0.1 --port 5174 --strictPort",
      url: "http://127.0.0.1:5174",
      env: { UNDERCOVER_API_TARGET: "http://127.0.0.1:8001" },
    },
  ],
});
