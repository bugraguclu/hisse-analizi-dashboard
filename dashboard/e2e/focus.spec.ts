import type { Page } from "@playwright/test";
import { expect, settle, test } from "./support/test";

/**
 * The focus ring is one for the whole site (globals.css): 2px, in --ring, all four sides visible,
 * there for the keyboard only. These tests walk real pages with Tab and look at every stop.
 */

/** What is wrong with the ring of the focused element; null once Tab has left the page. */
const inspectFocus = (page: Page) =>
  page.evaluate(() => {
    const target = document.activeElement as HTMLElement | null;
    if (!target || target === document.body) return null;
    const visited = window as typeof window & { stops?: Set<Element> };
    visited.stops ??= new Set();
    const seen = visited.stops.has(target);
    visited.stops.add(target);

    const name = `${target.tagName.toLowerCase()} "${(target.getAttribute("aria-label") || target.innerText || target.id).trim().replace(/\s+/g, " ").slice(0, 50)}"`;
    const probe = document.createElement("i");
    probe.style.color = "var(--ring)";
    document.body.append(probe);
    const ringColor = getComputedStyle(probe).color;
    probe.remove();

    // The ring sits on the element, or on what stands in for it.
    const frame = target.parentElement?.closest<HTMLElement>(".focus-frame, .focus-field");
    const host = target.closest<HTMLElement>(".focus-host");
    let box: HTMLElement = target;
    let style = getComputedStyle(target);
    let reach = parseFloat(style.outlineOffset) + 2;
    let drawn = style.outlineStyle === "solid" && style.outlineWidth === "2px" && style.outlineColor === ringColor;
    if (target.matches(".focus-over") || (frame?.matches(".focus-frame") && target.parentElement === frame)) {
      box = target.matches(".focus-over") ? target : frame!;
      style = getComputedStyle(box, "::after");
      reach = 0;
      drawn = style.borderTopWidth === "2px" && style.borderTopColor === ringColor;
    } else if (target.matches(".focus-stretched")) {
      style = getComputedStyle(target, "::after");
      reach = 0;
      drawn = style.outlineStyle === "solid" && style.outlineWidth === "2px" && style.outlineColor === ringColor;
      box = (target.offsetParent as HTMLElement | null) ?? target;
      if (getComputedStyle(target).position === "relative") box = target;
    } else if (host || (frame?.matches(".focus-field") && target.parentElement === frame)) {
      box = host ?? frame!;
      style = getComputedStyle(box);
      reach = parseFloat(style.outlineOffset) + 2;
      drawn = style.outlineStyle === "solid" && style.outlineWidth === "2px" && style.outlineColor === ringColor;
    }

    const rect = box.getBoundingClientRect();
    const ring = { left: rect.left - reach, top: rect.top - reach, right: rect.right + reach, bottom: rect.bottom + reach };
    const problems: string[] = [];
    if (!drawn) problems.push(`no standard ring (${style.outlineStyle} ${style.outlineWidth} ${style.outlineColor})`);

    if (parseFloat(style.borderTopLeftRadius) === 0) problems.push("sharp corners");

    // A table longer than the window cannot show all of its frame.
    if (rect.height < innerHeight / 2 && rect.width <= innerWidth) {
      if (ring.left < -0.5 || ring.top < -0.5 || ring.right > innerWidth + 0.5 || ring.bottom > innerHeight + 0.5) problems.push("outside the window");
      for (let parent = box.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
        const { overflowX, overflowY, position } = getComputedStyle(parent);
        const clip = parent.getBoundingClientRect();
        if (overflowX !== "visible" && (ring.left < clip.left - 0.5 || ring.right > clip.right + 0.5)) problems.push(`cut sideways by <${parent.tagName.toLowerCase()} class="${parent.className}">`);
        if (overflowY !== "visible" && (ring.top < clip.top - 0.5 || ring.bottom > clip.bottom + 0.5)) problems.push(`cut above or below by <${parent.tagName.toLowerCase()} class="${parent.className}">`);
        if (position === "fixed") break;
      }
      const header = document.querySelector("header.motion-header");
      const cover = header?.getBoundingClientRect();
      if (header && cover && !header.contains(target) && !target.closest('[role="dialog"], dialog') && style.position !== "fixed" && ring.top < cover.bottom - 0.5 && cover.bottom > 0) problems.push("under the site header");
      const lead = target.closest("th, td")?.parentElement?.firstElementChild;
      if (lead && !lead.contains(target) && getComputedStyle(lead).position === "sticky" && ring.left < lead.getBoundingClientRect().right - 0.5) problems.push("under the sticky column");
    }
    return { seen, problem: problems.length ? `${name}: ${problems.join(", ")}` : "" };
  });

