import assert from "node:assert/strict";
import { describe, test } from "node:test";
import {
  findSearchMatch,
  fiscalPeriodLabel,
  istanbulDay,
  mergeKapItems,
  mergeRatios,
  movingAverageRows,
  normalizeSignal,
  parseCompany,
  parseCompanyProfile,
  parseDbEvents,
  parseDividends,
  parseEarnings,
  parseFastInfo,
  parseHistory,
  parseHolders,
  parseIndicators,
  parseLiveKap,
  parseMovingAverageCross,
  parseNews,
  parsePivots,
  parseRecommendation,
  parseSignals,
  parseSnapshotQuote,
  parseStatement,
  parseStatementPeriod,
  parseTargets,
  parseTimeframes,
  parseTimestamp,
  isQuoteFallbackPending,
  quoteFromFastInfo,
  rebasedDividends,
  signalTone,
  trailingDividendYield,
} from "./parsers.ts";

describe("parseTimestamp & istanbulDay", () => {
  test("parses KAP Turkish timestamps and naive ISO as Istanbul (UTC+3)", () => {
    const kap = parseTimestamp("22.09.2026 14:30:15");
    assert.equal(kap, Date.parse("2026-09-22T14:30:15+03:00"));
    assert.equal(istanbulDay(kap!), "2026-09-22");

    const kapDateOnly = parseTimestamp("05.01.2026");
    assert.equal(kapDateOnly, Date.parse("2026-01-05T00:00:00+03:00"));

    const naiveIso = parseTimestamp("2026-09-22 10:00:00");
    assert.equal(naiveIso, Date.parse("2026-09-22T10:00:00+03:00"));

    const dateOnly = parseTimestamp("2026-09-22");
    assert.equal(dateOnly, Date.parse("2026-09-22T00:00:00+03:00"));

    const utcIso = parseTimestamp("2026-09-22T22:30:00Z");
    assert.equal(utcIso, Date.parse("2026-09-22T22:30:00Z"));
    // 22:30 UTC is 01:30 next calendar day in Istanbul.
    assert.equal(istanbulDay(utcIso!), "2026-09-23");
  });

  test("handles numeric epochs and rejects invalid inputs", () => {
    assert.equal(parseTimestamp(1_700_000_000_000), 1_700_000_000_000);
    assert.equal(parseTimestamp(Number.NaN), null);
    assert.equal(parseTimestamp(Number.POSITIVE_INFINITY), null);
    assert.equal(parseTimestamp(""), null);
    assert.equal(parseTimestamp("not-a-date"), null);
    assert.equal(parseTimestamp(null), null);
  });
});

