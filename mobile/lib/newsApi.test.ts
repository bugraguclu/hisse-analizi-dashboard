import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";
import { groupByDay } from "../../dashboard/src/components/news/model.ts";
import { MobileApiError } from "./api.ts";
import { fetchLatestNews, NEWS_LIMIT, newsCopyTime, newsDayTitle } from "./newsApi.ts";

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

describe("fetchLatestNews", () => {
  it("asks for the chosen window and keeps tickers and other outlets' copies", async () => {
    const urls = respondWith({
      hours: 72,
      count: 2,
      news: [
        { title: "Eski haber", url: "javascript:alert(1)", source: null, published_at: "2026-12-24T08:00:00+00:00", tickers: ["GARAN"] },
        {
          title: "Yeni haber",
          url: "https://example.com/a",
          source: "Ajans",
          published_at: "2026-12-25T08:00:00+00:00",
          tickers: ["THYAO", "kötü değer"],
          also: [{ title: "Aynı haber", url: "https://example.com/b", source: "Gazete", published_at: "2026-12-25T09:00:00+00:00" }],
        },
      ],
    });
    const { items } = await fetchLatestNews("72");
    assert.match(urls[0], /\/news\/latest\?hours=72&limit=200$/);
    assert.deepEqual(items.map((item) => item.title), ["Yeni haber", "Eski haber"]);
    assert.deepEqual(items[0].tickers, ["THYAO"]);
    assert.deepEqual(items[0].also.map((copy) => copy.source), ["Gazete"]);
    // Only web links may be opened.
    assert.equal(items[1].url, null);
  });

  it("tells an empty list from a broken response", async () => {
    respondWith({ hours: 24, count: 0, news: [] });
    assert.deepEqual(await fetchLatestNews("24"), { items: [], truncated: false });
    for (const payload of [{}, null, { news: null }]) {
      respondWith(payload);
      await assert.rejects(
        fetchLatestNews("24"),
        (error) => error instanceof MobileApiError && error.code === "invalid_response",
      );
    }
  });

  it("reports a cut list from the server's flag, or from a full page when there is none", async () => {
    const stories = (count: number) =>
      Array.from({ length: count }, (_, i) => ({ title: `Haber ${i}`, published_at: "2026-12-25T08:00:00+00:00" }));
    const cut = async (count: number, truncated?: unknown) => {
      respondWith({ hours: 168, count, news: stories(count), truncated });
      return (await fetchLatestNews("168")).truncated;
    };
    assert.equal(await cut(150, true), true);
    assert.equal(await cut(NEWS_LIMIT, false), false);
    assert.equal(await cut(150), false);
    assert.equal(await cut(NEWS_LIMIT), true);
  });

  it("passes server failures on", async () => {
    respondWith({ detail: "Kaynak yok" }, 503);
    await assert.rejects(fetchLatestNews("24"), (error) => error instanceof MobileApiError && error.status === 503);
  });
});

describe("newsDayTitle", () => {
  it("names today and yesterday by the Istanbul calendar", () => {
    // 22:30 UTC on 25 December is already the 26th in Istanbul.
    const now = Date.parse("2026-12-25T22:30:00Z");
    const story = (publishedAt: string | null) => ({ title: "x", url: null, source: null, publishedAt, tickers: [], also: [] });
    const days = groupByDay([
      story("2026-12-25T21:10:00Z"),
      story("2026-12-25T20:50:00Z"),
      story("2026-12-24T12:00:00Z"),
      story(null),
    ]);
    assert.deepEqual(days.map((day) => newsDayTitle(day.key, now)), ["Bugün", "Dün", "24 Ara 2026", "Tarihi belirtilmemiş"]);
  });
});

describe("newsCopyTime", () => {
  const copy = (publishedAt: string | null) => ({ title: "x", url: null, source: null, publishedAt });
  const story = copy("2026-12-25T20:50:00Z");

  it("gives the Istanbul time, with the day only when it is not the story's", () => {
    assert.equal(newsCopyTime(copy("2026-12-25T07:05:00Z"), story), "10:05");
    assert.equal(newsCopyTime(copy("2026-12-25T21:10:00Z"), story), "26 Ara 00:10");
  });

  it("has nothing to show for a missing or unreadable date", () => {
    assert.equal(newsCopyTime(copy(null), story), null);
    assert.equal(newsCopyTime(copy("dün"), story), null);
  });
});
