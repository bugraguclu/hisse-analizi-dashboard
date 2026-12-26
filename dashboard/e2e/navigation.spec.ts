import { expect, test } from "./support/test";

test.describe("first visit", () => {
  test.use({ noticeSeen: false });

  test("the legal notice shows once", async ({ page }) => {
    await page.goto("/rehber");
    const notice = page.getByRole("dialog");
    await expect(notice).toBeVisible();
    await notice.getByRole("button", { name: "Anladım" }).click();
    await expect(notice).toBeHidden();
    await page.reload();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(notice).toBeHidden();
  });
});

test("the main menu marks the current page", async ({ page }) => {
  await page.goto("/");
  const menu = page.getByRole("navigation", { name: "Ana menü" });
  await menu.getByRole("link", { name: "Makro" }).click();
  await expect(page).toHaveURL(/\/makro/);
  await expect(menu.locator("[aria-current='page']")).toHaveText(/Makro/);
});

test("Ctrl+K finds a stock and opens it", async ({ page }) => {
  await page.goto("/rehber");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("ControlOrMeta+k");
  await page.keyboard.type("garan");
  await expect(page.getByRole("option", { name: /GARAN/ }).first()).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/hisse\/GARAN$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/GARAN/);
});

test("the language choice survives a reload", async ({ page, context, baseURL }) => {
  await context.addCookies([{ name: "locale", value: "en", url: baseURL }]);
  await page.goto("/makro");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("heading", { level: 1 })).not.toHaveText(/Ekonomi/);
});

test("a lower-case ticker address is corrected, an unknown one says so", async ({ page }) => {
  await page.goto("/hisse/thyao");
  await expect(page).toHaveURL(/\/hisse\/THYAO$/);
});

test.describe("missing pages", () => {
  test.use({ allowedErrors: [/404/] });

  test("an unknown stock and an unknown address show their own message", async ({ page }) => {
    await page.goto("/hisse/ZZZZZ");
    await expect(page.getByText(/bulunamadı/i).first()).toBeVisible();
    const response = await page.goto("/boyle-bir-sayfa-yok");
    expect(response?.status()).toBe(404);
    await expect(page.getByText("Sayfa bulunamadı")).toBeVisible();
  });
});

test("security headers are sent", async ({ request }) => {
  const headers = (await request.get("/")).headers();
  expect(headers["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["x-powered-by"]).toBeUndefined();
});

test("admin and personal endpoints are closed on the public proxy", async ({ request }) => {
  for (const path of ["admin/data/refresh", "notifications", "outbox", "openapi.json", "docs"]) {
    expect((await request.get(`/api/${path}`)).status(), path).toBe(404);
  }
});
