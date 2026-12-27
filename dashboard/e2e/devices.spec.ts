import type { Page } from "@playwright/test";
import { expect, overflowOf, PAGES, settle, test } from "./support/test";

/** Screens between and beyond the two default projects: small phones, foldables, landscape, tablets, large monitors. */
const SCREENS = [
  { name: "small phone", width: 320, height: 568, touch: true },
  { name: "phone in landscape", width: 740, height: 360, touch: true },
  { name: "tablet", width: 820, height: 1180, touch: true },
  { name: "small laptop", width: 1024, height: 768, touch: false },
  { name: "large monitor", width: 2560, height: 1440, touch: false },
];

for (const { name, width, height, touch } of SCREENS) {
  test.describe(name, () => {
    test.use({ viewport: { width, height }, hasTouch: touch, isMobile: touch });

    for (const { path } of PAGES) {
      test(`${path} cannot be pushed sideways`, async ({ page }) => {
        test.slow();
        await page.goto(path);
        await settle(page);
        expect(await overflowOf(page)).toBeLessThanOrEqual(0);
      });
    }
  });
}

/** Popups that reach past the screen edge, with where they end. */
const outsideScreen = (page: Page) =>
  page.getByRole("dialog").evaluateAll((popups) =>
    popups
      .map((popup) => popup.getBoundingClientRect())
      .filter((box) => box.top < 0 || box.left < 0 || box.right > window.innerWidth || box.bottom > window.innerHeight)
      .map((box) => `${Math.round(box.left)},${Math.round(box.top)} – ${Math.round(box.right)},${Math.round(box.bottom)}`),
  );

test.describe("on a phone", () => {
  test.use({ viewport: { width: 393, height: 659 }, hasTouch: true, isMobile: true });

  test("opening the scoring method keeps the page in place", async ({ page }) => {
    await page.goto("/hisse/THYAO");
    await settle(page);
    await page.getByRole("button", { name: "Nasıl puanlandı?" }).click();
    await expect(page.getByRole("region", { name: "Gösterge", exact: true })).toBeVisible();
    expect(await overflowOf(page)).toBeLessThanOrEqual(0);
  });

  test("chart menus have a name and stay on the screen", async ({ page }) => {
    await page.goto("/teknik/ASELS");
    await settle(page);
    for (const [button, title] of [["Göstergeler", "Göstergeler"], ["Karşılaştır", "Hisse veya endeksleri yüzde getiri olarak karşılaştır"]]) {
      await page.getByRole("button", { name: button, exact: true }).first().click();
      const menu = page.getByRole("dialog", { name: title });
      await expect(menu).toBeVisible();
      await expect.poll(() => outsideScreen(page), button).toEqual([]);
      await page.keyboard.press("Escape");
      await expect(menu).toBeHidden();
    }
  });

  test("fields are large enough that iOS does not zoom the page", async ({ page }) => {
    for (const path of ["/tarama", "/events", "/endeks/bist-100", "/sektor", "/atlas", "/sayfalarim", "/alarmlar", "/makro"]) {
      await page.goto(path);
      await settle(page);
      const small = await page
        .locator("input:not([type='checkbox'], [type='radio'], [type='range']), select, textarea")
        .evaluateAll((fields) => fields.filter((field) => parseFloat(getComputedStyle(field).fontSize) < 16).map((field) => field.outerHTML.slice(0, 120)));
      expect.soft(small, path).toEqual([]);
    }
  });
});

test.describe("without a connection to the API", () => {
  test.use({ viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true, allowedErrors: [/ERR_|Failed to load resource/] });

  for (const [locale, text] of [["tr", "Sunucuya ulaşılamadı"], ["en", "Could not reach the server"], ["fr", "Serveur injoignable"]]) {
    test(`the error is short, translated and fits a phone (${locale})`, async ({ page, context, baseURL }) => {
      await context.addCookies([{ name: "locale", value: locale, url: baseURL }]);
      await page.route("**/api/**", (route) => route.abort("connectionfailed"));
      await page.goto("/endeks");
      const alert = page.getByRole("main").getByRole("alert").first();
      await expect(alert).toBeVisible({ timeout: 20_000 });
      await expect(alert).toContainText(text);
      await expect(alert).not.toContainText("/market/");
      expect(await overflowOf(page)).toBeLessThanOrEqual(0);
    });
  }
});

