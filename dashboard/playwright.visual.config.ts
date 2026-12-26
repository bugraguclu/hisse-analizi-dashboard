import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

/**
 * Pictures of every page, compared between two builds on this machine (e2e/visual.spec.ts).
 * No reference images are committed: fonts are drawn differently on macOS and on the CI's Linux.
 *
 *   (unchanged version)  npm run build && npm run test:visual:base
 *   (with the change)    npm run build && npm run test:visual
 *   npx playwright show-report visual/report
 */
export default defineConfig({
  ...base,
  testIgnore: [],
  outputDir: "visual/results",
  snapshotPathTemplate: "visual/base/{projectName}/{arg}{ext}",
  updateSnapshots: "none",
  retries: 0,
  timeout: 90_000,
  expect: {
    timeout: 30_000,
    // Same machine, same browser: an unchanged page is identical, so nearly nothing is tolerated.
    toHaveScreenshot: { threshold: 0.02, maxDiffPixels: 0, stylePath: "e2e/support/visual.css" },
  },
  reporter: [
    ["list"],
    ["html", { open: "never", outputFolder: "visual/report" }],
    ["./e2e/support/visual-reporter.ts"],
  ],
  use: { ...base.use, trace: "off", screenshot: "off" },
  projects: base.projects?.map((project) => ({ ...project, testMatch: /visual\.spec\.ts/, testIgnore: [] })),
  // A server left from another run would show the wrong build.
  webServer: [base.webServer ?? []].flat().map((server) => ({ ...server, reuseExistingServer: false })),
});
