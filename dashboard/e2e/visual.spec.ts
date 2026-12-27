import { existsSync } from "node:fs";
import path from "node:path";
import type { Page, TestInfo } from "@playwright/test";
import { expect, PAGES, test } from "./support/test";

// Whether a page throws is the smoke test's question; the base version may still do so.
test.use({ allowedErrors: [/./] });

/** Set by answerInOrder: requests without an answer, and when that number last changed. */
type Requests = typeof window & { openRequests: number; requestsChangedAt: number };

/**
 * Answers requests one by one, in the order they were made, each once the one before is on the
 * screen. Recharts lets the order in which charts get their data show: which axis labels fit,
 * which line lies on top.
 */
function answerInOrder() {
  const page = window as Requests;
  const { fetch } = window;
  const count = (change: number) => {
    page.openRequests = (page.openRequests ?? 0) + change;
    page.requestsChangedAt = performance.now();
  };
  const drawn = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  let previous: Promise<unknown> = Promise.resolve();
  count(0);
  page.fetch = (...args) => {
    count(1);
    const response = previous.then(() => fetch(...args));
    previous = response
      .then((answer) => answer.clone().arrayBuffer())
      .catch(() => {})
      .then(drawn)
      .finally(() => count(-1));
    return response;
  };
}

/** Every request answered, none following for half a second, no placeholder left. */
async function settle(page: Page) {
  await page.waitForFunction(() => {
    const { openRequests, requestsChangedAt } = window as Requests;
    const quiet = openRequests === 0 && performance.now() - requestsChangedAt > 500;
    return quiet && !document.querySelector(".skeleton, main [aria-busy='true']");
  });
}

/** Widgets load as they come near the screen: pass by all of them, then wait for their data. */
async function loadWholePage(page: Page) {
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  await settle(page);
  await page.evaluate(async () => {
    for (let y = 0; y < document.documentElement.scrollHeight; y += window.innerHeight) {
      window.scrollTo({ top: y, behavior: "instant" });
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    window.scrollTo({ top: 0, behavior: "instant" });
  });
  await settle(page);
}

/**
 * Makes the window as tall as the page. A picture that reaches beyond the window makes Chromium
 * forget the touch screen while it is taken, so phones would show the mouse layout. Panels
 * limited to a share of the window grow with it: repeat until the height settles.
 */
async function fitWindowToPage(page: Page) {
  const pageHeight = () => page.evaluate(() => document.documentElement.scrollHeight);
  const width = page.viewportSize()?.width ?? 0;
  await expect(async () => {
    const height = await pageHeight();
    await page.setViewportSize({ width, height });
    await settle(page);
    expect(await pageHeight()).toBe(height);
  }).toPass({ intervals: [50] });
  // Sticky cells round half pixels by where they have been scrolled: lay everything out anew.
  await page.evaluate(() => {
    document.body.style.display = "none";
    void document.body.offsetHeight;
    document.body.style.display = "";
  });
}

const isRecording = (testInfo: TestInfo) => testInfo.config.updateSnapshots === "all";
const basePicture = (testInfo: TestInfo, name: string) => testInfo.snapshotPath(name, { kind: "screenshot" });

test.beforeAll(({}, testInfo) => {
  if (isRecording(testInfo) || existsSync(path.dirname(basePicture(testInfo, "any.png")))) return;
  throw new Error("Nothing to compare with: run `npm run test:visual:base` on the unchanged build first.");
});

for (const theme of ["light", "dark"]) {
  for (const { path: route } of PAGES) {
    test(`${route} (${theme})`, async ({ page }, testInfo) => {
      const recording = isRecording(testInfo);
      const name = `${route.slice(1).replaceAll("/", "-") || "home"}-${theme}.png`;
      await page.addInitScript((value) => window.localStorage.setItem("theme", value), theme);
      await page.addInitScript(answerInOrder);

      const response = await page.goto(route);
      test.skip(recording && response?.status() === 404, "not in the base version");
      expect(response?.status()).toBe(200);
      await loadWholePage(page);
      await fitWindowToPage(page);

      if (!recording && !existsSync(basePicture(testInfo, name))) {
        testInfo.annotations.push({ type: "new page" });
        await testInfo.attach(name, { body: await page.screenshot({ fullPage: true, scale: "css" }), contentType: "image/png" });
        return;
      }
      await expect(page).toHaveScreenshot(name, { fullPage: true });
    });
  }
}
