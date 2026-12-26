import type { Page } from "@playwright/test";
import { CAPTURED_AT } from "./support/clock";
import { expect, test } from "./support/test";

test.describe("alerts", () => {
  test("create, edit and delete", async ({ page }) => {
    await page.goto("/alarmlar");
    const list = page.getByRole("region", { name: "Alarmlarınız" });
    const form = page.locator("form");
    await form.getByLabel("Hisse kodu").fill("THYAO");
    await form.getByLabel("Eşik fiyat (TL)").fill("350");
    await form.getByRole("button", { name: "Alarm kur" }).click();
    await expect(list.getByText("THYAO").first()).toBeVisible();
    await expect(list).toContainText("350");

    await list.getByRole("button", { name: "Düzenle: THYAO" }).click();
    await form.getByLabel("Eşik fiyat (TL)").fill("400");
    await form.getByRole("button", { name: "Kaydet" }).click();
    await expect(list).toContainText("400");
    await page.reload();
    await expect(list).toContainText("400");

    await list.getByRole("button", { name: "Sil: THYAO" }).click();
    await expect(list.getByText("THYAO")).toHaveCount(0);
    await page.reload();
    await expect(page.getByText(/Henüz alarm yok/)).toBeVisible();
  });

  test("an edit opened before the server confirmed the alert is saved", async ({ page }) => {
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route("**/api/me/alerts", async (route) => {
      if (route.request().method() === "POST") await held;
      await route.fallback();
    });
    await page.goto("/alarmlar");
    const list = page.getByRole("region", { name: "Alarmlarınız" });
    const form = page.locator("form");
    await form.getByLabel("Hisse kodu").fill("THYAO");
    await form.getByLabel("Eşik fiyat (TL)").fill("350");
    await form.getByRole("button", { name: "Alarm kur" }).click();
    await list.getByRole("button", { name: "Düzenle: THYAO" }).click();
    const confirmed = page.waitForResponse((response) => response.request().method() === "POST" && response.url().endsWith("/me/alerts"));
    release();
    await (await confirmed).finished();
    await form.getByLabel("Eşik fiyat (TL)").fill("400");
    const saved = page.waitForResponse((response) => response.request().method() === "PUT");
    await form.getByRole("button", { name: "Kaydet" }).click();
    expect((await saved).status()).toBe(200);
    await expect(list).toContainText("400");
  });

  test("a deleted alert comes back, a paused one says so, the same one is not added twice", async ({ page }) => {
    await page.goto("/alarmlar");
    const list = page.getByRole("region", { name: "Alarmlarınız" });
    const form = page.locator("form");
    const add = async () => {
      await form.getByLabel("Hisse kodu").fill("THYAO");
      await form.getByLabel("Eşik fiyat (TL)").fill("1.250");
      await form.getByRole("button", { name: "Alarm kur" }).click();
    };
    await add();
    await expect(list).toContainText("1.250");
    await page.getByRole("button", { name: "Yeni alarm" }).click();
    await add();
    await expect(page.getByText("THYAO için aynı alarm zaten var.")).toBeVisible();

    await list.getByRole("button", { name: /^Durdur/ }).click();
    await expect(list.getByRole("button", { name: /^Etkinleştir/ })).toBeVisible();

    await list.getByRole("button", { name: "Sil: THYAO" }).click();
    await expect(list.getByText("THYAO")).toHaveCount(0);
    await page.getByRole("button", { name: "Geri al" }).click();
    await expect(list).toContainText("1.250");
    await expect(list.getByRole("button", { name: /^Etkinleştir/ })).toBeVisible();
  });

  test("a wrong price is explained at its field", async ({ page }) => {
    await page.goto("/alarmlar");
    const form = page.locator("form");
    await form.getByLabel("Hisse kodu").fill("THYAO");
    await form.getByLabel("Eşik fiyat (TL)").fill("0");
    await form.getByRole("button", { name: "Alarm kur" }).click();
    await expect(form.getByText("0'dan büyük bir fiyat girin.")).toBeVisible();
    await expect(form.getByLabel("Eşik fiyat (TL)")).toBeFocused();
  });
});

