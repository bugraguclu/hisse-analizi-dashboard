import { expect, test } from "./support/test";

test("editing an alert brings the form into view, and saving leads back to the list", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 600 });
  await page.goto("/alarmlar");
  const list = page.getByRole("region", { name: "Alarmlarınız" });
  const form = page.locator("form");
  for (const price of ["1.250", "301", "302", "303", "304", "305"]) {
    // Saving closes the form; the first one is open because the list is empty.
    if (price !== "1.250") await page.getByRole("button", { name: "Yeni alarm" }).click();
    await form.getByLabel("Hisse kodu").fill("THYAO");
    await form.getByLabel("Eşik fiyat (TL)").fill(price);
    await form.getByRole("button", { name: "Alarm kur" }).click();
    await expect(list.getByRole("listitem").filter({ hasText: price })).toBeVisible();
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await list.getByRole("button", { name: "Düzenle: THYAO" }).first().click();
  await expect(form.getByLabel("Alarm türü")).toBeFocused();
  await expect(form.getByLabel("Eşik fiyat (TL)")).toBeInViewport();
  await form.getByRole("button", { name: "Vazgeç" }).click();
  await expect(page.getByRole("heading", { name: "Alarmlarınız" })).toBeFocused();
});

test("a full watchlist and the list limit are explained", async ({ page }) => {
  await page.addInitScript(() => {
    const tickers = Array.from({ length: 40 }, (_, i) => `T${String(i).padStart(3, "0")}`);
    const lists = Array.from({ length: 12 }, (_, i) => ({ id: i === 0 ? "favorites" : `list-${i}`, name: i === 0 ? "" : `Liste ${i}`, tickers: i === 0 ? tickers : [], rev: 1 }));
    window.localStorage.setItem("watchlists", JSON.stringify(lists));
  });
  await page.goto("/");
  const card = page.getByRole("region", { name: "Takip Listesi" });
  await card.getByRole("button", { name: "Listeleri Düzenle" }).click();
  await card.getByRole("combobox").fill("garan");
  await card.getByRole("option", { name: /GARAN/ }).first().click();
  await expect(card.getByText("Bu liste dolu: en çok 40 hisse")).toBeVisible();
  await card.getByRole("textbox", { name: "Liste Adı" }).fill("Yeni");
  await card.getByRole("button", { name: "Yeni Liste" }).click();
  await expect(card.getByText("En çok 12 liste oluşturabilirsiniz")).toBeVisible();
});

test("the first card removed from an untouched page can be brought back", async ({ page }) => {
  await page.goto("/makro");
  await page.getByRole("button", { name: "Düzenle", exact: true }).click();
  const cards = page.locator("[data-widget-id]");
  const before = await cards.count();
  await cards.first().getByRole("button", { name: /widget'ını kaldır/ }).click();
  await expect(cards).toHaveCount(before - 1);
  const notice = page.locator("[data-sonner-toast]");
  await expect(notice).toContainText("kaldırıldı");
  await notice.getByRole("button", { name: "Geri al" }).click();
  await expect(cards).toHaveCount(before);
});

test.describe("search before the stock list has loaded", () => {
  // The recorded data has no page for this stock.
  test.use({ allowedErrors: [/404/] });

  test("Enter on a ticker waits for the stock list instead of opening a screen", async ({ page }) => {
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route("**/api/market/companies/all**", async (route) => {
      await held;
      await route.fallback();
    });
    await page.goto("/rehber");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.keyboard.press("ControlOrMeta+k");
    await page.keyboard.type("hedef");
    await expect(page.getByRole("option").first()).toBeVisible();
    await page.keyboard.press("Enter");
    await expect(page.locator("[role='combobox'][aria-busy='true']")).toBeVisible();
    await expect(page).toHaveURL(/\/rehber/);
    release();
    await expect(page).toHaveURL(/\/hisse\/HEDEF$/);
  });
});
