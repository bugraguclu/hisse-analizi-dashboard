import React from "react";
import { Pressable, StyleSheet, TextInput, View } from "react-native";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { Icon } from "../ui";

export function AtlasSearchField({ value, onChange }: { value: string; onChange: (text: string) => void }) {
  const colors = useThemeColors();
  return (
    <View style={[styles.field, { backgroundColor: colors.fill }]}>
      <Icon name="magnifyingglass" size={15} color={colors.textMuted} weight="semibold" />
      <TextInput
        value={value}
        onChangeText={onChange}
        autoCapitalize="none"
        autoCorrect={false}
        returnKeyType="search"
        placeholder="Kavram ara"
        placeholderTextColor={colors.textMuted}
        accessibilityLabel="Kavram atlasında ara"
        style={[styles.input, { color: colors.textPrimary }]}
      />
      {value ? (
        <Pressable
          onPress={() => onChange("")}
          accessibilityRole="button"
          accessibilityLabel="Aramayı temizle"
          style={styles.clear}
        >
          <Icon name="xmark.circle.fill" size={16} color={colors.textMuted} />
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  field: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    minHeight: 44,
    paddingLeft: Spacing.md,
    borderRadius: BorderRadius.md,
  },
  input: { flex: 1, minHeight: 44, paddingVertical: Spacing.sm, fontSize: FontSize.md },
  clear: { width: 44, height: 44, alignItems: "center", justifyContent: "center" },
});
