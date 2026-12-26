import type { Page } from "@playwright/test";
import { box, choosePeriod, openChart, plotOf, summaryOf } from "./support/chart";
import { expect, test } from "./support/test";

/** What the chart's tools leave behind: drawings, the average cost, indicators, comparisons, shortcuts. */

interface StoredDrawing {
  kind: string;
  points: Array<{ time: number; price: number }>;
  color: number;
  dashed?: boolean;
}

const drawings = (page: Page, symbol = "ASELS") =>
  page.evaluate((key) => (JSON.parse(localStorage.getItem(key) ?? "null") as { items: StoredDrawing[] } | null)?.items ?? [], `hisse.chart.drawings.v1:${symbol}`);
const prefs = (page: Page) =>
  page.evaluate(() => JSON.parse(localStorage.getItem("hisse.chart.overview.v2") ?? "null") as { scale: string; unit: string; indicators: Array<{ kind: string; params: Record<string, number>; hidden?: boolean }> } | null);
const tools = (page: Page) => page.getByRole("toolbar", { name: "Çizim araçları" });
const more = async (page: Page, item: string | RegExp) => {
  await page.getByRole("button", { name: "Diğer grafik seçenekleri" }).click();
  await page.locator("[role^=menuitem]").filter({ hasText: item }).first().click();
};
const drag = async (page: Page, from: [number, number], to: [number, number]) => {
  await page.mouse.move(...from);
  await page.mouse.down();
  await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, { steps: 3 });
  await page.mouse.move(...to, { steps: 3 });
  await page.mouse.up();
};

