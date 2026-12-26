import assert from "node:assert/strict";
import { describe, test } from "node:test";
import {
  aggregateBars,
  buildCandles,
  buildCandleShapes,
  buildCloseLine,
  candleAxisLabels,
  candleDateLabel,
  candleDomain,
  candleIndexAt,
  candleNotes,
  candleSpanLabel,
  describeCandles,
  detectBarUnit,
  formatCandlePrice,
  maxCandlesForWidth,
  maxVolume,
  volumeBarHeight,
} from "./candles.ts";
import type { ChartBar } from "./stockParsers.ts";

const DAY = 86_400_000;
const START = Date.parse("2026-03-02T00:00:00+03:00");

function bar(index: number, over: Partial<ChartBar> = {}): ChartBar {
  return { time: START + index * DAY, open: 10, high: 12, low: 9, close: 11, volume: 100, ...over };
}

describe("aggregateBars", () => {
  test("takes the first open, highest high, lowest low, last close and summed volume", () => {
    const candle = aggregateBars([
      bar(0, { open: 10, high: 12, low: 9, close: 11, volume: 100 }),
      bar(1, { open: 11, high: 20, low: 10, close: 15, volume: 250 }),
      bar(2, { open: 15, high: 16, low: 4, close: 8, volume: 50 }),
    ]);
    assert.deepEqual(candle, {
      startTime: START,
      endTime: START + 2 * DAY,
      barCount: 3,
      open: 10,
      high: 20,
      low: 4,
      close: 8,
      volume: 400,
    });
  });

  test("keeps a single bar as it is, and has nothing for no bars", () => {
    const candle = aggregateBars([bar(0)]);
    assert.deepEqual(candle, {
      startTime: START, endTime: START, barCount: 1, open: 10, high: 12, low: 9, close: 11, volume: 100,
    });
    assert.equal(aggregateBars([]), null);
  });

  test("a missing value makes only that figure unknown, never 0 or a partial figure", () => {
    const candle = aggregateBars([bar(0), bar(1, { high: null, volume: null }), bar(2)]);
    assert.equal(candle?.high, null);
    assert.equal(candle?.volume, null);
    assert.equal(candle?.low, 9);
    assert.equal(candle?.open, 10);
    assert.equal(candle?.close, 11);
  });

  test("a later open does not stand in for a missing first open", () => {
    assert.equal(aggregateBars([bar(0, { open: null }), bar(1, { open: 10.5 })])?.open, null);
    assert.equal(aggregateBars([bar(0), bar(1, { open: null })])?.open, 10);
  });

  test("a real zero volume stays zero", () => {
    assert.equal(aggregateBars([bar(0, { volume: 0 }), bar(1, { volume: 0 })])?.volume, 0);
  });

  test("widens the range when a feed reports a close or open outside it", () => {
    const candle = aggregateBars([bar(0, { open: 8, high: 12, low: 9, close: 13 })]);
    assert.equal(candle?.high, 13);
    assert.equal(candle?.low, 8);
  });
});

describe("buildCandles", () => {
  test("draws one candle per bar while they fit", () => {
    const { candles, barsPerCandle } = buildCandles([bar(0), bar(1), bar(2)], 3);
    assert.equal(barsPerCandle, 1);
    assert.equal(candles.length, 3);
  });

  test("covers every bar once, keeps extremes and total volume", () => {
    const bars = Array.from({ length: 251 }, (_, i) => bar(i, { volume: i }));
    bars[137] = bar(137, { high: 99, volume: 137 });
    bars[42] = bar(42, { low: 1, volume: 42 });
    const { candles, barsPerCandle } = buildCandles(bars, 64);
    assert.equal(barsPerCandle, 4);
    assert.equal(candles.length, 63);
    assert.equal(candles.reduce((sum, c) => sum + c.barCount, 0), 251);
    assert.equal(candles.reduce((sum, c) => sum + (c.volume ?? 0), 0), (250 * 251) / 2);
    assert.equal(Math.max(...candles.map((c) => c.high ?? 0)), 99);
    assert.equal(Math.min(...candles.map((c) => c.low ?? 99)), 1);
    assert.equal(candles[0].startTime, bars[0].time);
    assert.equal(candles[candles.length - 1].endTime, bars[250].time);
    for (let i = 1; i < candles.length; i += 1) assert.ok(candles[i].startTime > candles[i - 1].endTime);
  });

  test("leaves the short candle at the old end", () => {
    const { candles } = buildCandles([0, 1, 2, 3, 4].map((i) => bar(i)), 3);
    assert.deepEqual(candles.map((c) => c.barCount), [1, 2, 2]);
  });

  test("a gap in the dates adds no empty candle", () => {
    const { candles, unit } = buildCandles([bar(0), bar(1), bar(12), bar(13)], 10);
    assert.equal(candles.length, 4);
    assert.equal(unit.kind, "day");
    const grouped = buildCandles([bar(0), bar(1), bar(12), bar(13)], 2).candles;
    assert.deepEqual(grouped.map((c) => c.barCount), [2, 2]);
  });

  test("an intraday candle never spans two sessions", () => {
    const open = Date.parse("2026-03-02T10:00:00+03:00");
    const bars = [0, 1, 2].flatMap((day) =>
      Array.from({ length: 17 }, (_, i) => bar(0, { time: open + day * DAY + i * 30 * 60_000 })),
    );
    const { candles, unit, barsPerCandle } = buildCandles(bars, 20);
    assert.deepEqual(unit, { kind: "intraday", minutes: 30 });
    assert.ok(candles.length <= 20);
    assert.equal(barsPerCandle, 3);
    assert.equal(candles.reduce((sum, c) => sum + c.barCount, 0), 51);
    for (const c of candles) assert.ok(c.endTime - c.startTime < 12 * 60 * 60_000);
  });

  test("still ends when there are more sessions than candles", () => {
    const bars = Array.from({ length: 40 }, (_, i) =>
      bar(0, { time: START + Math.floor(i / 4) * DAY + (i % 4) * 60 * 60_000 }),
    );
    assert.ok(buildCandles(bars, 5).candles.length <= 5);
  });

  test("no bars give no candles", () => {
    assert.deepEqual(buildCandles([], 60).candles, []);
  });

  test("candle count follows the width within limits", () => {
    assert.equal(maxCandlesForWidth(290), 64);
    assert.equal(maxCandlesForWidth(10), 20);
    assert.equal(maxCandlesForWidth(2000), 90);
  });
});

