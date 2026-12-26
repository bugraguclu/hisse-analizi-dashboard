import { expect, test } from "./support/test";

test("the menu opens, closes with Escape and gives focus back", async ({ page, isMobile }) => {
  test.skip(!isMobile, "phone layout only");
  await page.goto("/");
  const trigger = page.getByRole("button", { name: "Menüyü aç" });
  await trigger.click();
  const menu = page.getByRole("dialog", { name: "Ana menü" });
  await expect(menu).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(trigger).toBeFocused();
  await trigger.click();
  await menu.getByRole("link", { name: "Hisse Tarama" }).or(menu.getByRole("link", { name: /Tarama/ })).first().click();
  await expect(page).toHaveURL(/\/tarama/);
  await expect(menu).toBeHidden();
});

test("choosing a rate on the macro page brings its chart into view", async ({ page, isMobile }) => {
  test.skip(!isMobile, "phone layout only");
  await page.goto("/makro");
  await page.getByRole("main").getByRole("button", { name: /^Gram altın/ }).click();
  await expect(page.getByRole("heading", { name: /Gram altın/ }).first()).toBeInViewport();
});
