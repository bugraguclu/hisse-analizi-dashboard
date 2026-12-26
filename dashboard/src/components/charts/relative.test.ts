import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { asMultiple, relativeTo } from "./relative.ts";

const near = (a: number, b: number, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} ≉ ${b}`);

describe("relativeTo", () => {
  it("gives points for ordinary moves", () => {
    const out = relativeTo(6.64, -23.5);
    assert.equal(out.kind, "points");
    near(out.value, 30.14);
  });
  it("gives multiples when the stock left the index far behind", () => {
    const out = relativeTo(1789.35, 525.1);
    assert.equal(out.kind, "times");
    near(out.value, 18.8935 / 6.251);
  });
  it("gives a percentage when the stock fell behind over decades", () => {
    const out = relativeTo(14_243_144.44, 92_536_400);
    assert.equal(out.kind, "percent");
    near(out.value, (142_432.4444 / 925_365 - 1) * 100, 1e-3);
  });
  it("survives an index that lost everything", () => assert.equal(relativeTo(500, -100).kind, "points"));
});

describe("asMultiple", () => {
  it("starts at a hundredfold rise", () => {
    assert.equal(asMultiple(1789), null);
    near(asMultiple(14_243_144.44) ?? 0, 142_432.4444);
  });
});
