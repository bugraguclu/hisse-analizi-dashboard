import type { Locator, Page } from "@playwright/test";
import { box, choosePeriod, openChart, summaryOf } from "./support/chart";
import { expect, test } from "./support/test";

/** Real touch input: a finger that comes down, optionally rests and slides, and lifts. */
async function finger(page: Page, path: Array<{ x: number; y: number }>, { hold = 0 } = {}) {
  const cdp = await page.context().newCDPSession(page);
  const send = (type: "touchStart" | "touchMove" | "touchEnd", point?: { x: number; y: number }) =>
    cdp.send("Input.dispatchTouchEvent", { type, touchPoints: point ? [point] : [] });
  await send("touchStart", path[0]);
  if (hold) await page.waitForTimeout(hold);
  for (const point of path.slice(1)) {
    await send("touchMove", point);
    await page.waitForTimeout(30);
  }
  await send("touchEnd");
  await cdp.detach();
}

const at = async (plot: Locator, share: number, y = 90) => {
  const rect = await box(plot);
  return { x: rect.x + rect.width * share, y: rect.y + y };
};

test("a tap reads the bar and a second tap clears it", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  const summary = summaryOf(page);
  const resting = await summary.textContent();
  await finger(page, [await at(plot, 0.4)]);
  await expect(summary).toContainText("→");
  const first = await summary.textContent();
  await page.waitForTimeout(700);
  await finger(page, [await at(plot, 0.6)]);
  await expect(summary).toContainText("→");
  await expect(summary).not.toHaveText(first ?? "");
  await page.waitForTimeout(700);
  await finger(page, [await at(plot, 0.6)]);
  await expect(summary).toHaveText(resting ?? "");
});

test("a long press scrubs and leaves the last value on screen; touching elsewhere clears it", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  const summary = summaryOf(page);
  await finger(page, [await at(plot, 0.3), await at(plot, 0.45), await at(plot, 0.6)], { hold: 400 });
  await expect(summary).toContainText("→");
  const read = await summary.textContent();
  await page.waitForTimeout(400);
  await expect(summary).toHaveText(read ?? "");
  await page.getByRole("heading", { level: 1 }).first().tap();
  await expect(summary).not.toContainText("→");
});

test("a sideways swipe moves the chart, also while a value is shown", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  await finger(page, [await at(plot, 0.5)]);
  await page.waitForTimeout(600);
  await finger(page, [await at(plot, 0.3), await at(plot, 0.45), await at(plot, 0.6), await at(plot, 0.75)]);
  await expect(page.getByRole("button", { name: "Görünümü sıfırla" })).toBeVisible();
});

test("changing the period drops the old reading", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  await finger(page, [await at(plot, 0.4)]);
  await expect(summaryOf(page)).toContainText("→");
  await choosePeriod(page, "1Y");
  await expect(summaryOf(page)).not.toContainText("→");
});

test("full screen gives the plot most of a phone", async ({ page }) => {
  await openChart(page, "/hisse/THYAO");
  await page.locator("[data-chart-action=fullscreen]").tap();
  const dialog = page.getByRole("dialog", { name: /THYAO/ });
  const plot = dialog.locator("[aria-roledescription='etkileşimli grafik']");
  await expect(plot).toBeVisible();
  const height = page.viewportSize()?.height ?? 1;
  expect((await box(plot)).height / height).toBeGreaterThan(0.6);
  // Nothing wider than the screen.
  expect(await dialog.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0);
  await dialog.getByRole("button", { name: /Tam ekrandan çık/ }).tap();
  await expect(dialog).toHaveCount(0);
});

test("a phone held sideways in full screen gives the height to the price", async ({ page }) => {
  await page.setViewportSize({ width: 844, height: 390 });
  await openChart(page, "/teknik/THYAO");
  await page.locator("[data-chart-action=fullscreen]").tap();
  const dialog = page.getByRole("dialog");
  const plot = dialog.locator("[role=group][aria-roledescription]");
  await expect.poll(async () => (await plot.boundingBox())?.height ?? 0).toBeGreaterThan(200);
  // The price pane is the library's first canvas row; one indicator pane has the rest.
  await expect.poll(() => plot.evaluate((el) => el.querySelector("canvas")?.clientHeight ?? 0)).toBeGreaterThan(120);
  const overflow = await dialog.evaluate((el) => [...el.querySelectorAll("*")].some((child) => child.getBoundingClientRect().bottom > window.innerHeight + 1 && getComputedStyle(child).visibility !== "hidden"));
  expect(overflow, "nothing runs off the screen").toBe(false);
  await expect(dialog.getByRole("link", { name: /TradingView/ })).toBeVisible();
  await expect(dialog.getByText("+1 gösterge sığmadı")).toBeVisible();
  // Nothing was removed: the menu still counts all four.
  await expect(dialog.getByRole("button", { name: /Göstergeler/ })).toContainText("4");
});

test("the drawing tools and the edit bar fit a phone", async ({ page }) => {
  const plot = await openChart(page, "/hisse/ASELS");
  await page.getByRole("button", { name: "Diğer grafik seçenekleri" }).tap();
  await page.getByRole("menuitem", { name: /Çizim araçları/ }).tap();
  const strip = page.getByRole("toolbar", { name: "Çizim araçları" });
  const width = page.viewportSize()?.width ?? 0;
  const fits = async (bar: Locator) => {
    for (const button of await bar.getByRole("button").all()) {
      const rect = await button.boundingBox();
      expect(rect && rect.x >= 0 && rect.x + rect.width <= width, `${await button.getAttribute("aria-label")} is on the screen`).toBe(true);
    }
  };
  await fits(strip);
  await strip.getByRole("button", { name: /^Trend/ }).tap();
  const rect = await box(plot);
  await page.touchscreen.tap(rect.x + 70, rect.y + 130);
  await expect(page.getByText("İkinci noktaya dokunun")).toBeVisible();
  await page.touchscreen.tap(rect.x + 190, rect.y + 170);
  const edit = page.getByRole("toolbar", { name: "Çizimi düzenle" });
  await expect(edit).toBeVisible();
  await fits(edit);
  await edit.getByRole("button", { name: "Çizimi sil" }).tap();
  await expect(edit).toHaveCount(0);
  await strip.getByRole("button", { name: /^Geri al/ }).tap();
  await expect(page.getByRole("button", { name: "Çizim", exact: true })).toContainText("1");
});
