/**
 * Every indicator against a second, deliberately naive implementation (explicit windows and
 * closed-form weights, no running sums) on recorded BIST bars: a slip in the fast version —
 * an off-by-one window, a wrong seed, drift in a running sum — shows up as a difference.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import * as ind from "./indicators.ts";

interface Row {
  Date: string;
  Open: number;
  High: number;
  Low: number;
  Close: number;
  Volume: number | null;
}

function recorded(file: string) {
  const raw = JSON.parse(readFileSync(new URL(`../../../demo/data/${file}`, import.meta.url), "utf8")) as { warmup?: Row[]; data: Row[] };
  const rows = [...(raw.warmup ?? []), ...raw.data];
  return {
    high: rows.map((row) => row.High),
    low: rows.map((row) => row.Low),
    close: rows.map((row) => row.Close),
    volume: rows.map((row) => row.Volume),
    session: rows.map((row) => row.Date.slice(0, 10)),
  };
}

const SAMPLES = {
  "THYAO daily": recorded("market_ticker_THYAO_history__period_1y_warmup_250.json"),
  "ASELS intraday": recorded("market_ticker_ASELS_history__period_1d_warmup_250.json"),
  "GARAN monthly": recorded("market_ticker_GARAN_history__period_max_warmup_250.json"),
};

type Values = ReadonlyArray<number | null>;

function same(actual: Values, expected: Values, name: string) {
  assert.equal(actual.length, expected.length, name);
  let compared = 0;
  actual.forEach((value, i) => {
    const wanted = expected[i];
    if (value === null || wanted === null) {
      assert.equal(value, wanted, `${name}[${i}]`);
      return;
    }
    compared += 1;
    assert.ok(Math.abs(value - wanted) <= 1e-7 * Math.max(1, Math.abs(wanted)), `${name}[${i}]: ${value} ≠ ${wanted}`);
  });
  assert.ok(compared > 20, `${name}: only ${compared} values compared`);
}

const sum = (values: readonly number[]) => values.reduce((total, value) => total + value, 0);
const windowOf = <T,>(values: readonly T[], i: number, n: number): T[] | null => (i >= n - 1 ? values.slice(i - n + 1, i + 1) : null);
const rolling = (values: Values, n: number, fn: (window: number[], i: number) => number): Array<number | null> =>
  values.map((_, i) => {
    const window = windowOf(values, i, n);
    return window && window.every((value) => value !== null) ? fn(window as number[], i) : null;
  });
const mean = (values: Values, n: number) => rolling(values, n, (window) => sum(window) / n);

/** Σ weight × value from the seed on, written out for each bar instead of recursively. */
function smoothed(values: Values, n: number, alpha: number): Array<number | null> {
  const first = values.findIndex((value) => value !== null);
  const list = values.slice(first) as number[];
  const seed = sum(list.slice(0, n)) / n;
  return values.map((_, i) => {
    const k = i - first;
    if (first < 0 || k < n - 1) return null;
    let total = seed * (1 - alpha) ** (k - (n - 1));
    for (let j = n; j <= k; j += 1) total += alpha * (1 - alpha) ** (k - j) * list[j];
    return total;
  });
}
const emaOf = (values: Values, n: number) => smoothed(values, n, 2 / (n + 1));
const wilder = (values: Values, n: number) => smoothed(values, n, 1 / n);
const combine = (a: Values, b: Values, fn: (x: number, y: number) => number) => a.map((x, i) => (x === null || b[i] === null ? null : fn(x, b[i] as number)));

function rsiOf(close: readonly number[], n: number) {
  const change: Values = close.map((value, i) => (i === 0 ? null : value - close[i - 1]));
  const gain = wilder(change.map((value) => (value === null ? null : Math.max(value, 0))), n);
  const loss = wilder(change.map((value) => (value === null ? null : Math.max(-value, 0))), n);
  return combine(gain, loss, (g, l) => (g + l === 0 ? 50 : (100 * g) / (g + l)));
}

const trueRangeOf = (s: (typeof SAMPLES)["THYAO daily"]) =>
  s.close.map((_, i) => (i === 0 ? s.high[0] - s.low[0] : Math.max(s.high[i], s.close[i - 1]) - Math.min(s.low[i], s.close[i - 1])));