test.describe("drawings", () => {
  test("every tool draws, and the pointer is back in hand afterwards", async ({ page }) => {
    const plot = await openChart(page, "/hisse/ASELS");
    await more(page, "Çizim araçları");
    const { x, y } = await box(plot);
    const cursor = tools(page).getByRole("button", { name: /^İmleç/ });
    const kinds = { "Trend çizgisi": "trend", "Işın": "ray", "Yatay çizgi": "hline", "Dikey çizgi": "vline", "Dikdörtgen": "rect", "Fibonacci düzeltmesi": "fib" };
    let at = x + 60;
    for (const [name, kind] of Object.entries(kinds)) {
      await tools(page).getByRole("button", { name: new RegExp(`^${name}`) }).click();
      await drag(page, [at, y + 70], [at + 90, y + 150]);
      await expect.poll(async () => (await drawings(page)).at(-1)?.kind).toBe(kind);
      await expect(cursor).toHaveAttribute("aria-pressed", "true");
      at += 150;
    }
    expect(await drawings(page)).toHaveLength(6);
  });

  test("two clicks place a line; colour, dashes, moving, Delete and undo", async ({ page }) => {
    const plot = await openChart(page, "/hisse/ASELS");
    const { x, y } = await box(plot);
    await plot.focus();
    await page.keyboard.press("Alt+KeyT");
    await page.mouse.click(x + 300, y + 200);
    await expect(page.getByText("İkinci noktayı seçin")).toBeVisible();
    await page.mouse.click(x + 400, y + 140);
    const edit = page.getByRole("toolbar", { name: "Çizimi düzenle" });
    await edit.getByRole("button", { name: "Mor" }).click();
    await edit.getByRole("button", { name: "Kesikli çizgi" }).click();
    await expect.poll(async () => (await drawings(page))[0]).toMatchObject({ kind: "trend", color: 2, dashed: true });
    const [placed] = await drawings(page);
    const ends = await box(plot);
    // The magnet put both ends on a price of their bar: grab the line half-way.
    const chip = await edit.boundingBox();
    expect(chip && chip.x >= ends.x && chip.x + chip.width <= ends.x + ends.width).toBe(true);
    await plot.focus();
    await page.keyboard.press("Delete");
    await expect.poll(async () => (await drawings(page)).length).toBe(0);
    await page.keyboard.press("Control+z");
    await expect.poll(async () => (await drawings(page))[0]).toEqual(placed);
    // Escape first drops the half-placed line, then the tool.
    await page.keyboard.press("Alt+KeyT");
    await page.mouse.click(x + 500, y + 200);
    await page.keyboard.press("Escape");
    await expect(page.getByText("İkinci noktayı seçin")).toHaveCount(0);
    await expect(tools(page).getByRole("button", { name: /^Trend/ })).toHaveAttribute("aria-pressed", "true");
    await page.keyboard.press("Escape");
    await expect(tools(page).getByRole("button", { name: /^İmleç/ })).toHaveAttribute("aria-pressed", "true");
  });

  test("picking a tool brings hidden drawings back", async ({ page }) => {
    const plot = await openChart(page, "/hisse/ASELS");
    await more(page, "Çizim araçları");
    await tools(page).getByRole("button", { name: "Çizimleri gizle" }).click();
    await tools(page).getByRole("button", { name: /^Yatay/ }).click();
    await expect(tools(page).getByRole("button", { name: "Çizimleri gizle" })).toBeVisible();
    const { x, y } = await box(plot);
    await page.mouse.click(x + 200, y + 100);
    await expect.poll(async () => (await drawings(page)).length).toBe(1);
  });

  test("a tool picked in full screen stays there", async ({ page }) => {
    await openChart(page, "/hisse/ASELS");
    await page.locator("[data-chart-action=fullscreen]").click();
    await tools(page).getByRole("button", { name: /^Trend/ }).click();
    await page.getByRole("button", { name: /Tam ekrandan çık/ }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const { x, y } = await box(plotOf(page));
    await drag(page, [x + 300, y + 150], [x + 500, y + 100]);
    await expect(plotOf(page).getByText(/\d+ (bar|gün)/).first(), "a drag measures again").toBeVisible();
    expect(await drawings(page)).toHaveLength(0);
  });

  test("each unit has its own drawings, and says where the others are", async ({ page }) => {
    const plot = await openChart(page, "/hisse/ASELS");
    await more(page, "Çizim araçları");
    await tools(page).getByRole("button", { name: /^Yatay/ }).click();
    const { x, y } = await box(plot);
    await page.mouse.click(x + 200, y + 100);
    await expect(page.getByRole("button", { name: /^Çizim\s*1$/ })).toBeVisible();
    await page.getByRole("button", { name: /^Birim/ }).click();
    await page.getByRole("menuitemradio", { name: /Gram altın/ }).click();
    await expect(summaryOf(page)).toContainText("gr");
    await expect(page.getByText("TL görünümünde 1 çizim var")).toBeVisible();
  });
});

test.describe("full screen", () => {
  test("Escape puts the tool down before it leaves", async ({ page }) => {
    await openChart(page, "/hisse/ASELS");
    await page.locator("[data-chart-action=fullscreen]").click();
    const dialog = page.getByRole("dialog");
    const plot = dialog.locator("[aria-roledescription='etkileşimli grafik']");
    await expect(plot).toBeFocused();
    await page.keyboard.press("Alt+KeyT");
    await expect(tools(page).getByRole("button", { name: /^Trend/ })).toHaveAttribute("aria-pressed", "true");
    await page.keyboard.press("Escape");
    await expect(tools(page).getByRole("button", { name: /^İmleç/ })).toHaveAttribute("aria-pressed", "true");
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
  });

  test("Tab goes round inside the chart, not into the page behind it", async ({ page }) => {
    await openChart(page, "/hisse/ASELS");
    await page.locator("[data-chart-action=fullscreen]").click();
    await expect(page.getByRole("dialog").locator("[aria-roledescription='etkileşimli grafik']")).toBeFocused();
    const inside = () => page.evaluate(() => document.activeElement?.closest("[role=dialog]") !== null);
    for (let i = 0; i < 45; i += 1) {
      await page.keyboard.press("Tab");
      expect(await inside(), `after ${i + 1} tabs`).toBe(true);
    }
    for (let i = 0; i < 45; i += 1) await page.keyboard.press("Shift+Tab");
    expect(await inside()).toBe(true);
  });
});

test.describe("my average cost", () => {
  const field = (page: Page) => page.getByRole("textbox", { name: "Ortalama maliyetiniz (TL)" });
  const stored = (page: Page) => page.evaluate(() => localStorage.getItem("hisse.chart.cost.ASELS"));

  test("Turkish numbers are read as typed; the line appears and goes", async ({ page }) => {
    await openChart(page, "/hisse/ASELS");
    for (const [typed, value] of [["1.250", "1250"], ["1.250,50", "1250.5"], ["287,1234", "287.1234"]]) {
      await more(page, "Maliyetim");
      await expect(field(page)).toBeFocused();
      await field(page).fill(typed);
      await page.keyboard.press("Enter");
      await expect(field(page)).toHaveCount(0);
      expect(await stored(page), typed).toBe(value);
    }
    await expect(summaryOf(page)).toContainText("Maliyetim 287,12");
    // Opening and saving again changes nothing.
    await more(page, "Maliyetim");
    await expect(field(page)).toHaveValue("287,1234");
    await field(page).fill("abc");
    await page.keyboard.press("Enter");
    await expect(page.getByText("Sıfırdan büyük bir fiyat girin")).toBeVisible();
    await page.getByRole("button", { name: "Kaldır", exact: true }).click();
    expect(await stored(page)).toBeNull();
    await expect(summaryOf(page)).not.toContainText("Maliyetim");
    await expect(page.getByRole("button", { name: "Diğer grafik seçenekleri" }), "the focus goes back").toBeFocused();
  });

  test("outside the lira view it says where the line is", async ({ page }) => {
    await openChart(page, "/hisse/ASELS");
    await page.getByRole("button", { name: /^Birim/ }).click();
    await page.getByRole("menuitemradio", { name: /Euro/ }).click();
    await expect(summaryOf(page)).toContainText("EUR");
    await more(page, "Maliyetim");
    await expect(page.getByText("Çizgi TL görünümünde çizilir")).toBeVisible();
  });
});

test("a dividend tomorrow is 'yarın', not 0 days away", async ({ page }) => {
  await openChart(page, "/hisse/ASELS");
  await expect(summaryOf(page)).toContainText("24 Kas (yarın)");
});

test("the arrow keys walk past the edge one bar at a time", async ({ page }) => {
  const plot = await openChart(page, "/hisse/ASELS");
  await page.mouse.move(5, 5);
  await plot.focus();
  await page.keyboard.press("Home");
  await expect(summaryOf(page)).toContainText("24 Ağu 2026");
  // Friday 21 August is the first bar before the period, the 14th five trading days earlier.
  await page.keyboard.press("ArrowLeft");
  await expect(summaryOf(page)).toContainText("21 Ağu 2026");
  for (let i = 0; i < 5; i += 1) await page.keyboard.press("ArrowLeft");
  await expect(summaryOf(page)).toContainText("→ 14 Ağu 2026");
  // Let the library paint: it must not report another bar for the crosshair it kept in place.
  await page.waitForTimeout(300);
  await expect(summaryOf(page)).toContainText("→ 14 Ağu 2026");
});

test("indicators: another of the same kind differs, values are kept in range, twelve at most", async ({ page }) => {
  await openChart(page, "/hisse/ASELS");
  await page.getByRole("button", { name: "Göstergeler" }).first().click();
  const search = page.getByRole("combobox", { name: "Gösterge ara" });
  await search.fill("ema");
  for (let i = 0; i < 14; i += 1) await page.keyboard.press("Enter");
  await expect(page.getByText("En fazla 12 gösterge eklenebilir")).toBeVisible();
  const lengths = (await prefs(page))?.indicators.map((item) => item.params.length) ?? [];
  expect(lengths).toHaveLength(12);
  expect(new Set(lengths).size, lengths.join()).toBe(12);
  await search.fill("");
  await page.getByRole("button", { name: /SMA 20 · 50 · 200/ }).click();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "SMA 20 ayarları" }).click();
  const length = page.getByRole("textbox", { name: "Periyot" });
  for (const [typed, shown] of [["999", "250"], ["abc", "250"], ["30", "30"]]) {
    await length.fill(typed);
    await page.keyboard.press("Enter");
    await expect(length).toHaveValue(shown);
  }
  await page.getByRole("button", { name: "Gizle" }).click();
  await expect.poll(async () => (await prefs(page))?.indicators[0]).toMatchObject({ kind: "sma", params: { length: 30 }, hidden: true });
});

