"use client";

import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { RATIO_FORMULA_KEY, useMiniChartI18n } from "@/components/charts/mini";
import { useMediaQuery } from "@/components/charts/use-coarse-pointer";
import { inflationQuery } from "@/components/makro/queries";
import { ApiDataMeta } from "@/components/shared/DataMeta";
import { Skeleton } from "@/components/ui/skeleton";
import { EMPTY_VALUE, formatMultiple, formatNumber, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useQuery } from "@tanstack/react-query";
import { useCompanySector, useFastInfo, useLossMaking, useRatios } from "./hooks";
import { useStockI18n, type StockKey } from "./i18n";
import { usePeriodLabel } from "./RatiosCard";
import {
  buildScorecard,
  extremeAreas,
  inflationByMonth,
  MIN_AREAS,
  type AreaId,
  type MetricDef,
  type MetricId,
  type Scorecard,
  type ScoredArea,
  type ScoredMetric,
} from "./scorecard";
import type { CompanySector } from "./sector";
import { useSectorName } from "./sector-ui";
import type { RatioKey } from "./types";
import { SectionCard, SectionEmpty, SectionError, SectionSkeleton } from "./ui";

const AREA_LABEL: Record<AreaId, StockKey> = {
  profitability: "score.profitability",
  growth: "score.growth",
  health: "score.health",
  valuation: "score.valuation",
};

const METRIC_LABEL: Record<MetricId, StockKey> = {
  roe: "ratios.roe",
  netMargin: "ratios.netMargin",
  revGrowth: "ratios.revenueGrowth",
  niGrowth: "ratios.netIncomeGrowth",
  current: "ratios.currentRatio",
  de: "ratios.debtToEquity",
  nde: "ratios.netDebtEbitda",
  pe: "stats.pe",
  pb: "stats.pb",
};

const PERCENT: ReadonlySet<MetricId> = new Set(["roe", "netMargin", "revGrowth", "niGrowth"]);

/** The multiples read as plain numbers, like the quote's F/K and PD/DD. */
function formatValue(id: MetricId, value: number): string {
  if (PERCENT.has(id)) return formatPercent(value, 1);
  return id === "pe" || id === "pb" ? formatNumber(value, 2) : formatMultiple(value, 2);
}

function formatCutoff(id: MetricId, value: number): string {
  if (PERCENT.has(id)) return formatPercent(value, 0);
  return formatNumber(value, Number.isInteger(value) ? 0 : 1);
}

/** What the figure says, in the company's own numbers; null when there is nothing to say. */
function useReading() {
  const { t } = useStockI18n();
  return (metric: ScoredMetric, card: Scorecard): string => {
    const { id, value, note, real } = metric;
    if (note) {
      return t(`score.read.${note}` as StockKey);
    }
    if (value == null) return t("score.noData");
    if (real != null && card.inflation) {
      return t(real < 0 ? "score.read.realDown" : "score.read.realUp", {
        v: formatPercent(Math.abs(real), 1),
        cpi: formatPercent(card.inflation.rate, 1),
      });
    }
    switch (id) {
      case "roe":
        return t(value < 0 ? "score.read.roeLoss" : "score.read.roe", { v: formatNumber(Math.abs(value), 1) });
      case "netMargin":
        return t(value < 0 ? "score.read.netMarginLoss" : "score.read.netMargin", { v: formatNumber(Math.abs(value), 1) });
      case "current":
        return t("score.read.current", { v: formatNumber(value, 2) });
      case "de":
        return t("score.read.de", { v: formatNumber(value, 2) });
      case "nde":
        return t("score.read.nde", { v: formatNumber(value, 2) });
      case "pe":
        return t("score.read.pe", { v: formatNumber(value, 2) });
      case "pb":
        return t("score.read.pb", { v: formatNumber(value, 2) });
      default:
        return "";
    }
  };
}