for (const [name, s] of Object.entries(SAMPLES)) {
  describe(`indicators on ${name} (${s.close.length} bars)`, () => {
    const typical = s.close.map((close, i) => (close + s.high[i] + s.low[i]) / 3);

    test("moving averages and Bollinger bands", () => {
      same(ind.sma(s.close, 20), mean(s.close, 20), "SMA 20");
      same(ind.ema(s.close, 21), emaOf(s.close, 21), "EMA 21");
      const bands = ind.bollinger(s.close, 20, 2);
      const sigma = rolling(s.close, 20, (window) => Math.sqrt(sum(window.map((v) => v * v)) / 20 - (sum(window) / 20) ** 2));
      const middle = mean(s.close, 20);
      same(bands.middle, middle, "BB middle");
      // The textbook σ = √(E[x²] − E[x]²) loses digits to cancellation: compare to a hundredth of a kuruş.
      bands.upper.forEach((value, i) => {
        if (value === null) return assert.equal(middle[i], null);
        assert.ok(Math.abs(value - ((middle[i] as number) + 2 * (sigma[i] as number))) < 1e-4, `BB upper[${i}]`);
        assert.ok(Math.abs((bands.lower[i] as number) - ((middle[i] as number) - 2 * (sigma[i] as number))) < 1e-4, `BB lower[${i}]`);
      });
    });

    test("RSI, stochastic RSI, MACD", () => {
      const rsi = rsiOf(s.close, 14);
      same(ind.rsi(s.close, 14), rsi, "RSI 14");
      const raw = rolling(rsi, 14, (window) => {
        const low = Math.min(...window);
        const high = Math.max(...window);
        return high - low < 1e-9 ? 50 : (100 * (window[13] - low)) / (high - low);
      });
      const stoch = ind.stochRsi(s.close, 14, 14, 3, 3);
      same(stoch.k, mean(raw, 3), "StochRSI %K");
      same(stoch.d, mean(mean(raw, 3), 3), "StochRSI %D");
      const line = combine(emaOf(s.close, 12), emaOf(s.close, 26), (a, b) => a - b);
      const macd = ind.macd(s.close, 12, 26, 9);
      same(macd.macd, line, "MACD");
      same(macd.signal, emaOf(line, 9), "MACD signal");
      same(macd.histogram, combine(line, emaOf(line, 9), (a, b) => a - b), "MACD histogram");
    });

    test("stochastic, Williams %R, CCI, ROC", () => {
      const raw = s.close.map((close, i) => {
        const highs = windowOf(s.high, i, 14);
        const lows = windowOf(s.low, i, 14);
        if (!highs || !lows) return null;
        const high = Math.max(...highs);
        const low = Math.min(...lows);
        return high === low ? 50 : (100 * (close - low)) / (high - low);
      });
      const slow = ind.stochastic(s.high, s.low, s.close, 14, 3, 3);
      same(slow.k, mean(raw, 3), "Stoch %K");
      same(slow.d, mean(mean(raw, 3), 3), "Stoch %D");
      same(ind.williamsR(s.high, s.low, s.close, 14), raw.map((value) => (value === null ? null : value - 100)), "Williams %R");
      same(
        ind.cci(s.high, s.low, s.close, 20),
        rolling(typical, 20, (window) => {
          const average = sum(window) / 20;
          const deviation = sum(window.map((value) => Math.abs(value - average))) / 20;
          return deviation < 1e-9 ? 0 : (window[19] - average) / (0.015 * deviation);
        }),
        "CCI 20",
      );
      same(ind.roc(s.close, 9), s.close.map((close, i) => (i < 9 ? null : (close / s.close[i - 9] - 1) * 100)), "ROC 9");
    });

    test("ATR and the directional index", () => {
      const range = trueRangeOf(s);
      same(ind.atr(s.high, s.low, s.close, 14), wilder(range, 14), "ATR 14");
      const from = (fn: (i: number) => number): Values => s.close.map((_, i) => (i === 0 ? null : fn(i)));
      const up = from((i) => (s.high[i] - s.high[i - 1] > Math.max(s.low[i - 1] - s.low[i], 0) ? s.high[i] - s.high[i - 1] : 0));
      const down = from((i) => (s.low[i - 1] - s.low[i] > Math.max(s.high[i] - s.high[i - 1], 0) ? s.low[i - 1] - s.low[i] : 0));
      const total = wilder(from((i) => range[i]), 14);
      const plus = combine(wilder(up, 14), total, (a, b) => (100 * a) / b);
      const minus = combine(wilder(down, 14), total, (a, b) => (100 * a) / b);
      const dmi = ind.dmi(s.high, s.low, s.close, 14, 14);
      same(dmi.plus, plus, "+DI");
      same(dmi.minus, minus, "−DI");
      same(dmi.adx, wilder(combine(plus, minus, (a, b) => (100 * Math.abs(a - b)) / (a + b || 1)), 14), "ADX");
    });

    test("volume indicators", () => {
      const volume = s.volume.map((value) => value ?? 0);
      same(ind.obv(s.close, s.volume), s.close.map((_, i) => sum(s.close.slice(0, i + 1).map((close, j) => (j === 0 ? 0 : Math.sign(close - s.close[j - 1]) * volume[j])))), "OBV");
      same(
        ind.mfi(s.high, s.low, s.close, s.volume, 14),
        typical.map((_, i) => {
          if (i < 14) return null;
          const bars = Array.from({ length: 14 }, (_v, k) => i - 13 + k);
          const positive = sum(bars.filter((j) => typical[j] > typical[j - 1]).map((j) => typical[j] * volume[j]));
          const negative = sum(bars.filter((j) => typical[j] < typical[j - 1]).map((j) => typical[j] * volume[j]));
          return positive + negative === 0 ? 50 : (100 * positive) / (positive + negative);
        }),
        "MFI 14",
      );
      same(
        ind.vwap(s.high, s.low, s.close, s.volume, s.session),
        s.close.map((_, i) => {
          const bars = s.session.flatMap((session, j) => (j <= i && session === s.session[i] ? [j] : []));
          const traded = sum(bars.map((j) => volume[j]));
          return traded === 0 ? null : sum(bars.map((j) => typical[j] * volume[j])) / traded;
        }),
        "VWAP",
      );
    });

    test("trend followers stay on their side of the price and flip only when it crosses them", () => {
      const { sar, uptrend } = ind.parabolicSar(s.high, s.low, s.close);
      for (let i = 1; i < sar.length; i += 1) {
        const value = sar[i] as number;
        if (uptrend[i]) assert.ok(value <= Math.min(s.low[i - 1], s.low[i]) + 1e-9 || uptrend[i - 1] !== uptrend[i], `SAR under the lows [${i}]`);
        else assert.ok(value >= Math.max(s.high[i - 1], s.high[i]) - 1e-9 || uptrend[i - 1] !== uptrend[i], `SAR over the highs [${i}]`);
      }
      const { up, down } = ind.supertrend(s.high, s.low, s.close, 10, 3);
      let flips = 0;
      for (let i = 10; i < up.length; i += 1) {
        assert.notEqual(up[i] === null, down[i] === null, `exactly one Supertrend side [${i}]`);
        if (up[i] !== null) assert.ok(s.close[i] >= (up[i] as number) - 1e-9, `Supertrend under the close [${i}]`);
        else assert.ok(s.close[i] <= (down[i] as number) + 1e-9, `Supertrend over the close [${i}]`);
        // Within one trend the line only moves towards the price.
        if (up[i] !== null && up[i - 1] !== null) assert.ok((up[i] as number) >= (up[i - 1] as number) - 1e-9, `ratchets up [${i}]`);
        if (down[i] !== null && down[i - 1] !== null) assert.ok((down[i] as number) <= (down[i - 1] as number) + 1e-9, `ratchets down [${i}]`);
        if ((up[i] === null) !== (up[i - 1] === null)) flips += 1;
      }
      assert.ok(flips > 0, "the sample contains trend changes");
    });
  });
}

test("too little history gives nothing, not wrong numbers", () => {
  const close = [1, 2, 3];
  for (const values of [ind.sma(close, 5), ind.ema(close, 5), ind.rsi(close, 14), ind.atr(close, close, close, 14), ind.cci(close, close, close, 20), ind.roc(close, 9), ind.macd(close).signal]) {
    assert.deepEqual(values, [null, null, null]);
  }
});

test("a flat market reads neutral", () => {
  const flat = new Array<number>(60).fill(10);
  assert.equal(ind.rsi(flat, 14)[59], 50);
  assert.equal(ind.stochastic(flat, flat, flat)?.k[59], 50);
  assert.equal(ind.cci(flat, flat, flat, 20)[59], 0);
  assert.equal(ind.obv(flat, flat.map(() => 0))[59], null);
});
