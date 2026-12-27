import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { createSnapshotCache, type KeyValueStore } from "./cache.ts";
import { formatCompactCount, formatCompactMoney, formatCompactTry, formatPercent, formatSignedPercent } from "./format.ts";
import { computeWindowIndicators, latestFinite, latestRsi14 } from "./indicators.ts";
import {
  analystUpside,
  computeTrailingDividendYield,
  extractMovingAverageRows,
  parseAnalystSummary,
  parseChartHistory,
  parseDividends,
  parseFastInfo,
  parsePivots,
  parseStatement,
  parseTechnicalSignals,
  positiveMultiple,
} from "./stockParsers.ts";

// Shapes trimmed from the live API (THYAO, 2026-11-23).
describe("stock parsers against live response shapes", () => {
  test("chart history keeps window and warmup bars apart", () => {
    const parsed = parseChartHistory({
      ticker: "THYAO",
      period: "3mo",
      interval: "1d",
      data: [
        { Date: "2026-08-24T00:00:00+03:00", Open: 304.25, High: 307.5, Low: 300, Close: 300.5, Volume: 57788778 },
        { Date: "2026-11-21T00:00:00+03:00", Open: 330.5, High: 333.5, Low: 320.5, Close: 324, Volume: 31097200 },
      ],
      warmup: [{ Date: "2026-08-21T00:00:00+03:00", Open: 302, High: 304.75, Low: 300.25, Close: 301, Volume: 41126204 }],
      reference_close: 301,
      reference_date: "2026-08-21",
    });
    assert.equal(parsed.bars.length, 2);
    assert.equal(parsed.bars[1].close, 324);
    assert.equal(parsed.warmup.length, 1);
    assert.equal(parsed.referenceClose, 301);
  });

  test("pivots and moving averages", () => {
    assert.deepEqual(
      parsePivots({
        ticker: "THYAO",
        method: "classic",
        session_date: "2026-11-20",
        pivots: { pivot: 327, r1: 331.25, r2: 333.5, r3: 337.75, s1: 324.75, s2: 320.5, s3: 318.25 },
      })?.pivot,
      327,
    );
    const signals = parseTechnicalSignals({
      ticker: "THYAO",
      signals: {
        summary: { recommendation: "BUY", buy: 14, sell: 4, neutral: 8, score: 0.3545 },
        moving_averages: {
          recommendation: "STRONG_BUY",
          buy: 13,
          sell: 1,
          neutral: 1,
          compute: { SMA20: "BUY", EMA20: "BUY" },
          values: { close: 324, SMA20: 297.3975, EMA20: 306.5904 },
        },
      },
    });
    assert.equal(signals?.summary?.level, "buy");
    const rows = extractMovingAverageRows(signals?.movingAverages ?? null, null);
    const sma20 = rows.find((r) => r.period === 20);
    assert.equal(sma20?.sma, 297.3975);
  });

  test("quarterly statements expose single-quarter figures from `discrete`", () => {
    const table = parseStatement({
      data: [{ Item: "Hasılat", "2026/09": 981030000000, "2026/06": 585069000000 }],
      discrete: [{ Item: "Hasılat", "2026/09": 395961000000, "2026/06": 327108000000 }],
      period_info: [{ period: "2026/09", months: 9, period_type: "interim" }],
      value_basis: "cumulative_ytd",
      available: true,
    });
    assert.equal(table?.cumulative, true);
    assert.deepEqual(table?.periods.map((p) => p.key), ["2026/09", "2026/06"]);
    assert.equal(table?.rows[0].values[0], 981030000000);
    assert.equal(table?.discreteRows?.[0].values[0], 395961000000);
  });
});

