import React, { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import {
  AccessibilityInfo,
  Keyboard,
  KeyboardAvoidingView,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
  Platform,
  Pressable,
  ScrollView,
  type ScrollViewInstance,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import {
  MAX_QUESTION_CHARS,
  suggestedQuestions,
  type AskContext,
} from "../../dashboard/src/components/assistant/model.ts";
import { Composer } from "../components/assistant/Composer";
import { TurnView } from "../components/assistant/TurnView";
import { EmptyCard, ErrorCard, LoadingBlock } from "../components/StatusViews";
import { haptic, Icon, IconButton, ScreenHeader } from "../components/ui";
import { useAppContext } from "../contexts/AppContext";
import { conversation, getAssistantStatus, settledAnnouncement } from "../lib/assistantClient";
import { normalizeTicker } from "../lib/externalLinking";
import { openAppPath } from "../lib/openAppPath";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../lib/theme";
import { useResource } from "../lib/useResource";

/** Closer to the end than this counts as "reading along". */
const FOLLOW_DISTANCE = 48;

function useKeyboardVisible(): boolean {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const show = Keyboard.addListener("keyboardWillShow", () => setVisible(true));
    const hide = Keyboard.addListener("keyboardWillHide", () => setVisible(false));
    return () => {
      show.remove();
      hide.remove();
    };
  }, []);
  return visible;
}

/** VoiceOver hears the outcome of an answer once, not every chunk of it. */
function useSettledAnnouncement(turns: ReturnType<typeof conversation.getTurns>) {
  const last = turns.at(-1);
  const awaited = useRef<number | null>(null);
  useEffect(() => {
    if (!last) return;
    if (last.state === "streaming") {
      awaited.current = last.id;
      return;
    }
    if (awaited.current !== last.id) return;
    awaited.current = null;
    const message = settledAnnouncement(last);
    if (message) AccessibilityInfo.announceForAccessibility(message);
  }, [last]);
}

/**
 * Form sheet, opened from the home screen or, with `?ticker=X&section=temel`, from a stock page.
 * Links inside must use `openAppPath(path, { replace: true })`.
 */
