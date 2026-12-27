import { expect, type Locator, type Page } from "@playwright/test";

/** The interactive plot (canvas, keyboard and pointer target) of a page's price chart. */
export const plotOf = (page: Page): Locator => page.locator("[role=group][aria-roledescription='etkileşimli grafik']").first();
export const summaryOf = (page: Page): Locator => page.locator("[data-chart-summary]").first();

export async function openChart(page: Page, path: string): Promise<Locator> {
  await page.goto(path);
  const plot = plotOf(page);
  await expect(plot).toBeVisible();
  await expect(plot).not.toHaveAttribute("aria-busy", "true", { timeout: 20_000 });
  await expect(plot.locator("canvas").first()).toBeVisible();
  // Cards above still load: the plot counts as settled once it has stayed put for a moment.
  let last = "";
  await expect(async () => {
    await plot.evaluate((element) => element.scrollIntoView({ block: "center" }));
    const now = JSON.stringify(await plot.boundingBox());
    const settled = now === last;
    last = now;
    expect(settled).toBe(true);
  }).toPass({ intervals: [250], timeout: 15_000 });
  return plot;
}

export async function choosePeriod(page: Page, label: string): Promise<void> {
  const radio = page.getByRole("radiogroup", { name: "Grafik dönemi" }).first().getByRole("radio", { name: label, exact: true });
  await radio.click();
  await expect(radio).toBeChecked();
  await expect(page.getByText("Güncelleniyor")).toHaveCount(0);
}

export async function box(plot: Locator) {
  const rect = await plot.boundingBox();
  if (!rect) throw new Error("the plot is not on screen");
  return rect;
}

/** Share of the plot's canvas pixels that are painted (0 = an empty chart). */
export function inkOf(plot: Locator): Promise<number> {
  return plot.evaluate((element) => {
    let painted = 0;
    let total = 0;
    for (const canvas of element.querySelectorAll("canvas")) {
      if (canvas.width < 200 || canvas.height < 80) continue;
      const data = canvas.getContext("2d")?.getImageData(0, 0, canvas.width, canvas.height).data ?? new Uint8ClampedArray();
      for (let i = 3; i < data.length; i += 16) {
        total += 1;
        if (data[i] > 40) painted += 1;
      }
    }
    return total === 0 ? 0 : painted / total;
  });
}

/** How many pixels differ visibly between two screenshots of the same size. */
export function changedPixels(page: Page, a: Buffer, b: Buffer): Promise<number> {
  return page.evaluate(
    async (images) => {
      const [first, second] = await Promise.all(
        images.map(async (image) => {
          const bytes = Uint8Array.from(atob(image), (char) => char.charCodeAt(0));
          const bitmap = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
          const context = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d");
          context?.drawImage(bitmap, 0, 0);
          return context?.getImageData(0, 0, bitmap.width, bitmap.height).data ?? new Uint8ClampedArray();
        }),
      );
      let changed = Math.abs(first.length - second.length);
      for (let i = 0; i < first.length; i += 4) {
        if (Math.max(Math.abs(first[i] - second[i]), Math.abs(first[i + 1] - second[i + 1]), Math.abs(first[i + 2] - second[i + 2])) > 24) changed += 1;
      }
      return changed;
    },
    [a.toString("base64"), b.toString("base64")],
  );
}
