import assert from "node:assert/strict";
import { describe, test as it } from "node:test";
import { MAX_REPORTS, createErrorReporter, describeError, redactMessage, reportClientError, routePattern } from "./client-errors.ts";

const ORIGIN = "https://site.example";
const CHUNK = `${ORIGIN}/_next/static/chunks/0a~b_c.1.js`;

function thrown(message: string, stack: string, name = "TypeError"): Error {
  const error = new Error(message);
  error.name = name;
  error.stack = stack;
  return error;
}

function setup(path = "/hisse/THYAO") {
  const sent: Record<string, string>[] = [];
  const report = createErrorReporter({
    origin: ORIGIN,
    version: "1.1.0",
    path: () => path,
    send: (body) => void sent.push(JSON.parse(body)),
  });
  return { sent, report };
}

// The same pairs are checked against the server's redact_message in tests/unit/test_client_errors.py.
const REDACTIONS: [string, string][] = [
  ["TypeError: Cannot read properties of undefined (reading 'price')", "TypeError: Cannot read properties of undefined (reading 'price')"],
  ["Failed to execute 'insertBefore' on 'Node'", "Failed to execute 'insertBefore' on 'Node'"],
  ["Can't find variable: foo", "Can't find variable: foo"],
  ['Unexpected token \'m\', "my note" is not valid JSON', "Unexpected token 'm', \"…\" is not valid JSON"],
  ["bad value 'sold all my shares'", "bad value '…'"],
  ["Minified React error #418; visit https://react.dev/errors/418?args[]=text for", "Minified React error #418; visit <url> for"],
  ["GET /api/events?q=thyao failed", "GET /api/events failed"],
  ["no user ali.veli@example.com here", "no user <email> here"],
  ["Bearer abc.def refused, token=xyz", "Bearer <token> refused, token=<token>"],
  ["key 4eef0646-8800-4551-bc2c-4730aafe1503", "key <token>"],
  ["call +90 532 123 45 67 now", "call <n> now"],
  ["first line\nsecond line", "first line"],
];

describe("redactMessage", () => {
  for (const [raw, expected] of REDACTIONS) {
    it(raw, () => {
      assert.equal(redactMessage(raw), expected);
      assert.equal(redactMessage(expected), expected, "stable when applied again by the server");
    });
  }

  it("bounds the length", () => {
    assert.equal(redactMessage("ab ".repeat(5000)).length <= 300, true);
  });
});

describe("routePattern", () => {
  it("keeps only the page section", () => {
    assert.equal(routePattern("/"), "/");
    assert.equal(routePattern("/tarama?q=x"), "/tarama");
    assert.equal(routePattern("/hisse/THYAO/teknik"), "/hisse/*");
  });
});

describe("describeError", () => {
  it("reads the top frame of Chrome, Firefox and Safari stacks", () => {
    const frame = "/_next/static/chunks/0a~b_c.1.js:1:234";
    const chrome = thrown("x is null", `TypeError: x is null\n    at fn (${CHUNK}:1:234)\n    at ${CHUNK}:9:9`);
    const firefox = thrown("x is null", `fn@${CHUNK}:1:234\nother@${CHUNK}:9:9`);
    assert.deepEqual(describeError(chrome, ORIGIN), { message: "TypeError: x is null", frame });
    assert.deepEqual(describeError(firefox, ORIGIN), { message: "TypeError: x is null", frame });
  });

  it("does not leak the page address of an inline script", () => {
    const error = thrown("boom", `TypeError: boom\n    at ${ORIGIN}/hisse/THYAO?q=secret:3:7`);
    assert.equal(describeError(error, ORIGIN)?.frame, "inline:3:7");
  });

  it("identifies a server error by its digest", () => {
    const error = Object.assign(thrown("An error occurred", `Error\n    at ${CHUNK}:1:2`, "Error"), { digest: "2338210442" });
    assert.equal(describeError(error, ORIGIN)?.frame, "digest:2338210442");
  });

  it("uses the event position when a non-Error was thrown", () => {
    const position = { filename: CHUNK, lineno: 1, colno: 5 };
    assert.deepEqual(describeError("plain", ORIGIN, position), { message: "plain", frame: "/_next/static/chunks/0a~b_c.1.js:1:5" });
    assert.deepEqual(describeError("plain", ORIGIN), { message: "plain", frame: "" });
  });

  it("ignores noise and code that is not ours", () => {
    const ignored: unknown[] = [
      "ResizeObserver loop completed with undelivered notifications.",
      "Script error.",
      thrown("The user aborted a request.", "", "AbortError"),
      thrown("Failed to fetch", `TypeError: Failed to fetch\n    at ${CHUNK}:1:2`),
      thrown("Load failed", ""),
      thrown("x", "TypeError: x\n    at chrome-extension://abcdef/content.js:1:2"),
      thrown("x", "f@moz-extension://abcdef/content.js:1:2"),
      thrown("x", "f@webkit-masked-url://hidden/:1:2"),
      thrown("x", "TypeError: x\n    at https://cdn.other.example/a.js:1:2"),
      undefined,
      null,
      42,
      {},
    ];
    for (const error of ignored) assert.equal(describeError(error, ORIGIN), null, String(error));
  });

  it("still reports a chunk that failed to load", () => {
    const error = thrown(`Failed to fetch dynamically imported module: ${CHUNK}`, "");
    assert.equal(describeError(error, ORIGIN)?.message, "TypeError: Failed to fetch dynamically imported module: <url>");
  });
});

describe("createErrorReporter", () => {
  it("sends only the agreed fields", () => {
    const { sent, report } = setup();
    report("boundary", thrown("x is null", `TypeError\n    at ${CHUNK}:1:2`));
    assert.deepEqual(sent, [
      { kind: "boundary", message: "TypeError: x is null", frame: "/_next/static/chunks/0a~b_c.1.js:1:2", path: "/hisse/*", version: "1.1.0" },
    ]);
  });

  it("reports the same error once per page load, however it arrives", () => {
    const { sent, report } = setup();
    const error = thrown("x is null", `TypeError\n    at ${CHUNK}:1:2`);
    for (let i = 0; i < 50; i++) report("error", error);
    report("boundary", error);
    assert.equal(sent.length, 1);
  });

  it("stops after a few different errors", () => {
    const { sent, report } = setup();
    for (let i = 0; i < 50; i++) report("error", `error ${"x".repeat(i % 19)} ${i}`);
    assert.equal(sent.length, MAX_REPORTS);
  });

  it("never throws, and a failed send is not repeated", () => {
    let calls = 0;
    const report = createErrorReporter({
      origin: ORIGIN,
      version: "1",
      path: () => "/",
      send: () => {
        calls++;
        throw new Error("network down");
      },
    });
    const hostile = {
      get message(): string {
        throw new Error("getter");
      },
    };
    assert.doesNotThrow(() => {
      report("error", hostile);
      report("error", "boom");
      report("error", "boom");
    });
    assert.equal(calls, 1);
  });
});

describe("reportClientError", () => {
  it("does nothing outside a production browser page", () => {
    assert.doesNotThrow(() => reportClientError("error", new Error("x")));
  });
});
