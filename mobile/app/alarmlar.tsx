import React, { useCallback, useEffect, useState } from "react";
import { Alert, RefreshControl, StyleSheet, Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { AlertEditor, type EditorTarget } from "../components/alerts/AlertEditor";
import { AlertRuleList, TriggeredList } from "../components/alerts/AlertLists";
import { useAlerts } from "../components/alerts/useAlerts";
import { StackScreen } from "../components/StackScreen";
import { EmptyCard, ErrorCard, FreshnessBanner, LoadingBlock } from "../components/StatusViews";
import { Card, haptic, Icon, IconButton, SegmentedControl, usePullToRefresh } from "../components/ui";
import { alertWriteErrorText, describeAlert, MAX_ALERT_RULES, readAlertConflict, type AlertRule } from "../lib/alertsApi";
import { normalizeTicker } from "../lib/externalLinking";
import { FontSize, Spacing, useThemeColors } from "../lib/theme";
import { isFetching } from "../lib/useResource";

const TABS = [
  { id: "rules", label: "Alarmlarım" },
  { id: "triggered", label: "Tetiklenenler" },
] as const;

type Tab = (typeof TABS)[number]["id"];

/** `?ticker=X` opens the new-alert form for that stock. */
export default function AlertsScreen() {
  const colors = useThemeColors();
  const params = useLocalSearchParams<{ ticker?: string }>();
  const ticker = normalizeTicker(params.ticker ?? "");
  const alerts = useAlerts();
  const { list, rules, triggered, running } = alerts;
  const [tab, setTab] = useState<Tab>("rules");
  const [editor, setEditor] = useState<{ open: boolean; target: EditorTarget | null }>({ open: false, target: null });
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const pull = usePullToRefresh(alerts.reload, isFetching(rules) || isFetching(triggered));

  const openEditor = useCallback((rule: AlertRule | null, forTicker = "") => {
    setEditor((current) => ({
      open: true,
      target: { session: (current.target?.session ?? 0) + 1, rule, ticker: forTicker },
    }));
  }, []);

  useEffect(() => {
    if (ticker) openEditor(null, ticker);
  }, [openEditor, ticker]);

  const openNew = () => {
    if (list.length >= MAX_ALERT_RULES) {
      Alert.alert("Yeni alarm kurulamıyor", `En fazla ${MAX_ALERT_RULES} alarm kurabilirsiniz. Önce birini silin.`);
      return;
    }
    openEditor(null, ticker ?? "");
  };

  const toggle = async (rule: AlertRule, enabled: boolean) => {
    setPending((current) => ({ ...current, [rule.id]: enabled }));
    try {
      await alerts.setEnabled(rule, enabled);
    } catch (error) {
      haptic.warning();
      const conflict = readAlertConflict(error);
      if (conflict?.kind === "deleted") {
        Alert.alert("Alarm bulunamadı", `${rule.ticker} alarmı silinmiş. Listeden kaldırıldı.`);
      } else if (conflict) {
        Alert.alert(
          "Alarm bu arada değişmiş",
          `Güncel hali: ${conflict.current.ticker} · ${describeAlert(conflict.current)}. Liste yenilendi, isterseniz tekrar deneyin.`,
        );
      } else {
        Alert.alert("Alarm değiştirilemedi", alertWriteErrorText(error));
      }
    } finally {
      setPending(({ [rule.id]: _done, ...rest }) => rest);
    }
  };

  const noteStyle = { color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 17 };

  return (
    <View style={{ flex: 1 }}>
      <StackScreen
        title="Alarmlar"
        right={<IconButton icon="plus" label="Yeni alarm kur" onPress={openNew} />}
        refreshControl={<RefreshControl {...pull} tintColor={colors.accent} />}
      >
        <Card>
          <View style={styles.notice}>
            <Icon name="bell.slash" size={18} color={colors.textMuted} />
            <View style={styles.noticeText}>
              <Text style={{ color: colors.textPrimary, fontSize: FontSize.sm, lineHeight: 19, fontWeight: "600" }}>
                Uygulama kapalıyken telefona bildirim gelmez.
              </Text>
              <Text style={{ color: colors.textSecondary, fontSize: FontSize.sm, lineHeight: 19 }}>
                Buradaki alarmlar çaldığında Tetiklenenler listesinde görünür. Bildirim almak için alarmı internet
                sitesinde kurup tarayıcı bildirimlerini açın. Sitedeki alarmlar ile buradakiler ayrıdır.
              </Text>
            </View>
          </View>
        </Card>

        {running === false ? (
          <View style={[styles.warning, { backgroundColor: colors.warnSoft, borderColor: colors.warn }]} accessibilityRole="alert">
            <Text style={{ color: colors.textPrimary, fontSize: FontSize.sm, lineHeight: 19 }}>
              Alarm denetimi sunucuda şu anda kapalı. Alarmlar kaydedilir ama çalmaz.
            </Text>
          </View>
        ) : null}

        <SegmentedControl options={TABS} value={tab} onChange={setTab} />

        {tab === "rules" ? (
          <>
            {rules.data ? (
              <FreshnessBanner
                status={rules.status}
                fetchedAt={rules.fetchedAt}
                refreshing={rules.refreshing}
                error={rules.error}
                onRetry={rules.reload}
              />
            ) : rules.status === "error" ? (
              <ErrorCard title="Alarmlar alınamadı" message={rules.error ?? "Bağlantı hatası."} onRetry={rules.reload} />
            ) : (
              <LoadingBlock message="Alarmlar yükleniyor…" />
            )}
            {list.length > 0 ? (
              <>
                <AlertRuleList
                  rules={list}
                  pending={pending}
                  onEdit={(rule) => openEditor(rule)}
                  onToggle={(rule, enabled) => void toggle(rule, enabled)}
                />
                <Text style={noteStyle}>Düzenlemek veya silmek için alarma dokunun.</Text>
              </>
            ) : rules.data ? (
              <EmptyCard
                icon="bell"
                title="Henüz alarm yok"
                message="Fiyat, günlük değişim veya yeni KAP bildirimi için alarm kurabilirsiniz."
                actionLabel="Alarm kur"
                onAction={openNew}
              />
            ) : null}
            <Text style={noteStyle}>
              Fiyat ve günlük değişim alarmları 15 dakika gecikmeli fiyatlarla, yalnızca seans saatlerinde denetlenir.
            </Text>
          </>
        ) : (
          <>
            {triggered.data ? (
              <>
                <FreshnessBanner
                  status={triggered.status}
                  fetchedAt={triggered.fetchedAt}
                  refreshing={triggered.refreshing}
                  error={triggered.error}
                  onRetry={triggered.reload}
                />
                {triggered.data.length > 0 ? (
                  <TriggeredList items={triggered.data} />
                ) : (
                  <EmptyCard icon="bell" title="Tetiklenen alarm yok" message="Çalan alarmlar burada listelenir." />
                )}
              </>
            ) : triggered.status === "error" ? (
              <ErrorCard
                title="Tetiklenen alarmlar alınamadı"
                message={triggered.error ?? "Bağlantı hatası."}
                onRetry={triggered.reload}
              />
            ) : (
              <LoadingBlock message="Tetiklenen alarmlar yükleniyor…" />
            )}
            <Text style={noteStyle}>Son 30 günde çalan en yeni 50 alarm gösterilir.</Text>
          </>
        )}
      </StackScreen>

      <AlertEditor
        target={editor.target}
        visible={editor.open}
        actions={alerts}
        onClose={() => setEditor((current) => ({ ...current, open: false }))}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  notice: { flexDirection: "row", gap: Spacing.md },
  noticeText: { flex: 1, gap: Spacing.xs },
  warning: { borderWidth: 1, borderRadius: 10, padding: Spacing.md },
});
