import React from "react";
import { useRouter } from "expo-router";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, useWindowDimensions, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { BorderRadius, FontSize, Spacing, Type, useThemeColors, MaxFontScale } from "../../lib/theme";
import BottomSheetModal from "../BottomSheetModal";
import { SheetScrollView } from "../SwipeDismissSheet";
import { Icon, IconButton, Touchable, trUpper, type IconName } from "../ui";

/** Like `StackHeader`, with a title that wraps: many sector names do not fit on one line. */
export function DiscoveryHeader({ title, eyebrow, lead }: { title: string; eyebrow?: string; lead: string }) {
  const colors = useThemeColors();
  const router = useRouter();
  return (
    <View style={styles.header}>
      <View style={styles.backRow}>
        <IconButton
          icon="chevron.left"
          label="Geri"
          onPress={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)/markets" as never))}
        />
      </View>
      <View style={styles.titles}>
        {eyebrow ? <Text style={[Type.overline, { color: colors.textMuted }]}>{trUpper(eyebrow)}</Text> : null}
        <Text
          style={[title.length > 20 ? Type.title : Type.largeTitle, { color: colors.textPrimary }]}
          maxFontSizeMultiplier={MaxFontScale.title}
          accessibilityRole="header"
        >
          {title}
        </Text>
      </View>
      <Text style={[styles.lead, { color: colors.textSecondary }]}>{lead}</Text>
    </View>
  );
}

/** Small pill with a 44pt touch area. */
export function LinkChip({
  label,
  onPress,
  icon,
  tinted = false,
  accessibilityLabel,
}: {
  label: string;
  onPress: () => void;
  icon?: IconName;
  tinted?: boolean;
  accessibilityLabel?: string;
}) {
  const colors = useThemeColors();
  const fg = tinted ? colors.accent : colors.textSecondary;
  return (
    <Touchable
      onPress={onPress}
      accessibilityRole="link"
      accessibilityLabel={accessibilityLabel ?? label}
      style={styles.chipTarget}
    >
      <View
        style={[
          styles.chip,
          tinted
            ? { backgroundColor: colors.accentLight, borderColor: "transparent" }
            : { backgroundColor: colors.bgCard, borderColor: colors.border },
        ]}
      >
        {icon ? <Icon name={icon} size={12} color={fg} weight="semibold" /> : null}
        <Text style={{ flexShrink: 1, color: fg, fontSize: FontSize.xs, fontWeight: tinted ? "600" : "500" }} numberOfLines={1}>
          {label}
        </Text>
      </View>
    </Touchable>
  );
}

/** One scrolling line of chips that runs to the screen edges. */
export function ChipRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      keyboardShouldPersistTaps="handled"
      style={styles.chipScroll}
      contentContainerStyle={styles.chipRow}
      accessibilityLabel={label}
    >
      {children}
    </ScrollView>
  );
}

export function SearchField({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (text: string) => void;
  placeholder: string;
}) {
  const colors = useThemeColors();
  return (
    <View style={[styles.search, { backgroundColor: colors.fill }]}>
      <Icon name="magnifyingglass" size={15} color={colors.textMuted} weight="semibold" />
      <TextInput
        value={value}
        onChangeText={onChange}
        placeholder={placeholder}
        placeholderTextColor={colors.textMuted}
        accessibilityLabel={placeholder}
        autoCapitalize="none"
        autoCorrect={false}
        returnKeyType="search"
        style={[styles.searchInput, { color: colors.textPrimary }]}
      />
      {value ? (
        <Pressable
          onPress={() => onChange("")}
          accessibilityRole="button"
          accessibilityLabel="Aramayı temizle"
          style={styles.searchClear}
        >
          <Icon name="xmark.circle.fill" size={16} color={colors.textMuted} />
        </Pressable>
      ) : null}
    </View>
  );
}

export interface SortOption<K extends string> {
  key: K;
  label: string;
}