export default function AssistantScreen() {
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const params = useLocalSearchParams<{ ticker?: string; section?: string }>();
  const ticker = normalizeTicker(params.ticker ?? "");
  // The path the same page has on the website.
  const page = ticker ? `/${params.section ?? "hisse"}/${ticker}` : "/";
  const { height: windowHeight } = useWindowDimensions();
  const [height, setHeight] = useState(windowHeight);
  const keyboardVisible = useKeyboardVisible();
  const { watchlists } = useAppContext();
  const turns = useSyncExternalStore(conversation.subscribe, conversation.getTurns);
  useSettledAnnouncement(turns);
  const status = useResource({
    key: "assistant:status",
    foregroundStaleMs: 10 * 60_000,
    fetcher: (signal) => getAssistantStatus(signal),
  });

  const scrollRef = useRef<ScrollViewInstance>(null);
  const following = useRef(true);
  const follow = () => {
    if (following.current) scrollRef.current?.scrollToEnd({ animated: false });
  };
  const onScrollSettled = ({ nativeEvent }: NativeSyntheticEvent<NativeScrollEvent>) => {
    const { contentSize, contentOffset, layoutMeasurement } = nativeEvent;
    following.current = contentSize.height - contentOffset.y - layoutMeasurement.height < FOLLOW_DISTANCE;
  };

  const context = useMemo<AskContext>(
    () => ({ locale: "tr", page, ticker, watchlist: watchlists.flatMap((list) => list.tickers) }),
    [page, ticker, watchlists],
  );
  const suggestions = suggestedQuestions(page, ticker, "tr", context.watchlist.length > 0);

  const ask = (question: string) => {
    following.current = true;
    return conversation.ask(question, context);
  };
  const retry = useCallback(
    (id: number) => {
      following.current = true;
      haptic.light();
      conversation.retry(id, context);
    },
    [context],
  );

  // Opening the list of other sources must not push the reader to its end.
  const holdPosition = useCallback(() => {
    following.current = false;
  }, []);

  const streaming = turns.some((turn) => turn.state === "streaming");
  // A running answer keeps its stop button even if the status turns off meanwhile.
  const disabled = status.data?.enabled === false && !streaming;
  const empty = turns.length === 0;

  return (
    <KeyboardAvoidingView
      // A flattened root makes the sheet stretch the answers over the header.
      collapsable={false}
      onLayout={(event) => setHeight(event.nativeEvent.layout.height)}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
      // The keyboard is measured from the top of the window, the sheet starts below it:
      // it reaches the bottom on iPhone and is centred on iPad.
      keyboardVerticalOffset={Math.max(0, windowHeight - height) / (Platform.OS === "ios" && Platform.isPad ? 2 : 1)}
      style={[styles.container, { backgroundColor: colors.bgPrimary }]}
    >
      <View style={styles.header}>
        <ScreenHeader
          title="Veri asistanı"
          subtitle="Deneysel"
          right={
            <>
              {!empty ? (
                <IconButton
                  icon="square.and.pencil"
                  label="Yeni sohbet"
                  onPress={() => {
                    following.current = true;
                    conversation.reset();
                  }}
                />
              ) : null}
              <IconButton
                icon="xmark"
                label="Asistanı kapat"
                onPress={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)/markets" as never))}
              />
            </>
          }
        />
      </View>

      <ScrollView
        ref={scrollRef}
        style={styles.scroll}
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        onLayout={() => {
          if (!empty) follow();
        }}
        onContentSizeChange={() => {
          if (!empty) follow();
        }}
        // The finger wins over the growing answer; following resumes once the reader is back at the end.
        onScrollBeginDrag={holdPosition}
        onScrollEndDrag={onScrollSettled}
        onMomentumScrollEnd={onScrollSettled}
        onScrollToTop={holdPosition}
      >
        {empty ? (
          <>
            <Text style={[styles.intro, { color: colors.textSecondary }]}>
              Oranların nasıl hesaplandığını, bilançoları, KAP bildirimlerini ve makro verileri yalnızca Hisse Analizi
              verileriyle, kaynak göstererek açıklarım. Al/sat önerisi vermem.
            </Text>
            {disabled ? (
              <EmptyCard
                icon="bubble.left"
                title="Asistan şu an kapalı"
                message="Oranların nasıl hesaplandığını Kavram Atlası'nda bulabilirsiniz."
                actionLabel="Kavram Atlası'nı aç"
                onAction={() => openAppPath("/atlas", { replace: true })}
              />
            ) : status.data ? (
              <View style={styles.suggestions}>
                <Text accessibilityRole="header" style={[styles.label, { color: colors.textMuted }]}>
                  Örnek sorular
                </Text>
                {suggestions.map((question) => (
                  <Pressable
                    key={question}
                    onPress={() => {
                      haptic.light();
                      Keyboard.dismiss();
                      ask(question);
                    }}
                    accessibilityRole="button"
                    accessibilityHint="Bu soruyu asistana sorar"
                    style={({ pressed }) => [
                      styles.suggestion,
                      { backgroundColor: colors.bgCard, borderColor: colors.border, opacity: pressed ? 0.6 : 1 },
                    ]}
                  >
                    <Text style={[styles.suggestionText, { color: colors.textPrimary }]}>{question}</Text>
                    <Icon name="arrow.up" size={12} color={colors.textMuted} weight="semibold" />
                  </Pressable>
                ))}
              </View>
            ) : status.error ? (
              <ErrorCard title="Asistana ulaşılamadı" message={status.error} onRetry={status.reload} />
            ) : (
              <LoadingBlock message="Asistan hazırlanıyor…" />
            )}
          </>
        ) : (
          turns.map((turn) => (
            <TurnView
              key={turn.id}
              turn={turn}
              onRetry={streaming || disabled ? undefined : retry}
              onExpandSources={holdPosition}
            />
          ))
        )}
      </ScrollView>

      <View
        style={[
          styles.footer,
          {
            borderTopColor: colors.separator,
            paddingBottom: keyboardVisible ? Spacing.sm : Math.max(insets.bottom, Spacing.lg),
          },
        ]}
      >
        {disabled ? (
          empty ? null : (
            <Text style={[styles.label, { color: colors.textMuted }]}>Asistan şu an kapalı.</Text>
          )
        ) : status.data || !empty ? (
          <Composer
            streaming={streaming}
            maxChars={status.data?.maxQuestionChars ?? MAX_QUESTION_CHARS}
            onSend={ask}
            onStop={conversation.stop}
          />
        ) : null}
        <Text style={[styles.note, { color: colors.textMuted }]}>
          Yanıtlar hata içerebilir. Yatırım tavsiyesi değildir.
        </Text>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, paddingTop: Spacing.xl },
  header: { paddingHorizontal: Spacing.lg, paddingBottom: Spacing.md },
  scroll: { flex: 1 },
  content: { paddingHorizontal: Spacing.lg, paddingBottom: Spacing.xl, gap: Spacing.xl },
  intro: { fontSize: FontSize.md, lineHeight: 22 },
  suggestions: { gap: Spacing.sm },
  label: { fontSize: FontSize.xs, fontWeight: "600" },
  suggestion: {
    minHeight: 48,
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.md,
    borderRadius: BorderRadius.md,
    borderWidth: StyleSheet.hairlineWidth,
  },
  suggestionText: { flex: 1, fontSize: FontSize.md, lineHeight: 20 },
  footer: {
    gap: Spacing.sm,
    paddingHorizontal: Spacing.lg,
    paddingTop: Spacing.md,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  note: { fontSize: FontSize.xs, textAlign: "center" },
});
