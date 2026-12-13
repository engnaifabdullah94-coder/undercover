import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { isAbsolute, join } from "node:path";
import { createInterface } from "node:readline";
import { createServer } from "vite";

export default async function setup() {
  const uv = process.env.UV;
  if (!uv || !isAbsolute(uv))
    throw new Error("Start Playwright with npm run e2e.");
  const directory = await mkdtemp(join(tmpdir(), "undercover-e2e-"));
  const database = join(directory, "claims.db");
  const backend = spawn(uv, ["run", "-m", "e2e.test_server"], {
    env: { ...process.env, UNDERCOVER_DB: database },
    stdio: ["pipe", "pipe", "inherit"],
    windowsHide: true,
  });
  const closed = new Promise<void>((resolve) => {
    backend.once("close", () => {
      resolve();
    });
  });
  const output = createInterface({ input: backend.stdout });
  let dashboard: Awaited<ReturnType<typeof createServer>> | undefined;

  async function cleanup() {
    try {
      await dashboard?.close();
    } finally {
      backend.stdin.end();
      await closed;
      output.close();
      await rm(directory, { recursive: true, force: true });
    }
  }

  try {
    const port = await new Promise<number>((resolve, reject) => {
      const timeout = setTimeout(() => {
        reject(new Error("Timed out starting the test backend."));
      }, 15000);
      output.once("line", (line) => {
        clearTimeout(timeout);
        resolve(Number(line));
      });
      backend.once("error", (error) => {
        clearTimeout(timeout);
        reject(error);
      });
      void closed.then(() => {
        clearTimeout(timeout);
        reject(new Error("Test backend exited before reporting its port."));
      });
    });
    dashboard = await createServer({
      root: "dashboard",
      server: {
        host: "127.0.0.1",
        port: 5174,
        strictPort: true,
        proxy: { "/api": "http://127.0.0.1:" + String(port) },
      },
    });
    await dashboard.listen();
    process.env.UNDERCOVER_E2E_DB = database;
    return cleanup;
  } catch (error) {
    await cleanup();
    throw error;
  }
}