test.describe("alerts: what the user is told", () => {
  /** Notifications the server lists for this browser; the page asks again when a push arrives. */
  const fired = (id: string, minutesAgo: number, status = "sent") => ({
    id, rule_id: null, kind: "price_above", ticker: "THYAO", title: `THYAO ${id} TL üstüne çıktı`, body: "Son fiyat 301,25 TL", url: "/hisse/THYAO",
    status, sent_count: 1, sent_at: null, created_at: new Date(Date.parse(CAPTURED_AT) - minutesAgo * 60_000).toISOString(),
  });
  const useDevice = (page: Page) => page.addInitScript(() => localStorage.setItem("hisse.device.key.v1", "e".repeat(43)));

  test("a price that is already past the threshold is said before saving, with the way out", async ({ page }) => {
    await page.goto("/hisse/THYAO");
    await page.getByRole("button", { name: "Alarm kur" }).first().click();
    const dialog = page.getByRole("dialog", { name: "THYAO için alarm" });
    await expect(dialog.getByText(/Son fiyat:/)).toBeVisible();
    await dialog.getByLabel("Eşik fiyat (TL)").fill("1");
    await expect(dialog.getByText(/Fiyat zaten 1,00 TL veya üstünde/)).toBeVisible();
    await dialog.getByRole("button", { name: "Altına inince çalsın" }).click();
    await expect(dialog.getByLabel("Alarm türü")).toHaveValue("price_below");
    await expect(dialog.getByText(/Fiyat zaten/)).toHaveCount(0);
  });

  test("a one-tap threshold, then the notification step, then the stock's own alerts", async ({ page }) => {
    await page.goto("/hisse/THYAO");
    await page.getByRole("button", { name: "Alarm kur" }).first().click();
    const dialog = page.getByRole("dialog", { name: "THYAO için alarm" });
    await dialog.getByRole("button", { name: "+%5" }).click();
    await expect(dialog.getByLabel("Eşik fiyat (TL)")).toHaveValue(/^\d+(,\d+)?$/);
    await expect(dialog.getByText(/eşiğe \+%5,0/)).toBeVisible();
    await dialog.getByRole("button", { name: "Alarm kur" }).click();
    await expect(dialog.getByText(/^Alarm kaydedildi: THYAO/)).toBeVisible();
    // Nothing can be sent in this setup: the dialog says so instead of closing as if all were well.
    await expect(dialog.getByRole("region", { name: "Bildirimler" })).toContainText("zil simgesinde görünür");
    await dialog.getByRole("button", { name: "Kapat" }).last().click();

    const opener = page.getByRole("button", { name: "Alarm kur, bu hissede 1 alarm var" });
    await opener.click();
    await expect(dialog.getByText("THYAO için kurulu alarmlar")).toBeVisible();
    await dialog.getByRole("button", { name: "+%5" }).click();
    await dialog.getByRole("button", { name: "Alarm kur" }).click();
    await expect(dialog.getByRole("alert")).toHaveText("THYAO için aynı alarm zaten var.");
  });

  test("the bell counts fired alerts until they are opened", async ({ page }) => {
    await useDevice(page);
    await page.route("**/api/me/alerts/deliveries*", (route) => route.fulfill({ json: [fired("310", 5), fired("300", 90), { ...fired("test", 1), kind: "test" }] }));
    await page.goto("/");
    await page.getByRole("link", { name: "Alarmlar, 2 yeni" }).click();
    const history = page.getByRole("region", { name: "Çalan alarmlar" });
    await expect(history.getByRole("listitem")).toHaveCount(2);
    await expect(history.getByText("Yeni", { exact: true })).toHaveCount(2);
    await expect(page.getByRole("banner").getByRole("link", { name: "Alarmlar", exact: true })).toBeVisible();
    await page.reload();
    await expect(history.getByRole("listitem")).toHaveCount(2);
    await expect(history.getByText("Yeni", { exact: true })).toHaveCount(0);
  });

  test("an alert that fires while the site is open is announced when no notification could be sent", async ({ page }) => {
    await useDevice(page);
    let list = [fired("300", 90, "skipped")];
    await page.route("**/api/me/alerts/deliveries*", (route) => route.fulfill({ json: list }));
    await page.goto("/gizlilik");
    await expect(page.getByRole("link", { name: "Alarmlar, 1 yeni" })).toBeVisible();
    // The first answer is the baseline: let the page take it in before the second one.
    await page.evaluate(() => new Promise((resolve) => requestIdleCallback(resolve)));
    list = [fired("310", 1, "skipped"), ...list];
    await page.evaluate(() => navigator.serviceWorker.dispatchEvent(new MessageEvent("message", { data: { type: "ALERT_FIRED" } })));
    await expect(page.getByText("THYAO 310 TL üstüne çıktı")).toBeVisible();
    await expect(page.getByText("THYAO 300 TL üstüne çıktı")).toHaveCount(0);
    await page.getByRole("button", { name: "Göster", exact: true }).click();
    await expect(page).toHaveURL(/\/hisse\/THYAO$/);
  });

  test("a one-time alert that fired is set again with one tap", async ({ page }) => {
    await useDevice(page);
    const done = {
      id: "7b0c7f0e-0000-4000-8000-000000000001", ticker: "THYAO", company_name: null, kind: "price_above", threshold: 300, direction: null,
      repeat: "once", hysteresis_pct: 1, min_severity: null, enabled: true, state: "done", trigger_count: 1,
      last_triggered_at: CAPTURED_AT, version: 1, created_at: CAPTURED_AT, updated_at: CAPTURED_AT,
    };
    let current: Record<string, unknown> = done;
    await page.route("**/api/me/alerts", (route) => route.fulfill({ json: [current] }));
    await page.route(`**/api/me/alerts/${done.id}`, async (route) => {
      expect(route.request().postDataJSON()).toMatchObject({ enabled: true, threshold: 300, version: 1 });
      current = { ...done, state: "armed", trigger_count: 0, version: 2 };
      await route.fulfill({ json: current });
    });
    await page.goto("/alarmlar");
    const row = page.getByRole("region", { name: "Alarmlarınız" }).getByRole("listitem");
    await expect(row).toContainText("Çaldı");
    await row.getByRole("button", { name: /^Yeniden kur/ }).click();
    await expect(row).toContainText("Bekliyor");
    await expect(row.getByRole("button", { name: /^Durdur/ })).toBeVisible();
  });
});

