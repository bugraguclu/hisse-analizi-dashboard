import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";
import { latestExpectedBistSessionDateKey } from "./local-store/offline-cache.ts";
import { installMarketSession, marketCalendar, resetMarketCalendar, type SessionDay } from "./market-calendar.ts";
import { getMarketStatus, isLiveDataWindow, nextWeekdayEntry, sessionQuoteTime } from "./market-hours.ts";

const at = (text: string) => Date.parse(`${text}:00+03:00`);
const entry = (date: string, status: SessionDay["status"], source: SessionDay["source"] = "table"): SessionDay => ({
  date, status, source, name: "republic", url: null,
});

const SESSION = {
  as_of: "2026-10-28T09:00:00+03:00",
  days: [entry("2026-10-28", "half"), entry("2026-10-29", "closed"), entry("2026-11-04", "closed", "notice")],
  halts: [
    { id: "1", kind: "circuit_breaker", starts_at: "2026-11-02T14:00:00+03:00", ends_at: "2026-11-02T14:20:00+03:00", url: null },
    { id: "2", kind: "circuit_breaker", starts_at: "2026-11-03T11:00:00+03:00", ends_at: null, url: null },
    { id: "3", kind: "suspension", starts_at: "2026-11-05T11:00:00+03:00", ends_at: null, url: null },
  ],
  no_trades: false,
};

afterEach(() => resetMarketCalendar());

describe("market status with the exchange calendar", () => {
  it("knows holidays, half days, closures and halts", () => {
    installMarketSession(SESSION);
    const cases: [string, string][] = [
      ["2026-10-27T12:00", "open"], ["2026-10-27T18:00", "afterClose"], ["2026-10-28T09:59", "preOpen"],
      ["2026-10-28T12:29", "open"], ["2026-10-28T12:30", "afterClose"], ["2026-10-29T12:00", "holiday"],
      ["2026-10-31T12:00", "weekend"], ["2026-11-04T12:00", "closure"],
      ["2026-11-02T14:10", "halted"], ["2026-11-02T14:20", "open"],
      ["2026-11-03T11:44", "halted"], ["2026-11-03T11:45", "open"],
      ["2026-11-05T17:59", "halted"], ["2026-11-06T11:00", "open"],
    ];
    for (const [moment, phase] of cases) {
      const status = getMarketStatus(at(moment));
      assert.equal(status.phase, phase, moment);
      assert.equal(status.isOpen, phase === "open", moment);
    }
    assert.equal(getMarketStatus(at("2026-11-02T14:10")).halt?.id, "1");
  });

  it("trusts 'nobody trades' only while it is fresh", () => {
    const calendar = installMarketSession({ ...SESSION, as_of: "2026-10-27T12:00:00+03:00", no_trades: true });
    assert.equal(getMarketStatus(at("2026-10-27T12:04"), null, calendar).phase, "noTrading");
    assert.equal(getMarketStatus(at("2026-10-27T12:06"), null, calendar).phase, "open");
  });

  it("falls back to weekdays without a calendar and keeps the last good one", () => {
    assert.equal(getMarketStatus(at("2026-10-29T12:00")).phase, "open");
    assert.equal(getMarketStatus(at("2026-10-29T12:00"), at("2026-10-28T12:40")).phase, "noTrading");
    installMarketSession(SESSION);
    for (const broken of [null, {}, { detail: "Not Found" }, { as_of: "?", days: [], halts: [] }]) {
      installMarketSession(broken);
      assert.equal(marketCalendar()?.days.size, 3);
    }
  });

  it("moves quote times and the expected session over closed days", () => {
    installMarketSession(SESSION);
    assert.equal(sessionQuoteTime(at("2026-10-28T17:00")), at("2026-10-28T12:40"));
    assert.equal(sessionQuoteTime(at("2026-10-29T15:00")), at("2026-10-28T12:40"));
    assert.equal(latestExpectedBistSessionDateKey(at("2026-10-30T09:00")), "2026-10-28");
    assert.equal(isLiveDataWindow(at("2026-10-28T12:59")), true);
    assert.equal(isLiveDataWindow(at("2026-10-28T13:00")), false);
    assert.equal(isLiveDataWindow(at("2026-10-29T12:00")), false);
  });

  it("announces a special day on the weekday before it", () => {
    installMarketSession({ ...SESSION, days: [...SESSION.days, entry("2026-11-09", "closed")] });
    assert.equal(nextWeekdayEntry(at("2026-10-27T23:59"))?.date, "2026-10-28");
    assert.equal(nextWeekdayEntry(at("2026-10-26T12:00")), undefined);
    assert.equal(nextWeekdayEntry(at("2026-11-06T12:00"))?.date, "2026-11-09"); // over the weekend
  });
});
