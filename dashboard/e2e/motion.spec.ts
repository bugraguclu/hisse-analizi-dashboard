import type { Locator } from "@playwright/test";
import { expect, test } from "./support/test";

/** Popups and dialogs fade in and out on the shared tokens (lib/motion.ts), and jump under reduced motion. */

/** Runs `act` and returns every transition the element started meanwhile: "opacity 220". */
async function transitionsOf(target: Locator, act: () => Promise<unknown>): Promise<string[]> {
  const page = target.page();
  await page.evaluate(() => {
    const seen: string[] = [];
    (window as unknown as { seen: string[] }).seen = seen;
    document.addEventListener(
      "transitionrun",
      (event) => {
        const element = event.target as HTMLElement;
        const animation = element
          .getAnimations()
          .find((item) => (item as CSSTransition).transitionProperty === event.propertyName);
        seen.push(`${element.className}|${event.propertyName} ${animation?.effect?.getTiming().duration}`);
      },
      true,
    );
  });
  await act();
  await page.waitForTimeout(400);
  const seen = await page.evaluate(() => (window as unknown as { seen: string[] }).seen);
  const surface = seen.filter((entry) => /popover-surface|dialog-surface/.test(entry.split("|")[0]));
  return [...new Set(surface.map((entry) => entry.split("|").at(-1) as string))];
}

test.describe("with motion", () => {
  test.use({ contextOptions: { reducedMotion: "no-preference" } });

  test("a native dialog fades in, and out before it is gone", async ({ page }) => {
    await page.goto("/hisse/THYAO");
    const dialog = page.getByRole("dialog", { name: /THYAO/ });
    const opened = await transitionsOf(dialog, () => page.getByRole("button", { name: /Alarm/ }).first().click());
    await expect(dialog).toBeVisible();
    expect(opened).toContain("opacity 220");
    const closed = await transitionsOf(dialog, () => page.keyboard.press("Escape"));
    expect(closed).toContain("opacity 176");
    await expect(dialog).toBeHidden();
  });

  test("the macro page's explanations open like every other popover", async ({ page }) => {
    await page.goto("/makro");
    const info = page.locator("main button:has(svg.lucide-info)").first();
    await info.scrollIntoViewIfNeeded();
    const popup = page.locator(".popover-surface.motion-popover");
    const opened = await transitionsOf(popup, () => info.click());
    await expect(popup).toBeVisible();
    expect(opened).toEqual(expect.arrayContaining(["scale 200", "opacity 200"]));
  });
});

test("under reduced motion nothing moves", async ({ page }) => {
  await page.goto("/makro");
  const info = page.locator("main button:has(svg.lucide-info)").first();
  await info.scrollIntoViewIfNeeded();
  const popup = page.locator(".popover-surface.motion-popover");
  const opened = await transitionsOf(popup, () => info.click());
  await expect(popup).toBeVisible();
  expect(opened.filter((entry) => !entry.startsWith("opacity"))).toEqual([]);
});
