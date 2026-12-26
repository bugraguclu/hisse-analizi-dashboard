import { expect, test } from "./support/test";

test("the four stock pages are reachable from each other", async ({ page }) => {
  await page.goto("/hisse/THYAO");
  const tabs = page.getByRole("navigation", { name: "Hisse bölümleri" });
  for (const [name, path] of [["Temel", "/temel/THYAO"], ["Teknik", "/teknik/THYAO"], ["Kombine", "/analiz/THYAO"]]) {
    await tabs.getByRole("link", { name: new RegExp(name) }).click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(tabs.locator("[aria-current='page']")).toHaveText(new RegExp(name));
  }
});

test("a favourite is remembered", async ({ page }) => {
  await page.goto("/hisse/SISE");
  const star = page.getByRole("button", { name: /SISE.*favori/ }).first();
  const before = await star.getAttribute("aria-pressed");
  await star.click();
  await expect(star).not.toHaveAttribute("aria-pressed", String(before));
  await page.reload();
  await expect(star).not.toHaveAttribute("aria-pressed", String(before));
});

test("financial statements switch between tables", async ({ page }) => {
  await page.goto("/temel/THYAO");
  const kinds = page.getByRole("radiogroup", { name: "Tablo türü" });
  // Cards below the fold load when they come near the screen.
  await expect(async () => {
    await page.keyboard.press("End");
    await expect(kinds).toBeVisible({ timeout: 1_000 });
  }).toPass();
  for (const kind of ["Gelir tablosu", "Nakit akışı", "Bilanço"]) {
    await kinds.getByRole("radio", { name: kind }).click();
    await expect(page.getByRole("region", { name: new RegExp(kind) }).getByRole("row").nth(3)).toBeVisible();
  }
});

test("a note is kept on the stock it belongs to", async ({ page }) => {
  await page.goto("/hisse/THYAO");
  await page.getByRole("button", { name: "Not ekle" }).click();
  await page.getByRole("textbox", { name: "THYAO notum" }).fill("Bilanço sonrası bak");
  await page.getByRole("button", { name: "Notu kaydet" }).click();
  await expect(page.getByText("Bilanço sonrası bak")).toBeVisible();
  await page.reload();
  await expect(page.getByText("Bilanço sonrası bak")).toBeVisible();
  await page.goto("/hisse/GARAN");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/GARAN/);
  await expect(page.getByText("Bilanço sonrası bak")).toHaveCount(0);
});
