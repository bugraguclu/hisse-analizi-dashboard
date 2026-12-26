import React, { useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import type { Citation } from "../../../dashboard/src/components/assistant/model.ts";
import { CITATION_KIND_LABELS, citationTarget, splitCitations } from "../../lib/assistantClient";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { haptic, Icon } from "../ui";
import { openCitation } from "./openCitation";

function SourceRow({ citation }: { citation: Citation }) {
  const colors = useThemeColors();
  const inBrowser = citationTarget(citation.url)?.kind === "browser";
  const kind = CITATION_KIND_LABELS[citation.kind];
  return (
    <Pressable
      onPress={() => openCitation(citation)}
      accessibilityRole="link"
      accessibilityLabel={`Kaynak ${citation.id}: ${citation.title}, ${kind}`}
      accessibilityHint={inBrowser ? "Tarayıcıda açar" : undefined}
      style={({ pressed }) => [styles.row, { opacity: pressed ? 0.6 : 1 }]}
    >
      <View style={[styles.number, { backgroundColor: colors.accentLight }]}>
        <Text style={[styles.numberText, { color: colors.accent }]}>{citation.id}</Text>
      </View>
      <View style={styles.copy}>
        <Text style={{ color: colors.textPrimary, fontSize: FontSize.sm, lineHeight: 18 }}>{citation.title}</Text>
        <Text style={{ color: colors.textMuted, fontSize: FontSize.xs }}>{kind}</Text>
      </View>
      <Icon name={inBrowser ? "arrow.up.right" : "chevron.right"} size={11} color={colors.textMuted} weight="semibold" />
    </Pressable>
  );
}

/** The sources an answer refers to; what else was looked at stays behind a toggle. */
export function SourceList({
  citations,
  onExpand,
}: {
  citations: readonly Citation[];
  onExpand: () => void;
}): React.ReactElement | null {
  const colors = useThemeColors();
  const [open, setOpen] = useState(false);
  if (citations.length === 0) return null;
  const { cited, others } = splitCitations(citations);
  return (
    <View style={[styles.box, { borderTopColor: colors.separator }]}>
      {cited.length > 0 ? (
        <>
          <Text accessibilityRole="header" style={[styles.heading, { color: colors.textMuted }]}>
            Kaynaklar
          </Text>
          {cited.map((citation) => (
            <SourceRow key={citation.id} citation={citation} />
          ))}
        </>
      ) : null}
      {others.length > 0 ? (
        <>
          <Pressable
            onPress={() => {
              haptic.selection();
              if (!open) onExpand();
              setOpen((value) => !value);
            }}
            accessibilityRole="button"
            accessibilityState={{ expanded: open }}
            style={({ pressed }) => [styles.toggle, { opacity: pressed ? 0.6 : 1 }]}
          >
            <Text style={{ color: colors.accent, fontSize: FontSize.xs, fontWeight: "600" }}>
              {cited.length > 0 ? "İncelenen diğer veriler" : "İncelenen veriler"} ({others.length})
            </Text>
            <Icon name={open ? "chevron.up" : "chevron.down"} size={10} color={colors.accent} weight="semibold" />
          </Pressable>
          {open ? others.map((citation) => <SourceRow key={citation.id} citation={citation} />) : null}
        </>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderTopWidth: StyleSheet.hairlineWidth, paddingTop: Spacing.sm },
  heading: { fontSize: FontSize.xs, fontWeight: "600", paddingVertical: Spacing.xs },
  row: {
    minHeight: 44,
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
    paddingVertical: Spacing.xs,
  },
  number: {
    minWidth: 24,
    alignItems: "center",
    paddingHorizontal: 6,
    paddingVertical: 3,
    borderRadius: BorderRadius.sm,
  },
  numberText: { fontSize: FontSize.xs, fontWeight: "600", fontVariant: ["tabular-nums"] },
  copy: { flex: 1, gap: 1 },
  toggle: { minHeight: 44, flexDirection: "row", alignItems: "center", gap: 6 },
});
