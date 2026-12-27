import assert from "node:assert/strict";
import { describe, test } from "node:test";
import "../../lib/testing/alias-hooks.ts";
import type { ChartBar } from "./types.ts";

const { buildIndicatorView } = await import("./indicator-view.ts");
const { buildIndicatorInput } = await import("./indicator-catalog.ts");
const { formatFineChartPrice, formatChartPrice } = await import("./format.ts");

/** ATR of bars whose range is always `range`. */
function atrView(price: number, range: number, priceFormat: (value: number) => string) {
  const bars: ChartBar[] = Array.from({ length: 40 }, (_, i) => ({
    time: Date.parse("2026-10-01T09:00:00+03:00") + i * 86_400_000,
    open: price,
    high: price + range / 2,
    low: price - range / 2,
    close: price,
    volume: null,
  }));
  return buildIndicatorView(
    { id: "atr", kind: "atr", params: { length: 14 }, color: 0 } as unknown as Parameters<typeof buildIndicatorView>[0],
    { input: buildIndicatorInput(bars, "daily"), hasVolume: false, overlaysSuspended: false, priceFormat },
  );
}

describe("axis step of price-format indicators", () => {
  test("lira ATR keeps the cent", () => {
    assert.equal(atrView(300, 6, formatChartPrice).minMove, 0.01);
  });

  test("ATR in grams of gold gets a step far below its own size", () => {
    const view = atrView(0.0075, 0.0003, formatFineChartPrice);
    assert.equal(view.status, "ok");
    assert.ok(Math.abs(view.minMove - 1e-5) < 1e-12, String(view.minMove));
  });

  test("ATR of a low-priced share in dollars", () => {
    assert.ok(Math.abs(atrView(0.9, 0.03, formatFineChartPrice).minMove - 1e-3) < 1e-12);
  });

  test("a hidden indicator has no output to size the step from", () => {
    const hidden = buildIndicatorView(
      { id: "atr", kind: "atr", params: { length: 14 }, color: 0, hidden: true } as unknown as Parameters<typeof buildIndicatorView>[0],
      { input: buildIndicatorInput([], "daily"), hasVolume: false, overlaysSuspended: false, priceFormat: formatChartPrice },
    );
    assert.equal(hidden.minMove, 0.01);
  });
});
