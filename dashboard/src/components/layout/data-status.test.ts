import assert from "node:assert/strict";
import { afterEach, describe, test } from "node:test";
import { setFormatLocale } from "../../lib/format.ts";
import { t, type Locale, type TranslationKey, type TranslationVars } from "../../lib/i18n.ts";
import type { DataStatusOut, PollingStateOut, QualityCheckOut, SourceOut } from "@/types";
import {
  buildLegacyStatusModel,
  buildPlatformStatusModel,
  formatFeedLine,
  formatQualityLine,
  formatStatusTooltip,
  summarizeQuality,
} from "./data-status-model.ts";

const makeTranslator =
  (locale: Locale = "tr") =>
  (key: TranslationKey, vars?: TranslationVars) =>
    t(key, locale, vars);

afterEach(() => {
  setFormatLocale("tr");
});

function healthyDataStatus(): DataStatusOut {
  return {
    generated_at: "2026-11-25T10:00:00Z",
    status: "ok",
    domains: [
      {
        domain: "quality",
        status: "ok",
        freshness: "fresh",
        jobs: [{ job: "quality.daily", status: "ok", finished_at: "2026-11-25T09:30:00Z", items_total: 10, items_ok: 10, items_failed: 0 }],
        tables: [{ table: "data_quality_checks", row_count: 10, latest: "2026-11-25T09:30:00Z" }],
      },
      {
        domain: "fundamentals",
        status: "ok",
        freshness: "fresh",
        jobs: [{ job: "fundamentals.ratios", status: "ok", finished_at: "2026-11-25T08:00:00Z", items_total: 100, items_ok: 100, items_failed: 0 }],
        tables: [
          // Fiscal period string must NOT be misread as an ingestion timestamp.
          { table: "financial_statements", row_count: 400, latest: "2026/06" },
          { table: "financial_ratios", row_count: 200, latest: "2026-11-25T08:00:00Z" },
        ],
      },
      {
        domain: "market",
        status: "ok",
        freshness: "fresh",
        jobs: [{ job: "market.quotes", status: "ok", finished_at: "2026-11-25T09:58:00Z", items_total: 600, items_ok: 600, items_failed: 0 }],
        tables: [
          { table: "quotes", row_count: 600, latest: "2026-11-25T09:58:00Z" },
          { table: "price_bars", row_count: 50_000, latest: "2026-11-24" },
        ],
      },
      {
        domain: "macro",
        status: "ok",
        freshness: "fresh",
        jobs: [{ job: "macro.fx", status: "ok", finished_at: "2026-11-25T09:00:00Z", items_total: 20, items_ok: 20, items_failed: 0 }],
        tables: [{ table: "fx_bulletins", row_count: 500, latest: "2026-11-24" }],
      },
      {
        domain: "universe",
        status: "ok",
        freshness: "fresh",
        jobs: [{ job: "universe.sync", status: "ok", finished_at: "2026-11-25T04:30:00Z", items_total: 620, items_ok: 620, items_failed: 0 }],
        tables: [{ table: "companies", row_count: 620, latest: "2026-11-25T04:30:00Z" }],
      },
    ],
    polling_state: [],
  };
}

function qualityCheck(overrides: Partial<QualityCheckOut>): QualityCheckOut {
  return {
    id: "chk-1",
    check_name: "freshness.quotes",
    subject: "quotes",
    status: "pass",
    expected: "0.3333",
    actual: "0.0500",
    deviation: null,
    details_json: null,
    checked_at: "2026-11-25T09:30:00Z",
    ...overrides,
  };
}