test("bar length comes from the usual spacing, not from weekends", () => {
  assert.equal(detectBarUnit([0, 1, 4, 5, 6].map((i) => bar(i))).kind, "day");
  assert.equal(detectBarUnit([0, 7, 14, 28].map((i) => bar(i))).kind, "week");
  assert.equal(detectBarUnit([0, 30, 61, 91].map((i) => bar(i))).kind, "month");
  assert.equal(detectBarUnit([bar(0)]).kind, "day");
});

describe("geometry", () => {
  const domain = { min: 0, max: 20 };

  test("projects wick and body", () => {
    const { candles } = buildCandles([bar(0, { open: 15, high: 20, low: 0, close: 5 }), bar(1)], 5);
    const [falling, rising] = buildCandleShapes(candles, domain, 100, 200);
    assert.deepEqual(falling, {
      index: 0, centerX: 25, wickTop: 0, wickHeight: 200, bodyTop: 50, bodyHeight: 100, rising: false,
    });
    assert.equal(rising.rising, true);
    assert.equal(rising.centerX, 75);
  });

  test("an unchanged price keeps a visible body inside the plot", () => {
    const { candles } = buildCandles([bar(0, { open: 0.001, high: 0.001, low: 0.001, close: 0.001 })], 5);
    const [shape] = buildCandleShapes(candles, domain, 100, 200);
    assert.equal(shape.bodyHeight, 1);
    assert.ok(shape.bodyTop + shape.bodyHeight <= 200);
  });

  test("candles without all four prices get the close line, joined to both neighbours", () => {
    const bars = [bar(0), bar(1), bar(2, { open: null }), bar(3), bar(4)];
    const { candles } = buildCandles(bars, 10);
    assert.deepEqual(buildCandleShapes(candles, domain, 100, 200).map((s) => s.index), [0, 1, 3, 4]);
    assert.deepEqual(buildCloseLine(candles, domain, 100, 200).map((s) => s.key), ["2", "3"]);
  });

  test("closes alone give a full line and no candles", () => {
    const bars = [0, 1, 2].map((i) => bar(i, { open: null, high: null, low: null, close: 10 + i }));
    const { candles } = buildCandles(bars, 10);
    assert.equal(buildCandleShapes(candles, domain, 100, 200).length, 0);
    assert.equal(buildCloseLine(candles, domain, 100, 200).length, 2);
    const closeDomain = candleDomain(candles);
    assert.ok(closeDomain && closeDomain.min < 10 && closeDomain.min > 9 && closeDomain.max > 12);
  });

  test("complete candles need no line", () => {
    assert.deepEqual(buildCloseLine(buildCandles([bar(0), bar(1)], 5).candles, domain, 100, 200), []);
  });

  test("a touch picks the candle under the finger and stays in range", () => {
    assert.equal(candleIndexAt(0, 4, 100), 0);
    assert.equal(candleIndexAt(24.9, 4, 100), 0);
    assert.equal(candleIndexAt(25, 4, 100), 1);
    assert.equal(candleIndexAt(-20, 4, 100), 0);
    assert.equal(candleIndexAt(500, 4, 100), 3);
    assert.equal(candleIndexAt(10, 0, 100), null);
    assert.equal(candleIndexAt(10, 4, 0), null);
  });

  test("volume bars scale to the highest and tell zero from missing", () => {
    const { candles } = buildCandles([bar(0, { volume: null }), bar(1, { volume: 50 }), bar(2, { volume: 200 })], 5);
    assert.equal(maxVolume(candles), 200);
    assert.equal(volumeBarHeight(50, 200, 40), 10);
    assert.equal(volumeBarHeight(1, 1_000_000, 40), 1);
    assert.equal(volumeBarHeight(0, 200, 40), 0);
    assert.equal(volumeBarHeight(null, 200, 40), 0);
    assert.equal(volumeBarHeight(0, 0, 40), 0);
    assert.equal(maxVolume(buildCandles([bar(0, { volume: null })], 5).candles), null);
  });
});