describe("signals & technical parsers", () => {
  test("normalizeSignal and signalTone map Turkish and English aliases", () => {
    assert.equal(normalizeSignal("GÜÇLÜ AL"), "strongBuy");
    assert.equal(normalizeSignal("strong-buy"), "strongBuy");
    assert.equal(normalizeSignal("OUTPERFORM"), "buy");
    assert.equal(normalizeSignal("TUT"), "neutral");
    assert.equal(normalizeSignal("NÖTR"), "neutral");
    assert.equal(normalizeSignal("SAT"), "sell");
    assert.equal(normalizeSignal("GUCLU_SAT"), "strongSell");
    assert.equal(normalizeSignal("UNKNOWN"), null);

    assert.equal(signalTone("strongBuy"), "up");
    assert.equal(signalTone("buy"), "up");
    assert.equal(signalTone("neutral"), "flat");
    assert.equal(signalTone("sell"), "down");
    assert.equal(signalTone("strongSell"), "down");
    assert.equal(signalTone(null), "flat");
  });

  test("parseSignals extracts summary, oscillators and moving averages", () => {
    const parsed = parseSignals({
      signals: {
        interval: "1d",
        summary: { recommendation: "BUY", buy: 14, neutral: 8, sell: 4 },
        oscillators: { signal: "NEUTRAL", buy_count: 2, neutral_count: 7, sell_count: 2, compute: { RSI: "NEUTRAL" }, values: { RSI: 51.2 } },
        moving_averages: {
          recommendation: "STRONG_BUY",
          buy: 12,
          neutral: 1,
          sell: 2,
          compute: { SMA20: "BUY", EMA20: "BUY", SMA50: "SELL" },
          values: { SMA20: 300.5, EMA20: 302.1, SMA50: 310.0 },
        },
      },
    });
    assert.ok(parsed);
    assert.equal(parsed.interval, "1d");
    assert.equal(parsed.summary?.level, "buy");
    assert.equal(parsed.summary?.buy, 14);
    assert.equal(parsed.oscillators?.values.RSI, 51.2);
    assert.deepEqual(movingAverageRows(parsed.movingAverages), [
      { period: 20, sma: 300.5, ema: 302.1, smaVote: "buy", emaVote: "buy" },
      { period: 50, sma: 310.0, ema: null, smaVote: "sell", emaVote: null },
    ]);
    assert.equal(parseSignals({}), null);
    assert.equal(parseSignals(null), null);
  });

  test("parseTimeframes orders canonically and keeps error slots as null summary", () => {
    const frames = parseTimeframes({
      timeframes: {
        "1M": { summary: { recommendation: "BUY", buy: 10, neutral: 2, sell: 1 } },
        "5m": { error: "no data" },
        "1d": { summary: { recommendation: "SELL", buy: 3, neutral: 5, sell: 12 } },
        custom: { summary: { recommendation: "NEUTRAL", buy: 1, neutral: 1, sell: 1 } },
      },
    });
    assert.deepEqual(
      frames.map((f) => [f.timeframe, f.summary?.level ?? null]),
      [
        ["5m", null],
        ["1d", "sell"],
        ["1M", "buy"],
        ["custom", "neutral"],
      ],
    );
  });

  test("parseMovingAverageCross, parseIndicators and parsePivots handle partial and invalid fields", () => {
    assert.deepEqual(parseMovingAverageCross({ last_cross: { type: "GOLDEN", date: "2026-09-01", bars_ago: 12 } }), {
      type: "golden",
      date: "2026-09-01",
      barsAgo: 12,
    });
    assert.equal(parseMovingAverageCross({ last_cross: { type: "sideways" } }), null);

    const ind = parseIndicators({
      rsi: { value: 61.5, period: 14 },
      macd: { data: { macd: 1.2, signal: 0.8, histogram: 0.4 }, params: { fast: 12, slow: 26, signal: 9 } },
      bollinger: { data: { upper: 320, middle: 300, lower: 0 }, period: 20, std_dev: 2 },
      stochastic: { data: { k: null, d: null } },
      supertrend: { data: { value: 295.4, direction: 1 }, params: { atr_period: 10, multiplier: 3 } },
    });
    assert.equal(ind.rsi, 61.5);
    assert.equal(ind.macdParams, "12, 26, 9");
    // Non-positive Bollinger band values become null.
    assert.equal(ind.bollinger?.lower, null);
    assert.equal(ind.stochastic, null);
    assert.equal(ind.supertrend?.value, 295.4);
    assert.equal(ind.supertrendParams, "10, 3");

    const pivots = parsePivots({
      session_date: "2026-09-22",
      pivots: { pivot: 300, r1: 310, r2: 320, r3: 330, s1: 290, s2: 280, s3: 0 },
    });
    assert.ok(pivots);
    assert.equal(pivots.pivot, 300);
    assert.equal(pivots.s3, null);
    assert.equal(parsePivots({ pivots: { pivot: 0 } }), null);
  });
});