describe("DataStatus model (/data/status + /data/quality)", () => {
  test("builds healthy platform status with canonical domain order and all-pass quality summary", () => {
    const tr = makeTranslator("tr");
    const checks = [
      qualityCheck({ id: "1", check_name: "freshness.quotes", status: "pass" }),
      qualityCheck({ id: "2", check_name: "cross_source.price_tv_vs_isyatirim", subject: "THYAO", status: "pass" }),
    ];
    const model = buildPlatformStatusModel(healthyDataStatus(), checks, tr);

    assert.equal(model.source, "platform");
    assert.equal(model.health, "fresh");
    assert.deepEqual(
      model.feeds.map((f) => f.code),
      ["market", "fundamentals", "macro", "universe", "quality"],
    );
    assert.equal(model.primary?.code, "market");
    assert.equal(model.primary?.lastSuccess?.toISOString(), "2026-11-25T09:58:00.000Z");

    // Fundamentals uses the ISO timestamp from financial_ratios/jobs, not the "2026/06" fiscal period.
    const fundamentals = model.feeds.find((f) => f.code === "fundamentals");
    assert.equal(fundamentals?.lastSuccess?.toISOString(), "2026-11-25T08:00:00.000Z");

    assert.equal(model.quality?.total, 2);
    assert.equal(model.quality?.pass, 2);
    assert.equal(model.quality?.issues.length, 0);
    assert.equal(formatQualityLine(model.quality, tr), "Kalite: 2/2 geçti");

    const now = Date.parse("2026-11-25T10:00:00Z");
    const tooltip = formatStatusTooltip(model, tr, now);
    assert.ok(tooltip?.includes("Piyasa verileri:"));
    assert.ok(tooltip?.includes("Kalite: 2/2 geçti"));
  });

  test("escalates health on degraded/down domains and warn/fail quality checks", () => {
    const en = makeTranslator("en");
    setFormatLocale("en");

    // Warn quality check turns an otherwise ok status into stale.
    const warnModel = buildPlatformStatusModel(
      healthyDataStatus(),
      [
        qualityCheck({ id: "1", status: "pass" }),
        qualityCheck({ id: "2", check_name: "freshness.price_bars", subject: "price_bars", status: "warn" }),
      ],
      en,
    );
    assert.equal(warnModel.health, "stale");
    assert.equal(formatQualityLine(warnModel.quality, en), "Quality: 1 warnings (2 checks)");

    // Fail quality check degrades an ok status to stale (never down) and orders fail ahead of warn.
    const failModel = buildPlatformStatusModel(
      healthyDataStatus(),
      [
        qualityCheck({ id: "1", check_name: "z.warn", subject: "A", status: "warn" }),
        qualityCheck({ id: "2", check_name: "a.fail", subject: "THYAO", status: "fail" }),
        qualityCheck({ id: "3", check_name: "b.pass", subject: "B", status: "pass" }),
      ],
      en,
    );
    assert.equal(failModel.health, "stale");
    assert.deepEqual(
      failModel.quality?.issues.map((i) => `${i.status}:${i.checkName}`),
      ["fail:a.fail", "warn:z.warn"],
    );
    assert.equal(formatQualityLine(failModel.quality, en), "Quality: 1 failed, 1 warnings (3 checks)");

    // Degraded domain with failed job does NOT count failed job's finished_at as lastSuccess.
    const degradedStatus: DataStatusOut = {
      generated_at: "2026-11-25T10:00:00Z",
      status: "degraded",
      domains: [
        {
          domain: "fundamentals",
          status: "degraded",
          freshness: "stale",
          jobs: [
            { job: "fundamentals.statements", status: "failed", finished_at: "2026-11-25T09:59:00Z", items_total: 10, items_ok: 0, items_failed: 10, error: "WAF" },
          ],
          tables: [{ table: "financial_statements", row_count: 10, latest: "2025/12" }],
        },
      ],
      polling_state: [],
    };
    const degradedModel = buildPlatformStatusModel(degradedStatus, null, en);
    assert.equal(degradedModel.health, "stale");
    assert.equal(degradedModel.feeds[0].lastSuccess, null);
    assert.equal(degradedModel.feeds[0].failures, 1);
    assert.equal(
      formatFeedLine(degradedModel.feeds[0], "platform", en, Date.parse("2026-11-25T10:00:00Z")),
      "Fundamentals: never ran · 1 failed jobs",
    );
  });

  test("handles empty domains, empty quality list, and unavailable quality gracefully", () => {
    const fr = makeTranslator("fr");
    setFormatLocale("fr");

    const emptyDb: DataStatusOut = {
      generated_at: "2026-11-25T10:00:00Z",
      status: "down",
      domains: [
        { domain: "market", status: "down", freshness: "empty", jobs: [], tables: [{ table: "quotes", row_count: 0, latest: null }] },
      ],
      polling_state: [],
    };
    const model = buildPlatformStatusModel(emptyDb, [], fr);
    assert.equal(model.health, "down");
    assert.equal(model.feeds[0].empty, true);
    assert.equal(
      formatFeedLine(model.feeds[0], "platform", fr, Date.parse("2026-11-25T10:00:00Z")),
      "Données marché: aucune donnée",
    );
    assert.equal(formatQualityLine(model.quality, fr), "Aucun contrôle qualité exécuté");

    assert.equal(buildPlatformStatusModel(null, null, fr).health, "unknown");
    assert.equal(buildPlatformStatusModel({ generated_at: "", status: "ok", domains: [], polling_state: [] }, null, fr).health, "unknown");
    assert.equal(summarizeQuality(null), null);
    assert.equal(formatStatusTooltip(model, fr, null), undefined);
  });

  test("legacy fallback maps /polling-state + /sources cleanly", () => {
    const tr = makeTranslator("tr");
    const now = Date.parse("2026-11-25T10:00:00Z");
    const sources: SourceOut[] = [
      { id: "s1", code: "kap", name: "KAP", kind: "kap", poll_interval_seconds: 60, enabled: true },
      { id: "s2", code: "price", name: "Prices", kind: "price", poll_interval_seconds: 60, enabled: true },
      { id: "s3", code: "disabled", name: "Disabled", kind: "other", poll_interval_seconds: 60, enabled: false },
    ];
    const polling: PollingStateOut[] = [
      { id: "p1", source_id: "s1", last_success_at: "2026-11-25T09:58:00Z", last_attempt_at: null, last_seen_external_id: null, consecutive_failures: 0, last_error: null },
      { id: "p2", source_id: "s2", last_success_at: "2026-11-24T09:00:00Z", last_attempt_at: null, last_seen_external_id: null, consecutive_failures: 3, last_error: "timeout" },
      { id: "p3", source_id: "s3", last_success_at: "2026-11-25T09:59:00Z", last_attempt_at: null, last_seen_external_id: null, consecutive_failures: 0, last_error: null },
    ];

    const model = buildLegacyStatusModel(polling, sources, now, tr);
    assert.equal(model.source, "legacy");
    assert.equal(model.health, "fresh");
    assert.deepEqual(
      model.feeds.map((f) => f.code),
      ["kap", "price"],
    );
    assert.equal(model.primary?.code, "kap");
    assert.ok(formatFeedLine(model.feeds[1], "legacy", tr, now).includes("3 ardışık hata"));
  });
});

test("a nameless row from the server is skipped instead of breaking the footer", () => {
  const status = healthyDataStatus();
  const nameless = { ...status.domains[0], domain: null } as unknown as DataStatusOut["domains"][number];
  const checks = [
    { check_name: null, status: "fail" },
    { check_name: "prices.fresh", status: "warn" },
    { check_name: null, status: "warn" },
  ] as unknown as QualityCheckOut[];
  const model = buildPlatformStatusModel({ ...status, domains: [nameless, nameless, ...status.domains] }, checks, makeTranslator());
  assert.equal(model.feeds.length, status.domains.length);
  assert.deepEqual(model.quality?.issues.map((issue) => issue.checkName), ["prices.fresh"]);
});