/** Count on the left, current order on the right; the order opens a sheet with every column. */
export function SortBar<K extends string>({
  count,
  options,
  sort,
  onPick,
}: {
  count: string;
  options: readonly SortOption<K>[];
  sort: { key: K; dir: "asc" | "desc" };
  onPick: (key: K) => void;
}) {
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const [open, setOpen] = React.useState(false);
  const current = options.find((option) => option.key === sort.key)?.label ?? "";
  const direction = sort.dir === "asc" ? "artan" : "azalan";
  return (
    <View style={styles.sortBar}>
      <Text style={[styles.count, { color: colors.textMuted }]}>{count}</Text>
      <Touchable
        onPress={() => setOpen(true)}
        accessibilityRole="button"
        accessibilityLabel={`Sıralama: ${current}, ${direction}`}
        accessibilityHint="Sıralama seçeneklerini açar"
        style={styles.chipTarget}
      >
        <View style={[styles.chip, { backgroundColor: colors.fill, borderColor: "transparent" }]}>
          <Icon name="arrow.up.arrow.down" size={11} color={colors.accent} weight="semibold" />
          <Text style={{ color: colors.accent, fontSize: FontSize.xs, fontWeight: "600" }}>
            {current} {sort.dir === "asc" ? "↑" : "↓"}
          </Text>
        </View>
      </Touchable>

      <BottomSheetModal
        visible={open}
        onClose={() => setOpen(false)}
        title="Sıralama"
        subtitle="Aynı alana tekrar dokunarak yönü değiştirin"
      >
        <SheetScrollView
          contentContainerStyle={[styles.sheet, { paddingBottom: Math.max(insets.bottom, Spacing.lg) }]}
        >
          {options.map((option) => {
            const active = option.key === sort.key;
            return (
              <Pressable
                key={option.key}
                onPress={() => {
                  onPick(option.key);
                  setOpen(false);
                }}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
                accessibilityLabel={
                  active ? `${option.label}, ${direction}; yönü değiştirmek için dokunun` : option.label
                }
                style={[
                  styles.sheetRow,
                  {
                    backgroundColor: active ? colors.accentLight : colors.bgSecondary,
                    borderColor: active ? colors.accent : colors.border,
                  },
                ]}
              >
                <Text
                  style={{
                    flex: 1,
                    color: active ? colors.accent : colors.textPrimary,
                    fontSize: FontSize.md,
                    fontWeight: active ? "700" : "500",
                  }}
                >
                  {option.label}
                </Text>
                {active ? (
                  <Text style={{ color: colors.accent, fontSize: FontSize.sm, fontWeight: "700" }}>
                    {sort.dir === "asc" ? "Artan ↑" : "Azalan ↓"}
                  </Text>
                ) : null}
              </Pressable>
            );
          })}
        </SheetScrollView>
      </BottomSheetModal>
    </View>
  );
}

/** Label over value cells, three to a line; two with large text sizes. */
export function MetricGrid({
  items,
  activeKey,
}: {
  items: ReadonlyArray<{ key: string; label: string; value: string }>;
  /** The sorted column, drawn stronger. */
  activeKey?: string;
}) {
  const colors = useThemeColors();
  const { fontScale } = useWindowDimensions();
  const width = fontScale > 1.3 ? "50%" : "33.333%";
  return (
    <View style={styles.grid}>
      {items.map((item) => {
        const active = item.key === activeKey;
        return (
          <View key={item.key} style={[styles.cell, { width }]}>
            <Text style={[styles.cellLabel, { color: active ? colors.accent : colors.textMuted }]} numberOfLines={1}>
              {item.label}
            </Text>
            <Text
              style={[styles.cellValue, { color: active ? colors.textPrimary : colors.textSecondary }]}
              numberOfLines={1}
              adjustsFontSizeToFit
              minimumFontScale={0.8}
            >
              {item.value}
            </Text>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  header: { gap: Spacing.md },
  backRow: { flexDirection: "row" },
  titles: { gap: 2 },
  lead: { fontSize: FontSize.sm, lineHeight: 19 },
  chipTarget: { minHeight: 44, justifyContent: "center" },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    minHeight: 32,
    maxWidth: 260,
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: BorderRadius.full,
    borderWidth: StyleSheet.hairlineWidth,
  },
  chipScroll: { marginHorizontal: -Spacing.lg },
  chipRow: { paddingHorizontal: Spacing.lg, gap: Spacing.sm },
  search: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    minHeight: 44,
    paddingLeft: Spacing.md,
    borderRadius: BorderRadius.md,
  },
  searchInput: { flex: 1, minHeight: 44, paddingVertical: Spacing.sm, fontSize: FontSize.md },
  searchClear: { width: 44, height: 44, alignItems: "center", justifyContent: "center" },
  sortBar: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: Spacing.sm },
  count: { flex: 1, fontSize: FontSize.xs, fontVariant: ["tabular-nums"] },
  sheet: { paddingHorizontal: Spacing.lg, gap: Spacing.xs },
  sheetRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
    minHeight: 48,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
    borderRadius: BorderRadius.md,
    borderWidth: StyleSheet.hairlineWidth,
  },
  grid: { flexDirection: "row", flexWrap: "wrap", rowGap: Spacing.sm },
  cell: { paddingRight: Spacing.sm, gap: 1 },
  cellLabel: { fontSize: 11 },
  cellValue: { fontSize: FontSize.sm, fontWeight: "600", fontVariant: ["tabular-nums"] },
});
