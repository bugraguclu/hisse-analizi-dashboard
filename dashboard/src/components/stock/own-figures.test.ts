import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { isLossMaking, ownFigures } from "./own-figures.ts";
import type { CompanySector } from "./sector.ts";

const sector = (loss: boolean): CompanySector => ({
  key: "X", kapName: "X", size: 1, minCompanies: 3, metrics: {},
  peers: [{ symbol: "EKGYO", name: null, loss, values: { market_cap: 53.5e9, pe: 9, dividend_yield: 4.1 } }],
});

describe("ownFigures", () => {
  it("replaces the table's figures with the page's", () => {
    assert.deepEqual(ownFigures({ marketCap: 55.3e9, pe: 6.2, pb: 0.34 }, 3.9), { market_cap: 55.3e9, pe: 6.2, pb: 0.34, dividend_yield: 3.9 });
  });

  it("clears a multiple the header does not show, keeps the market cap of a silent source", () => {
    const row = { market_cap: 1, pe: 9, pb: 2, ...ownFigures({ marketCap: null, pe: null, pb: -1 }, null) };
    assert.equal(row.market_cap, 1);
    assert.equal(row.pe, undefined);
    assert.equal(row.pb, undefined);
  });

  it("changes nothing before the page's own data arrives, and counts a year without dividends as 0", () => {
    assert.deepEqual(ownFigures(undefined, null), {});
    assert.deepEqual(ownFigures(undefined, 0), { dividend_yield: 0 });
  });
});

describe("isLossMaking", () => {
  it("needs a reported loss and no trailing P/E", () => {
    assert.equal(isLossMaking(sector(true), "EKGYO", null, undefined), true);
    assert.equal(isLossMaking(sector(true), "EKGYO", 9, true), false);
    assert.equal(isLossMaking(sector(false), "EKGYO", null, undefined), false);
    assert.equal(isLossMaking(null, "EKGYO", null, undefined), false);
  });

  it("outranks a P/E left over from the last annual report", () => {
    assert.equal(isLossMaking(sector(true), "EKGYO", 9, false), true);
    assert.equal(isLossMaking(sector(false), "EKGYO", 9, false), false);
  });
});
