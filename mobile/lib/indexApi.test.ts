import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";
import { computeGroupMetrics } from "../../dashboard/src/lib/discovery.ts";
import type { IndexHistoryOut, SnapshotOut } from "../../dashboard/src/types/index.ts";
import { MobileApiError } from "./api.ts";
import {
  DEFAULT_SECTOR_SORT,
  DEFAULT_STOCK_SORT,
  formatBreadth,
  formatSignedPoints,
  groupTiles,
  indexApi,
  indexConstituents,
  indexGroupMetrics,
  listSectors,
  listStocks,
  newerLevel,
  nextStockSort,
  parseIndexHistory,
  parseIndexLevels,
  SECTOR_SORT_LABELS,
  sectorCompanies,
  sectorHubRows,
  sessionQuoteTime,
  stockMetricText,
  stockSpokenLabel,
  summarizeIndexChart,
  visibleStockMetrics,
  withLiveLevel,
  type IndexLevel,
  type Row,
} from "./indexApi.ts";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
});

function respondWith(payload: unknown, status = 200) {
  const urls: string[] = [];
  globalThis.fetch = async (input) => {
    urls.push(String(input));
    return Response.json(payload, { status });
  };
  return urls;
}

const at = (iso: string) => Date.parse(iso);

function level(patch: Partial<IndexLevel> = {}): IndexLevel {
  return {
    last: 110,
    change: 2,
    changePct: 1.85,
    open: 108.5,
    high: 111,
    low: 107,
    prevClose: 108,
    updatedAt: at("2026-12-24T12:00:00+03:00"),
    ...patch,
  };
}

const bar = (Date: string, Open: number, High: number, Low: number, Close: number) => ({ Date, Open, High, Low, Close, Volume: 1 });

function historyOut(patch: Partial<IndexHistoryOut> = {}): IndexHistoryOut {
  return {
    symbol: "XU100",
    period: "3mo",
    interval: "1d",
    data: [
      bar("2026-12-23T00:00:00+03:00", 100, 104, 99, 103),
      bar("2026-12-24T00:00:00+03:00", 103, 109, 102, 108),
    ],
    reference_close: 96,
    ...patch,
  } as IndexHistoryOut;
}

const ROWS: Row[] = [
  { symbol: "AKBNK", name: "Akbank", close: 60, change_pct: 1.2, market_cap: 300e9, pe: 5, pb: 1, roe: 20, kap_sector: "bankalar", indices: ["XU100", "XBANK"] },
  { symbol: "GARAN", name: "Garanti BBVA", close: 120, change_pct: -0.4, market_cap: 500e9, pe: 6, pb: 1.4, roe: 30, kap_sector: "bankalar", indices: ["XU100", "XBANK"] },
  { symbol: "ISCTR", name: "İş Bankası", close: 13, change_pct: 0.5, market_cap: 320e9, pe: 9, pb: 0.8, roe: 14, kap_sector: "bankalar", indices: ["XU100", "XBANK"] },
  { symbol: "THYAO", name: "Türk Hava Yolları", close: 280, market_cap: 390e9, ev_ebitda: 4.2, loss: true, kap_sector: "ulastirma-ve-depolama", indices: ["XU100"] },
] as Row[];

describe("index levels", () => {
  it("keeps only codes with a level and never turns a gap into zero", () => {
    const levels = parseIndexLevels(
      {
        symbols: ["XU100", "XU030", "XBANK"],
        snapshot: {
          XU100: { last_price: 11234.5, change_percent: -0.8, change: null, previous_close: 11325 },
          XU030: { last_price: 0 },
        },
      } as unknown as SnapshotOut,
      ["XU100", "XU030", "XBANK"],
    );
    assert.deepEqual(Object.keys(levels), ["XU100"]);
    assert.equal(levels.XU100?.changePct, -0.8);
    assert.equal(levels.XU100?.change, null);
    assert.equal(levels.XU100?.updatedAt, null);
  });

  it("asks for every code at once and reports an answer without levels as an error", async () => {
    const urls = respondWith({ symbols: ["XU100", "XU030"], snapshot: {} });
    await assert.rejects(indexApi.levels(["XU100", "XU030"]), (error) => error instanceof MobileApiError);
    assert.match(urls[0], /\/market\/snapshot\?symbols=XU100%2CXU030$/);
  });

  it("prefers the fresher of two levels", () => {
    const old = level({ last: 1, updatedAt: 1000 });
    const fresh = level({ last: 2, updatedAt: 2000 });
    assert.equal(newerLevel(old, fresh)?.last, 2);
    assert.equal(newerLevel(fresh, old)?.last, 2);
    assert.equal(newerLevel(null, old)?.last, 1);
    assert.equal(newerLevel(undefined, undefined), null);
  });

  it("shows stamps after the session and over the weekend as the last 18:10", () => {
    assert.equal(sessionQuoteTime(at("2026-12-24T12:00:00+03:00")), at("2026-12-24T12:00:00+03:00"));
    assert.equal(sessionQuoteTime(at("2026-12-24T21:30:00+03:00")), at("2026-12-24T18:10:00+03:00"));
    // Sunday to Friday
    assert.equal(sessionQuoteTime(at("2026-12-27T10:00:00+03:00")), at("2026-12-25T18:10:00+03:00"));
    assert.equal(sessionQuoteTime(null), null);
  });
});

