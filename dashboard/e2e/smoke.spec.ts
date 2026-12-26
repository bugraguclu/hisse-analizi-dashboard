import { expect, PAGES, test } from "./support/test";

for (const { path, heading } of PAGES) {
  test(`${path} opens without errors`, async ({ page }) => {
    const response = await page.goto(path);
    expect(response?.status()).toBe(200);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(heading);
    // Loading placeholders must give way to content, and nothing may push the page sideways.
    await expect(page.locator("main .skeleton, main [aria-busy='true']")).toHaveCount(0);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, "horizontal overflow in px").toBeLessThanOrEqual(0);
  });
}