/** 1–5 points as five ticks and the figure. One colour: a mark is a position on a scale, not good or bad news. */
function Points({ score }: { score: number | null }) {
  const { t } = useStockI18n();
  if (score == null) {
    return (
      <span className="text-muted-foreground">
        <span aria-hidden>{EMPTY_VALUE}</span>
        <span className="sr-only">{t("score.noData")}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className="flex gap-0.5">
        {[1, 2, 3, 4, 5].map((step) => (
          <span key={step} className={cn("h-2.5 w-1 rounded-[1px]", step <= score ? "bg-foreground/75" : "bg-foreground/15")} />
        ))}
      </span>
      <span aria-hidden className="w-2 text-right font-mono text-xs font-semibold tabular-nums text-foreground">
        {score}
      </span>
      <span className="sr-only">{t("score.outOf", { score })}</span>
    </span>
  );
}

const FIGURE = "whitespace-nowrap pl-3 pt-2 text-right align-top font-mono text-xs leading-4 tabular-nums";
const HEAD = "pb-1.5 pl-3 text-right align-bottom text-2xs font-normal text-muted-foreground";

function AreaTable({
  area,
  index,
  card,
  ticker,
  sector,
  sectorPending,
  withPrevious,
  withSector,
}: {
  area: ScoredArea;
  index: number;
  card: Scorecard;
  ticker: string;
  sector: CompanySector | null;
  sectorPending: boolean;
  withPrevious: boolean;
  withSector: boolean;
}) {
  const { t } = useStockI18n();
  const reading = useReading();
  // The column names are written once per column of tables; screen readers get them in every table.
  const name = (text: string) => <span className={cn(index > 0 && "sr-only", index === 1 && "@3xl:not-sr-only")}>{text}</span>;
  return (
    <table className="w-full table-fixed border-collapse">
      <thead>
        <tr className="border-b border-border">
          <th scope="col" className="pb-1.5 text-left align-bottom text-xs font-semibold text-foreground">
            {t(AREA_LABEL[area.id])}
          </th>
          <th scope="col" className={cn(HEAD, "w-[4.75rem]")}>{name(ticker)}</th>
          {withPrevious ? <th scope="col" className={cn(HEAD, "hidden w-[4.75rem] @md:table-cell")}>{name(t("score.previous"))}</th> : null}
          {withSector ? <th scope="col" className={cn(HEAD, "hidden w-[4.75rem] @md:table-cell")}>{name(t("score.sector"))}</th> : null}
          <th scope="col" className={cn(HEAD, "w-[4.5rem]")}>
            <span className="sr-only">{t("score.points")}: </span>
            {area.score != null ? (
              <span className="font-mono text-xs font-semibold tabular-nums text-foreground">{formatNumber(area.score, 1)}</span>
            ) : (
              <span className="font-mono text-xs">{EMPTY_VALUE}</span>
            )}
          </th>
        </tr>
      </thead>
      {area.metrics.every((metric) => metric.value == null && metric.note == null) ? (
        <tbody>
          <tr>
            <td colSpan={3} className="py-2 text-2xs text-muted-foreground">{t("score.noData")}</td>
          </tr>
        </tbody>
      ) : (
        area.metrics.map((metric) => {
          const figure = (value: number | null | undefined) => (value == null ? EMPTY_VALUE : formatValue(metric.id, value));
          const median = sector?.metrics[metric.source]?.median;
          const context = [
            withPrevious && metric.previous != null ? `${t("score.previous")} ${figure(metric.previous)}` : null,
            withSector && median != null ? `${t("score.sector")} ${figure(median)}` : null,
          ].filter(Boolean);
          // Two rows per figure, so the sentence has the card's width under the numbers. Three
          // columns are always there; spanning the hidden ones would bring them back on a phone.
          return (
            <tbody key={metric.id} className="border-b border-border/40 last:border-0">
              <tr>
                <th scope="row" className="pt-2 text-left align-top text-xs font-normal leading-4 text-foreground">
                  {t(METRIC_LABEL[metric.id])}
                </th>
                <td className={cn(FIGURE, "font-semibold text-foreground")}>
                  {metric.note === "loss" ? <span className="font-sans font-normal">{t("score.lossMaking")}</span> : figure(metric.value)}
                </td>
                {withPrevious ? <td className={cn(FIGURE, "hidden text-muted-foreground @md:table-cell")}>{figure(metric.previous)}</td> : null}
                {withSector ? (
                  <td className={cn(FIGURE, "hidden text-muted-foreground @md:table-cell")}>
                    {sectorPending ? <Skeleton className="ml-auto h-3 w-10" /> : figure(median)}
                  </td>
                ) : null}
                <td className="whitespace-nowrap pl-3 pt-2 text-right align-top leading-4">
                  <Points score={metric.score} />
                </td>
              </tr>
              <tr>
                <td colSpan={3} className="pb-2 pt-0.5 text-2xs leading-4 text-muted-foreground">
                  {reading(metric, card)}
                  {context.length > 0 ? <span className="block tabular-nums @md:hidden">{context.join(" · ")}</span> : null}
                </td>
              </tr>
            </tbody>
          );
        })
      )}
    </table>
  );
}

const POINTS = [5, 4, 3, 2, 1] as const;

/** The scale of every figure, with the range the stock falls in marked. */
function Method({ card }: { card: Scorecard }) {
  const { t } = useStockI18n();
  const { t: tMini } = useMiniChartI18n();
  const range = (def: MetricDef, points: number) => {
    const higher = def.direction === "higher";
    if (points === 1) return `${higher ? "<" : ">"} ${formatCutoff(def.id, def.thresholds[3])}`;
    return `${higher ? "≥" : "≤"} ${formatCutoff(def.id, def.thresholds[5 - points])}`;
  };
  const formulaOf = (metric: ScoredMetric): RatioKey =>
    metric.source === "pe" ? "pe_ratio" : metric.source === "pb" ? "pb_ratio" : metric.source;
  return (
    <div className="mt-3 space-y-3 border-t border-border pt-3 text-2xs leading-relaxed text-muted-foreground">
      <p>{t("score.methodIntro")}</p>
      <div role="region" aria-label={t("score.metric")} tabIndex={0} className="overflow-x-auto overflow-y-hidden scrollbar-thin focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring">
        <table className="w-full min-w-[30rem] border-collapse text-left">
          <thead>
            <tr className="border-b border-border">
              <th scope="col" className="py-1.5 pr-3 font-normal">{t("score.metric")}</th>
              {POINTS.map((points) => (
                <th key={points} scope="col" className="w-14 px-1 py-1.5 text-right font-normal">
                  <span className="sr-only">{t("score.points")} </span>
                  {points}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {card.areas.flatMap((area) =>
              area.metrics.map((metric) => (
                <tr key={metric.id} className="border-b border-border/40 last:border-0">
                  <th scope="row" className="py-1.5 pr-3 align-top font-normal">
                    <span className="block text-foreground">
                      {t(METRIC_LABEL[metric.id])}
                      {metric.basis === "real" ? <span className="text-muted-foreground"> ({t("score.realSuffix")})</span> : null}
                    </span>
                    <span className="block">{tMini(RATIO_FORMULA_KEY[formulaOf(metric)])}</span>
                  </th>
                  {POINTS.map((points) => {
                    const active = metric.score === points;
                    return (
                      <td
                        key={points}
                        aria-current={active || undefined}
                        className={cn(
                          "whitespace-nowrap px-1 py-1.5 text-right align-top font-mono tabular-nums",
                          active && "bg-foreground/[0.08] font-semibold text-foreground",
                        )}
                      >
                        {range(metric, points)}
                      </td>
                    );
                  })}
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
      {card.inflation ? (
        <p>{t("score.methodGrowth", { month: card.inflation.month, cpi: formatPercent(card.inflation.rate, 1) })}</p>
      ) : null}
      <p>{t("score.methodValuation")}</p>
    </div>
  );
}

/** "2026/09" → "2025/09", fiscal year "2025" → "2024". */
const yearBefore = (label: string) => label.replace(/^\d{4}/, (year) => String(Number(year) - 1));

/**
 * "Şirket analiz karnesi": nine figures in four areas, each with what it means in
 * the company's own numbers, a year ago, the sector median and 1–5 points on a
 * fixed scale (rules in scorecard.ts). It describes the company, so the daily
 * buy/sell signal is not part of it; that has its own card.
 *
 * A bank has four figures instead of nine. Beside taller cards that left the
 * lower third of its card blank, so there the scale starts open; `compact` (a
 * column where nothing is taller) and one-column screens keep it closed.
 */
export function FinancialHealthScorecard({ ticker, compact = false }: { ticker: string; compact?: boolean }) {
  const { t } = useStockI18n();
  const periodLabel = usePeriodLabel();
  // Null until the visitor opens or closes the scale.
  const [methodChoice, setMethodChoice] = useState<boolean | null>(null);
  const sideBySide = useMediaQuery("(min-width: 64rem)");
  const methodId = useId();
  const ratiosQ = useRatios(ticker);
  // F/K and PD/DD come from the quote's source (consolidated, current), so the page shows
  // one of each; the computed ones are only a fallback.
  const fastQ = useFastInfo(ticker);
  const lossMaking = useLossMaking(ticker);
  const inflationQ = useQuery(inflationQuery());
  const sectorQ = useCompanySector(ticker);
  const sector = sectorQ.data ?? null;
  const sectorName = useSectorName(sector);

  const ratios = ratiosQ.data;
  const card = buildScorecard({
    ratios,
    // A loss over the last 12 months outranks a P/E computed from the last (profitable) annual report.
    marketPe: lossMaking ? 0 : fastQ.data?.pe,
    marketPb: fastQ.data?.pb,
    inflation: inflationByMonth(inflationQ.data?.tufe_history),
  });
  const showMethod = methodChoice ?? (card.financial && sideBySide && !compact);
  // Without a trailing P/E the sector data says whether that is a loss; waiting keeps the mark from changing.
  const noTrailingPe = fastQ.data?.pe == null || ratios?.periods.pe_ratio?.ttm === false;
  const lossUnknown = fastQ.isSuccess && noTrailingPe && sectorQ.isPending;
  const pending = ratiosQ.isPending || fastQ.isPending || inflationQ.isPending || lossUnknown;
  const failed = !pending && ratiosQ.isError && !ratios;
  const ready = !pending && !failed && card.scoredAreas > 0;

  const areas = card.areas.filter((area) => area.metrics.length > 0);
  const metrics = areas.flatMap((area) => area.metrics);
  const withPrevious = metrics.some((metric) => metric.previous != null);
  const withSector = sectorQ.isPending || metrics.some((metric) => sector?.metrics[metric.source]?.median != null);
  const mainPeriod = ratios?.mainPeriod ?? null;
  const extremes = extremeAreas(card);
  const areaList = (list: ScoredArea[]) =>
    `${list.map((area) => t(AREA_LABEL[area.id])).join(", ")} (${formatNumber(list[0].score, 1)})`;

  return (
    <SectionCard
      title={t("score.title")}
      actions={
        ready && mainPeriod ? <span className="text-2xs tabular-nums text-muted-foreground">{periodLabel(mainPeriod)}</span> : null
      }
      footer={
        ready ? (
          <>
            {[
              t("score.footerSources"),
              withPrevious && mainPeriod ? t("score.footerPrevious", { period: yearBefore(mainPeriod.label) }) : null,
              sector && sectorName && withSector ? t("score.footerSector", { sector: sectorName, count: sector.size }) : null,
            ]
              .filter(Boolean)
              .join(" ")}
            <ApiDataMeta path={`/fundamentals/${ticker}/live-ratios`} className="mt-1" />
          </>
        ) : undefined
      }
    >
      {pending ? (
        <SectionSkeleton rows={9} />
      ) : failed ? (
        <SectionError error={ratiosQ.error} onRetry={ratiosQ.refetch} />
      ) : !ready ? (
        <SectionEmpty message={t("score.empty")} />
      ) : (
        <>
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
            {card.overall != null ? (
              <p className="text-xs text-muted-foreground">
                {t("score.overall")}{" "}
                <span className="ml-1 font-mono text-xl font-semibold tabular-nums text-foreground">{formatNumber(card.overall, 1)}</span>
                <span className="font-mono text-xs"> / 5</span>
              </p>
            ) : (
              <p className="text-xs leading-relaxed text-muted-foreground">
                {t("score.tooFewAreas", { min: MIN_AREAS, count: card.scoredAreas })}
              </p>
            )}
            {card.overall != null && extremes ? (
              <p className="text-xs text-muted-foreground">
                {t("score.extremes", { best: areaList(extremes.best), worst: areaList(extremes.worst) })}
              </p>
            ) : null}
          </div>
          <div className="mt-4 grid items-start gap-x-10 gap-y-4 @3xl:grid-cols-2">
            {areas.map((area, index) => (
              <AreaTable
                key={area.id}
                area={area}
                index={index}
                card={card}
                ticker={ticker}
                sector={sector}
                sectorPending={sectorQ.isPending}
                withPrevious={withPrevious}
                withSector={withSector}
              />
            ))}
          </div>
          {card.financial ? <p className="mt-3 text-2xs leading-relaxed text-muted-foreground">{t("score.financialNote")}</p> : null}
          <Button
            variant="link"
            aria-expanded={showMethod}
            aria-controls={methodId}
            onClick={() => setMethodChoice(!showMethod)}
            className="mt-3 text-xs"
          >
            {t("score.howCalculated")}
            <ChevronDown aria-hidden className={cn("size-3.5 motion-turn", showMethod && "rotate-180")} />
          </Button>
          <div id={methodId}>{showMethod ? <Method card={card} /> : null}</div>
        </>
      )}
    </SectionCard>
  );
}
