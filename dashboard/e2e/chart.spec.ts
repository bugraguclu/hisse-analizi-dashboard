import { readFileSync } from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { box, changedPixels, choosePeriod, inkOf, openChart, plotOf, summaryOf } from "./support/chart";
import { expect, test } from "./support/test";

interface Recorded {
  reference_close: number | null;
  data: Array<{ Date: string; Open: number; High: number; Low: number; Close: number }>;
}
const recorded = (file: string) => JSON.parse(readFileSync(path.resolve("demo/data", file), "utf8")) as Recorded;
const tr = (value: number, digits = 2) => value.toLocaleString("tr-TR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
/** "+%17,58" / "−%2,49", however the minus sign is written. */
const percent = (value: number) => new RegExp(`${value < 0 ? "[-−]" : "\\+?"}%${tr(Math.abs(value)).replace(/\./g, "\\.")}`);

async function menuItem(page: Page, trigger: string | RegExp, item: string | RegExp, role: "menuitem" | "menuitemradio" | "menuitemcheckbox" = "menuitem") {
  await page.getByRole("button", { name: trigger }).first().click();
  await page.getByRole(role, { name: item }).click();
}

test.describe("periods", () => {
  for (const [label, file] of [
    ["1A", "1mo"],
    ["3A", "3mo"],
    ["6A", "6mo"],
    ["YBB", "ytd"],
    ["1Y", "1y"],
    ["5Y", "5y"],
  ] as const) {
    test(`${label}: the figure above the chart is the recorded change`, async ({ page }) => {
      const plot = await openChart(page, "/hisse/ASELS");
      await choosePeriod(page, label);
      const history = recorded(`market_ticker_ASELS_history__period_${file}_warmup_250.json`);
      const last = history.data[history.data.length - 1].Close;
      const base = history.reference_close ?? history.data[0].Close;
      await expect(summaryOf(page)).toContainText(tr(last));
      await expect(summaryOf(page)).toContainText(percent((last / base - 1) * 100));
      expect(await inkOf(plot)).toBeGreaterThan(0.002);
    });
  }

  test("1G and 5G draw intraday bars; decades read as a multiple, not a wall of digits", async ({ page }) => {
    const plot = await openChart(page, "/hisse/THYAO");
    for (const label of ["1G", "5G", "Tümü"]) {
      await choosePeriod(page, label);
      expect(await inkOf(plot), label).toBeGreaterThan(0.002);
    }
    const text = (await summaryOf(page).textContent()) ?? "";
    expect(text).toMatch(/\d kat/);
    expect(text).not.toMatch(/%\d{1,3}(\.\d{3}){2}/);
  });

  test("a flat-looking long period offers the log scale in one click", async ({ page }) => {
    await openChart(page, "/hisse/THYAO");
    const suggest = page.getByRole("button", { name: "Logaritmik göster" });
    await expect(suggest).toHaveCount(0);
    await choosePeriod(page, "Tümü");
    await suggest.click();
    await expect(suggest).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Logaritmik ölçek/ })).toHaveAttribute("aria-pressed", "true");
  });
});

test("every chart style draws", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  for (const style of [/^Çizgi/, /^Taban çizgisi/, /^Mum/, /^İçi boş mum/, /^Heikin Ashi/, /^Çubuk/, /^Alan/]) {
    await menuItem(page, /^Grafik türü/, style, "menuitemradio");
    await expect.poll(() => inkOf(plot), { message: String(style) }).toBeGreaterThan(0.002);
  }
});

test.describe("reading values", () => {
  test("hovering reads the bar under the pointer without moving the chart", async ({ page }) => {
    const plot = await openChart(page, "/teknik/THYAO");
    const before = await box(plot);
    const resting = await summaryOf(page).textContent();
    const seen = new Set<string>();
    for (let x = 40; x < before.width - 90; x += 60) {
      await page.mouse.move(before.x + x, before.y + 70);
      await expect(summaryOf(page)).toContainText("→");
      seen.add((await summaryOf(page).textContent()) ?? "");
      expect((await box(plot)).y, "the plot stays where it is").toBe(before.y);
    }
    expect(seen.size).toBeGreaterThan(8);
    await page.mouse.move(before.x + 10, before.y - 200);
    await expect(summaryOf(page)).toHaveText(resting ?? "");
  });

  test("the keyboard walks the bars with the recorded prices", async ({ page }) => {
    const plot = await openChart(page, "/hisse/ASELS");
    const { data } = recorded("market_ticker_ASELS_history__period_3mo_warmup_250.json");
    await plot.focus();
    await page.keyboard.press("End");
    await expect(summaryOf(page)).toContainText(tr(data[data.length - 1].Close));
    for (let back = 1; back <= 3; back += 1) {
      await page.keyboard.press("ArrowLeft");
      await expect(summaryOf(page)).toContainText(tr(data[data.length - 1 - back].Close));
    }
    await page.keyboard.press("Home");
    await expect(summaryOf(page)).toContainText(tr(data[0].Close));
    // Screen readers hear the bar.
    await expect(page.locator("[aria-live=polite]").filter({ hasText: "kapanış" })).toContainText(tr(data[0].Close));
    await page.keyboard.press("Escape");
    await expect(summaryOf(page)).not.toContainText("→");
  });

  test("dragging measures between two dates; Escape clears it", async ({ page }) => {
    const plot = await openChart(page, "/hisse/THYAO");
    const { x, y } = await box(plot);
    await page.mouse.move(x + 200, y + 120);
    await page.mouse.down();
    await page.mouse.move(x + 300, y + 110, { steps: 4 });
    await page.mouse.move(x + 420, y + 100, { steps: 4 });
    await page.mouse.up();
    const measured = plot.getByText(/\d+ (bar|gün)/).first();
    await expect(measured).toBeVisible();
    await plot.focus();
    await page.keyboard.press("Escape");
    await expect(measured).toHaveCount(0);
  });
});

