import type { Page } from "@playwright/test";
import { expect, test } from "./support/test";

type Session = { days?: unknown[]; halts?: unknown[]; no_trades?: boolean };

/** The page at `time` (Istanbul), with the exchange calendar the server would send. */
async function openAt(page: Page, time: string, session: Session, path = "/") {
  await page.clock.setFixedTime(new Date(`${time}:00+03:00`));
  await page.route("**/api/market/session", (route) =>
    route.fulfill({ json: { as_of: `${time}:00+03:00`, days: [], halts: [], no_trades: false, ...session } }),
  );
  // The recorded index quotes are from another day, which alone reads as "no trading today".
  const recorded = (await (await page.request.get("/api/market/indices")).json()) as { quotes: object[] };
  const timestamp = Date.parse(`${time}:00+03:00`) / 1000;
  const json = { ...recorded, quotes: recorded.quotes.map((quote) => ({ ...quote, timestamp })) };
  await page.route("**/api/market/indices", (route) => route.fulfill({ json }));
  const quotes = page.waitForResponse("**/api/market/indices");
  await page.goto(path);
  await quotes;
}

const notice = (page: Page) => page.getByRole("status").filter({ hasText: /Borsa|Devre kesici|Hisselerde/ });
const source = "https://www.kap.org.tr/tr/Bildirim/1";

test("a holiday is named instead of showing an open market", async ({ page }) => {
  await openAt(page, "2027-03-10T12:00", {
    days: [{ date: "2027-03-10", status: "closed", name: "ramadan", source: "table", url: source }],
  }, "/hisse/THYAO");
  await expect(page.getByText("Resmî tatil", { exact: true })).toBeVisible();
  await expect(notice(page)).toContainText("Borsa bugün kapalı: Ramazan Bayramı.");
  await expect(page.getByText("Piyasa Açık")).toHaveCount(0);
});

test("a circuit breaker shows with its end and the official notice, and goes away by itself", async ({ page }) => {
  await openAt(page, "2026-09-16T16:10", {
    halts: [{ id: "1", kind: "circuit_breaker", starts_at: "2026-09-16T16:04:33+03:00", ends_at: "2026-09-16T16:24:32+03:00", url: source }],
  });
  await expect(notice(page)).toContainText("Devre kesici çalıştı");
  await expect(notice(page)).toContainText("Yeniden başlama saati: 16:24.");
  await expect(notice(page).getByRole("link", { name: "Resmî duyuru" })).toHaveAttribute("href", source);
  await expect(page.getByText("İşlemler durdu · devam 16:24")).toBeVisible();
  await page.clock.setFixedTime(new Date("2026-09-16T16:25:00+03:00"));
  await page.reload();
  await expect(page.getByText("Piyasa Açık", { exact: true })).toBeVisible();
  await expect(notice(page)).toHaveCount(0);
});

test("a sudden closure and a half day are announced", async ({ page }) => {
  await openAt(page, "2026-12-16T12:00", {
    days: [{ date: "2026-12-16", status: "closed", name: "exchange_decision", source: "notice", url: source }],
  });
  await expect(notice(page)).toContainText("Borsa İstanbul’un kararıyla borsa bugün kapalı.");
  await page.unrouteAll();
  await openAt(page, "2027-03-08T11:00", {
    days: [{ date: "2027-03-08", status: "half", name: "ramadan", source: "table", url: null }],
  });
  await expect(page.getByText("Piyasa Açık · 12:30’a kadar")).toBeVisible();
  await expect(notice(page)).toContainText("10:00–12:30");
});

test("an ordinary day shows no notice", async ({ page }) => {
  await openAt(page, "2026-12-16T12:00", {});
  await expect(page.getByText("Piyasa Açık", { exact: true })).toBeVisible();
  await expect(notice(page)).toHaveCount(0);
});
