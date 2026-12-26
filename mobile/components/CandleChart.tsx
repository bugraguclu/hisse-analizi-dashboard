import React, { useMemo, useState } from "react";
import {
  type GestureResponderEvent,
  type LayoutChangeEvent,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from "react-native";
import {
  buildCandles,
  buildCandleShapes,
  buildCloseLine,
  candleAxisLabels,
  candleBodyWidth,
  candleCenterX,
  candleDateLabel,
  candleDomain,
  candleIndexAt,
  candleNotes,
  candleSpanLabel,
  describeCandles,
  formatCandlePrice,
  isComplete,
  isRising,
  maxCandlesForWidth,
  maxVolume,
  volumeBarHeight,
  type Candle,
} from "../lib/candles";
import { formatCompactCount, formatNumber } from "../lib/format";
import { projectY, type YDomain } from "../lib/indicators";
import type { ChartBar } from "../lib/stockParsers";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../lib/theme";
import { EmptyCard } from "./StatusViews";

export interface CandleChartProps {
  /** Every bar of the selected period, oldest first; open/high/low/volume can be null. */
  bars: ChartBar[];
  /** Plot height in points, volume strip included; the readout and dates come on top. */
  height?: number;
}

const VOLUME_RATIO = 0.22;
const PANE_GAP = 10;
const LINE_WIDTH = 2;
/** The axis column has a fixed width, so its text grows only a little with Dynamic Type. */
const AXIS_FONT_SCALE = 1.2;
/** Narrowest price column at the default text size; four fit on a 320pt screen. */
const READOUT_COLUMN = 54;
/** Used for the text around the plot until the first layout reports the real width. */
const FALLBACK_WIDTH = 290;

/** Candles with a volume strip and a touch readout, drawn with plain views. */
export function CandleChart({ bars, height = 230 }: CandleChartProps): React.ReactElement {
  const colors = useThemeColors();
  const [plotWidth, setPlotWidth] = useState(0);
  const [activeIndex, setActiveIndex] = useState<number | null>(null);

  const maxCandles = maxCandlesForWidth(plotWidth > 0 ? plotWidth : FALLBACK_WIDTH);
  const set = useMemo(() => buildCandles(bars, maxCandles), [bars, maxCandles]);
  const { candles, barsPerCandle, unit } = set;
  const domain = useMemo(() => candleDomain(candles), [candles]);
  const volumeMax = useMemo(() => maxVolume(candles), [candles]);
  const axisLabels = useMemo(() => candleAxisLabels(candles, unit), [candles, unit]);
  const summary = useMemo(() => describeCandles(set), [set]);
  const hasCandles = candles.some(isComplete);

  if (!domain || candles.length === 0 || (!hasCandles && candles.length < 2)) {
    return <EmptyCard title="Grafik verisi yok" message="Seçilen dönem için yeterli fiyat geçmişi bulunamadı." />;
  }

  const volumeHeight = volumeMax === null ? 0 : Math.round(height * VOLUME_RATIO);
  const priceHeight = volumeMax === null ? height : height - volumeHeight - PANE_GAP;

  const scrubbing = activeIndex !== null && activeIndex < candles.length;
  const shownIndex = scrubbing ? activeIndex : candles.length - 1;
  const shown = candles[shownIndex];
  const shownX = candleCenterX(shownIndex, candles.length, plotWidth);
  const axisDecimals = domain.max >= 1000 ? 0 : domain.max < 1 ? 4 : 2;

  const notes = candleNotes(candles);
  if (barsPerCandle > 1) {
    notes.unshift(`${hasCandles ? "Mum" : "Nokta"} başına ${candleSpanLabel(barsPerCandle, unit)}.`);
  }

  const handleLayout = (e: LayoutChangeEvent) => {
    const width = Math.floor(e.nativeEvent.layout.width);
    if (width > 0 && width !== plotWidth) setPlotWidth(width);
  };
  const handleTouch = (e: GestureResponderEvent) => {
    setActiveIndex(candleIndexAt(e.nativeEvent.locationX, candles.length, plotWidth));
  };
  const endTouch = () => setActiveIndex(null);

  return (
    <View style={styles.wrapper}>
      <View style={styles.wrapper} accessible accessibilityRole="image" accessibilityLabel={summary}>
        {/* The latest candle shows when idle, so the plot does not jump when a touch starts. */}
        <View style={styles.readout}>
          <Text style={[styles.date, { color: scrubbing ? colors.textPrimary : colors.textSecondary }]}>
            {candleDateLabel(shown, unit)}
          </Text>
          <View style={styles.columns}>
            <ReadoutValue label="Açılış" value={formatCandlePrice(shown.open)} />
            <ReadoutValue label="Yüksek" value={formatCandlePrice(shown.high)} />
            <ReadoutValue label="Düşük" value={formatCandlePrice(shown.low)} />
            <ReadoutValue
              label="Kapanış"
              value={formatCandlePrice(shown.close)}
              color={isComplete(shown) ? (isRising(shown) ? colors.up : colors.down) : undefined}
            />
          </View>
          <Text style={[styles.value, { color: colors.textMuted }]}>
            Hacim (lot){" "}
            <Text style={[styles.valueStrong, { color: colors.textPrimary }]}>{formatCompactCount(shown.volume)}</Text>
          </Text>
        </View>

        <View style={styles.plotRow}>
          <View style={[styles.yAxis, { height }]}>
            <View style={[styles.yAxisPane, { height: priceHeight }]}>
              {[domain.max, (domain.max + domain.min) / 2, domain.min].map((value, i) => (
                <AxisLabel key={i}>{formatNumber(value, axisDecimals)}</AxisLabel>
              ))}
            </View>
            {volumeMax !== null ? (
              <View style={[styles.yAxisPane, { height: volumeHeight }]}>
                <AxisLabel>{formatCompactCount(volumeMax)}</AxisLabel>
              </View>
            ) : null}
          </View>

          <View
            style={[styles.plotArea, { height }]}
            onLayout={handleLayout}
            onStartShouldSetResponder={() => true}
            onMoveShouldSetResponder={() => true}
            onResponderGrant={handleTouch}
            onResponderMove={handleTouch}
            onResponderRelease={endTouch}
            onResponderTerminate={endTouch}
          >
            {plotWidth > 0 ? (
              <CandleMarks
                candles={candles}
                domain={domain}
                volumeMax={volumeMax}
                width={plotWidth}
                priceHeight={priceHeight}
                volumeHeight={volumeHeight}
              />
            ) : null}
            {plotWidth > 0 && scrubbing ? (
              <>
                <View
                  pointerEvents="none"
                  style={[styles.crosshair, { left: shownX - 0.5, height, backgroundColor: colors.textMuted }]}
                />
                <View
                  pointerEvents="none"
                  style={[
                    styles.crosshairDot,
                    {
                      left: shownX - 4,
                      top: projectY(shown.close, domain, priceHeight) - 4,
                      backgroundColor: colors.accent,
                      borderColor: colors.bgCard,
                    },
                  ]}
                />
              </>
            ) : null}
          </View>
        </View>

        <View style={styles.xAxis}>
          {axisLabels.map((label, i) => (
            <AxisLabel key={i}>{label}</AxisLabel>
          ))}
        </View>
      </View>

      {notes.length > 0 ? <Text style={[styles.note, { color: colors.textMuted }]}>{notes.join(" ")}</Text> : null}
    </View>
  );
}

/** Equal columns, so the figures do not shift while scrubbing; large text wraps to two rows. */
function ReadoutValue({ label, value, color }: { label: string; value: string; color?: string }) {
  const colors = useThemeColors();
  const { fontScale } = useWindowDimensions();
  return (
    <View style={[styles.column, { minWidth: READOUT_COLUMN * fontScale }]}>
      <Text style={[styles.value, { color: colors.textMuted }]}>{label}</Text>
      <Text style={[styles.value, styles.valueStrong, { color: color ?? colors.textPrimary }]}>{value}</Text>
    </View>
  );
}

function AxisLabel({ children }: { children: string }) {
  const colors = useThemeColors();
  return (
    <Text
      style={[styles.axisLabel, { color: colors.textMuted }]}
      numberOfLines={1}
      adjustsFontSizeToFit
      maxFontSizeMultiplier={AXIS_FONT_SCALE}
    >
      {children}
    </Text>
  );
}

interface CandleMarksProps {
  candles: readonly Candle[];
  domain: YDomain;
  volumeMax: number | null;
  width: number;
  priceHeight: number;
  volumeHeight: number;
}

/** Memoized: a scrub moves only the crosshair and must not redraw a few hundred views. */
const CandleMarks = React.memo(function CandleMarks({
  candles,
  domain,
  volumeMax,
  width,
  priceHeight,
  volumeHeight,
}: CandleMarksProps) {
  const colors = useThemeColors();
  const bodyWidth = candleBodyWidth(candles.length, width);
  const wickWidth = Math.min(1, bodyWidth);

  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {[0, priceHeight / 2, priceHeight - 1].map((top) => (
        <View key={top} style={[styles.gridLine, { top, backgroundColor: colors.border }]} />
      ))}

      {buildCloseLine(candles, domain, width, priceHeight, LINE_WIDTH).map((segment) => (
        <View
          key={`line-${segment.key}`}
          style={[
            styles.mark,
            {
              left: segment.left,
              top: segment.top,
              width: segment.width,
              height: LINE_WIDTH,
              borderRadius: LINE_WIDTH / 2,
              backgroundColor: colors.accent,
              transform: [{ rotate: `${segment.angleRad}rad` }],
            },
          ]}
        />
      ))}

      {buildCandleShapes(candles, domain, width, priceHeight).map((shape) => {
        const backgroundColor = shape.rising ? colors.up : colors.down;
        return (
          <React.Fragment key={`candle-${shape.index}`}>
            <View
              style={[
                styles.mark,
                {
                  left: shape.centerX - wickWidth / 2,
                  top: shape.wickTop,
                  width: wickWidth,
                  height: shape.wickHeight,
                  backgroundColor,
                },
              ]}
            />
            <View
              style={[
                styles.mark,
                {
                  left: shape.centerX - bodyWidth / 2,
                  top: shape.bodyTop,
                  width: bodyWidth,
                  height: shape.bodyHeight,
                  backgroundColor,
                },
              ]}
            />
          </React.Fragment>
        );
      })}

      {volumeMax !== null ? (
        <>
          <View style={[styles.gridLine, { bottom: 0, backgroundColor: colors.border }]} />
          {candles.map((candle, index) => {
            const barHeight = volumeBarHeight(candle.volume, volumeMax, volumeHeight);
            if (barHeight === 0) return null;
            const tone = isComplete(candle) ? (isRising(candle) ? colors.up : colors.down) : colors.textMuted;
            return (
              <View
                key={`volume-${index}`}
                style={[
                  styles.mark,
                  styles.volumeBar,
                  {
                    left: candleCenterX(index, candles.length, width) - bodyWidth / 2,
                    width: bodyWidth,
                    height: barHeight,
                    backgroundColor: tone,
                  },
                ]}
              />
            );
          })}
        </>
      ) : null}
    </View>
  );
});