describe("wording", () => {
  test("a candle is labelled with its date or the range it covers", () => {
    const one = buildCandles([bar(0), bar(1)], 5);
    assert.equal(candleDateLabel(one.candles[0], one.unit), "02 Mar 2026");
    const two = buildCandles([bar(0), bar(1)], 1);
    assert.equal(candleDateLabel(two.candles[0], two.unit), "02 Mar 2026 – 03 Mar 2026");
    assert.equal(candleDateLabel(one.candles[0], { kind: "week" }), "02 Mar 2026 haftası");
    assert.equal(candleDateLabel(one.candles[0], { kind: "month" }), "Mar 2026");
    const intraday = { kind: "intraday", minutes: 5 } as const;
    assert.match(candleDateLabel({ ...one.candles[0], startTime: START + 10 * 3_600_000 }, intraday), /02 Mar.*10:00/);
  });

  test("axis shows times for one session and dates for more", () => {
    const ten = START + 10 * 3_600_000;
    const session = buildCandles([0, 5, 10].map((m) => bar(0, { time: ten + m * 60_000 })), 5);
    assert.deepEqual(candleAxisLabels(session.candles, session.unit), ["10:00", "10:05", "10:10"]);
    const days = buildCandles([bar(0), bar(1), bar(2)], 5);
    assert.deepEqual(candleAxisLabels(days.candles, days.unit), ["02 Mar 2026", "03 Mar 2026", "04 Mar 2026"]);
  });

  test("names the length of a candle", () => {
    assert.equal(candleSpanLabel(4, { kind: "day" }), "4 işlem günü");
    assert.equal(candleSpanLabel(5, { kind: "week" }), "5 hafta");
    assert.equal(candleSpanLabel(4, { kind: "month" }), "4 ay");
    assert.equal(candleSpanLabel(2, { kind: "intraday", minutes: 5 }), "10 dakika");
    assert.equal(candleSpanLabel(2, { kind: "intraday", minutes: 30 }), "1 saat");
  });

  test("small prices keep their digits and missing ones show a dash", () => {
    assert.equal(formatCandlePrice(0.0123), "0,0123");
    assert.equal(formatCandlePrice(324), "324,00");
    assert.equal(formatCandlePrice(null), "—");
  });

  test("notes say what is missing", () => {
    const notes = (bars: ChartBar[]) => candleNotes(buildCandles(bars, 10).candles);
    assert.deepEqual(notes([bar(0), bar(1)]), []);
    assert.match(notes([bar(0), bar(1, { low: null })])[0], /bölümlerde yalnızca kapanış/);
    assert.match(notes([bar(0, { open: null }), bar(1, { low: null })])[0], /yalnızca kapanış çizgisi gösteriliyor/);
    assert.deepEqual(notes([bar(0, { volume: null }), bar(1, { volume: null })]), ["Hacim verisi yok."]);
    assert.deepEqual(notes([bar(0), bar(1, { volume: null })]), ["Bazı bölümlerde hacim verisi eksik."]);
  });

  test("the spoken summary covers range, prices, direction and volume", () => {
    const text = describeCandles(
      buildCandles([bar(0, { volume: 2_000_000 }), bar(1, { open: 11, close: 9.5, volume: 1_000_000 }), bar(2, { open: 11, volume: 0 })], 5),
    );
    assert.equal(
      text,
      "Mum grafiği, 02 Mar 2026 – 04 Mar 2026. Mum başına 1 işlem günü. İlk açılış 10,00 ₺, son kapanış 11,00 ₺. En yüksek 12,00 ₺, en düşük 9,00 ₺. 1 yükselen, 1 düşen, 1 değişmeyen mum. Toplam hacim 3,00 milyon lot",
    );
  });

  test("the spoken summary does not claim figures it lacks", () => {
    const text = describeCandles(
      buildCandles([bar(0, { open: null, high: null, low: null }), bar(1, { open: null, volume: null, close: 14 })], 5),
    );
    assert.match(text, /^Kapanış grafiği/);
    assert.match(text, /İlk kapanış 11,00 ₺, son kapanış 14,00 ₺/);
    assert.match(text, /En yüksek kapanış 14,00 ₺, en düşük kapanış 11,00 ₺/);
    assert.doesNotMatch(text, /hacim|açılış|yükselen/);
    assert.equal(describeCandles(buildCandles([], 5)), "Mum grafiği, veri yok");
  });
});
