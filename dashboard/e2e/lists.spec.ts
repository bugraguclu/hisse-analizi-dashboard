import { expect, test } from "./support/test";

test.describe("screener", () => {
  test("sorts by a column and turns the page", async ({ page }) => {
    await page.goto("/tarama");
    const table = page.getByRole("table", { name: "Hisse tarama sonuçları" });
    const firstTicker = () => table.getByRole("row").nth(1).innerText();
    await expect(table.getByRole("row").nth(5)).toBeVisible();
    const initial = await firstTicker();
    const header = table.getByRole("columnheader", { name: /F\/K/ });
    await header.getByRole("button").click();
    await expect(header).toHaveAttribute("aria-sort", /ascending|descending/);
    await expect.poll(firstTicker).not.toBe(initial);
    const sorted = await firstTicker();
    await page.getByRole("navigation", { name: "Sayfalama" }).getByRole("button", { name: "Sonraki sayfa" }).click();
    await expect.poll(firstTicker).not.toBe(sorted);
  });

  test("the name filter narrows the list", async ({ page }) => {
    await page.goto("/tarama");
    await page.getByPlaceholder("Hisse kodu veya şirket adı").fill("garanti");
    const table = page.getByRole("table", { name: "Hisse tarama sonuçları" });
    await expect(table.getByRole("row", { name: /GARAN/ })).toBeVisible();
    await expect(table.getByRole("row", { name: /THYAO/ })).toHaveCount(0);
  });
});

test("index, sector and atlas lists lead to their detail pages", async ({ page }) => {
  await page.goto("/endeks");
  await page.getByRole("table", { name: "BIST Endeksleri" }).getByRole("link", { name: /BIST 100/ }).first().click();
  await expect(page).toHaveURL(/\/endeks\/bist-100/);

  await page.goto("/sektor");
  await page.getByRole("searchbox", { name: "Sektör ara" }).fill("banka");
  await page.getByRole("main").getByRole("link", { name: /Banka/ }).first().click();
  await expect(page).toHaveURL(/\/sektor\/bankalar/);

  await page.goto("/atlas");
  await page.getByRole("searchbox", { name: "Kavram atlasında ara" }).fill("temettü");
  await page.getByRole("main").getByRole("link", { name: /Temettü/ }).first().click();
  await expect(page).toHaveURL(/\/atlas\/.+/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Temettü/);
});

test.describe("disclosures", () => {
  test("a search lands in the address and survives a reload", async ({ page }) => {
    await page.goto("/events");
    const search = page.getByRole("combobox", { name: "Bildirimlerde ara" });
    await search.fill("temettü");
    await search.press("Enter");
    await expect(page).toHaveURL(/temett/i);
    await page.reload();
    await expect(page).toHaveURL(/temett/i);
    await expect(page.getByRole("region", { name: "Bildirim akışı" }).getByRole("button").first()).toBeVisible();
  });

  test("details open over the list and Back closes them", async ({ page }) => {
    await page.goto("/events");
    await page.getByRole("region", { name: "Bildirim akışı" }).locator("button[aria-haspopup='dialog']").first().click();
    const drawer = page.getByRole("dialog");
    await expect(drawer).toContainText("Test bildirimi metni.");
    await page.goBack();
    await expect(drawer).toBeHidden();
    await expect(page).toHaveURL(/\/events/);
  });
});

test("the macro page switches the exchange rate period", async ({ page }) => {
  await page.goto("/makro");
  const group = page.getByRole("radiogroup", { name: "Aralık" }).first();
  await group.getByRole("radio").nth(1).click();
  await expect(group.getByRole("radio").nth(1)).toBeChecked();
});

test("the atlas search is still there after reading a concept, and says what other categories hold", async ({ page }) => {
  await page.goto("/atlas");
  const search = page.getByRole("searchbox", { name: "Kavram atlasında ara" });
  await search.fill("temettü");
  await page.getByRole("main").getByRole("link", { name: /Temettü/ }).first().click();
  await expect(page).toHaveURL(/\/atlas\/.+/);
  await page.goBack();
  await expect(search).toHaveValue("temettü");

  await page.getByRole("group", { name: "Yatırım Kavram Atlası" }).getByRole("button", { name: /Teknik/ }).click();
  await page.getByRole("button", { name: /^Diğer kategorilerdeki/ }).click();
  await expect(page.getByRole("main").getByRole("link", { name: /Temettü/ }).first()).toBeVisible();
});

test("the macro page offers the markets card back when a link needs it", async ({ page }) => {
  await page.goto("/makro");
  await page.evaluate(() => {
    const row = (type: string) => ({ id: `r-${type}`, columns: [{ id: `c-${type}`, width: 12, widgets: [{ id: `w-${type}`, type }] }] });
    localStorage.setItem("hisse.layouts.v1", JSON.stringify({ macro: { rows: [row("macro.kpis")] } }));
  });
  await page.goto("/makro?piyasa=gram_gold");
  await page.getByRole("button", { name: "Kartı ekle" }).click();
  await expect(page.getByRole("heading", { name: /Gram altın/ }).first()).toBeInViewport();
});

test("a scrolling panel draws the line under its title only once content slides under it", async ({ page }) => {
  await page.setViewportSize({ width: 1000, height: 700 });
  await page.goto("/events");
  await page.getByText(/^Filtrele$/i).first().click();
  const body = page.locator("[data-fb-body]").filter({ visible: true }).first();
  await expect(body).toBeVisible();
  const read = () =>
    body.evaluate((element) => {
      const style = getComputedStyle(element);
      return { line: style.borderTopColor, fade: style.getPropertyValue("--fb-fade") };
    });
  const top = await read();
  expect(top.fade).toBe("32px");
  await body.evaluate((element) => element.scrollTo({ top: 200, behavior: "instant" }));
  await expect.poll(async () => (await read()).line).not.toBe(top.line);
});
