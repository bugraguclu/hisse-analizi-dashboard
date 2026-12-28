import React, { useEffect, useMemo, useRef, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { SymbolSearchResult } from "../../dashboard/src/types/index.ts";
import { ErrorCard } from "../components/StatusViews";
import { Card, ChangePill, Icon, ListRow, SkeletonRows, trUpper } from "../components/ui";
import { useAppContext } from "../contexts/AppContext";
import { mobileApi } from "../lib/api";
import { normalizeTicker } from "../lib/externalLinking";
import { formatPrice, formatSignedPercent } from "../lib/format";
import { describeApiFailure, isAbortError, RequestGuard } from "../lib/requestState";
import type { ScreenerStockRow } from "../lib/screener";
import { searchLocal, type SearchHit, type StockHit } from "../lib/searchHits";
import { BorderRadius, FontSize, Spacing, Type, useThemeColors, MaxFontScale } from "../lib/theme";
import { useMarketUniverse } from "../lib/useMarketUniverse";
import { useStockActions } from "../lib/useStockActions";
import { SEARCH_PAUSE_MS } from "../lib/timing";

const POPULAR = ["THYAO", "GARAN", "AKBNK", "ASELS", "EREGL", "TUPRS", "KCHOL", "SISE"] as const;

export default function SearchModalScreen() {
  const params = useLocalSearchParams<{ q?: string }>();
  const router = useRouter();
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const { watchlists } = useAppContext();
  const universe = useMarketUniverse();
  const stockActions = useStockActions();
  const [query, setQuery] = useState(params.q ?? "");
  const [remoteResults, setRemoteResults] = useState<SymbolSearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const guardRef = useRef(new RequestGuard());

  const trimmed = query.trim();

  // Local, instant matches: the quote board (all BIST shares) and the index pages.
  const localHits = useMemo(
    () => searchLocal(trimmed, (universe.data?.rows ?? []) as ScreenerStockRow[]),
    [trimmed, universe.data?.rows],
  );
  const hasLocalStock = localHits.some((hit) => hit.kind === "stock");

  // Remote search only fills in when the local board has no share (offline cache, new listings).
  const needRemote = trimmed.length >= 2 && !hasLocalStock && universe.status !== "loading";

  useEffect(() => {
    const guard = guardRef.current;
    if (!needRemote) {
      guard.cancel();
      setRemoteResults([]);
      setLoading(false);
      setError(null);
      return;
    }

    // Results of the previous text must not be listed, or opened with Return, for this one.
    setRemoteResults([]);
    setLoading(true);
    setError(null);
    const timer = setTimeout(() => {
      const { token, signal } = guard.begin(trimmed);
      void mobileApi
        .searchSymbols(trimmed, signal)
        .then((res) => {
          if (!guard.isCurrent(token, trimmed)) return;
          setRemoteResults(res.results ?? []);
          setLoading(false);
        })
        .catch((err) => {
          if (isAbortError(err) || !guard.isCurrent(token, trimmed)) return;
          setError(describeApiFailure(err).message);
          setRemoteResults([]);
          setLoading(false);
        });
    }, SEARCH_PAUSE_MS);

    return () => {
      clearTimeout(timer);
      guard.cancel();
    };
  }, [needRemote, trimmed]);

  const remoteHits = useMemo<StockHit[]>(
    () =>
      remoteResults
        .map((item): StockHit | null => {
          const code = normalizeTicker(item.symbol ?? item.ticker ?? "");
          return code ? { kind: "stock", code, name: item.name ?? item.description ?? null, row: universe.bySymbol.get(code) } : null;
        })
        .filter((h): h is StockHit => h !== null)
        .slice(0, 20),
    [remoteResults, universe.bySymbol],
  );

  const watchSet = useMemo(() => new Set(watchlists[0]?.tickers ?? []), [watchlists]);

  const suggestions = useMemo<StockHit[]>(() => {
    const seen = new Set<string>();
    const list: StockHit[] = [];
    for (const code of [...(watchlists[0]?.tickers ?? []), ...POPULAR]) {
      if (seen.has(code)) continue;
      seen.add(code);
      const row = universe.bySymbol.get(code);
      list.push({ kind: "stock", code, name: row?.name ?? null, row });
    }
    return list.slice(0, 10);
  }, [universe.bySymbol, watchlists]);

  const openTicker = (raw: string) => {
    const ticker = normalizeTicker(raw);
    if (!ticker) return;
    router.replace(`/stock/${ticker}` as never);
  };

  const openHit = (hit: SearchHit) => {
    if (hit.kind === "index") router.replace(`/endeks/${hit.slug}` as never);
    else openTicker(hit.code);
  };

  const hits: SearchHit[] = needRemote ? [...localHits, ...remoteHits] : localHits;
  const submit = () => {
    if (hits[0]) openHit(hits[0]);
    // Without the share list a typed code cannot be checked, so it is opened as it is.
    else if (!universe.data) openTicker(query);
  };
  const showingSuggestions = trimmed.length === 0;
  const list: SearchHit[] = showingSuggestions ? suggestions : hits;

  return (
    <View
      // A flattened root makes the sheet stretch the list over the search field.
      collapsable={false}
      style={[
        styles.container,
        {
          backgroundColor: colors.bgPrimary,
          paddingTop: Spacing.lg,
          paddingBottom: Math.max(insets.bottom, Spacing.lg),
        },
      ]}
    >
      <View style={styles.searchRow}>
        <View style={[styles.inputWrap, { backgroundColor: colors.fill }]}>
          <Icon name="magnifyingglass" size={15} color={colors.textMuted} weight="semibold" />
          <TextInput
            value={query}
            onChangeText={setQuery}
            autoFocus
            autoCapitalize="characters"
            autoCorrect={false}
            returnKeyType="search"
            onSubmitEditing={submit}
            placeholder="Hisse kodu, şirket veya endeks"
            placeholderTextColor={colors.textMuted}
            maxFontSizeMultiplier={MaxFontScale.control}
            style={[styles.input, { color: colors.textPrimary }]}
            accessibilityLabel="Hisse, şirket veya endeks ara"
          />
          {query ? (
            <Pressable onPress={() => setQuery("")} hitSlop={8} accessibilityRole="button" accessibilityLabel="Aramayı temizle">
              <Icon name="xmark.circle.fill" size={16} color={colors.textMuted} />
            </Pressable>
          ) : null}
        </View>
        <Pressable onPress={() => router.back()} accessibilityRole="button" hitSlop={8}>
          <Text maxFontSizeMultiplier={MaxFontScale.control} style={{ color: colors.accent, fontSize: FontSize.md }}>Vazgeç</Text>
        </Pressable>
      </View>

      <ScrollView contentContainerStyle={styles.list} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag">
        <Text style={[Type.overline, { color: colors.textMuted, marginLeft: 2 }]}>
          {trUpper(showingSuggestions ? (watchSet.size > 0 ? "Takip listen ve popüler" : "Popüler") : `${hits.length} sonuç`)}
        </Text>

        {!showingSuggestions && hits.length === 0 && (loading || (universe.status === "loading" && !universe.data)) ? (
          <Card padded={false}>
            <SkeletonRows count={4} />
          </Card>
        ) : !showingSuggestions && error && hits.length === 0 ? (
          <ErrorCard title="Arama yapılamadı" message={error} />
        ) : list.length === 0 ? (
          <View style={styles.noResult}>
            <Icon name="magnifyingglass" size={28} color={colors.textMuted} />
            <Text style={[Type.headline, { color: colors.textPrimary }]}>Sonuç yok</Text>
            <Text style={{ color: colors.textMuted, fontSize: FontSize.sm, textAlign: "center" }}>
              “{trimmed}” ile eşleşen BIST şirketi veya endeksi bulunamadı. Kodu veya adı kontrol edin.
            </Text>
          </View>
        ) : (
          <Card padded={false}>
            {list.map((hit, i) => (
              <ListRow
                key={hit.code}
                title={hit.code}
                subtitle={hit.name}
                onPress={() => openHit(hit)}
                onLongPress={
                  hit.kind === "stock"
                    ? () =>
                        stockActions(hit.code, { name: hit.name, price: hit.row?.close, changePct: hit.row?.change_pct })
                    : undefined
                }
                isLast={i === list.length - 1}
                accessibilityLabel={hit.kind === "index" ? `${hit.name} endeksini aç` : `${hit.code} ${hit.name ?? ""} analizini aç${hit.row ? `, ${formatPrice(hit.row.close)}, ${formatSignedPercent(hit.row.change_pct)}` : ""}`}
                trailing={
                  hit.kind === "index" ? (
                    <Text style={{ color: colors.textMuted, fontSize: FontSize.xs }}>Endeks</Text>
                  ) : hit.row ? (
                    <View style={styles.trailing}>
                      <Text maxFontSizeMultiplier={MaxFontScale.title} style={[Type.number, { color: colors.textPrimary, fontSize: FontSize.sm, fontWeight: "600" }]}>
                        {formatPrice(hit.row.close)}
                      </Text>
                      <ChangePill value={hit.row.change_pct} size="sm" />
                    </View>
                  ) : watchSet.has(hit.code) ? (
                    <Icon name="star.fill" size={13} color={colors.warn} />
                  ) : null
                }
              />
            ))}
          </Card>
        )}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, paddingHorizontal: Spacing.lg, gap: Spacing.md },
  searchRow: { flexDirection: "row", alignItems: "center", gap: Spacing.md },
  inputWrap: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    height: 40,
    paddingHorizontal: Spacing.md,
    borderRadius: BorderRadius.md,
  },
  input: { flex: 1, fontSize: FontSize.md, paddingVertical: 0 },
  list: { gap: Spacing.sm, paddingBottom: Spacing.xxl },
  trailing: { alignItems: "flex-end", gap: 4 },
  noResult: { alignItems: "center", gap: Spacing.sm, paddingVertical: Spacing.xxl, paddingHorizontal: Spacing.lg },
});
