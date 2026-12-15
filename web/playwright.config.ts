import { defineConfig } from "@playwright/test";
import { config } from "dotenv";
import path from "node:path";

// Default: starts its own demo API and dashboard, so the suite needs no keys, accounts or .env.
// E2E_TARGET=running tests servers that are already up (Compose, or the real-provider setup in .env).
const running = process.env.E2E_TARGET === "running";
if (running) config({ path: path.resolve(process.cwd(), "../.env"), quiet: true });
else {
  process.env.API_URL = "http://127.0.0.1:8100";
  process.env.API_TOKEN = "playwright-local-demo";
}
const web = process.env.WEB_URL || (running ? "http://127.0.0.1:3000" : "http://127.0.0.1:3100");

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: "list",
  // PLAYWRIGHT_CHANNEL=chrome uses an installed Chrome instead of Playwright's own download.
  use: { baseURL: web, screenshot: "only-on-failure", channel: process.env.PLAYWRIGHT_CHANNEL },
  webServer: running ? undefined : [
    { command: "uv run --directory ../api uvicorn main:app --port 8100 --no-access-log", url: "http://127.0.0.1:8100/health",
      env: { DEMO_MODE: "1", API_TOKEN: process.env.API_TOKEN!, DEMO_SIP_HOST: "" }, reuseExistingServer: false, timeout: 60_000 },
    { command: "node_modules/.bin/next start --port 3100 --hostname 127.0.0.1", url: "http://127.0.0.1:3100",
      env: { API_URL: process.env.API_URL!, API_TOKEN: process.env.API_TOKEN! }, reuseExistingServer: false, timeout: 60_000 },
  ],
});