test.describe("assistant", () => {
  test("streams an answer with its source", async ({ page }) => {
    await page.goto("/hisse/THYAO");
    await page.getByRole("button", { name: "Asistana sor" }).first().click();
    const panel = page.getByRole("dialog", { name: "Veri asistanı" });
    await panel.getByRole("textbox").fill("F/K oranı nasıl?");
    await panel.getByRole("button", { name: "Gönder" }).click();
    await expect(panel).toContainText("sektör medyanının altında");
    await expect(panel.getByRole("link", { name: /THYAO temel veriler/ }).first()).toHaveAttribute("href", "/temel/THYAO");
  });

  test("a new chat can be taken back and keeps the text being written", async ({ page }) => {
    await page.goto("/hisse/THYAO");
    await page.getByRole("button", { name: "Asistana sor" }).first().click();
    const panel = page.getByRole("dialog", { name: "Veri asistanı" });
    await panel.getByRole("textbox").fill("F/K oranı nasıl?");
    await panel.getByRole("button", { name: "Gönder" }).click();
    await expect(panel.getByRole("button", { name: "Yanıtı kopyala" })).toBeVisible();
    await panel.getByRole("textbox").fill("yarım kalan soru");
    await panel.getByRole("button", { name: "Yeni sohbet" }).click();
    await expect(panel.getByRole("textbox")).toHaveValue("yarım kalan soru");
    await panel.getByRole("button", { name: "Önceki sohbeti geri getir" }).click();
    await expect(panel).toContainText("sektör medyanının altında");
  });

  test("an answer can be stopped", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Asistana sor" }).first().click();
    const panel = page.getByRole("dialog", { name: "Veri asistanı" });
    await panel.getByRole("textbox").fill("yavaş soru");
    await panel.getByRole("button", { name: "Gönder" }).click();
    await expect(panel).toContainText("bekliyor");
    await panel.getByRole("button", { name: "Durdur" }).click();
    await expect(panel).toContainText("Yanıt durduruldu.");
  });

  test.describe("over the limit", () => {
    test.use({ allowedErrors: [/429/] });

    test("says when to try again", async ({ page }) => {
      await page.goto("/");
      await page.getByRole("button", { name: "Asistana sor" }).first().click();
      const panel = page.getByRole("dialog", { name: "Veri asistanı" });
      await panel.getByRole("textbox").fill("sınır sorusu");
      await panel.getByRole("button", { name: "Gönder" }).click();
      await expect(panel.getByRole("alert").or(panel.getByText(/dakika|saniye|sınır/i)).first()).toBeVisible();
    });
  });
});

test.describe("backup", () => {
  test("a deleted restore point can be taken back inside the dialog", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("contentinfo").getByRole("button", { name: /Yedek|yedek/ }).first().click();
    const dialog = page.getByRole("dialog", { name: "Çalışma Alanı ve Yerel Veri" });
    await dialog.getByRole("button", { name: "Yerel Geri Dönüş Noktası Al" }).click();
    await expect(dialog.getByRole("status")).toContainText("kaydedildi");
    await dialog.getByRole("button", { name: "Sil", exact: true }).click();
    await expect(dialog.getByRole("button", { name: "Sil", exact: true })).toHaveCount(0);
    await dialog.getByRole("button", { name: "Geri al" }).click();
    await expect(dialog.getByRole("button", { name: "Sil", exact: true })).toHaveCount(1);
  });
});

test.describe("when the server fails", () => {
  test.use({ allowedErrors: [/503/] });

  test("a list says so and recovers on retry", async ({ page }) => {
    let failing = true;
    await page.route("**/api/me/alerts", (route) => (failing ? route.fulfill({ status: 503, json: { detail: "Bakım" } }) : route.fallback()));
    await page.route("**/api/market/screener/universe**", (route) => (failing ? route.fulfill({ status: 503, json: { detail: "Bakım" } }) : route.fallback()));
    await page.goto("/tarama");
    const retry = page.getByRole("main").getByRole("button", { name: "Tekrar Dene" }).first();
    await expect(retry).toBeVisible({ timeout: 15_000 });
    failing = false;
    await retry.click();
    await expect(page.getByRole("table", { name: "Hisse tarama sonuçları" }).getByRole("row").nth(3)).toBeVisible();
  });
});

test.describe("offline", () => {
  test.use({ serviceWorkers: "allow", allowedErrors: [/ERR_INTERNET_DISCONNECTED|Failed to (load|fetch)/] });

  test("an unvisited page explains itself without a connection", async ({ page, context }) => {
    await page.goto("/");
    await page.evaluate(async () => {
      await navigator.serviceWorker.ready;
    });
    await page.reload();
    await context.setOffline(true);
    await page.goto("/rehber").catch(() => null);
    await expect(page.getByText(/çevrimdışı/i).first()).toBeVisible();
  });
});
