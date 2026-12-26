import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import type { AtlasConcept } from "../../../dashboard/src/lib/atlas.ts";
import { FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { Card, Icon, type IconName } from "../ui";

/** Tappable row whose texts wrap: `ListRow` cuts titles to one line, which hides concept names. */
export function AtlasRow({
  title,
  description,
  overline,
  icon,
  isLast,
  onPress,
}: {
  title: string;
  description: string;
  overline?: string;
  icon?: IconName;
  isLast: boolean;
  onPress: () => void;
}) {
  const colors = useThemeColors();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={[overline, title, description].filter(Boolean).join(", ")}
      style={({ pressed }) => ({ backgroundColor: pressed ? colors.pressed : "transparent" })}
    >
      <View style={styles.row}>
        {icon ? <Icon name={icon} size={18} color={colors.accent} style={styles.icon} /> : null}
        <View
          style={[
            styles.body,
            isLast ? null : { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.separator },
          ]}
        >
          <View style={styles.texts}>
            {overline ? <Text style={{ color: colors.accent, fontSize: FontSize.xs, fontWeight: "500" }}>{overline}</Text> : null}
            <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, fontWeight: "600" }}>{title}</Text>
            <Text style={{ color: colors.textMuted, fontSize: FontSize.sm, lineHeight: 18 }}>{description}</Text>
          </View>
          <Icon name="chevron.right" size={12} color={colors.textMuted} weight="semibold" />
        </View>
      </View>
    </Pressable>
  );
}

export function ConceptList({
  concepts,
  onOpen,
}: {
  concepts: readonly AtlasConcept[];
  onOpen: (concept: AtlasConcept) => void;
}) {
  return (
    <Card padded={false}>
      {concepts.map((concept, index) => (
        <AtlasRow
          key={concept.slug}
          title={concept.title.tr}
          description={concept.cardDesc.tr}
          isLast={index === concepts.length - 1}
          onPress={() => onOpen(concept)}
        />
      ))}
    </Card>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", paddingLeft: Spacing.lg, gap: Spacing.md },
  icon: { marginTop: Spacing.md + 1 },
  body: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
    minHeight: 56,
    paddingVertical: Spacing.md,
    paddingRight: Spacing.lg,
  },
  texts: { flex: 1, gap: 3 },
});
