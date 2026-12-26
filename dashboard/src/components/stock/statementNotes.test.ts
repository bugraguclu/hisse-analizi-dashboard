import assert from "node:assert/strict";
import { test } from "node:test";
import { statementNoteText } from "./statementNotes.ts";

const omitted = { text: "gösterilmiyor: 2024/09.", code: "unknown_restated", periods: "2024/09" };

test("a coded note is shown in the reader's language with its periods", () => {
  assert.equal(statementNoteText(omitted, "tr"), "gösterilmiyor: 2024/09.");
  assert.match(statementNoteText(omitted, "en"), /not shown: 2024\/09\.$/);
  assert.match(statementNoteText(omitted, "fr"), /affichées : 2024\/09\.$/);
});

test("a note without a known code keeps the server's text", () => {
  assert.equal(statementNoteText({ text: "Not", code: null, periods: null }, "en"), "Not");
  assert.equal(statementNoteText({ text: "Not", code: "toString", periods: null }, "en"), "Not");
});
