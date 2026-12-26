import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

/**
 * Buttons go through components/ui/button.tsx, so size, focus ring, press and touch target stay the
 * same everywhere. A raw <button> needs a line in RAW with the reason it is not a button to the eye.
 */
const SRC = path.resolve(import.meta.dirname, "../..");

/** Files with unfinished work on other branches. Migrate one, move what stays raw to RAW, delete its line here. */
const PENDING = new Set([
  "components/charts/ChartLegend.tsx",
  "components/charts/ChartWorkspace.tsx",
  "components/charts/ComparePicker.tsx",
  "components/charts/FinancialChart.tsx",
  "components/charts/IndicatorMenu.tsx",
  "components/charts/cost.tsx",
  "components/news/NewsList.tsx",
  "components/stock/DividendHistory.tsx",
  "components/stock/FinancialHealthScorecard.tsx",
  "components/stock/FinancialStatements.tsx",
  "components/stock/NewsCard.tsx",
  "components/stock/SectorComparisonCard.tsx",
  "components/stock/SimilarCompaniesCard.tsx",
  "components/stock/StockHeader.tsx",
  "components/stock/ui.tsx",
  "components/widgets/CustomPagesView.tsx",
  "components/widgets/EditBar.tsx",
  "components/widgets/WidgetBoard.tsx",
  "components/widgets/WidgetFrame.tsx",
  "components/widgets/WidgetGallery.tsx",
]);

/** file: [how many raw buttons it may hold, why]. */
const RAW: Record<string, [number, string]> = {
  "app/global-error.tsx": [3, "replaces the root layout and must work without the app's CSS"],
  "components/assistant/AssistantPanel.tsx": [1, "suggested question: a full-width row of wrapping text"],
  "components/charts/IndicatorSettings.tsx": [3, "minus and plus joined to a number field, and colour swatches"],
  "components/charts/controls.tsx": [2, "the chart toolbar's own icon and text button, shared by all chart tools"],
  "components/charts/drawings/DrawingOverlay.tsx": [1, "colour swatches of a drawing"],
  "components/events/EventRow.tsx": [1, "headline of a feed row: wrapping text that opens the disclosure"],
  "components/makro/EconomicCalendar.tsx": [1, "next release: a label over the event name and its time"],
  "components/makro/MarketsSection.tsx": [1, "quote row of the board: name, value and change in columns"],
  "components/makro/YieldCurvePanel.tsx": [1, "maturity cell of the yield table, as wide as its column"],
  "components/makro/calendar/CalendarTable.tsx": [1, "event name: wrapping text that opens its row"],
  "components/makro/calendar/DayStrip.tsx": [1, "day cell with its event count"],
  "components/stock/KapEventsCard.tsx": [1, "disclosure row: title and date, opens the disclosure"],
  "components/ui/button.tsx": [1, "the component itself"],
  "components/ui/date-picker.tsx": [10, "day, month and year cells and the frame around them, styled in date-picker.module.css"],
  "components/ui/DismissibleSheet.tsx": [1, "drag handle of a sheet"],
  "components/ui/segmented-control.tsx": [1, "radio options sharing one sliding background"],
};

const isPending = (file: string) => PENDING.has(file);

function countRawButtons(source: string): number {
  const code = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  return code.match(/<button\b/g)?.length ?? 0;
}

const files = fs
  .readdirSync(SRC, { recursive: true, encoding: "utf8" })
  .map((file) => file.split(path.sep).join("/"))
  .filter((file) => file.endsWith(".tsx"));

describe("raw <button> elements", () => {
  it("appear only where RAW gives a reason", () => {
    const problems = files
      .filter((file) => !isPending(file))
      .map((file) => ({ file, found: countRawButtons(fs.readFileSync(path.join(SRC, file), "utf8")), allowed: RAW[file]?.[0] ?? 0 }))
      .filter(({ found, allowed }) => found !== allowed)
      .map(({ file, found, allowed }) => `${file}: ${found} raw <button>, ${allowed} allowed — use <Button> (components/ui/button.tsx) or update RAW`);
    assert.deepEqual(problems, []);
  });

  it("has no leftover entries", () => {
    assert.deepEqual(Object.keys(RAW).filter((file) => !files.includes(file) || isPending(file)), []);
    assert.deepEqual([...PENDING].filter((file) => !files.includes(file)), []);
  });

  it("ignores comments, counts several on one line", () => {
    assert.equal(countRawButtons('/** a <button> */\n// <button>\n<Button /><button type="button" /><button\n>'), 2);
  });
});