test("one Escape closes the technical signal explanation", async ({ page }) => {
  await page.goto("/hisse/THYAO");
  await page.getByRole("button", { name: /Teknik sinyal/ }).first().click();
  const explanation = page.getByRole("dialog");
  await expect(explanation).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(explanation).toBeHidden();
});

test("the site works where the browser refuses all storage", async ({ page }) => {
  await page.addInitScript(() => {
    for (const name of ["localStorage", "sessionStorage", "indexedDB"]) {
      Object.defineProperty(window, name, {
        get() {
          throw new DOMException("denied", "SecurityError");
        },
      });
    }
  });
  await page.goto("/hisse/THYAO");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/THYAO/);
  await expect(page.getByText(/Beklenmeyen/)).toHaveCount(0);
});

test("a change the browser cannot store is kept for the visit and announced once", async ({ page }) => {
  await page.addInitScript(() => {
    // The notice flag is written by the fixture before the storage "fills up".
    Storage.prototype.setItem = () => {
      throw new DOMException("full", "QuotaExceededError");
    };
  });
  await page.goto("/hisse/THYAO");
  const favourite = page.getByRole("button", { name: /favorilerden çıkar/ }).first();
  await favourite.click();
  await expect(page.getByText(/veri saklamaya izin vermiyor/)).toBeVisible();
  const add = page.getByRole("button", { name: /favorilere ekle/ }).first();
  await expect(add).toBeVisible();
  await add.click();
  await expect(page.getByText(/veri saklamaya izin vermiyor/)).toHaveCount(1);
});

test("a weekday without trading is not shown as an open session", async ({ page }) => {
  // 29 October, noon: the newest index quote is from another day.
  await page.clock.setFixedTime(new Date("2027-10-29T09:00:00Z"));
  await page.goto("/hisse/THYAO");
  await settle(page);
  await expect(page.locator("header").filter({ hasText: "THYAO" }).getByText("Seans kapalı")).toBeAttached();
  await expect(page.getByText("Seans açık")).toHaveCount(0);
});

test("the dark theme prints as dark text on white, without the site's menus", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("theme", "dark"));
  await page.goto("/hisse/THYAO");
  await settle(page);
  await page.emulateMedia({ media: "print" });
  await expect(page.locator("body")).toHaveCSS("background-color", "rgb(255, 255, 255)");
  const lightness = await page.locator("h1").evaluate((node) => {
    const context = document.createElement("canvas").getContext("2d")!;
    context.fillStyle = getComputedStyle(node).color;
    context.fillRect(0, 0, 1, 1);
    return context.getImageData(0, 0, 1, 1).data[0];
  });
  expect(lightness).toBeLessThan(80);
  await expect(page.getByRole("banner").first()).toBeHidden();
  await expect(page.getByRole("button", { name: "Asistana sor" })).toBeHidden();
  for (const dialog of await page.locator("dialog").all()) await expect(dialog).toBeHidden();
});

test("a nameless status row or publication from the server does not take the page down", async ({ page }) => {
  await page.route("**/api/data/status*", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const nameless = { ...body.domains[0], domain: null };
    await route.fulfill({ response, json: { ...body, domains: [nameless, nameless, ...body.domains] } });
  });
  await page.route("**/api/macro/tcmb-calendar*", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const next = Object.fromEntries(Object.entries(body.next).map(([type, event]) => [type, { ...(event as object), type: null }]));
    await route.fulfill({ response, json: { ...body, next } });
  });
  await page.goto("/makro");
  await settle(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Makro Ekonomi/);
  await expect(page.getByText(/Beklenmeyen/)).toHaveCount(0);
});
