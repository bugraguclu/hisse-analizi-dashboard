import assert from "node:assert/strict";
import { test } from "node:test";
import { errorText } from "./error-text.ts";

const failed = (message: string, fields: object) => Object.assign(new Error(message), fields);

test("a request path never reaches the reader", () => {
  const timeout = failed("İstek zaman aşımına uğradı: /market/snapshot", { status: null, code: "timeout" });
  assert.equal(errorText(timeout, "tr"), "Sunucu zamanında yanıt vermedi.");
  assert.equal(errorText(timeout, "en"), "The server took too long to respond.");
  assert.match(errorText(failed("API'ye ulaşılamıyor: /x", { status: null, code: "network" }), "fr"), /injoignable/);
});

test("the server's Turkish explanation of a refusal is for Turkish readers only", () => {
  const refused = failed("Hisse bulunamadı.", { status: 404, code: null });
  assert.equal(errorText(refused, "tr"), "Hisse bulunamadı.");
  assert.equal(errorText(refused, "en"), "The request was not accepted.");
});

test("rate limits, server failures and unknown errors have their own text", () => {
  assert.match(errorText(failed("x", { status: 429 }), "en"), /Too many/);
  assert.match(errorText(failed("Beklenmeyen hata", { status: 502 }), "tr"), /alınamıyor/);
  assert.equal(errorText(new TypeError("undefined is not a function"), "tr"), "İşlem tamamlanamadı.");
  assert.equal(errorText("boom", "fr"), "L'opération n'a pas abouti.");
});
