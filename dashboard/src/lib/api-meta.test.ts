import assert from "node:assert/strict";
import { beforeEach, describe, test } from "node:test";
import { clearApiMeta, latestFor, matchesApiPath, parseApiPath, recordApiMeta } from "./api-meta.ts";
import { extractRawMeta, extractRawMetaFromHeaders, readDataMeta, readDataMetaFromHeaders, sourceName } from "./data-meta.ts";

beforeEach(() => {
  clearApiMeta();
});

describe("data-meta parsing (body + X-Data-Meta + X-Data-* headers)", () => {
  test("readDataMeta parses full backend DataMeta shape including delay_seconds", () => {
    const info = readDataMeta({
      meta: {
        source: "kap+isyatirim",
        source_url: "https://www.kap.org.tr",
        as_of: "2026/06",
        fetched_at: "2026-11-25T07:00:00+00:00",
        age_seconds: 42,
        served_from: "store",
        stale: false,
        delay_seconds: 900,
        notes: ["İlk açıklanan KAP verisi"],
      },
    });
    assert.ok(info);
    assert.equal(info.source, "kap+isyatirim");
    assert.equal(sourceName(info.source), "KAP + İş Yatırım");
    assert.equal(info.asOf, "2026/06");
    assert.equal(info.servedFrom, "store");
    assert.equal(info.stale, false);
    assert.equal(info.delaySeconds, 900);
    assert.deepEqual(info.notes, ["İlk açıklanan KAP verisi"]);
  });

  test("extractRawMetaFromHeaders parses X-Data-Meta JSON header", () => {
    const headers = new Headers({
      "X-Data-Meta": JSON.stringify({
        source: "tradingview",
        as_of: "2026-11-24",
        fetched_at: "2026-11-25T07:00:00Z",
        age_seconds: 120,
        served_from: "store",
        stale: false,
        delay_seconds: 900,
        notes: [],
      }),
      "X-Data-Source": "tradingview",
      "X-Data-Served-From": "store",
      "X-Data-Stale": "false",
    });
    const info = readDataMetaFromHeaders(headers);
    assert.ok(info);
    assert.equal(info.source, "tradingview");
    assert.equal(info.asOf, "2026-11-24");
    assert.equal(info.servedFrom, "store");
    assert.equal(info.stale, false);
    assert.equal(info.delaySeconds, 900);
  });

  test("falls back to individual X-Data-* headers when X-Data-Meta is absent or malformed", () => {
    const fromFields = readDataMetaFromHeaders(
      new Headers({
        "X-Data-Source": "kap+isyatirim",
        "X-Data-Served-From": "stale",
        "X-Data-Stale": "true",
        "X-Data-As-Of": "2026/06",
        "X-Data-Delay-Seconds": "900",
      }),
    );
    assert.ok(fromFields);
    assert.equal(fromFields.source, "kap+isyatirim");
    assert.equal(fromFields.servedFrom, "stale");
    assert.equal(fromFields.stale, true);
    assert.equal(fromFields.asOf, "2026/06");
    assert.equal(fromFields.delaySeconds, 900);

    const malformedJsonFallback = readDataMetaFromHeaders({
      "X-Data-Meta": "{not valid json",
      "X-Data-Source": "tcmb",
      "X-Data-Served-From": "live",
      "X-Data-Stale": "false",
    });
    assert.ok(malformedJsonFallback);
    assert.equal(malformedJsonFallback.source, "tcmb");
    assert.equal(malformedJsonFallback.servedFrom, "live");
    assert.equal(malformedJsonFallback.stale, false);

    assert.equal(extractRawMetaFromHeaders(new Headers({ "X-Total-Count": "10" })), null);

    // Null fields in X-Data-Meta JSON must not clobber populated individual X-Data-* headers.
    const mergedWithNullJson = readDataMetaFromHeaders(
      new Headers({
        "X-Data-Meta": JSON.stringify({
          source: "kap+isyatirim",
          as_of: null,
          delay_seconds: null,
          served_from: "store",
          stale: false,
        }),
        "X-Data-As-Of": "2026/06",
        "X-Data-Delay-Seconds": "900",
      }),
    );
    assert.ok(mergedWithNullJson);
    assert.equal(mergedWithNullJson.asOf, "2026/06");
    assert.equal(mergedWithNullJson.delaySeconds, 900);
  });

  test("extractRawMeta prefers body meta over headers and uses headers for array/null bodies", () => {
    const bodyMeta = { source: "tcmb", fetched_at: "2026-11-25T07:00:00Z", served_from: "live", stale: false };
    const headerBag = new Headers({
      "X-Data-Source": "isyatirim",
      "X-Data-Served-From": "stale",
      "X-Data-Stale": "true",
    });

    const preferred = extractRawMeta({ value: 1, meta: bodyMeta }, headerBag);
    assert.deepEqual(preferred, bodyMeta);

    const arrayBody = extractRawMeta([{ id: "1" }], headerBag);
    assert.equal(arrayBody?.source, "isyatirim");
    assert.equal(arrayBody?.stale, true);

    const nullBody = extractRawMeta(null, headerBag);
    assert.equal(nullBody?.source, "isyatirim");
  });
});