describe("quote, fast info and history parsers", () => {
  test("parseSnapshotQuote derives previous_close and rejects errors or non-positive prices", () => {
    const quote = parseSnapshotQuote(
      {
        snapshot: {
          THYAO: {
            last_price: 330,
            change_percent: 10,
            open: 310,
            day_high: 335,
            day_low: 308,
            volume: 15_000_000,
            market_cap: 450e9,
            updated_at: "2026-09-22T15:00:00+03:00",
          },
        },
      },
      "THYAO",
    );
    assert.ok(quote);
    assert.equal(quote.last, 330);
    assert.ok(quote.prevClose !== null && Math.abs(quote.prevClose - 300) < 1e-6);
    assert.ok(quote.change !== null && Math.abs(quote.change - 30) < 1e-6);
    assert.equal(quote.changePct, 10);

    // Guard against division by zero/negative when change_percent <= -100.
    const extreme = parseSnapshotQuote({ snapshot: { X: { last_price: 10, change_percent: -100 } } }, "X");
    assert.equal(extreme?.prevClose, null);

    assert.equal(parseSnapshotQuote({ snapshot: { THYAO: { error: "missing" } } }, "THYAO"), null);
    assert.equal(parseSnapshotQuote({ snapshot: { THYAO: { last_price: 0 } } }, "THYAO"), null);
  });

  test("isQuoteFallbackPending only awaits history when fast-info has no usable price", () => {
    // Fast-info still loading: keep the skeleton.
    assert.equal(isQuoteFallbackPending({ fastPending: true, fastLast: undefined, historyPending: false }), true);
    // Fast-info answered with a price: never wait for the (slower) history request.
    assert.equal(isQuoteFallbackPending({ fastPending: false, fastLast: 312.5, historyPending: true }), false);
    // Fast-info failed / had no price: wait for history, then settle.
    assert.equal(isQuoteFallbackPending({ fastPending: false, fastLast: null, historyPending: true }), true);
    assert.equal(isQuoteFallbackPending({ fastPending: false, fastLast: undefined, historyPending: false }), false);
  });

  test("parseFastInfo and quoteFromFastInfo compute fallback quote using Istanbul session dates", () => {
    const fi = parseFastInfo({
      fast_info: {
        last_price: 315,
        open: 305,
        day_high: 318,
        day_low: 304,
        volume: 1000,
        pe_ratio: 5.4,
        currency: "TRY",
        exchange: "BIST",
      },
    });
    assert.ok(fi);
    assert.equal(fi.last, 315);
    assert.equal(parseFastInfo({ fast_info: { currency: "TRY", exchange: "BIST" } }), null);

    const history = parseHistory({
      interval: "1d",
      reference_close: 290,
      data: [
        { Date: "2026-09-22", Close: 315, Open: 305, High: 318, Low: 304, Volume: 1000 },
        { Date: "2026-09-21", Close: 300, Open: 295, High: 302, Low: 294, Volume: 900 },
        { Date: "2026-09-20", Close: 0 }, // dropped
      ],
    });
    assert.equal(history.bars.length, 2);
    assert.equal(history.bars[0].close, 300);
    assert.equal(history.bars[1].close, 315);

    const now = Date.parse("2026-09-22T15:00:00+03:00");
    const fallback = quoteFromFastInfo(fi, history.bars, now);
    assert.ok(fallback);
    assert.equal(fallback.last, 315);
    assert.equal(fallback.prevClose, 300);
    assert.equal(fallback.change, 15);
    assert.ok(fallback.changePct !== null && Math.abs(fallback.changePct - 5) < 1e-9);

    // Works from daily bars alone when fast_info is unavailable.
    const barsOnly = quoteFromFastInfo(null, history.bars, now);
    assert.equal(barsOnly?.last, 315);
    assert.equal(barsOnly?.prevClose, 300);
    assert.equal(quoteFromFastInfo(null, [], now), null);
  });
});

describe("company identity & search parsers", () => {
  test("parseCompany, parseCompanyProfile and findSearchMatch", () => {
    assert.deepEqual(parseCompany({ display_name: "THY", legal_name: "TÜRK HAVA YOLLARI A.O." }), {
      name: "THY",
      legalName: "TÜRK HAVA YOLLARI A.O.",
    });
    assert.deepEqual(
      parseCompanyProfile({ info: { longName: "THY", sector: "Ulaştırma", market: "YILDIZ PAZAR", website: "https://thy.com" } }),
      { legalName: "THY", sector: "Ulaştırma", market: "YILDIZ PAZAR", website: "https://thy.com" },
    );
    assert.equal(parseCompanyProfile({ info: {} }), null);

    const match = findSearchMatch(
      { results: [{ symbol: "THYAO2", name: "Other" }, { symbol: "thyao", name: "Türk Hava Yolları" }] },
      "THYAO",
    );
    assert.deepEqual(match, { name: "Türk Hava Yolları" });
    assert.equal(findSearchMatch({ results: [{ symbol: "THYAO2" }] }, "THYAO"), null);
  });
});