describe("figures on the stock page", () => {
  test("each analyst target gets its own upside at the latest price", () => {
    const analyst = parseAnalystSummary(
      { recommendations: { recommendation: "AL", target_price: 450, upside_potential: 40.63 } },
      { targets: { mean: 400, low: 300, high: 500 } },
    );
    assert.ok(analyst);
    const at = (target: number | null, price: number | null) => analystUpside(analyst, target, price)?.toFixed(1);
    assert.equal(at(analyst.mean, 350), "14.3");
    assert.equal(at(analyst.target, 350), "28.6");
    // Without a price the upstream figure stands in, but only for the target it belongs to.
    assert.equal(at(analyst.target, null), "40.6");
    assert.equal(at(analyst.mean, null), undefined);
  });

  test("dividends paid before a bonus issue are spread over today's shares", () => {
    // BIMAS: 13 TL on 600 mn shares, then a 2:1 bonus and no dividend since.
    const dividends = parseDividends({ dividends: [{ Date: "2025-12-17", Amount: 13, TotalDividend: 7_800_000_000 }] });
    const now = Date.parse("2026-06-16T00:00:00Z");
    const shares = parseFastInfo({ fast_info: { last_price: 386, shares: 1_200_000_000 } })?.shares ?? null;
    assert.equal(computeTrailingDividendYield(dividends, 386, shares, now).perShare, 6.5);
    assert.equal(computeTrailingDividendYield(dividends, 386, shares, now).yieldPct?.toFixed(2), "1.68");
    // Unknown share count: the newest dividend row is all there is to go by.
    assert.equal(computeTrailingDividendYield(dividends, 386, null, now).perShare, 13);
  });

  test("a multiple at or below zero is not shown, while the parsed value keeps its sign", () => {
    assert.equal(parseFastInfo({ fast_info: { pb_ratio: -3.2 } })?.pb, -3.2);
    for (const value of [-3.2, 0, null, undefined]) assert.equal(positiveMultiple(value), null);
    assert.equal(positiveMultiple(0.8), 0.8);
  });

  test("the RSI figure is there without the RSI chart and equals its last point", () => {
    const closes = Array.from({ length: 40 }, (_, i) => 100 + Math.sin(i) * 5);
    const [warmup, window] = [closes.slice(0, 30), closes.slice(30)];
    const latest = latestRsi14(warmup, window);
    assert.notEqual(latest, null);
    assert.equal(latest, latestFinite(computeWindowIndicators(warmup, window, ["RSI 14"]).rsi14));
    assert.equal(latestRsi14([], [1, 2]), null);
  });
});

describe("formatting", () => {
  test("missing values are a dash, never zero", () => {
    for (const value of [null, undefined, Number.NaN, Number.POSITIVE_INFINITY]) {
      assert.equal(formatPercent(value), "—");
      assert.equal(formatSignedPercent(value), "—");
      assert.equal(formatCompactMoney(value, "USD"), "—");
    }
    assert.equal(formatSignedPercent(-1.52), "−%1,52");
    // Turkish puts the sign before "%"; a value that rounds to zero carries no sign.
    assert.equal(formatPercent(-1.88, 1), "−%1,9");
    assert.equal(formatPercent(-0.001, 2), "%0,00");
  });

  test("thousands are written out, so they are not read as billions", () => {
    assert.equal(formatCompactCount(850_000), "850,0 bin");
    assert.equal(formatCompactTry(-850_000), "−850,0 bin ₺");
    assert.equal(formatCompactMoney(850_000, "USD"), "$850,0 bin");
    assert.equal(formatCompactCount(8_500_000), "8,50 Mn");
  });
});

describe("snapshot cache", () => {
  const memoryStore = (): KeyValueStore & { keys: () => string[] } => {
    const map = new Map<string, string>();
    return {
      async getItem(key) {
        return map.get(key) ?? null;
      },
      async setItem(key, value) {
        map.set(key, value);
      },
      async removeItem(key) {
        map.delete(key);
      },
      keys: () => [...map.keys()],
    };
  };

  test("round-trips entries with their save time", async () => {
    const cache = createSnapshotCache(memoryStore());
    await cache.write("a", { x: 1 }, "2026-11-23T10:00:00.000Z");
    assert.deepEqual(await cache.read("a"), { savedAt: "2026-11-23T10:00:00.000Z", data: { x: 1 } });
    assert.equal(await cache.read("missing"), null);
  });

  test("an answer with failed parts does not replace a complete saved copy", async () => {
    const cache = createSnapshotCache(memoryStore());
    const partial = { ratios: null, failed: ["ratios"] };
    await cache.save("a", partial);
    assert.deepEqual((await cache.read("a"))?.data, partial, "kept while there is nothing better");
    await cache.save("a", { ratios: 1, failed: [] });
    await cache.save("a", partial);
    assert.deepEqual((await cache.read("a"))?.data, { ratios: 1, failed: [] });
    await cache.save("a", { ratios: 2, failed: [] });
    assert.deepEqual((await cache.read("a"))?.data, { ratios: 2, failed: [] });
  });

  test("keeps every snapshot (no entry cap) and drops the legacy index", async () => {
    const store = memoryStore();
    await store.setItem("hisse_analizi_cache_v1:__index", "{}");
    const cache = createSnapshotCache(store);
    const keys = Array.from({ length: 120 }, (_, i) => `k${i}`);
    for (const key of keys) await cache.write(key, key);
    for (const key of keys) assert.equal((await cache.read<string>(key))?.data, key);
    assert.equal(store.keys().length, 120);
    assert.ok(!store.keys().some((k) => k.endsWith("__index")));
  });

  test("a newer write to the same key replaces the older one", async () => {
    const store = memoryStore();
    const cache = createSnapshotCache(store);
    await cache.write("THYAO:1y", 1, "2026-11-24T10:00:00.000Z");
    await cache.write("THYAO:1y", 2, "2026-11-25T10:00:00.000Z");
    assert.deepEqual(await cache.read("THYAO:1y"), { savedAt: "2026-11-25T10:00:00.000Z", data: 2 });
    assert.equal(store.keys().length, 1);
  });
});
