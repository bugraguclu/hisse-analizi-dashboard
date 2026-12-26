import React, { useEffect, useState, useSyncExternalStore } from "react";
import { AccessibilityInfo, Alert, Pressable, StyleSheet, Text, TextInput, useWindowDimensions, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { formatIstanbulDateTime } from "../lib/format";
import { notesStore } from "../lib/notes";
import {
  isNoteTicker,
  MAX_NOTE_LENGTH,
  MAX_NOTES,
  NoteLimitError,
  type NoteChange,
  type NoteChoice,
} from "../lib/notesStore";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../lib/theme";
import { ActionButton } from "./alerts/parts";
import BottomSheetModal from "./BottomSheetModal";
import { SectionCard } from "./StatusViews";
import { SheetNoDrag, SheetScrollView } from "./SwipeDismissSheet";
import { haptic } from "./ui";

const STORAGE_FAILED = "Not bu telefona kaydedilemedi. Tekrar deneyin.";
/** Longer notes are folded so they do not push the rest of the page away. */
const FOLDED_LINES = 6;

function isLong(text: string): boolean {
  return text.length > 280 || text.split("\n").length > FOLDED_LINES;
}

export interface StockNoteCardProps {
  ticker: string;
}

/** The user's own note on a stock (Genel tab). */
export function StockNoteCard({ ticker }: StockNoteCardProps): React.ReactElement | null {
  // The stock page swaps tickers in place; the key drops an open editor and the unfolded state.
  return isNoteTicker(ticker) ? <NoteCard key={ticker} ticker={ticker} /> : null;
}

function NoteCard({ ticker }: { ticker: string }) {
  const colors = useThemeColors();
  const view = useSyncExternalStore(notesStore.subscribe, notesStore.getView);
  const [editor, setEditor] = useState<{ open: boolean; session: number; text: string | null }>({
    open: false,
    session: 0,
    text: null,
  });

  useEffect(() => {
    void notesStore.sync();
  }, []);

  const note = view.state.notes[ticker] ?? null;
  const change = view.state.changes[ticker] ?? null;

  const openEditor = () =>
    setEditor((current) => ({ open: true, session: current.session + 1, text: note?.text ?? null }));

  /** Runs a change that only touches the phone; sending happens in the background. */
  const apply = (write: () => Promise<void>) => {
    write().catch(() => {
      haptic.warning();
      Alert.alert("Not değiştirilemedi", STORAGE_FAILED);
    });
  };

  const choose = (choice: NoteChoice) => {
    const resolve = () => {
      haptic.selection();
      apply(() => notesStore.resolve(ticker, choice));
    };
    if (choice === "mine" || change?.current) {
      resolve();
      return;
    }
    Alert.alert("Telefondaki not silinsin mi?", "Sunucuda bu not yok. Sunucudakini alırsanız telefondaki not da silinir.", [
      { text: "Vazgeç", style: "cancel" },
      { text: "Notu sil", style: "destructive", onPress: resolve },
    ]);
  };

  const mutedStyle = { color: colors.textMuted, fontSize: FontSize.sm, lineHeight: 19 };

  if (view.phase !== "ready") {
    return (
      <SectionCard title="Notum">
        {view.phase === "loading" ? (
          <Text style={mutedStyle}>Not yükleniyor…</Text>
        ) : (
          <>
            <Text style={mutedStyle} accessibilityRole="alert">
              Telefondaki notlar okunamadı.
            </Text>
            <ActionButton label="Tekrar dene" onPress={() => void notesStore.sync()} />
          </>
        )}
      </SectionCard>
    );
  }

  return (
    <>
      <SectionCard
        title="Notum"
        right={
          note ? <TextAction label="Düzenle" accessibilityLabel={`${ticker} notunu düzenle`} onPress={openEditor} /> : null
        }
      >
        {change?.status === "conflict" ? (
          <NoteConflict mine={note?.text ?? null} change={change} onChoose={choose} />
        ) : note ? (
          <FoldedText text={note.text} />
        ) : (
          <>
            <Text style={mutedStyle}>
              {change ? "Not silindi." : "Bu hisse için notunuz yok."}
            </Text>
            <ActionButton label="Not ekle" accessibilityLabel={`${ticker} için not ekle`} onPress={openEditor} />
          </>
        )}
        <NoteStatus
          change={change}
          savedAt={note?.updatedAt ?? null}
          sending={view.sending}
          sendFailed={view.sendFailed}
          pullFailed={view.pullFailed}
          onRetrySend={() => void notesStore.sync()}
          onRetryPull={() => void notesStore.sync({ force: true })}
          onRetryRejected={() => apply(() => notesStore.retry(ticker))}
        />
      </SectionCard>
      <NoteEditor
        ticker={ticker}
        session={editor.session}
        visible={editor.open}
        openedText={editor.text}
        onClose={() => setEditor((current) => ({ ...current, open: false }))}
      />
    </>
  );
}

function TextAction({
  label,
  accessibilityLabel,
  onPress,
}: {
  label: string;
  accessibilityLabel?: string;
  onPress: () => void;
}) {
  const colors = useThemeColors();
  return (
    <Pressable
      onPress={onPress}
      hitSlop={{ top: 12, bottom: 12, left: 8, right: 8 }}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      style={({ pressed }) => [styles.textAction, { opacity: pressed ? 0.6 : 1 }]}
    >
      <Text style={{ color: colors.accent, fontSize: FontSize.sm, fontWeight: "600" }}>{label}</Text>
    </Pressable>
  );
}

function FoldedText({ text }: { text: string }) {
  const colors = useThemeColors();
  const [open, setOpen] = useState(false);
  const long = isLong(text);
  return (
    <View style={styles.folded}>
      <Text
        selectable
        numberOfLines={long && !open ? FOLDED_LINES : undefined}
        style={{ color: colors.textPrimary, fontSize: FontSize.md, lineHeight: 21 }}
      >
        {text}
      </Text>
      {long ? <TextAction label={open ? "Daralt" : "Tamamını göster"} onPress={() => setOpen((value) => !value)} /> : null}
    </View>
  );
}

function NoteStatus({
  change,
  savedAt,
  sending,
  sendFailed,
  pullFailed,
  onRetrySend,
  onRetryPull,
  onRetryRejected,
}: {
  change: NoteChange | null;
  savedAt: string | null;
  sending: boolean;
  sendFailed: boolean;
  pullFailed: boolean;
  onRetrySend: () => void;
  onRetryPull: () => void;
  onRetryRejected: () => void;
}) {
  const colors = useThemeColors();
  let text: string | null = null;
  let retry: (() => void) | null = null;
  let warn = false;

  if (change?.status === "rejected") {
    text = `${change.error ?? "Sunucu bu notu kabul etmedi."} Değişiklik yalnızca bu telefonda.`;
    retry = onRetryRejected;
    warn = true;
  } else if (change?.status === "pending") {
    if (sendFailed && !sending) {
      text = "Telefona kaydedildi, sunucuya henüz gönderilemedi.";
      retry = onRetrySend;
    } else {
      text = "Telefona kaydedildi, sunucuya gönderiliyor…";
    }
  } else if (!change && pullFailed) {
    text = "Sunucudaki notlar alınamadı. Telefondaki hali gösteriliyor.";
    retry = onRetryPull;
  } else if (!change && savedAt) {
    text = `Kaydedildi · ${formatIstanbulDateTime(savedAt)}`;
  }
  if (!text) return null;

  return (
    <View style={styles.status}>
      <Text
        accessibilityLiveRegion="polite"
        style={{ flex: 1, color: warn ? colors.warn : colors.textMuted, fontSize: FontSize.xs, lineHeight: 17 }}
      >
        {text}
      </Text>
      {retry ? <TextAction label="Tekrar dene" onPress={retry} /> : null}
    </View>
  );
}

function NoteConflict({
  mine,
  change,
  onChoose,
}: {
  mine: string | null;
  change: NoteChange;
  onChoose: (choice: NoteChoice) => void;
}) {
  const colors = useThemeColors();
  const versions = [
    { label: "Bu telefonda", text: mine, missing: "Not silindi." },
    { label: "Sunucuda", text: change.current?.text ?? null, missing: "Not yok." },
  ];
  return (
    <View style={styles.conflict}>
      <Text accessibilityRole="alert" style={{ color: colors.warn, fontSize: FontSize.sm, lineHeight: 19, fontWeight: "600" }}>
        Bu notun telefondaki ve sunucudaki hali farklı. Hangisi kalsın?
      </Text>
      {versions.map((version) => (
        <View key={version.label} style={[styles.version, { backgroundColor: colors.bgSecondary, borderColor: colors.border }]}>
          <Text style={{ color: colors.textMuted, fontSize: FontSize.xs, fontWeight: "600" }}>{version.label}</Text>
          {version.text === null ? (
            <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>{version.missing}</Text>
          ) : (
            <FoldedText text={version.text} />
          )}
        </View>
      ))}
      <View style={styles.actions}>
        <ActionButton
          label="Telefondaki kalsın"
          accessibilityLabel="Telefondaki kalsın, sunucuya da yazılır"
          onPress={() => onChoose("mine")}
        />
        <ActionButton
          label="Sunucudakini al"
          accessibilityLabel="Sunucudakini al, telefondaki hali değişir"
          onPress={() => onChoose("server")}
        />
      </View>
    </View>
  );
}

function NoteEditor({
  ticker,
  session,
  visible,
  openedText,
  onClose,
}: {
  ticker: string;
  session: number;
  visible: boolean;
  openedText: string | null;
  onClose: () => void;
}) {
  const [dirty, setDirty] = useState(false);

  const requestClose = () => {
    if (!dirty) {
      onClose();
      return;
    }
    Alert.alert("Değişiklikler kaydedilmedi", "Kapatırsanız yazdıklarınız silinir.", [
      { text: "Yazmaya devam et", style: "cancel" },
      { text: "Kaydetmeden kapat", style: "destructive", onPress: onClose },
    ]);
  };

  return (
    <BottomSheetModal
      visible={visible}
      onClose={requestClose}
      // A swipe closes the sheet before it can ask about unsaved text.
      swipeEnabled={!dirty}
      title={`${ticker} notum`}
    >
      <NoteForm
        key={session}
        ticker={ticker}
        openedText={openedText}
        onDirtyChange={setDirty}
        onCancel={requestClose}
        onDone={onClose}
      />
    </BottomSheetModal>
  );
}

function NoteForm({
  ticker,
  openedText,
  onDirtyChange,
  onCancel,
  onDone,
}: {
  ticker: string;
  openedText: string | null;
  onDirtyChange: (dirty: boolean) => void;
  onCancel: () => void;
  onDone: () => void;
}) {
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const { height } = useWindowDimensions();
  const [draft, setDraft] = useState(openedText ?? "");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const blank = draft.trim() === "";
  const dirty = draft !== (openedText ?? "");

  useEffect(() => {
    onDirtyChange(dirty);
    return () => onDirtyChange(false);
  }, [dirty, onDirtyChange]);

  const run = async (write: () => Promise<void>, done: string) => {
    if (busy) return;
    setBusy(true);
    setFailure(null);
    try {
      await write();
      haptic.success();
      AccessibilityInfo.announceForAccessibility(done);
      onDone();
    } catch (error) {
      haptic.warning();
      setFailure(
        error instanceof NoteLimitError ? `En fazla ${MAX_NOTES} not kaydedebilirsiniz. Önce birini silin.` : STORAGE_FAILED,
      );
    } finally {
      setBusy(false);
    }
  };

  const confirmDelete = () =>
    Alert.alert("Not silinsin mi?", `${ticker} notunuz telefondan ve sunucudan silinir.`, [
      { text: "Vazgeç", style: "cancel" },
      {
        text: "Sil",
        style: "destructive",
        onPress: () => void run(() => notesStore.remove(ticker, openedText), "Not silindi"),
      },
    ]);

  const save = () => {
    // An emptied note is a delete, so it asks like one.
    if (blank) confirmDelete();
    else void run(() => notesStore.save(ticker, draft, openedText), "Not kaydedildi");
  };

  return (
    <SheetScrollView contentContainerStyle={[styles.form, { paddingBottom: Math.max(insets.bottom, Spacing.lg) }]}>
      <SheetNoDrag>
        <TextInput
          value={draft}
          onChangeText={setDraft}
          editable={!busy}
          multiline
          autoFocus
          maxLength={MAX_NOTE_LENGTH}
          placeholder="Bu hisse için notunuz"
          placeholderTextColor={colors.textMuted}
          accessibilityLabel={`${ticker} notu`}
          style={[
            styles.input,
            {
              height: Math.round(height * 0.21),
              color: colors.textPrimary,
              backgroundColor: colors.bgSecondary,
              borderColor: colors.border,
            },
          ]}
        />
      </SheetNoDrag>
      <View style={styles.hint}>
        <Text style={{ flex: 1, color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 17 }}>
          Önce telefona kaydedilir, bağlantı olunca sunucuya gönderilir.
        </Text>
        <Text
          accessibilityLabel={`${MAX_NOTE_LENGTH} karakterin ${draft.length} tanesi kullanıldı`}
          style={{ color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 17, fontVariant: ["tabular-nums"] }}
        >
          {draft.length}/{MAX_NOTE_LENGTH}
        </Text>
      </View>
      {failure ? (
        <Text accessibilityRole="alert" style={{ color: colors.down, fontSize: FontSize.sm, lineHeight: 18 }}>
          {failure}
        </Text>
      ) : null}
      <View style={styles.actions}>
        <ActionButton label="Vazgeç" disabled={busy} onPress={onCancel} />
        <ActionButton
          label="Kaydet"
          variant="filled"
          busy={busy}
          disabled={!dirty || (blank && openedText === null)}
          onPress={save}
        />
        {openedText !== null ? (
          <ActionButton label="Notu sil" variant="danger" disabled={busy} onPress={confirmDelete} />
        ) : null}
      </View>
    </SheetScrollView>
  );
}

const styles = StyleSheet.create({
  textAction: { minHeight: 20, justifyContent: "center" },
  folded: { gap: Spacing.sm, alignItems: "flex-start" },
  status: { flexDirection: "row", alignItems: "center", gap: Spacing.md },
  conflict: { gap: Spacing.md },
  version: { gap: Spacing.xs, padding: Spacing.md, borderRadius: BorderRadius.md, borderWidth: StyleSheet.hairlineWidth },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: Spacing.sm },
  form: { paddingHorizontal: Spacing.lg, gap: Spacing.md },
  hint: { flexDirection: "row", alignItems: "flex-start", gap: Spacing.md },
  input: {
    borderRadius: BorderRadius.md,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: Spacing.md,
    paddingTop: 12,
    paddingBottom: 12,
    fontSize: FontSize.md,
    lineHeight: 21,
    textAlignVertical: "top",
  },
});
