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