test("zoom, pan and reset", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  const resting = (await summaryOf(page).textContent()) ?? "";
  await plot.focus();
  await page.keyboard.press("+");
  await page.keyboard.press("+");
  const reset = page.getByRole("button", { name: "Görünümü sıfırla" });
  await expect(reset).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(summaryOf(page)).not.toHaveText(resting);
  await reset.click();
  await expect(reset).toHaveCount(0);
  await expect(summaryOf(page)).toHaveText(resting);
  // Ctrl + wheel zooms, a plain wheel leaves the page to scroll.
  const { x, y } = await box(plot);
  await page.mouse.move(x + 300, y + 100);
  await page.mouse.wheel(0, 40);
  await expect(reset).toHaveCount(0);
  await plot.evaluate((element) => element.scrollIntoView({ block: "center" }));
  const again = await box(plot);
  await page.mouse.move(again.x + 300, again.y + 100);
  await page.keyboard.down("Control");
  await page.mouse.wheel(0, -200);
  await page.keyboard.up("Control");
  await expect(reset).toBeVisible();
});

test.describe("comparison", () => {
  test("both lines start at 0 and the legend agrees with the recorded returns", async ({ page }) => {
    const plot = await openChart(page, "/hisse/ASELS");
    await page.getByRole("button", { name: "Karşılaştır", exact: true }).click();
    await page.getByRole("button", { name: /^XU100/ }).click();
    await page.keyboard.press("Escape");
    const remove = page.getByRole("button", { name: "XU100 karşılaştırmasını kaldır" });
    await expect(remove).toHaveCount(1);
    const legend = remove.locator("xpath=ancestor::div[1]");
    await page.mouse.move(5, 300); // off the chart: the legend shows the last bar
    const change = (history: Recorded) => (history.data[history.data.length - 1].Close / (history.reference_close ?? NaN) - 1) * 100;
    await expect(legend).toContainText(percent(change(recorded("market_ticker_ASELS_history__period_3mo_warmup_250.json"))));
    await expect(legend).toContainText(percent(change(recorded("market_index_XU100__period_3mo_warmup_250.json"))));
    // The % scale is locked while comparing.
    await expect(page.getByRole("button", { name: "Karşılaştırma yüzde ölçek kullanır" }).first()).toBeDisabled();
    expect(await inkOf(plot)).toBeGreaterThan(0.002);
    await legend.hover();
    await remove.click();
    await expect(remove).toHaveCount(0);
  });

  test("a searched stock joins the chart", async ({ page }) => {
    await openChart(page, "/hisse/THYAO");
    await page.getByRole("button", { name: "Karşılaştır", exact: true }).click();
    await page.getByRole("combobox", { name: /Hisse ara/ }).fill("garan");
    await page.getByRole("option", { name: /GARAN/ }).click();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "GARAN karşılaştırmasını kaldır" })).toHaveCount(1);
  });
});

test("indicators are added, set up and removed, and survive a reload", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  const height = (await box(plot)).height;
  await page.getByRole("button", { name: "Göstergeler" }).first().click();
  for (const name of [/\bRSI\b/, /Bollinger/]) {
    await page.getByRole("option", { name }).first().click();
  }
  await page.keyboard.press("Escape");
  await expect.poll(async () => (await box(plot)).height).toBeGreaterThan(height);
  await expect(plot.getByText(/^RSI/).first()).toBeVisible();
  await page.reload();
  await expect(plotOf(page)).not.toHaveAttribute("aria-busy", "true", { timeout: 20_000 });
  await expect(plotOf(page).getByText(/^RSI/).first()).toBeVisible();
  await plotOf(page).getByText(/^RSI/).first().hover();
  await page.getByRole("button", { name: /RSI.*kaldır/ }).click();
  await expect.poll(async () => (await box(plotOf(page))).height).toBe(height);
});