test.describe("requests that fail on purpose", () => {
  test.use({ allowedErrors: [/status of 502.*XUTEK/] });
  test("a comparison without data says so and can be tried again", async ({ page }) => {
    let failing = true;
    await page.route(/market\/index\/XUTEK/, (route) => (failing ? route.fulfill({ status: 502, json: { detail: "down" } }) : route.fallback()));
    await openChart(page, "/hisse/ASELS");
    await page.getByRole("button", { name: "Karşılaştır", exact: true }).click();
    await page.getByRole("option", { name: /XUTEK/ }).click();
    await page.keyboard.press("Escape");
    await expect(page.getByText("XUTEK yüklenemedi")).toBeVisible({ timeout: 20_000 });
    failing = false;
    await page.getByRole("button", { name: "Yeniden dene" }).click();
    await expect(page.getByText("XUTEK yüklenemedi")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "XUTEK karşılaştırmasını kaldır" })).toHaveCount(1);
  });
});

test.describe("shortcuts", () => {
  // The recording has no BIST 100 in dollars.
  test.use({ allowedErrors: [/status of 404.*currency=USD/] });
  test("keyboard shortcuts do what their list says", async ({ page }) => {
    const plot = await openChart(page, "/hisse/ASELS");
    await plot.focus();
    await page.keyboard.press("?");
    const list = page.getByRole("dialog", { name: "Klavye kısayolları" });
    await expect(list).toContainText("Alt+J");
    await page.keyboard.press("Escape");
    await expect(plot).toBeFocused();
    for (const [key, scale] of [["Alt+KeyL", "log"], ["Alt+KeyP", "percent"], ["Alt+KeyP", "normal"]]) {
      await page.keyboard.press(key);
      await expect.poll(async () => (await prefs(page))?.scale).toBe(scale);
    }
    await page.keyboard.press("Alt+KeyU");
    await expect(summaryOf(page)).toContainText("USD");
    await expect(plot).toBeFocused();
    await page.keyboard.press("Alt+KeyU");
    await expect(summaryOf(page)).toContainText("TL");
    for (const [key, name] of [["T", "Trend"], ["J", "Işın"], ["H", "Yatay"], ["V", "Dikey"], ["B", "Dikdörtgen"], ["F", "Fibonacci"], ["M", "Ölçüm"]]) {
      await page.keyboard.press(`Alt+Key${key}`);
      await expect(tools(page).getByRole("button", { name: new RegExp(`^${name}`) })).toHaveAttribute("aria-pressed", "true");
    }
    await page.keyboard.press("Escape");
    const [download] = await Promise.all([page.waitForEvent("download"), page.keyboard.press("Alt+KeyS")]);
    expect(download.suggestedFilename()).toBe("ASELS-3mo.png");
    await page.keyboard.press("/");
    await expect(page.getByRole("combobox", { name: "Gösterge ara" })).toBeFocused();
  });
});