describe("mergeRatios & fiscalPeriodLabel", () => {
  test("formats fiscal period labels cleanly", () => {
    assert.equal(fiscalPeriodLabel("2025/12"), "2025");
    assert.equal(fiscalPeriodLabel("2025-12"), "2025");
    assert.equal(fiscalPeriodLabel("2025"), "2025");
    assert.equal(fiscalPeriodLabel("2026/6"), "2026/06");
    assert.equal(fiscalPeriodLabel("2026-03"), "2026/03");
    assert.equal(fiscalPeriodLabel(null), null);
  });

  test("prefers live ratios, fills gaps from DB, and preserves TTM vs annual flags", () => {
    const merged = mergeRatios(
      {
        as_of: "2026/06",
        basis: "ttm",
        ratios: { roe: 24.5, net_margin: 12.1, pe_ratio: 6.2 },
      },
      [
        { period: "2025/12", basis: "annual", roe: 19.0, net_debt_ebitda: 1.4, current_ratio: 1.8 },
        { period: "2025/9", basis: "ttm", roe: 18.0, net_debt_ebitda: 9.9 },
      ],
    );
    assert.ok(merged);
    assert.equal(merged.values.roe, 24.5);
    assert.equal(merged.values.net_debt_ebitda, 1.4);
    assert.equal(merged.values.current_ratio, 1.8);
    assert.deepEqual(merged.mainPeriod, { label: "2026/06", ttm: true });
    assert.deepEqual(merged.periods.roe, { label: "2026/06", ttm: true });
    const ownBasis = mergeRatios(
      { as_of: "2026/06", basis: "ttm", ratios: { pe_ratio: 6.2, ev_ebitda: 4.1 }, ratio_bases: { ev_ebitda: "annual:2025/12" } },
      [],
    );
    assert.deepEqual(ownBasis?.periods.ev_ebitda, { label: "2025", ttm: false });
    assert.deepEqual(ownBasis?.periods.pe_ratio, { label: "2026/06", ttm: true });
    // 2025/12 ranks above 2025/9 (numeric month order, not lexicographic "9" > "1").
    assert.deepEqual(merged.periods.net_debt_ebitda, { label: "2025", ttm: false });
  });

  test("handles DB-only fallback, ttm_quarters inference, and same-period basis tie-breaking", () => {
    const dbOnly = mergeRatios(undefined, [
      { period: "2026/06", basis: "TTM", roe: 22.0, net_debt_ebitda: 0.9 },
      { period: "2025/12", basis: "annual", roe: 18.0, net_debt_ebitda: 1.5 },
    ]);
    assert.ok(dbOnly);
    assert.equal(dbOnly.values.roe, 22.0);
    assert.deepEqual(dbOnly.mainPeriod, { label: "2026/06", ttm: true });

    // Infer TTM from ttm_quarters when basis is omitted.
    const inferredTtm = mergeRatios(null, [
      { period: "2026/03", ttm_quarters: ["2025/06", "2025/09", "2025/12", "2026/03"], roe: 20.1 },
    ]);
    assert.deepEqual(inferredTtm?.mainPeriod, { label: "2026/03", ttm: true });

    // Same period with both annual & ttm rows: matches live basis if live exists, else prefers annual for /12.
    const samePeriodAnnual = mergeRatios(null, [
      { period: "2025/12", basis: "ttm", roe: 17.5 },
      { period: "2025/12", basis: "annual", roe: 18.2 },
    ]);
    assert.equal(samePeriodAnnual?.values.roe, 18.2);
    assert.deepEqual(samePeriodAnnual?.mainPeriod, { label: "2025", ttm: false });

    const samePeriodMatchLive = mergeRatios(
      { as_of: "2025/12", basis: "ttm", ratios: { pe_ratio: 5.5 } },
      [
        { period: "2025/12", basis: "annual", net_debt_ebitda: 2.0 },
        { period: "2025/12", basis: "ttm", net_debt_ebitda: 1.7 },
      ],
    );
    assert.equal(samePeriodMatchLive?.values.net_debt_ebitda, 1.7);
    assert.deepEqual(samePeriodMatchLive?.periods.net_debt_ebitda, { label: "2025", ttm: true });

    assert.equal(mergeRatios(null, []), null);

    // Skips a newer DB row whose ratio values are all null and falls back to the next populated row.
    const skipEmptyDbRow = mergeRatios(null, [
      { period: "2026/09", basis: "ttm", roe: null, pe_ratio: null },
      { period: "2026/06", basis: "ttm", roe: 21.5, pe_ratio: 6.4 },
    ]);
    assert.ok(skipEmptyDbRow);
    assert.equal(skipEmptyDbRow.values.roe, 21.5);
    assert.deepEqual(skipEmptyDbRow.mainPeriod, { label: "2026/06", ttm: true });
  });
});