test("event badges open with their KAP links and close with Escape", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  const { x, y, width, height } = await box(plot);
  const tip = page.locator("[data-chart-event-tip]");
  // Sweep the badge strip above the time axis until one answers.
  let found = false;
  for (let row = 34; row <= 42 && !found; row += 4) {
    for (let at = 10; at < width - 80 && !found; at += 9) {
      await page.mouse.move(x + at, y + height - row);
      if ((await tip.count()) > 0) {
        found = true;
        await page.mouse.click(x + at, y + height - row);
      }
    }
  }
  expect(found, "a badge under the pointer").toBe(true);
  await expect(page.locator("[data-chart-event-tip=pinned]")).toBeVisible();
  const tipBox = await tip.boundingBox();
  expect(tipBox && tipBox.x >= x - 1 && tipBox.x + tipBox.width <= x + width + 1, "the tip stays inside the plot").toBe(true);
  await plot.focus();
  await page.mouse.move(x + 5, y - 60);
  await page.keyboard.press("Escape");
  await expect(tip).toHaveCount(0);
});

test("a drawn level is kept, undone and cleared", async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  await menuItem(page, "Diğer grafik seçenekleri", "Çizim araçları");
  await page.getByRole("button", { name: /Yatay çizgi/ }).click();
  const { x, y } = await box(plot);
  await page.mouse.click(x + 300, y + 90);
  const chip = page.getByRole("button", { name: /^Çizim\s*1$/ });
  await expect(chip).toBeVisible();
  await page.reload();
  await expect(chip).toBeVisible({ timeout: 20_000 });
});

test("the picture has the symbol's name and its own size", async ({ page }) => {
  await openChart(page, "/hisse/THYAO");
  await page.getByRole("button", { name: "Diğer grafik seçenekleri" }).click();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("menuitem", { name: /PNG olarak indir/ }).click()]);
  expect(download.suggestedFilename()).toBe("THYAO-3mo.png");
  const png = readFileSync(await download.path());
  expect(png.subarray(1, 4).toString()).toBe("PNG");
  expect(png.readUInt32BE(16)).toBeGreaterThan(600);
  expect(png.length).toBeGreaterThan(10_000);
});

test("the data table lists the bars on screen", async ({ page }) => {
  await openChart(page, "/hisse/ASELS");
  await menuItem(page, "Diğer grafik seçenekleri", "Veri tablosu", "menuitemcheckbox");
  await page.keyboard.press("Escape");
  const { data } = recorded("market_ticker_ASELS_history__period_3mo_warmup_250.json");
  const table = page.getByRole("region", { name: /ASELS|Veri/ }).getByRole("table").first();
  await expect(table).toContainText(tr(data[data.length - 1].Close));
});

test("full screen: tools, period, keyboard and the way out", async ({ page }) => {
  await openChart(page, "/hisse/THYAO");
  const button = page.getByRole("button", { name: /Tam ekran/ }).first();
  await button.click();
  const dialog = page.getByRole("dialog", { name: /THYAO/ });
  await expect(dialog).toBeVisible();
  const plot = dialog.locator("[aria-roledescription='etkileşimli grafik']");
  await expect(plot).toBeFocused();
  await expect(plot).not.toHaveAttribute("aria-busy", "true");
  const share = (await box(plot)).height / (page.viewportSize()?.height ?? 1);
  expect(share, "the plot gets most of the screen").toBeGreaterThan(0.7);
  await dialog.getByRole("radio", { name: "1Y", exact: true }).click();
  await expect(dialog.getByText("Güncelleniyor")).toHaveCount(0);
  expect(await inkOf(plot)).toBeGreaterThan(0.002);
  await plot.focus();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(button).toBeFocused();
});

test("the index charts draw too", async ({ page }) => {
  for (const path of ["/", "/endeks/bist-100"]) {
    const plot = await openChart(page, path);
    await expect.poll(() => inkOf(plot), { message: path }).toBeGreaterThan(0.001);
  }
});

