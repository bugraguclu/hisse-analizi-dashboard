import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, PAGES, test } from "./support/test";

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const serious = violations
    .filter(({ impact }) => impact === "serious" || impact === "critical")
    .map(({ id, nodes }) => `${id}: ${nodes.slice(0, 5).map((node) => `${node.target.join(" ")} ${node.any[0]?.message ?? ""}`).join(" | ")}${nodes.length > 5 ? ` (+${nodes.length - 5})` : ""}`);
  expect(serious).toEqual([]);
}

for (const theme of ["light", "dark"]) {
  for (const { path } of PAGES) {
    test(`${path} is accessible (${theme})`, async ({ page }) => {
      await page.addInitScript((value) => window.localStorage.setItem("theme", value), theme);
      await page.goto(path);
      await expect(page.locator("main .skeleton, main [aria-busy='true']")).toHaveCount(0);
      await expectAccessible(page);
    });
  }
}
