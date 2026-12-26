import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { BADGE_SPACING, clusterEvents, clusterLabel } from "./event-clusters.ts";

const kap = (x: number, item = `k${x}`) => ({ x, rank: 1, item });
const report = (x: number, item = `b${x}`) => ({ x, rank: 0, item });

describe("clusterEvents", () => {
  it("leaves events apart where there is room", () => {
    assert.deepEqual(clusterEvents([kap(0), kap(40), kap(90)]).map((c) => [c.x, c.members]), [[0, ["k0"]], [40, ["k40"]], [90, ["k90"]]]);
  });

  it("gathers a run on its first bar, never to the right of it", () => {
    const [cluster] = clusterEvents([kap(100), kap(110), kap(120)]);
    assert.equal(cluster.x, 100);
    assert.deepEqual(cluster.members, ["k100", "k110", "k120"]);
  });

  it("keeps a report on its own bar and lets it name the badge", () => {
    const [cluster] = clusterEvents([kap(90), report(105), kap(112)]);
    assert.equal(cluster.x, 105);
    assert.equal(cluster.lead, "b105");
    assert.deepEqual(cluster.members, ["b105", "k90", "k112"]);
  });

  it("never lets badges touch and never loses an event, whatever the density", () => {
    let seed = 7;
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let round = 0; round < 200; round += 1) {
      const points = Array.from({ length: 80 }, (_, i) => ({ x: Math.round(random() * 1000), rank: random() < 0.1 ? 0 : 1, item: i }));
      const clusters = clusterEvents(points);
      for (let i = 1; i < clusters.length; i += 1) assert.ok(clusters[i].x - clusters[i - 1].x >= BADGE_SPACING);
      assert.deepEqual(clusters.flatMap((c) => c.members).sort((a, b) => a - b), points.map((p) => p.item));
      const places = new Set(points.map((p) => p.x));
      for (const c of clusters) assert.ok(places.has(c.x), "a badge sits on a day that has an event");
    }
  });
});

describe("clusterLabel", () => {
  it("counts the others", () => {
    assert.equal(clusterLabel("K", 1), "K");
    assert.equal(clusterLabel("T", 4), "T+3");
  });
});