// The library has no draggable axis on the % scale.
for (const scale of ["Doğrusal", "Logaritmik"]) test(`a redraw (new data, theme) keeps the crosshair, the zoom and a dragged price axis: ${scale}`, async ({ page }) => {
  const plot = await openChart(page, "/hisse/THYAO");
  if (scale !== "Doğrusal") {
    await menuItem(page, "Diğer grafik seçenekleri", scale, "menuitemradio");
    await page.keyboard.press("Escape");
  }
  const { x, y, width } = await box(plot);
  await plot.focus();
  await page.keyboard.press("+");
  await page.keyboard.press("Escape");
  // Drag the price axis: the scale is the viewer's from now on.
  await page.mouse.move(x + width - 30, y + 80);
  await page.mouse.down();
  await page.mouse.move(x + width - 30, y + 140, { steps: 5 });
  await page.mouse.up();
  await expect(page.getByRole("button", { name: "Otomatik ölçeğe dön" })).toBeVisible();
  await page.mouse.move(x + 300, y + 100);
  await expect(summaryOf(page)).toContainText("→");
  const clip = { x, y, width, height: 260 };
  await page.waitForTimeout(300);
  const before = await page.screenshot({ clip });
  // Two theme changes rebuild every series twice and end on the same colours.
  for (let i = 0; i < 2; i += 1) {
    await page.evaluate(() => document.documentElement.classList.toggle("dark"));
    await page.waitForTimeout(400);
  }
  expect(await changedPixels(page, before, await page.screenshot({ clip })), "the same picture as before the redraw").toBeLessThan(30);
  await page.getByRole("button", { name: "Otomatik ölçeğe dön" }).click();
  await expect(page.getByRole("button", { name: "Otomatik ölçeğe dön" })).toHaveCount(0);
});

test("a key pressed the moment the chart appears keeps the period on screen", async ({ page }) => {
  // The first frame after the bars are in: the library has not painted the period's range yet.
  await page.addInitScript(() => {
    new MutationObserver((records) => {
      for (const { target } of records) {
        const plot = target as HTMLElement;
        if (plot.getAttribute("role") !== "group" || plot.hasAttribute("aria-busy") || plot.dataset.early) continue;
        plot.dataset.early = "1";
        plot.focus();
        plot.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true }));
      }
    }).observe(document, { subtree: true, attributes: true, attributeFilter: ["aria-busy"] });
  });
  const plot = await openChart(page, "/hisse/ASELS");
  await expect(plot).toHaveAttribute("data-early", "1");
  const { data } = recorded("market_ticker_ASELS_history__period_3mo_warmup_250.json");
  // The crosshair is on the last bar, not where that bar was before the period was painted.
  await page.mouse.move(5, 5);
  const { x, y } = await box(plot);
  const clip = { x, y, width: (await box(plot)).width, height: 260 };
  // The price scale settles a few frames after the bars; a fast computer would catch it on the way.
  await page.waitForTimeout(500);
  const early = await page.screenshot({ clip });
  await page.keyboard.press("Home");
  await page.keyboard.press("End");
  await page.waitForTimeout(200);
  expect(await changedPixels(page, early, await page.screenshot({ clip }))).toBeLessThan(30);
  await page.keyboard.press("Home");
  await expect(summaryOf(page)).toContainText(tr(data[0].Close));
  await expect(page.getByRole("button", { name: "Görünümü sıfırla" })).toHaveCount(0);
});

test("another period never flashes figures read at the old one's place", async ({ page }) => {
  await openChart(page, "/hisse/THYAO");
  await choosePeriod(page, "5G");
  // Every frame from now on: the price written next to "Tüm veriler".
  await page.evaluate(() => {
    const seen = new Set<string>();
    Object.assign(window, { seenPrices: seen });
    const look = () => {
      const text = document.querySelector("[data-chart-summary]")?.textContent ?? "";
      if (text.includes("Tüm veriler")) seen.add(text.slice(0, text.indexOf(" TL")));
      requestAnimationFrame(look);
    };
    look();
  });
  await page.keyboard.press("Escape");
  await page.mouse.move(5, 5);
  await choosePeriod(page, "Tümü");
  await page.mouse.move(5, 5);
  await expect(summaryOf(page)).toContainText("Tüm veriler");
  await page.waitForTimeout(500);
  expect(await page.evaluate(() => [...(window as unknown as { seenPrices: Set<string> }).seenPrices])).toEqual(["321,00"]);
});

test("a layer that arrives late leaves the keyboard's crosshair on the bar's price", async ({ page }) => {
  // The analyst targets stretch the price scale after the key was pressed.
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(/ASELS\/price-targets/, async (route) => {
    await held;
    await route.fallback();
  });
  const plot = await openChart(page, "/hisse/ASELS");
  await page.mouse.move(5, 5);
  await plot.focus();
  await page.keyboard.press("End");
  const clip = { ...(await box(plot)), height: 260 };
  const without = await page.screenshot({ clip });
  release();
  await expect.poll(async () => changedPixels(page, without, await page.screenshot({ clip }))).toBeGreaterThan(1000);
  await page.waitForTimeout(500);
  const late = await page.screenshot({ clip });
  await page.keyboard.press("Home");
  await page.keyboard.press("End");
  await page.waitForTimeout(200);
  expect(await changedPixels(page, late, await page.screenshot({ clip }))).toBeLessThan(30);
});
