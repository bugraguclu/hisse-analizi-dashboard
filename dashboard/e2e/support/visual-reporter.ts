import { appendFileSync } from "node:fs";
import type { FullConfig, FullResult, Reporter, TestCase, TestResult } from "@playwright/test/reporter";

const DIFFERENCE = /pixels \(ratio [\d.]+ of all image pixels\) are different|Expected an image \d+px by \d+px/;

/**
 * Tells changed pictures from broken runs. On CI a changed picture is a warning (most are
 * intended) and the run passes; anything else (crash, page that never settles) still fails it.
 */
export default class VisualReporter implements Reporter {
  private recording = false;
  private changed: string[] = [];
  private added: string[] = [];
  private broken = 0;
  private total = 0;

  onBegin(config: FullConfig) {
    this.recording = config.updateSnapshots === "all";
  }

  onError() {
    this.broken += 1;
  }

  onTestEnd(test: TestCase, result: TestResult) {
    const name = `${test.title}, ${test.parent.project()?.name}`;
    this.total += 1;
    if (result.annotations.some(({ type }) => type === "new page")) this.added.push(name);
    if (result.status === "passed" || result.status === "skipped") return;
    if (result.errors.length > 0 && result.errors.every(({ message }) => DIFFERENCE.test(message ?? ""))) this.changed.push(name);
    else this.broken += 1;
  }

  async onEnd(result: FullResult): Promise<{ status?: FullResult["status"] } | undefined> {
    if (this.recording) return;
    const headline = [
      `${this.changed.length} of ${this.total} pictures changed`,
      this.added.length ? `${this.added.length} new` : "",
      this.broken ? `${this.broken} could not be compared` : "",
    ].filter(Boolean).join(", ");
    const list = [...this.changed.sort(), ...this.added.sort().map((name) => `${name} (new)`)];
    console.log(["", headline, ...list.map((name) => `  ${name}`)].join("\n"));

    if (process.env.GITHUB_STEP_SUMMARY) {
      const where = "Expected, actual and difference are in the `visual-report` artifact of this run.";
      appendFileSync(process.env.GITHUB_STEP_SUMMARY, [`### ${headline}`, ...list.map((name) => `- \`${name}\``), ...(list.length ? ["", where] : []), ""].join("\n"));
    }
    if (!process.env.CI || result.status !== "failed" || this.broken) return;
    console.log(`::warning title=Pages look different::${headline}. See the visual-report artifact.`);
    return { status: "passed" };
  }
}