describe("index chart", () => {
  it("requests the period and reads the embedded quote in seconds", async () => {
    const seconds = at("2026-12-24T12:00:00+03:00") / 1000;
    const urls = respondWith(historyOut({ info: { last: 109, prev_close: 108, timestamp: seconds } }));
    const history = await indexApi.history("XU100", "3mo");
    assert.match(urls[0], /\/market\/index\/XU100\?period=3mo$/);
    assert.equal(history.interval, "daily");
    assert.equal(history.bars.length, 2);
    assert.equal(history.level?.updatedAt, seconds * 1000);
  });

  it("measures a period from the close before it", () => {
    const summary = summarizeIndexChart(parseIndexHistory(historyOut(), "3mo"), level(), "3mo");
    assert.equal(summary?.base, 96);
    assert.equal(summary?.change, 12);
    assert.equal(summary?.changePct, 12.5);
    assert.deepEqual(summary?.figures, [
      { label: "Dönem başı", value: "96,00" },
      { label: "Dönem yüksek", value: "109,00" },
      { label: "Dönem düşük", value: "99,00" },
      { label: "Dönem getirisi", value: "+%12,50" },
    ]);
  });

  it("starts from the first open when there is no earlier close", () => {
    const history = parseIndexHistory(historyOut({ reference_close: null }), "max");
    assert.equal(summarizeIndexChart(history, null, "max")?.base, 100);
  });

  it("uses the official figures for the day", () => {
    const history = parseIndexHistory(historyOut({ period: "1d", interval: "15m" }), "1d");
    const summary = summarizeIndexChart(history, level(), "1d");
    assert.deepEqual([summary?.base, summary?.change, summary?.changePct], [108, 2, 1.85]);
    assert.deepEqual(summary?.figures.map((item) => item.value), ["108,50", "111,00", "107,00", "108,00"]);
    const noQuote = summarizeIndexChart(history, null, "1d");
    assert.equal(noQuote?.figures[3].value, "—");
  });

  it("has no summary without bars", () => {
    assert.equal(summarizeIndexChart(parseIndexHistory(historyOut({ data: [] }), "3mo"), level(), "3mo"), null);
  });

  it("brings the newest bar up to a quote of the same session only", () => {
    const history = parseIndexHistory(historyOut(), "3mo");
    const live = withLiveLevel(history, level({ last: 112 }));
    assert.deepEqual([live.bars[1].close, live.bars[1].high, live.bars[1].low], [112, 112, 102]);
    assert.equal(history.bars[1].close, 108);
    assert.equal(withLiveLevel(history, level({ last: 112, updatedAt: at("2026-12-25T12:00:00+03:00") })), history);
    assert.equal(withLiveLevel(history, level({ last: 112, updatedAt: null })), history);
  });

  it("touches an intraday bar only within its slot", () => {
    const history = parseIndexHistory(
      historyOut({ interval: "15m", data: [bar("2026-12-24T12:00:00+03:00", 100, 101, 99, 100)] }),
      "1d",
    );
    assert.equal(withLiveLevel(history, level({ last: 105, updatedAt: at("2026-12-24T12:14:00+03:00") })).bars[0].close, 105);
    assert.equal(withLiveLevel(history, level({ last: 105, updatedAt: at("2026-12-24T12:15:00+03:00") })), history);
  });

  it("writes points with a sign and no currency", () => {
    assert.equal(formatSignedPoints(104.11), "+104,11");
    assert.equal(formatSignedPoints(-1204.1), "−1.204,10");
    assert.equal(formatSignedPoints(-0.001), "0,00");
    assert.equal(formatSignedPoints(null), "—");
  });
});

