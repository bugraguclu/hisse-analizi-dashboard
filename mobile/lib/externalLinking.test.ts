import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { normalizeTicker, readExternalAppUrl, routeForAction, routeHref } from "./externalLinking.ts";

describe("externalLinking", () => {
  it("accepts stock links from the documented production host", () => {
    const result = readExternalAppUrl("https://hisse-analizi.duckdns.org/hisse/THYAO");
    assert.ok(result && "action" in result);
    assert.equal(result.action.kind, "stock");
  });
  it("normalizes BIST tickers using ASCII uppercasing", () => {
    assert.equal(normalizeTicker("sise"), "SISE");
    assert.equal(normalizeTicker("thyao"), "THYAO");
    assert.equal(normalizeTicker("bad-ticker!"), null);
  });

  it("honours ?section= on stock/ links and ignores unknown sections", () => {
    const analysis = readExternalAppUrl("hisseanalizi://stock/THYAO?section=analiz");
    assert.ok(analysis && "action" in analysis && analysis.action.kind === "stock");
    assert.equal(analysis.action.section, "analiz");
    const unknown = readExternalAppUrl("hisseanalizi://stock/THYAO?section=xyz");
    assert.ok(unknown && "action" in unknown && unknown.action.kind === "stock");
    assert.equal(unknown.action.section, "hisse");
  });

  it("parses custom-scheme stock, screener, events, and macro URLs", () => {
    const stock = readExternalAppUrl("hisseanalizi://analiz/garan?source=notification");
    assert.ok(stock && "action" in stock);
    assert.deepEqual(stock.action, {
      kind: "stock",
      ticker: "GARAN",
      section: "analiz",
      fromNotification: true,
    });
    assert.equal(routeForAction(stock.action).ensureHomeUnderneath, true);

    const tarama = readExternalAppUrl("hisseanalizi://tarama?preset=low_pe&index=XU100");
    assert.ok(tarama && "action" in tarama);
    assert.deepEqual(tarama.action, {
      kind: "tarama",
      preset: "low_pe",
      sector: undefined,
      index: "XU100",
      q: undefined,
      view: undefined,
      sort: undefined,
      dir: undefined,
    });

    const makro = readExternalAppUrl("hisseanalizi://makro?piyasa=usdtry");
    assert.ok(makro && "action" in makro);
    assert.deepEqual(routeForAction(makro.action), {
      pathname: "/makro",
      params: { piyasa: "usdtry" },
      isTabRoot: false,
      ensureHomeUnderneath: false,
    });
  });

  it("parses Universal Links on allowed hosts and ignores unrelated third-party URLs", () => {
    const universal = readExternalAppUrl("https://hisseanalizi.com/hisse/THYAO");
    assert.ok(universal && "action" in universal);
    assert.equal(universal.action.kind, "stock");
    if (universal.action.kind === "stock") {
      assert.equal(universal.action.ticker, "THYAO");
      assert.equal(universal.action.section, "hisse");
    }

    assert.equal(readExternalAppUrl("https://example.com/hisse/THYAO"), null);
  });

  it("rejects malformed, oversized, invalid-ticker, and unknown app URLs with structured reasons", () => {
    const badTicker = readExternalAppUrl("hisseanalizi://hisse/$$$");
    assert.ok(badTicker && "rejected" in badTicker);
    assert.equal(badTicker.rejected.reason, "invalidTicker");

    const unknown = readExternalAppUrl("hisseanalizi://bilinmeyen/yol");
    assert.ok(unknown && "rejected" in unknown);
    assert.equal(unknown.rejected.reason, "unknownRoute");

    const tooLong = readExternalAppUrl(`hisseanalizi://search?q=${"a".repeat(5000)}`);
    assert.ok(tooLong && "rejected" in tooLong);
    assert.equal(tooLong.rejected.reason, "tooLong");

    const control = readExternalAppUrl("hisseanalizi://hisse/THYAO\u0000");
    assert.ok(control && "rejected" in control);
    assert.equal(control.rejected.reason, "invalidUrl");
  });

  const route = (url: string) => {
    const result = readExternalAppUrl(url);
    assert.ok(result && "action" in result, url);
    const { pathname, params } = routeForAction(result.action);
    return { pathname, params };
  };

  it("opens Atlas, index and sector pages, with and without a slug", () => {
    for (const base of ["/atlas", "/endeks", "/sektor"]) {
      assert.deepEqual(route(`https://hisseanalizi.com${base}`), { pathname: base, params: {} });
    }
    assert.equal(route("https://hisseanalizi.com/atlas/fk-orani").pathname, "/atlas/fk-orani");
    assert.equal(route("https://hisseanalizi.com/endeks/BIST-100/").pathname, "/endeks/bist-100");
    assert.equal(route("hisseanalizi://endeks/XU100").pathname, "/endeks/xu100");
    assert.equal(route("hisseanalizi://sektor/bankalar").pathname, "/sektor/bankalar");
  });

  it("rejects malformed slugs and deeper paths", () => {
    for (const path of ["atlas/%2e%2e%2fhisse", "endeks/bist_100", "sektor/a/b", `atlas/${"a".repeat(81)}`]) {
      const result = readExternalAppUrl(`https://hisseanalizi.com/${path}`);
      assert.ok(result && "rejected" in result, path);
      assert.equal(result.rejected.reason, "unknownRoute");
    }
  });

  it("opens alerts, optionally for one stock", () => {
    assert.deepEqual(route("https://hisseanalizi.com/alarmlar"), { pathname: "/alarmlar", params: {} });
    assert.deepEqual(route("hisseanalizi://alarmlar?ticker=thyao"), {
      pathname: "/alarmlar",
      params: { ticker: "THYAO" },
    });
    const bad = readExternalAppUrl("hisseanalizi://alarmlar?ticker=$$");
    assert.ok(bad && "rejected" in bad);
    assert.equal(bad.rejected.reason, "invalidTicker");
  });

  it("keeps the quick screen, view, sort and index of the site's own Tarama links", () => {
    assert.deepEqual(
      route("https://hisseanalizi.com/tarama?screen=low_pe&view=fundamentals&sort=pe&dir=asc").params,
      { preset: "low_pe", view: "fundamentals", sort: "pe", dir: "asc" },
    );
    assert.deepEqual(route("https://hisseanalizi.com/tarama?screen=low_pe,high_roe&idx=XU100").params, {
      preset: "low_pe",
      index: "XU100",
    });
    assert.deepEqual(route("https://hisseanalizi.com/tarama?preset=high_roe&screen=low_pe").params, {
      preset: "high_roe",
    });
  });

  it("opens the section of the macro page a link points at; an instrument wins", () => {
    const params = (path: string) => route(`https://hisseanalizi.com/makro${path}`).params;
    assert.deepEqual(params("#enflasyon"), { piyasa: "enflasyon" });
    assert.deepEqual(params("#para-politikasi"), { piyasa: "faiz" });
    assert.deepEqual(params("#piyasalar"), { piyasa: "piyasalar" });
    assert.deepEqual(params("#takvim"), { piyasa: "takvim" });
    assert.deepEqual(params("?piyasa=usdtry#takvim"), { piyasa: "usdtry" });
    for (const path of ["", "#", "#constructor", "#dis-denge"]) assert.deepEqual(params(path), {});
  });

  it("marks each opening of a tab link, but not of a pushed screen", () => {
    const tab = routeForAction({ kind: "tarama", index: "XU100" });
    assert.deepEqual(routeHref(tab, 1), { pathname: "/(tabs)/tarama", params: { index: "XU100", at: "1" } });
    const pushed = routeForAction({ kind: "alerts", ticker: "THYAO" });
    assert.deepEqual(routeHref(pushed, 1).params, { ticker: "THYAO" });
  });
});
