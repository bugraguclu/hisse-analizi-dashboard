import React, { useState } from "react";
import { Alert, Linking, Pressable, StyleSheet, Text, View } from "react-native";
import { groupByDay, type NewsCopy, type NewsItem } from "../../dashboard/src/components/news/model.ts";
import { newsCopyTime, newsDayTitle } from "../lib/newsApi";
import { openAppPath } from "../lib/openAppPath";
import { FontSize, Spacing, useThemeColors } from "../lib/theme";
import { haptic, Icon } from "./ui";

export interface NewsListProps {
  /** Newest first, as `parseNews` returns them. */
  items: readonly NewsItem[];
  /** Called instead of opening the article in the browser. */
  onOpen?: (item: NewsItem) => void;
  /** The page's own ticker: not repeated as a chip on every row. */
  hideTicker?: string;
}

/** Tickers shown on one story; market-wide stories can list dozens. */
const MAX_TICKERS = 4;

function openArticle(url: string) {
  void Linking.openURL(url).catch(() => {
    Alert.alert("Bağlantı açılamadı", "Haber tarayıcıda açılamadı.");
  });
}

function CopyRow({ copy, story }: { copy: NewsCopy; story: NewsItem }) {
  const colors = useThemeColors();
  const { url } = copy;
  const meta = [copy.source, newsCopyTime(copy, story)].filter(Boolean).join(" · ");
  return (
    <Pressable
      onPress={url ? () => openArticle(url) : undefined}
      accessibilityRole={url ? "link" : "text"}
      accessibilityLabel={[copy.title, meta].filter(Boolean).join(", ")}
      accessibilityHint={url ? "Haberi tarayıcıda açar" : undefined}
      style={({ pressed }) => [styles.copy, { opacity: pressed && url ? 0.6 : 1 }]}
    >
      {meta ? <Text style={{ color: colors.textMuted, fontSize: FontSize.xs }}>{meta}</Text> : null}
      <Text style={{ color: colors.textSecondary, fontSize: FontSize.sm, lineHeight: 18 }}>{copy.title}</Text>
    </Pressable>
  );
}

function NewsRow({
  item,
  isLast,
  onOpen,
  hideTicker,
}: {
  item: NewsItem;
  isLast: boolean;
  onOpen?: (item: NewsItem) => void;
  hideTicker?: string;
}) {
  const colors = useThemeColors();
  const [open, setOpen] = useState(false);
  const { url } = item;
  const press = onOpen ? () => onOpen(item) : url ? () => openArticle(url) : undefined;
  const meta = [newsCopyTime(item, item), item.source].filter(Boolean).join(" · ");
  const tickers = item.tickers.filter((ticker) => ticker !== hideTicker).slice(0, MAX_TICKERS);
  const hasActions = item.also.length > 0 || tickers.length > 0;

  return (
    <View
      style={[
        styles.row,
        !hasActions ? { paddingBottom: Spacing.sm } : null,
        !isLast ? { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.separator } : null,
      ]}
    >
      <Pressable
        onPress={press}
        accessibilityRole={press ? "link" : "text"}
        accessibilityLabel={[item.title, meta].filter(Boolean).join(", ")}
        accessibilityHint={press && !onOpen ? "Haberi tarayıcıda açar" : undefined}
        style={({ pressed }) => [styles.story, { opacity: pressed && press ? 0.6 : 1 }]}
      >
        {meta ? (
          <Text style={{ color: colors.textMuted, fontSize: FontSize.xs, fontVariant: ["tabular-nums"] }}>{meta}</Text>
        ) : null}
        <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, lineHeight: 20 }}>{item.title}</Text>
      </Pressable>

      {hasActions ? (
        <View style={styles.actions}>
          {tickers.map((ticker) => (
            <Pressable
              key={ticker}
              onPress={() => openAppPath(`/hisse/${encodeURIComponent(ticker)}`)}
              accessibilityRole="link"
              accessibilityLabel={`${ticker} hisse sayfası`}
              style={({ pressed }) => [styles.target, { opacity: pressed ? 0.6 : 1 }]}
            >
              <View style={[styles.ticker, { backgroundColor: colors.fill }]}>
                <Text style={{ color: colors.textPrimary, fontSize: FontSize.xs, fontWeight: "600" }}>{ticker}</Text>
              </View>
            </Pressable>
          ))}
          {item.also.length > 0 ? (
            <Pressable
              onPress={() => {
                haptic.selection();
                setOpen((value) => !value);
              }}
              accessibilityRole="button"
              accessibilityLabel={`Aynı haberi veren ${item.also.length} kaynak daha`}
              accessibilityState={{ expanded: open }}
              style={({ pressed }) => [styles.target, styles.more, { opacity: pressed ? 0.6 : 1 }]}
            >
              <Text style={{ color: colors.accent, fontSize: FontSize.xs, fontWeight: "600" }}>
                +{item.also.length} kaynak
              </Text>
              <Icon name={open ? "chevron.up" : "chevron.down"} size={10} color={colors.accent} weight="semibold" />
            </Pressable>
          ) : null}
        </View>
      ) : null}

      {open ? (
        <View style={[styles.copies, { borderLeftColor: colors.border }]}>
          {item.also.map((copy, index) => (
            <CopyRow key={copy.url ?? `${copy.title}-${index}`} copy={copy} story={item} />
          ))}
        </View>
      ) : null}
    </View>
  );
}

/** Stories under day headings; other outlets' copies of a story sit behind "+N kaynak". Draws no card of its own. */
export function NewsList({ items, onOpen, hideTicker }: NewsListProps): React.ReactElement | null {
  const colors = useThemeColors();
  if (items.length === 0) return null;
  const now = Date.now();
  return (
    <View>
      {groupByDay(items).map((day) => (
        <View key={day.key || "undated"}>
          <Text
            accessibilityRole="header"
            style={[styles.day, { color: colors.textMuted, backgroundColor: colors.bgSecondary }]}
          >
            {newsDayTitle(day.key, now)}
          </Text>
          {day.items.map((item, index) => (
            <NewsRow
              key={item.url ?? `${item.title}-${index}`}
              item={item}
              isLast={index === day.items.length - 1}
              onOpen={onOpen}
              hideTicker={hideTicker}
            />
          ))}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  day: {
    fontSize: FontSize.xs,
    fontWeight: "600",
    paddingHorizontal: Spacing.lg,
    paddingVertical: 6,
  },
  row: { paddingHorizontal: Spacing.lg },
  story: { minHeight: 44, justifyContent: "center", gap: 3, paddingTop: Spacing.md, paddingBottom: Spacing.xs },
  actions: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: Spacing.sm },
  target: { minHeight: 44, minWidth: 44, justifyContent: "center" },
  ticker: { alignSelf: "flex-start", borderRadius: 6, paddingHorizontal: Spacing.sm, paddingVertical: 4 },
  more: { flexDirection: "row", alignItems: "center", gap: 4 },
  copies: { borderLeftWidth: 2, paddingLeft: Spacing.md, marginBottom: Spacing.md },
  copy: { minHeight: 44, justifyContent: "center", gap: 2, paddingVertical: Spacing.xs },
});