describe("group figures", () => {
  it("labels medians as medians and matches the website's calculation", () => {
    const metrics = computeGroupMetrics(sectorCompanies(ROWS, "bankalar"));
    assert.deepEqual(groupTiles(metrics, { countLabel: "Şirket sayısı", second: "pb" }), [
      { label: "Şirket sayısı", value: "3" },
      { label: "Toplam piyasa değeri", value: "1,12 Tr ₺" },
      { label: "Yükselen / düşen", value: "2 / 1" },
      { label: "Medyan F/K", value: "6,00" },
      { label: "Medyan PD/DD", value: "1,00" },
      { label: "Medyan ROE", value: "%20,0" },
    ]);
  });

  it("shows missing figures as missing", () => {
    const metrics = computeGroupMetrics(sectorCompanies(ROWS, "ulastirma-ve-depolama"));
    const values = groupTiles(metrics, { countLabel: "Şirket sayısı", second: "ev_ebitda" }).map((tile) => tile.value);
    assert.deepEqual(values, ["1", "390,0 Mr ₺", "—", "—", "—", "—"]);
    assert.equal(formatBreadth({ up: 0, down: 0, flat: 2 }), "0 / 0");
  });

  it("groups by index and leaves out an index without a member list", () => {
    assert.deepEqual(indexConstituents(ROWS, "XBANK").map((row) => row.symbol), ["AKBNK", "GARAN", "ISCTR"]);
    const metrics = indexGroupMetrics(ROWS);
    assert.equal(metrics.get("XU100")?.count, 4);
    assert.equal(metrics.has("XGMYO"), false);
  });
});

describe("company list", () => {
  const symbols = (rows: readonly Row[]) => rows.map((row) => row.symbol);

  it("starts with the largest company", () => {
    assert.deepEqual(symbols(listStocks(ROWS, "", DEFAULT_STOCK_SORT)), ["GARAN", "THYAO", "ISCTR", "AKBNK"]);
  });

  it("keeps companies without the value last in both directions", () => {
    assert.equal(symbols(listStocks(ROWS, "", { key: "change_pct", dir: "desc" })).at(-1), "THYAO");
    assert.equal(symbols(listStocks(ROWS, "", { key: "change_pct", dir: "asc" })).at(-1), "THYAO");
  });

  it("reverses on a second pick", () => {
    const first = nextStockSort(DEFAULT_STOCK_SORT, "pe");
    assert.equal(first.key, "pe");
    assert.notEqual(nextStockSort(first, "pe").dir, first.dir);
  });

  it("searches code and name without Turkish letters", () => {
    assert.deepEqual(symbols(listStocks(ROWS, " is bank ", DEFAULT_STOCK_SORT)), ["ISCTR"]);
    assert.deepEqual(symbols(listStocks(ROWS, "TÜRK", DEFAULT_STOCK_SORT)), ["THYAO"]);
    assert.deepEqual(listStocks(ROWS, "yok", DEFAULT_STOCK_SORT), []);
  });

  it("hides FD/FAVÖK for financials and when nobody has it", () => {
    assert.equal(visibleStockMetrics(ROWS, false).includes("ev_ebitda"), true);
    assert.equal(visibleStockMetrics(ROWS, true).includes("ev_ebitda"), false);
    assert.equal(visibleStockMetrics(sectorCompanies(ROWS, "bankalar"), false).includes("ev_ebitda"), false);
  });

  it("says a loss maker has no F/K and reads gaps out as missing", () => {
    assert.equal(stockMetricText(ROWS[3], "pe"), "Zararda");
    assert.equal(stockMetricText(ROWS[3], "pb"), "—");
    const text = stockSpokenLabel(ROWS[3], ["pe", "pb"]);
    assert.equal(text, "THYAO, Türk Hava Yolları, fiyat 280,00 ₺, günlük veri yok, F/K Zararda, PD/DD veri yok");
  });
});

describe("sector list", () => {
  it("lists every KAP sector and keeps figures unknown until the data is there", () => {
    const rows = sectorHubRows(null);
    assert.equal(rows.length, 48);
    assert.ok(rows.every((row) => row.size === null && row.cap === null && row.pe === null));
  });

  it("sums market value and takes medians from three companies up", () => {
    const rows = sectorHubRows(ROWS);
    const banks = rows.find((row) => row.key === "bankalar");
    assert.deepEqual([banks?.size, banks?.cap, banks?.pe, banks?.roe], [3, 1120e9, 6, 20]);
    const transport = rows.find((row) => row.key === "ulastirma-ve-depolama");
    assert.deepEqual([transport?.size, transport?.pe], [1, null]);
    assert.deepEqual(listSectors(rows, "", DEFAULT_SECTOR_SORT).slice(0, 2).map((row) => row.key), [
      "bankalar",
      "ulastirma-ve-depolama",
    ]);
  });

  it("finds a sector by its folded name and names medians as such", () => {
    assert.deepEqual(listSectors(sectorHubRows(ROWS), "BANKALAR", DEFAULT_SECTOR_SORT).map((row) => row.key), ["bankalar"]);
    assert.equal(SECTOR_SORT_LABELS.pe, "Medyan F/K");
  });
});
