import type { Page, Route } from "@playwright/test";
import { NOTICE, WAIT } from "../src/lib/timing.ts";
import { expect, test } from "./support/test";

/** The timing standard as a visitor sees it (src/lib/timing.ts, docs/sure-standardi.md). */

const UNIVERSE = "**/market/screener/universe*";

/** Holds matching requests until `release()`. */
async function hold(page: Page, url: string) {
  let release = () => {};
  const gate = new Promise<void>((resolve) => (release = resolve));
  await page.route(url, async (route: Route) => {
    await gate;
    await route.continue();
  });
  return () => release();
}

const placeholder = (page: Page) => page.locator("main [data-slot='skeleton']").first();

test("a placeholder waits a moment, then says what it is waiting for", async ({ page }) => {
  const release = await hold(page, UNIVERSE);
  await page.goto("/tarama");

  await expect(placeholder(page)).toHaveCSS("animation-name", "indicator-in");
  await expect(placeholder(page)).toHaveCSS("animation-delay", `${WAIT.indicator / 1_000}s`);
  await expect(placeholder(page)).toHaveCSS("opacity", "1"); // reduced motion: it appears, it does not pulse

  const note = page.locator("main").getByText("Veri kaynağı bekleniyor…");
  await expect(note).toBeVisible();
  release();
  await expect(page.getByRole("row", { name: /THYAO/ }).first()).toBeVisible();
  await expect(note).toHaveCount(0);
});

test("a refresh press answers at once and stays readable", async ({ page }) => {
  await page.goto("/events");
  await page.waitForLoadState("networkidle"); // the page's own first requests also show as busy
  const refresh = page.locator("main button:has(svg.lucide-refresh-cw)").first();
  await page.waitForTimeout(WAIT.indicator + WAIT.busyMin);
  await expect(refresh).toHaveAttribute("aria-busy", "false");
  const [shownAfter, shownFor] = await refresh.evaluate(async (button: HTMLButtonElement) => {
    const until = (busy: string) =>
      new Promise<number>((resolve) => {
        const check = () => (button.getAttribute("aria-busy") === busy ? resolve(document.timeline.currentTime as number) : requestAnimationFrame(check));
        check();
      });
    const pressed = document.timeline.currentTime as number;
    button.click();
    const on = await until("true");
    return [on - pressed, (await until("false")) - on];
  });
  expect(shownAfter).toBeLessThan(100);
  expect(shownFor).toBeGreaterThanOrEqual(WAIT.busyMin - 50); // measured in frames
});

test("a stored copy is replaced by the new answer without a reload", async ({ page }) => {
  let asked = 0;
  await page.route(UNIVERSE, async (route) => {
    asked += 1;
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({ response, json: { ...body, meta: { ...body.meta, source: "tradingview", refreshing: asked === 1 } } });
  });
  await page.goto("/tarama");
  await expect(page.getByRole("row", { name: /THYAO/ }).first()).toBeVisible();
  await expect.poll(() => asked).toBe(2);
  await page.waitForTimeout(WAIT.askAgain + 1_000);
  expect(asked).toBe(2); // the finished answer is not asked for again
});

test("the assistant names its step and counts the seconds of a long wait", async ({ page }) => {
  const release = await hold(page, "**/assistant/ask");
  await page.goto("/");
  await page.getByRole("button", { name: "Asistana sor" }).first().click();
  const panel = page.getByRole("dialog");
  await panel.getByRole("textbox").fill("THYAO F/K oranı nedir?");
  await panel.getByRole("textbox").press("Enter");
  await expect(panel.getByText("Soru inceleniyor…")).toBeVisible({ timeout: 1_000 });
  await expect(panel.getByText(/^\d+ sn$/)).toBeVisible();
  release();
  await expect(panel.getByText(/F\/K oranı sektör medyanının/)).toBeVisible();
  await expect(panel.getByText(/^\d+ sn$/)).toHaveCount(0);
});

test("an undo stays long enough to reach", () => {
  expect(NOTICE.action).toBeGreaterThanOrEqual(10_000);
});