describe("api-meta path canonicalization and collision-free matching", () => {
  test("prevents pathname prefix collisions across similar endpoints and symbols", () => {
    recordApiMeta("/market/index/XU100?period=3mo&warmup=250", { meta: { source: "tradingview", served_from: "store", stale: false } });
    recordApiMeta("/market/screener/universe", { meta: { source: "isyatirim+tradingview", served_from: "store", stale: false } });
    recordApiMeta("/technical/THYAO/signals/all-timeframes", { meta: { source: "tradingview", served_from: "live", stale: false } });
    recordApiMeta("/fundamentals/ASELS/live-ratios", { meta: { source: "kap+isyatirim", served_from: "store", stale: false } });

    // Similar prefixes must NEVER collide with longer pathnames or child routes.
    assert.equal(latestFor("/market/index/XU10"), null);
    assert.equal(latestFor("/market/screener"), null);
    assert.equal(latestFor("/technical/THYAO/signals"), null);
    assert.equal(latestFor("/fundamentals/A"), null);

    // Exact pathnames still match regardless of recorded query params.
    assert.equal((latestFor("/market/index/XU100")?.meta as { source: string })?.source, "tradingview");
    assert.equal((latestFor("/market/index/XU100/")?.meta as { source: string })?.source, "tradingview");
    assert.equal((latestFor("/market/screener/universe")?.meta as { source: string })?.source, "isyatirim+tradingview");
  });

  test("query-aware keys distinguish query parameter values and prevent query-prefix collisions", () => {
    recordApiMeta("/market/snapshot?symbols=THYAO", { meta: { source: "tradingview", as_of: "single", served_from: "live", stale: false } });
    recordApiMeta("/market/snapshot?symbols=THYAO,GARAN", { meta: { source: "tradingview", as_of: "multi", served_from: "stale", stale: true } });

    assert.equal(latestFor("/market/snapshot?symbols=THY"), null);
    assert.equal((latestFor("/market/snapshot?symbols=THYAO")?.meta as { as_of: string })?.as_of, "single");
    assert.equal((latestFor("/market/snapshot?symbols=THYAO,GARAN")?.meta as { as_of: string })?.as_of, "multi");

    // Distinct query params on the same endpoint stay isolated.
    recordApiMeta("/fundamentals/THYAO/balance-sheet?quarterly=false", {
      meta: { source: "kap", as_of: "2025/12", served_from: "store", stale: false },
    });
    recordApiMeta("/fundamentals/THYAO/balance-sheet?quarterly=true", {
      meta: { source: "kap+isyatirim", as_of: "2026/06", served_from: "stale", stale: true },
    });

    assert.equal((latestFor("/fundamentals/THYAO/balance-sheet?quarterly=false")?.meta as { as_of: string })?.as_of, "2025/12");
    assert.equal((latestFor("/fundamentals/THYAO/balance-sheet?quarterly=true")?.meta as { as_of: string })?.as_of, "2026/06");
    // Pathname-only lookup returns newest recorded response for that endpoint.
    assert.equal((latestFor("/fundamentals/THYAO/balance-sheet")?.meta as { as_of: string })?.as_of, "2026/06");

    // Exact canonical key lookup wins over subset matches with extra query params (e.g. TRY vs USD chart).
    recordApiMeta("/market/ticker/THYAO/history?period=3mo&warmup=250", {
      meta: { source: "tradingview", as_of: "TRY-chart", served_from: "store", stale: false },
    });
    recordApiMeta("/market/ticker/THYAO/history?period=3mo&warmup=250&currency=USD", {
      meta: { source: "tradingview+tcmb", as_of: "USD-chart", served_from: "stale", stale: true },
    });
    assert.equal(
      (latestFor("/market/ticker/THYAO/history?period=3mo&warmup=250")?.meta as { as_of: string })?.as_of,
      "TRY-chart",
    );
    assert.equal(
      (latestFor("/market/ticker/THYAO/history?period=3mo&warmup=250&currency=USD")?.meta as { as_of: string })?.as_of,
      "USD-chart",
    );
  });

  test("query targets never borrow meta from entries carrying extra params (TRY chart vs USD response)", () => {
    // Only the USD chart has answered so far: the default TRY target must stay empty, not show USD meta.
    recordApiMeta("/market/ticker/GARAN/history?period=3mo&warmup=250&currency=USD", {
      meta: { source: "tradingview+tcmb", as_of: "USD-chart", served_from: "live", stale: false },
    });
    assert.equal(latestFor("/market/ticker/GARAN/history?period=3mo&warmup=250"), null);
    assert.equal(latestFor("/market/ticker/GARAN/history?period=3mo"), null);
    // A query-less target still resolves to the newest response on that exact pathname.
    assert.equal((latestFor("/market/ticker/GARAN/history")?.meta as { as_of: string })?.as_of, "USD-chart");
    assert.equal(
      matchesApiPath(
        parseApiPath("/market/ticker/GARAN/history?period=3mo&warmup=250&currency=USD"),
        parseApiPath("/market/ticker/GARAN/history?warmup=250&period=3mo"),
      ),
      false,
    );
  });

  test("query-order invariance and strict query matching work cleanly", () => {
    recordApiMeta(
      "/financials?statement_type=income_stmt&ticker=THYAO",
      [{ id: "1" }],
      new Headers({
        "X-Data-Meta": JSON.stringify({ source: "kap+isyatirim", as_of: "2026/06", served_from: "store", stale: false }),
      }),
    );

    const sameReversed = latestFor("/financials?ticker=THYAO&statement_type=income_stmt");
    assert.equal((sameReversed?.meta as { as_of: string })?.as_of, "2026/06");

    // A narrower query target does not match an entry with extra params; only the bare pathname does.
    assert.equal(latestFor("/financials?ticker=THYAO"), null);
    assert.equal((latestFor("/financials")?.meta as { as_of: string })?.as_of, "2026/06");

    assert.equal(latestFor("/financials?ticker=GARAN"), null);
    assert.equal(latestFor("/financials?ticker=THYAO&statement_type=balance_sheet"), null);

    // Deleting a single canonical key does not erase other query keys on the same pathname.
    recordApiMeta("/financials?ticker=THYAO&statement_type=balance_sheet", [{ id: "2" }], new Headers({ "X-Data-Source": "kap" }));
    recordApiMeta("/financials?ticker=THYAO&statement_type=income_stmt", [{ id: "1" }]); // no meta -> removes income_stmt only
    assert.equal(latestFor("/financials?ticker=THYAO&statement_type=income_stmt"), null);
    assert.equal((latestFor("/financials?ticker=THYAO&statement_type=balance_sheet")?.meta as { source: string })?.source, "kap");
  });

  test("matchesApiPath handles duplicate query keys and parseApiPath normalizes paths", () => {
    const a = parseApiPath("/events?tag=b&tag=a");
    const b = parseApiPath("events/?tag=a&tag=b");
    assert.equal(a.key, b.key);
    assert.equal(matchesApiPath(a, b), true);
    assert.equal(matchesApiPath(a, parseApiPath("/events?tag=a")), false);
    assert.equal(parseApiPath("//macro/inflation/").pathname, "/macro/inflation");
  });

  test("bounds stored entries without throwing when exceeding cache limit", () => {
    for (let i = 0; i < 550; i += 1) {
      recordApiMeta(`/fundamentals/SYM${i}/live-ratios`, { meta: { source: "kap", served_from: "store", stale: false } });
    }
    assert.equal(latestFor("/fundamentals/SYM0/live-ratios"), null);
    assert.ok(latestFor("/fundamentals/SYM549/live-ratios"));
  });
});
