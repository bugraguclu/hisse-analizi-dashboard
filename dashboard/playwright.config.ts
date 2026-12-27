import { defineConfig, devices } from "@playwright/test";

// Each checkout gets its own pair of ports: worktrees tested side by side must not meet each other's build.
const checkout = [...process.cwd()].reduce((hash, char) => (hash * 31 + char.charCodeAt(0)) % 1000, 7);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 24_400 + checkout * 2);
const API_PORT = Number(process.env.E2E_API_PORT ?? WEB_PORT + 1);
const baseURL = `http://127.0.0.1:${WEB_PORT}`;

/** Browser tests against the production build (`npm run build` first) and a replayed API. */
export default defineConfig({
  testDir: "e2e",
  testIgnore: /visual\.spec\.ts/, // see playwright.visual.config.ts
  outputDir: "test-results",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : 4,
  // Generous on purpose: a busy computer must slow the suite down, not turn it red.
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : [["list"]],
  use: {
    baseURL,
    locale: "tr-TR",
    timezoneId: "Europe/Istanbul",
    // The production service worker would answer from its cache; only the offline test wants it.
    serviceWorkers: "block",
    contextOptions: { reducedMotion: "reduce" },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } }, testIgnore: /(visual|chart-touch)\.spec\.ts/ },
    { name: "phone", use: { ...devices["Pixel 7"] }, testMatch: /(smoke|a11y|phone|chart-touch)\.spec\.ts/ },
  ],
  // Never a server left from another run: it would show the wrong build.
  webServer: [
    {
      command: `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON e2e/support/api-server.ts ${API_PORT}`,
      url: `http://127.0.0.1:${API_PORT}/health/ready`,
      reuseExistingServer: false,
    },
    {
      command: "node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON e2e/support/web-server.ts",
      url: `${baseURL}/offline`,
      env: { API_URL: `http://127.0.0.1:${API_PORT}`, HOSTNAME: "127.0.0.1", PORT: String(WEB_PORT) },
      reuseExistingServer: false,
    },
  ],
});