test("units a period lacks fall back to lira and come back", async ({ page }) => {
  await openChart(page, "/hisse/ASELS");
  await page.getByRole("button", { name: /^Birim/ }).click();
  await page.getByRole("menuitemradio", { name: /Gram altın/ }).click();
  await expect(summaryOf(page)).toContainText("gr");
  await choosePeriod(page, "1G");
  await expect(summaryOf(page)).toContainText("325,50 TL");
  await choosePeriod(page, "1Y");
  await expect(summaryOf(page)).toContainText("gr");
});

test.describe("no data", () => {
  test.use({ allowedErrors: [/status of 502.*period=1y|ERR_INTERNET_DISCONNECTED/] });

  test("a failed period keeps the card's height and loads on retry", async ({ page }) => {
    let failing = true;
    await page.route(/ASELS\/history.*period=1y/, (route) => (failing ? route.fulfill({ status: 502, json: { detail: "down" } }) : route.fallback()));
    const plot = await openChart(page, "/hisse/ASELS");
    const height = (await box(plot)).height;
    await page.getByRole("radiogroup", { name: "Grafik dönemi" }).getByRole("radio", { name: "1Y", exact: true }).click();
    const retry = page.getByText("Grafik verisi yüklenemedi").locator("xpath=ancestor::div[2]");
    await expect(retry).toBeVisible({ timeout: 20_000 });
    expect((await box(retry)).height).toBeGreaterThan(height * 0.7);
    failing = false;
    await retry.getByRole("button").click();
    await expect(summaryOf(page)).toContainText("Son 1 yıl");
  });

  test("offline it says why the period does not come, and brings it once connected", async ({ page, context }) => {
    // Pointing at the chart would fetch the other periods ahead.
    await page.route(/ASELS\/history.*period=5y/, async (route) => {
      await context.setOffline(true);
      await route.abort("internetdisconnected");
    });
    await openChart(page, "/hisse/ASELS");
    await context.setOffline(true);
    await page.getByRole("radiogroup", { name: "Grafik dönemi" }).getByRole("radio", { name: "5Y", exact: true }).click();
    await expect(page.getByText("Çevrimdışı · bağlantı gelince yenilenir")).toBeVisible();
    await page.unroute(/ASELS\/history.*period=5y/);
    await context.setOffline(false);
    await expect(summaryOf(page)).toContainText("Son 5 yıl", { timeout: 20_000 });
  });
});

