import React from "react";
import { Pressable, StyleSheet, Switch, Text, View } from "react-native";
import { alertStatusText, describeAlert, isRuleOn, type AlertDelivery, type AlertRule } from "../../lib/alertsApi";
import { formatIstanbulDateTime } from "../../lib/format";
import { openAppPath } from "../../lib/openAppPath";
import { FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { Card, haptic, Icon } from "../ui";

export function AlertRuleList({
  rules,
  pending,
  onEdit,
  onToggle,
}: {
  rules: readonly AlertRule[];
  /** Wanted on/off state of rules whose change is on its way. */
  pending: Readonly<Record<string, boolean>>;
  onEdit: (rule: AlertRule) => void;
  onToggle: (rule: AlertRule, enabled: boolean) => void;
}) {
  const colors = useThemeColors();
  return (
    <Card padded={false}>
      {rules.map((rule, index) => {
        const summary = describeAlert(rule);
        const status = alertStatusText(rule);
        const saving = rule.id in pending;
        return (
          <View key={rule.id} style={[styles.row, index > 0 ? [styles.divided, { borderTopColor: colors.separator }] : null]}>
            <Pressable
              onPress={() => onEdit(rule)}
              disabled={saving}
              accessibilityRole="button"
              accessibilityLabel={`${rule.ticker}, ${summary}, ${status}`}
              accessibilityHint="Düzenlemek veya silmek için açar"
              style={({ pressed }) => [styles.text, { opacity: pressed ? 0.6 : 1 }]}
            >
              <Text style={[styles.title, { color: colors.textPrimary }]}>{rule.ticker}</Text>
              <Text style={[styles.body, { color: colors.textSecondary }]}>{summary}</Text>
              <Text style={[styles.meta, { color: colors.textMuted }]}>{status}</Text>
            </Pressable>
            <Switch
              value={pending[rule.id] ?? isRuleOn(rule)}
              disabled={saving}
              onValueChange={(enabled) => {
                haptic.selection();
                onToggle(rule, enabled);
              }}
              trackColor={{ true: colors.accent }}
              accessibilityLabel={`${rule.ticker} alarmı, ${summary}`}
            />
          </View>
        );
      })}
    </Card>
  );
}

export function TriggeredList({ items }: { items: readonly AlertDelivery[] }) {
  const colors = useThemeColors();
  return (
    <Card padded={false}>
      {items.map((item, index) => {
        const time = formatIstanbulDateTime(item.created_at);
        return (
          <Pressable
            key={item.id}
            onPress={() => openAppPath(item.url)}
            accessibilityRole="button"
            accessibilityLabel={[item.title, item.body, time].filter(Boolean).join(", ")}
            accessibilityHint={item.kind === "kap" ? "Şirketin KAP bildirimlerini açar" : "Hisse sayfasını açar"}
            style={({ pressed }) => [
              styles.row,
              index > 0 ? [styles.divided, { borderTopColor: colors.separator }] : null,
              pressed ? { backgroundColor: colors.pressed } : null,
            ]}
          >
            <View style={styles.text}>
              <Text style={[styles.title, { color: colors.textPrimary }]}>{item.title}</Text>
              {item.body ? (
                <Text style={[styles.body, { color: colors.textSecondary }]} numberOfLines={4}>
                  {item.body}
                </Text>
              ) : null}
              <Text style={[styles.meta, { color: colors.textMuted }]}>{time}</Text>
            </View>
            <Icon name="chevron.right" size={12} color={colors.textMuted} weight="semibold" />
          </Pressable>
        );
      })}
    </Card>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: Spacing.md, paddingHorizontal: Spacing.lg },
  divided: { borderTopWidth: StyleSheet.hairlineWidth },
  text: { flex: 1, minHeight: 56, justifyContent: "center", gap: 2, paddingVertical: Spacing.md },
  title: { fontSize: FontSize.md, fontWeight: "600" },
  body: { fontSize: FontSize.sm, lineHeight: 18 },
  meta: { fontSize: FontSize.xs, lineHeight: 16 },
});
