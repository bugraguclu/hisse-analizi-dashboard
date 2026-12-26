import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ATLAS_CONCEPTS } from "../../dashboard/src/lib/atlas.ts";
import { resolveAppPath, SITE_ORIGIN } from "./appPath.ts";
import { resolvePresetId } from "./screener.ts";

function pathnameOf(path: string): string | null {
  const target = resolveAppPath(path);
  return target?.kind === "route" ? target.route.pathname : null;
}

describe("resolveAppPath", () => {
  it("opens known site paths and full site URLs in the app", () => {
    assert.equal(pathnameOf("/"), "/(tabs)/markets");
    assert.equal(pathnameOf("/atlas/rsi"), "/atlas/rsi");
    assert.equal(pathnameOf("/makro"), "/makro");
    assert.equal(pathnameOf("/events?ticker=THYAO&event=1"), "/(tabs)/events");
    assert.equal(pathnameOf(`${SITE_ORIGIN}/teknik/THYAO`), "/stock/THYAO");
  });

  it("sends site pages the app does not have, and other sites, to the browser", () => {
    assert.deepEqual(resolveAppPath("/rehber?konu=kap"), { kind: "browser", url: `${SITE_ORIGIN}/rehber?konu=kap` });
    assert.deepEqual(resolveAppPath("/gizlilik"), { kind: "browser", url: `${SITE_ORIGIN}/gizlilik` });
    assert.deepEqual(resolveAppPath("https://www.kap.org.tr/tr/Bildirim/1"), {
      kind: "browser",
      url: "https://www.kap.org.tr/tr/Bildirim/1",
    });
  });

  it("never lets a path escape to another host and refuses other schemes", () => {
    for (const path of ["//evil.example/x", "/\\evil.example/x"]) {
      const target = resolveAppPath(path);
      assert.ok(target?.kind === "browser");
      assert.equal(new URL(target.url).origin, SITE_ORIGIN);
    }
    for (const path of ["", "javascript:alert(1)", "tel:112", "file:///etc/hosts", "atlas"]) {
      assert.equal(resolveAppPath(path), null);
    }
  });

  it("opens every Atlas action in the app and keeps its quick screen", () => {
    for (const concept of ATLAS_CONCEPTS) {
      for (const action of concept.actions) {
        const target = resolveAppPath(action.href);
        assert.ok(target?.kind === "route", action.href);
        const screen = new URL(action.href, SITE_ORIGIN).searchParams.get("screen");
        if (screen) assert.equal(resolvePresetId(target.route.params.preset), screen);
      }
    }
  });
});
