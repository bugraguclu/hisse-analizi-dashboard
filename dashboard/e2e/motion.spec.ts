import type { Locator } from "@playwright/test";
import { expect, settle, test } from "./support/test";

/** Popups and dialogs fade in and out on the shared tokens (lib/motion.ts), and jump under reduced motion. */

/** Runs `act` and returns every transition the element started meanwhile: "opacity 220". */
async function transitionsOf(target: Locator, act: () => Promise<unknown>): Promise<string[]> {
  const page = target.page();
  // While the page starts, next-themes turns every transition off for a moment (disableTransitionOnChange).
  await settle(page);
  await page.evaluate(() => {
    const seen: string[] = [];
    (window as unknown as { seen: string[] }).seen = seen;
    document.addEventListener(
      "transitionrun",
      (event) => {
        const element = event.target as HTMLElement;
        // From the style, not getAnimations(): on a slow computer the transition may already be over here.
        const style = getComputedStyle(element);
        const durations = style.transitionDuration.split(", ");
        const index = style.transitionProperty.split(", ").indexOf(event.propertyName);
        seen.push(`${element.className}|${event.propertyName} ${Math.round(parseFloat(durations[index % durations.length]) * 1000)}`);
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
    const popup = page.locator(".popover-surface.motion-popover");
    const opened = await transitionsOf(popup, () => info.click());
    await expect(popup).toBeVisible();
    expect(opened).toEqual(expect.arrayContaining(["scale 200", "opacity 200"]));
  });
});

test("under reduced motion nothing moves", async ({ page }) => {
  await page.goto("/makro");
  const info = page.locator("main button:has(svg.lucide-info)").first();
  const popup = page.locator(".popover-surface.motion-popover");
  const opened = await transitionsOf(popup, () => info.click());
  await expect(popup).toBeVisible();
  expect(opened.filter((entry) => !entry.startsWith("opacity"))).toEqual([]);
});