const styles = StyleSheet.create({
  wrapper: { gap: Spacing.xs },
  readout: { gap: Spacing.xs },
  columns: { flexDirection: "row", flexWrap: "wrap", columnGap: Spacing.sm, rowGap: 2 },
  column: { flexGrow: 1, flexBasis: 0 },
  date: { fontSize: FontSize.xs, fontWeight: "700", fontVariant: ["tabular-nums"] },
  value: { fontSize: FontSize.xs, fontVariant: ["tabular-nums"] },
  valueStrong: { fontWeight: "600" },
  plotRow: { flexDirection: "row", gap: Spacing.xs },
  yAxis: { width: 50, justifyContent: "space-between" },
  yAxisPane: { justifyContent: "space-between", alignItems: "flex-end" },
  axisLabel: { fontSize: 10, fontVariant: ["tabular-nums"] },
  plotArea: { flex: 1, overflow: "hidden", borderRadius: BorderRadius.sm },
  gridLine: { position: "absolute", left: 0, right: 0, height: StyleSheet.hairlineWidth, opacity: 0.7 },
  mark: { position: "absolute" },
  volumeBar: { bottom: 0, opacity: 0.45 },
  crosshair: { position: "absolute", top: 0, width: 1, opacity: 0.6 },
  crosshairDot: { position: "absolute", width: 8, height: 8, borderRadius: 4, borderWidth: 1.5 },
  xAxis: { flexDirection: "row", justifyContent: "space-between", paddingLeft: 54 },
  note: { fontSize: 11 },
});