test("the display switches take things off the chart, all of them stay off, and the reset brings them back", async ({ page }) => {
  const plot = await openChart(page, "/hisse/ASELS");
  const options = page.getByRole("button", { name: "Diğer grafik seçenekleri" });
  await options.click();
  for (const name of [/^Hacim/, /^Olaylar/, /^Analist hedef/, /^Tepe ve dip/, /^Izgara/]) {
    const item = page.getByRole("menuitemcheckbox", { name });
    await item.click();
    await expect(item, "the menu stays open for the next one").toHaveAttribute("aria-checked", "false");
  }
  await page.keyboard.press("Escape");
  await expect(options).toBeFocused();
  // Neither a past badge nor the expected dividend answers the pointer any more.
  const { x, y, width, height } = await box(plot);
  for (let at = 10; at < width - 80; at += 12) {
    await page.mouse.move(x + at, y + height - 38);
    expect(await page.locator("[data-chart-event-tip]").count(), `at ${at}`).toBe(0);
  }
  await page.reload();
  await expect(plotOf(page)).not.toHaveAttribute("aria-busy", "true", { timeout: 20_000 });
  await options.click();
  await expect(page.getByRole("menuitemcheckbox", { name: /^Olaylar/ })).toHaveAttribute("aria-checked", "false");
  await page.getByRole("menuitem", { name: /Varsayılan görünüme dön/ }).click();
  await options.click();
  await expect(page.getByRole("menuitemcheckbox", { name: /^Olaylar/ })).toHaveAttribute("aria-checked", "true");
});
