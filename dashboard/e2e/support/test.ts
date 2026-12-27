import { expect, test as base, type Page } from "@playwright/test";
import { CAPTURED_AT } from "./clock";

interface Options {
  /** Close the first-visit notice before the page loads (default true). */
  noticeSeen: boolean;
  /** Errors a test provokes on purpose. */
  allowedErrors: RegExp[];
}

/**
 * Every test runs at the recorded time and fails on uncaught exceptions and console errors,
 * whatever it is about: a page that looks right but throws is still broken.
 */
export const test = base.extend<Options>({
  noticeSeen: [true, { option: true }],
  allowedErrors: [[], { option: true }],
  page: async ({ page, noticeSeen, allowedErrors }, provide) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(`exception: ${error.message}`));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(`console: ${message.text()} (${message.location().url})`);
    });
    await page.clock.setFixedTime(new Date(CAPTURED_AT));
    if (noticeSeen) await page.addInitScript(() => window.localStorage.setItem("hisse.legalNotice.v1", "1"));
    await provide(page);
    const unexpected = errors.filter((text) => !allowedErrors.some((pattern) => pattern.test(text)));
    expect(unexpected, "uncaught errors on the page").toEqual([]);
  },
});

export { expect };

/**
 * Cards load as they come near the screen: scroll through the page, then wait until no
 * loading placeholder is left. Checks made before that would only see grey boxes.
 */
export async function settle(page: Page) {
  await page.evaluate(async () => {
    for (let y = 0; y < document.documentElement.scrollHeight; y += 500) {
      window.scrollTo(0, y);
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    window.scrollTo(0, 0);
  });
  await expect(page.locator("main .skeleton-pulse, main [aria-busy='true']")).toHaveCount(0, { timeout: 15_000 });
}

/** How many pixels the page can be pushed sideways. */
export const overflowOf = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

export const isMobile = (page: Page) => (page.viewportSize()?.width ?? 1280) < 1280;

/** Every public page with the heading it must show. */
export const PAGES: Array<{ path: string; heading: RegExp }> = [
  { path: "/", heading: /Piyasa Özeti/ },
  { path: "/events", heading: /KAP|Bildirim/ },
  { path: "/hisse/THYAO", heading: /THYAO/ },
  { path: "/temel/GARAN", heading: /GARAN/ },
  { path: "/teknik/ASELS", heading: /ASELS/ },
  { path: "/analiz/BIMAS", heading: /BIMAS/ },
  { path: "/tarama", heading: /Hisse Tarama/ },
  { path: "/makro", heading: /Makro Ekonomi/ },
  { path: "/endeks", heading: /Endeks/ },
  { path: "/endeks/bist-100", heading: /BIST 100/ },
  { path: "/sektor", heading: /Sektör/ },
  { path: "/sektor/bankalar", heading: /Banka/ },
  { path: "/atlas", heading: /Yatırım Kavram Atlası/ },
  { path: "/atlas/fk-orani", heading: /F\/K/ },
  { path: "/rehber", heading: /Rehber|Kılavuz|Nasıl/ },
  { path: "/sayfalarim", heading: /Kendi sayfanızı oluşturun/ },
  { path: "/alarmlar", heading: /Alarmlar/ },
  { path: "/gizlilik", heading: /Gizlilik/ },
  { path: "/offline", heading: /çevrimdışı/i },
];
