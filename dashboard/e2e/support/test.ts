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