async function walk(page: Page, key: "Tab" | "Shift+Tab", limit = 400) {
  const problems: string[] = [];
  let stops = 0;
  for (let step = 0; step < limit; step += 1) {
    await page.keyboard.press(key);
    // The scroll that brings the whole ring into view follows in the next frame.
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const found = await inspectFocus(page);
    if (!found || found.seen) {
      if (stops > 3) break;
      continue;
    }
    stops += 1;
    if (found.problem) problems.push(found.problem);
  }
  expect(stops, "Tab reaches the page").toBeGreaterThan(10);
  expect(problems).toEqual([]);
}

for (const path of ["/", "/hisse/THYAO", "/tarama", "/makro", "/events", "/endeks/bist-100", "/alarmlar"]) {
  test(`every Tab stop of ${path} has a whole ring`, async ({ page }) => {
    test.slow();
    await page.goto(path);
    await settle(page);
    await walk(page, "Tab");
  });
}

for (const path of ["/tarama", "/analiz/BIMAS"]) {
  test(`the site header never covers the focus on the way back up ${path}`, async ({ page }) => {
    test.slow();
    await page.goto(path);
    await settle(page);
    await page.locator("footer a:visible").last().focus();
    await walk(page, "Shift+Tab", 80);
  });
}

const outline = (page: Page) => page.evaluate(() => getComputedStyle(document.activeElement!).outlineStyle);

test("scrolling with the keys after a click leaves no ring on what was clicked", async ({ page }) => {
  await page.goto("/makro");
  await settle(page);
  const chart = page.locator('svg.recharts-surface[tabindex="0"]').first();
  for (const target of [page.getByRole("link", { name: "KAP Haberleri" }).first(), chart]) {
    // Stay on the page: only the focus the press leaves behind matters.
    await target.evaluate((element) => element.addEventListener("click", (event) => event.preventDefault(), { once: true }));
    await target.click();
    expect(await outline(page), "after the click").toBe("none");
    for (const key of ["ArrowDown", "PageDown", "End"]) {
      await page.keyboard.press(key);
      expect(await outline(page), `after ${key}`).toBe("none");
    }
  }
});

test("the ring appears at once, in its full colour, and goes with the next press of the mouse", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  await settle(page);
  const link = page.getByRole("link", { name: "KAP Haberleri" }).first();
  await page.keyboard.press("Tab");
  await link.focus();
  const color = () => link.evaluate((element) => getComputedStyle(element).outlineColor);
  const first = await color();
  await page.waitForTimeout(300);
  expect(first).toBe(await color());
  expect(await outline(page)).toBe("solid");
  await page.mouse.click(5, 600);
  await expect(page.locator("html")).not.toHaveAttribute("data-keyboard");
});

test("arrows that move the focus bring the ring; arrows in a field do not", async ({ page }) => {
  await page.goto("/tarama");
  await settle(page);
  const search = page.locator('main input[type="search"]').first();
  await search.click();
  await page.keyboard.type("ab");
  await page.keyboard.press("ArrowLeft");
  await expect(page.locator("html")).not.toHaveAttribute("data-keyboard");
  await page.getByRole("radiogroup").first().getByRole("radio").first().click();
  await page.keyboard.press("ArrowRight");
  await expect(page.locator("html")).toHaveAttribute("data-keyboard", "true");
});

test("Tab past an open filter panel closes it instead of hiding the focus under it", async ({ page }) => {
  await page.goto("/events");
  await settle(page);
  const menu = page.locator("[data-fb-menu]").first();
  await menu.locator("summary").first().focus();
  await page.keyboard.press("Enter");
  await expect(menu).toHaveAttribute("open", "");
  for (let step = 0; step < 12 && (await menu.evaluate((element) => element.contains(document.activeElement))); step += 1) await page.keyboard.press("Tab");
  await expect(menu).not.toHaveAttribute("open", "");
});
