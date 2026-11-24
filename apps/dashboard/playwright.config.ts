import { defineConfig, devices } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

// Read root .env without printing secrets; derive isolated E2E targets.
const root = resolve(process.cwd(), "../..");
const env: Record<string, string> = {};
for (const line of readFileSync(resolve(root, ".env"), "utf8").split("\n")) {
  const t = line.trim();
  if (!t || t.startsWith("#") || !t.includes("=")) continue;
  const i = t.indexOf("=");
  env[t.slice(0, i).trim()] = t.slice(i + 1).trim();
}
const e2eDbUrl = (env.UGA_DATABASE_URL ?? "").replace(
  /universal_growth$/, "universal_growth_e2e");
const e2eRedisUrl = (env.UGA_REDIS_URL ?? "").replace(/\/0(\?.*)?$/, "/1");

const backendDir = resolve(process.cwd(), "../backend");
const backendPython = resolve(backendDir, ".venv", "Scripts", "python.exe");

// Browser selection is env-driven: E2E_BROWSERS="chromium,firefox,webkit".
// Default excludes firefox because some managed Windows machines block
// firefox.exe via Device Guard policy (spawn UNKNOWN); set the env var to
// include it where the policy permits.
const requested = (process.env.E2E_BROWSERS ?? "chromium,webkit")
  .split(",")
  .map((b) => b.trim())
  .filter(Boolean);
const ALL_BROWSERS = {
  chromium: { name: "chromium", use: { ...devices["Desktop Chrome"] } },
  firefox: { name: "firefox", use: { ...devices["Desktop Firefox"] } },
  webkit: { name: "webkit", use: { ...devices["Desktop Safari"] } },
} as const;

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  retries: 0,
  workers: 1,
  reporter: [["list"], ["html", { outputFolder: "e2e-report", open: "never" }]],
  outputDir: "e2e-artifacts",
  use: {
    baseURL: "http://localhost:5174",
    trace: "retain-on-failure",
  },
  projects: requested.map((b) => ALL_BROWSERS[b as keyof typeof ALL_BROWSERS]).filter(Boolean),
  webServer: [
    {
      command: `"${backendPython}" -m uvicorn app.main:app --host 127.0.0.1 --port 8010`,
      cwd: backendDir,
      url: "http://localhost:8010/api/v1/health",
      reuseExistingServer: false,
      timeout: 90_000,
      env: {
        UGA_ENVIRONMENT: "development",
        UGA_DATABASE_URL: e2eDbUrl,
        UGA_REDIS_URL: e2eRedisUrl,
        UGA_API_KEY: "e2e-dummy-key",
        UGA_CORS_ORIGINS: '["http://localhost:5174"]',
      },
    },
    {
      command: "npm run dev -- --port 5174 --strictPort",
      url: "http://localhost:5174",
      reuseExistingServer: false,
      timeout: 90_000,
      env: {
        VITE_API_BASE_URL: "http://localhost:8010",
        VITE_API_KEY: "e2e-dummy-key",
      },
    },
  ],
});
