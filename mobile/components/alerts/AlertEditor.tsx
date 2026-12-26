import React, { useEffect, useRef, useState } from "react";
import {
  AccessibilityInfo,
  Alert,
  Keyboard,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from "react-native";
import { uuid } from "expo";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import {
  ALERT_FORM_ERRORS,
  ALERT_KIND_LABELS,
  alertFormFor,
  alertStatusText,
  alertWriteErrorText,
  describeAlert,
  isPastThreshold,
  readAlertConflict,
  readAlertForm,
  tickerInput,
  type AlertConflict,
  type AlertDirection,
  type AlertFormValues,
  type AlertKind,
  type AlertRule,
} from "../../lib/alertsApi";
import { formatPrice } from "../../lib/format";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { useMarketUniverse } from "../../lib/useMarketUniverse";
import BottomSheetModal from "../BottomSheetModal";
import { SheetNoDrag, SheetScrollView } from "../SwipeDismissSheet";
import { haptic } from "../ui";
import { ActionButton, ChoiceList, FieldLabel } from "./parts";
import type { useAlerts } from "./useAlerts";

type AlertActions = Pick<ReturnType<typeof useAlerts>, "create" | "update" | "remove">;

/** What the sheet was opened for; `session` separates one opening from the next. */
export interface EditorTarget {
  session: number;
  /** `null` for a new alert. */
  rule: AlertRule | null;
  ticker: string;
}

const KIND_OPTIONS = (Object.keys(ALERT_KIND_LABELS) as AlertKind[]).map((id) => ({ id, label: ALERT_KIND_LABELS[id] }));

const DIRECTION_OPTIONS: readonly { id: AlertDirection; label: string }[] = [
  { id: "both", label: "Yükseliş veya düşüş" },
  { id: "up", label: "Yalnızca yükseliş" },
  { id: "down", label: "Yalnızca düşüş" },
];

const REPEAT_OPTIONS = [
  { id: "once", label: "Bir kez" },
  { id: "rearm", label: "Fiyat geri dönünce yeniden" },
] as const;

const SEVERITY_OPTIONS: readonly { id: AlertFormValues["minSeverity"]; label: string }[] = [
  { id: "ALL", label: "Tümü" },
  { id: "WATCH", label: "Takip edilmesi gereken ve önemli" },
  { id: "HIGH", label: "Yalnızca önemli" },
];

export function AlertEditor({
  target,
  visible,
  actions,
  onClose,
}: {
  target: EditorTarget | null;
  visible: boolean;
  actions: AlertActions;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <BottomSheetModal
      visible={visible}
      onClose={() => {
        if (!busy) onClose();
      }}
      swipeEnabled={!busy}
      title={target?.rule ? "Alarmı düzenle" : "Yeni alarm"}
      subtitle={target?.rule?.ticker}
    >
      {target ? (
        <AlertForm key={target.session} target={target} actions={actions} busy={busy} setBusy={setBusy} onClose={onClose} />
      ) : null}
    </BottomSheetModal>
  );
}

function AlertForm({
  target,
  actions,
  busy,
  setBusy,
  onClose,
}: {
  target: EditorTarget;
  actions: AlertActions;
  busy: boolean;
  setBusy: (busy: boolean) => void;
  onClose: () => void;
}) {
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const universe = useMarketUniverse();
  /** The stored alert this form changes; moves on when a conflict is settled. */
  const [base, setBase] = useState(target.rule);
  const [values, setValues] = useState(() => alertFormFor(target.rule, target.ticker));
  const [showErrors, setShowErrors] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [conflict, setConflict] = useState<AlertConflict | null>(null);
  // One id for all attempts of this form, so a retry never creates a second alert.
  const newId = useRef(uuid.v4());

  // The threshold sits under the kind list, where the keyboard would cover it on small phones.
  const scroll = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const threshold = useRef({ y: 0, focused: false });
  const revealThreshold = () => {
    if (threshold.current.focused) scroll.current?.scrollTo({ y: threshold.current.y, animated: true });
  };
  useEffect(() => {
    const shown = Keyboard.addListener("keyboardDidShow", revealThreshold);
    return () => shown.remove();
  }, []);

  const parsed = readAlertForm(values, base);
  const error = showErrors && !parsed.ok ? parsed.error : null;
  const isPrice = values.kind === "price_above" || values.kind === "price_below";
  const ticker = tickerInput(values.ticker);
  const company = universe.bySymbol.get(ticker);
  const price = company?.close ?? null;

  const change = (patch: Partial<AlertFormValues>) => {
    setValues((current) => ({ ...current, ...patch }));
    setFailure(null);
  };

  const finish = (message: string) => {
    haptic.success();
    AccessibilityInfo.announceForAccessibility(message);
    onClose();
  };

  const fail = (reason: unknown) => {
    haptic.warning();
    const found = readAlertConflict(reason);
    setConflict(found);
    const text = found ? null : alertWriteErrorText(reason);
    setFailure(text);
    if (text) AccessibilityInfo.announceForAccessibility(text);
  };

  const run = async (write: () => Promise<unknown>, done: string, onError: (reason: unknown) => void = fail) => {
    if (busy) return;
    setBusy(true);
    setFailure(null);
    try {
      await write();
      finish(done);
    } catch (reason) {
      onError(reason);
    } finally {
      setBusy(false);
    }
  };

  const save = (onto: AlertRule | null) => {
    if (!parsed.ok) {
      setShowErrors(true);
      haptic.warning();
      AccessibilityInfo.announceForAccessibility(ALERT_FORM_ERRORS[parsed.error]);
      return;
    }
    const { input } = parsed;
    void run(() => (onto ? actions.update(onto, input) : actions.create(newId.current, input)), "Alarm kaydedildi");
  };

  const confirmDelete = (rule: AlertRule, title = "Alarm silinsin mi?") => {
    const remove = () =>
      void run(() => actions.remove(rule), "Alarm silindi", (reason) => {
        const found = readAlertConflict(reason);
        if (found?.kind === "changed") confirmDelete(found.current, "Alarm bu arada değişmiş. Yine de silinsin mi?");
        else fail(reason);
      });
    Alert.alert(title, `${rule.ticker} · ${describeAlert(rule)}`, [
      { text: "Vazgeç", style: "cancel" },
      { text: "Sil", style: "destructive", onPress: remove },
    ]);
  };

  const inputStyle = [
    styles.input,
    { color: colors.textPrimary, backgroundColor: colors.bgSecondary, borderColor: colors.border },
  ];
  const hintStyle = { color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 17 };

  return (
    <SheetScrollView
      ref={scroll}
      keyboardDismissMode="interactive"
      contentContainerStyle={[styles.body, { paddingBottom: Math.max(insets.bottom, Spacing.lg) }]}
    >
      {!base ? (
        <SheetNoDrag style={styles.field}>
          <FieldLabel>Hisse kodu</FieldLabel>
          <TextInput
            value={values.ticker}
            onChangeText={(text) => change({ ticker: tickerInput(text) })}
            editable={!busy}
            autoCapitalize="characters"
            autoCorrect={false}
            autoComplete="off"
            maxLength={10}
            returnKeyType="done"
            placeholder="THYAO"
            placeholderTextColor={colors.textMuted}
            accessibilityLabel="Hisse kodu"
            style={[inputStyle, error === "ticker" ? { borderColor: colors.down } : null]}
          />
          {error === "ticker" ? <FieldError text={ALERT_FORM_ERRORS.ticker} /> : null}
          {company?.name ? <Text style={hintStyle}>{company.name}</Text> : null}
        </SheetNoDrag>
      ) : null}

      <ChoiceList
        label="Ne zaman çalsın?"
        options={KIND_OPTIONS}
        value={values.kind}
        // A price makes no sense as a percentage and the other way round.
        onChange={(kind) => change({ kind, ...(isPrice !== kind.startsWith("price_") ? { threshold: "" } : null) })}
      />

      {values.kind !== "kap" ? (
        <SheetNoDrag
          style={styles.field}
          onLayout={(event) => {
            threshold.current.y = event.nativeEvent.layout.y;
          }}
        >
          <FieldLabel>{isPrice ? "Fiyat (₺)" : "Günlük değişim (%)"}</FieldLabel>
          <TextInput
            value={values.threshold}
            onChangeText={(text) => change({ threshold: text })}
            onFocus={() => {
              threshold.current.focused = true;
              revealThreshold();
            }}
            onBlur={() => {
              threshold.current.focused = false;
            }}
            editable={!busy}
            keyboardType="decimal-pad"
            maxLength={16}
            placeholder={isPrice ? "Örneğin 312,50" : "Örneğin 5"}
            placeholderTextColor={colors.textMuted}
            accessibilityLabel={isPrice ? "Fiyat, lira" : "Günlük değişim, yüzde"}
            style={[inputStyle, error && error !== "ticker" ? { borderColor: colors.down } : null]}
          />
          {error && error !== "ticker" ? <FieldError text={ALERT_FORM_ERRORS[error]} /> : null}
          {isPrice && price !== null ? (
            <Text style={hintStyle}>Son fiyat: {formatPrice(price)} (15 dk gecikmeli)</Text>
          ) : null}
          {parsed.ok ? (
            <Text style={hintStyle}>
              Alarm: {parsed.input.ticker} · {describeAlert(parsed.input)}
            </Text>
          ) : null}
          {parsed.ok && isPastThreshold(parsed.input, price) ? (
            <Text style={{ ...hintStyle, color: colors.warn }}>
              Fiyat bu seviyeyi zaten geçmiş. Alarm, fiyat geri dönüp seviyeyi yeniden geçerse çalar.
            </Text>
          ) : null}
        </SheetNoDrag>
      ) : null}

      {values.kind === "change_pct" ? (
        <ChoiceList
          label="Yön"
          options={DIRECTION_OPTIONS}
          value={values.direction}
          onChange={(direction) => change({ direction })}
        />
      ) : null}
      {isPrice ? (
        <ChoiceList
          label="Kaç kez çalsın?"
          options={REPEAT_OPTIONS}
          value={values.rearm ? "rearm" : "once"}
          onChange={(id) => change({ rearm: id === "rearm" })}
        />
      ) : null}
      {values.kind === "kap" ? (
        <ChoiceList
          label="Hangi bildirimler?"
          options={SEVERITY_OPTIONS}
          value={values.minSeverity}
          onChange={(minSeverity) => change({ minSeverity })}
        />
      ) : null}

      {base ? (
        <View style={styles.enabledRow}>
          <Text style={{ flex: 1, color: colors.textPrimary, fontSize: FontSize.md }}>Alarm açık</Text>
          <Switch
            value={values.enabled}
            disabled={busy}
            onValueChange={(enabled) => {
              haptic.selection();
              change({ enabled });
            }}
            trackColor={{ true: colors.accent }}
            accessibilityLabel="Alarm açık"
          />
        </View>
      ) : null}
      {base?.state === "done" && values.enabled ? (
        <Text style={hintStyle}>Bu alarm çaldı. Kaydederseniz yeniden kurulur.</Text>
      ) : null}

      {failure ? <FieldError text={failure} /> : null}

      {conflict ? (
        <ConflictBox
          conflict={conflict}
          busy={busy}
          onKeepMine={() => {
            setConflict(null);
            if (conflict.kind === "changed") {
              setBase(conflict.current);
              save(conflict.current);
            } else {
              setBase(null);
              save(null);
            }
          }}
          onUseServer={() => {
            setConflict(null);
            if (conflict.kind === "deleted") {
              onClose();
              return;
            }
            setBase(conflict.current);
            setValues(alertFormFor(conflict.current));
            setShowErrors(false);
          }}
        />
      ) : (
        <View style={styles.actions}>
          <ActionButton
            label={base ? "Kaydet" : "Alarm kur"}
            variant="filled"
            busy={busy}
            onPress={() => save(base)}
          />
          {base ? (
            <ActionButton label="Alarmı sil" variant="danger" disabled={busy} onPress={() => confirmDelete(base)} />
          ) : null}
        </View>
      )}
    </SheetScrollView>
  );
}

function ConflictBox({
  conflict,
  busy,
  onKeepMine,
  onUseServer,
}: {
  conflict: AlertConflict;
  busy: boolean;
  onKeepMine: () => void;
  onUseServer: () => void;
}) {
  const colors = useThemeColors();
  const deleted = conflict.kind === "deleted";
  return (
    <View style={[styles.conflict, { backgroundColor: colors.warnSoft, borderColor: colors.warn }]} accessibilityRole="alert">
      <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, fontWeight: "600" }}>
        {deleted ? "Bu alarm sunucuda yok" : "Bu alarm bu arada değişmiş"}
      </Text>
      <Text style={{ color: colors.textSecondary, fontSize: FontSize.sm, lineHeight: 19 }}>
        {deleted
          ? "Alarm silinmiş. Formdaki bilgilerle yeniden kurabilirsiniz."
          : `Sunucudaki hali: ${conflict.current.ticker} · ${describeAlert(conflict.current)}. ${alertStatusText(conflict.current)}.`}
      </Text>
      <View style={styles.actions}>
        <ActionButton label={deleted ? "Yeniden kur" : "Benimkini kaydet"} variant="filled" busy={busy} onPress={onKeepMine} />
        <ActionButton label={deleted ? "Kapat" : "Sunucudakini al"} disabled={busy} onPress={onUseServer} />
      </View>
    </View>
  );
}

function FieldError({ text }: { text: string }) {
  const colors = useThemeColors();
  return (
    <Text accessibilityRole="alert" style={{ color: colors.down, fontSize: FontSize.sm, lineHeight: 18 }}>
      {text}
    </Text>
  );
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: Spacing.lg, gap: Spacing.lg },
  field: { gap: Spacing.sm },
  input: {
    minHeight: 44,
    borderRadius: BorderRadius.md,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
    fontSize: FontSize.lg,
  },
  enabledRow: { minHeight: 44, flexDirection: "row", alignItems: "center", gap: Spacing.md },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: Spacing.sm },
  conflict: { gap: Spacing.sm, padding: Spacing.md, borderRadius: BorderRadius.md, borderWidth: 1 },
});