describe("statement, dividend, holder, analyst, KAP & news parsers", () => {
  test("parseStatementPeriod and parseStatement keep period_info, discrete rows and safe URLs", () => {
    assert.equal(parseStatementPeriod("2026Q2").rank, 202606);
    assert.equal(parseStatementPeriod("2025").rank, 202512);
    assert.equal(parseStatementPeriod("2026-09").periodType, "interim");

    const table = parseStatement(
      {
        source: "KAP",
        source_url: "javascript:alert(1)",
        value_basis: "cumulative_ytd",
        notes: ["IAS 29 uyarlı", "  "],
        period_info: [{ period: "2026/06", months: 6, period_type: "interim" }],
        data: [
          { Item: "Hasılat", "2025/12": 900e9, "2026/06": 500e9 },
          { Item: "  Brüt Kar", "2025/12": 200e9, "2026/06": 120e9 },
          { Item: "Boş Kalem", "2025/12": 0, "2026/06": null },
        ],
        discrete: [{ Item: "Hasılat", "2025/12": 250e9, "2026/06": 260e9 }],
      },
      2,
    );
    assert.ok(table);
    assert.deepEqual(
      table.periods.map((p) => p.key),
      ["2026/06", "2025/12"],
    );
    assert.equal(table.periods[0].months, 6);
    assert.equal(table.rows.length, 2);
    assert.equal(table.rows[1].depth, 2);
    assert.equal(table.discreteRows?.length, 1);
    assert.equal(table.cumulative, true);
    assert.equal(table.sourceUrl, null);
    assert.deepEqual(table.notes, [{ text: "IAS 29 uyarlı", code: null, periods: null }]);
  });

  test("parseDividends, rebasedDividends and trailingDividendYield rebase across bonus issues", () => {
    const divs = parseDividends({
      dividends: [
        { Date: "2026-05-01", Amount: 2.5, GrossRate: 250, NetRate: 212.5, TotalDividend: 3_000_000_000 }, // 1.2B shares now
        { Date: "2025-11-01", Amount: 5.0, GrossRate: 500, NetRate: 425, TotalDividend: 3_000_000_000 }, // 600M shares before 2:1 bonus
        { Date: "2024-05-01", Amount: 4.0, TotalDividend: 2_400_000_000 }, // >365 days ago
      ],
    });
    assert.equal(divs.length, 3);
    assert.ok(divs[0].netPerShare !== null && Math.abs(divs[0].netPerShare - 2.125) < 1e-6);

    // A bonus issue after the newest payment: only today's share count shows it (4:1 → 0,625 TL).
    assert.deepEqual(rebasedDividends(divs, 4_800_000_000).map((d) => d.perShare), [0.625, 0.625, 0.5]);

    const rebased = rebasedDividends(divs);
    assert.equal(rebased[0].perShare, 2.5);
    assert.equal(rebased[1].perShare, 2.5);

    const now = Date.parse("2026-06-01T12:00:00+03:00");
    const trailing = trailingDividendYield(divs, 100, now);
    assert.equal(trailing.count, 2);
    assert.equal(trailing.perShare, 5);
    assert.equal(trailing.yieldPct, 5);
  });

  test("parseHolders undoes Turkish casing in foreign names and keeps Turkish words", () => {
    const names = parseHolders({
      holders: [
        { Holder: "Merrıll Lynch Internatıonal", Percentage: 5 },
        { Holder: "Banco Bılbao Vızcaya Argentarıa", Percentage: 4 },
        { Holder: "Ag Sınai Yatırım Ve Yönetim Anonim Şirketi", Percentage: 3 },
        { Holder: "Ipek Kıraç", Percentage: 2 },
      ],
    }).map((holder) => holder.name);
    assert.deepEqual(names, [
      "Merrill Lynch International",
      "Banco Bilbao Vizcaya Argentaria",
      "Ag Sınai Yatırım ve Yönetim A.Ş.",
      "İpek Kıraç",
    ]);
  });

  test("holder names cut off by the source end in the company form", () => {
    const names = parseHolders({ holders: [
      { Holder: "Family Danışmanlık Gayrimenkul Ve Ticaret Anonim Ş", Percentage: 43.75 },
      { Holder: "T.C.Çevre Ve Şehircilik Bakanlığı", Percentage: 10 },
    ] }).map((holder) => holder.name);
    assert.deepEqual(names, ["Family Danışmanlık Gayrimenkul ve Ticaret A.Ş.", "T.C. Çevre ve Şehircilik Bakanlığı"]);
  });

  test("parseEarnings reads which report is due", () => {
    const rows = parseEarnings({
      earnings_dates: [
        { "Earnings Date": "2027-03-11T00:00:00", Period: "Yıllık", "Fiscal Year": 2026 },
        { "Earnings Date": "2027-05-10T00:00:00", Period: "3 Aylık", "Fiscal Year": 2027 },
        { "Earnings Date": "2027-08-10T00:00:00" },
      ],
    });
    assert.deepEqual(rows.map((row) => [row.year, row.months]), [[2026, 12], [2027, 3], [null, null]]);
  });

  test("parseHolders puts Diğer last, parseRecommendation/parseTargets/parseEarnings dedupe cleanly", () => {
    const holders = parseHolders({
      holders: [
        { Holder: "Diğer", Percentage: 50.1 },
        { Holder: "Varlık Fonu", Percentage: 49.12 },
        { Holder: "Kurucu", Percentage: 0.78 },
        { Holder: "Invalid", Percentage: -1 },
      ],
    });
    assert.deepEqual(
      holders.map((h) => h.name),
      ["Varlık Fonu", "Kurucu", "Diğer"],
    );

    const rec = parseRecommendation({ recommendations: { recommendation: "AL", target_price: 450, upside_potential: 36.4 } });
    assert.equal(rec?.level, "buy");
    assert.equal(rec?.target, 450);

    const targets = parseTargets({ targets: { current: 330, low: 380, high: 520, mean: 450, median: 445, numberOfAnalysts: 18 } });
    assert.equal(targets?.analysts, 18);

    const earnings = parseEarnings({
      earnings_dates: [
        { "Earnings Date": "2026-11-05", "EPS Estimate": 12.5, "Reported EPS": null },
        { "Earnings Date": "2026-11-05", "EPS Estimate": 12.5, "Reported EPS": null }, // duplicate
        { "Earnings Date": "2026-08-05", "EPS Estimate": 10.0, "Reported EPS": 11.2 },
      ],
    });
    assert.equal(earnings.length, 2);
    assert.equal(earnings[0].date, "2026-08-05");
  });

  test("parseDbEvents, parseLiveKap, mergeKapItems dedupe by KAP id and parseNews sorts newest first", () => {
    const dbItems = parseDbEvents([
      {
        id: "ev-1",
        title: "Temettü Kararı",
        event_url: "https://www.kap.org.tr/tr/Bildirim/123456",
        published_at: "2026-09-22T10:00:00+03:00",
        severity: "HIGH",
        category_code: "DIVIDEND",
        tickers: ["THYAO"],
        attachment_count: 2,
      },
    ]);
    const liveItems = parseLiveKap({
      news: [
        { Date: "22.09.2026 10:00:00", Title: "Temettü Kararı (dup)", URL: "https://www.kap.org.tr/en/Bildirim/123456" },
        { Date: "22.09.2026 11:30:00", Title: "Yeni Sözleşme", URL: "https://www.kap.org.tr/tr/Bildirim/123457" },
      ],
    });
    const merged = mergeKapItems(dbItems, liveItems, 10);
    assert.equal(merged.length, 2);
    assert.equal(merged[0].title, "Yeni Sözleşme");
    assert.equal(merged[1].id, "ev-1");
    assert.equal(merged[1].severity, "HIGH");

    const news = parseNews({
      news: [
        { title: "Older", url: "https://example.com/1", source: "AA", published_at: "2026-09-21T10:00:00Z" },
        { title: "Newer", url: "javascript:void(0)", source: "BloombergHT", published_at: "2026-09-22T10:00:00Z" },
      ],
    });
    assert.equal(news.length, 2);
    assert.equal(news[0].title, "Newer");
    assert.equal(news[0].url, null);
  });
});
