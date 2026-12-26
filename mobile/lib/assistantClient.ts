/**
 * Data assistant: the streaming request of `POST /assistant/ask` and the conversation it feeds.
 * The wire format, the request body and the answer markup are shared with the website.
 */
import {
  buildAskBody,
  createSseParser,
  MAX_QUESTION_CHARS,
  type AskContext,
  type AssistantEvent,
  type Citation,
  type CitationKind,
  type HistoryTurn,
} from "../../dashboard/src/components/assistant/model.ts";
import { apiBaseUrl, requestJson } from "./api.ts";
import { resolveAppPath, SITE_ORIGIN, type AppPathTarget } from "./appPath.ts";

// ---------------------------------------------------------------------------
// Status
// ---------------------------------------------------------------------------

export interface AssistantStatus {
  /** False when the server has no model configured: every assistant entry stays hidden. */
  enabled: boolean;
  /** Never above what `buildAskBody` sends, so typed text is not cut silently. */
  maxQuestionChars: number;
}

/** The server rejects anything shorter. */
export const MIN_QUESTION_CHARS = 2;

export async function getAssistantStatus(signal?: AbortSignal): Promise<AssistantStatus> {
  const raw = await requestJson<{ enabled?: unknown; max_question_chars?: unknown } | null>("/assistant/status", {
    signal,
  });
  const max = raw?.max_question_chars;
  return {
    enabled: raw?.enabled === true,
    maxQuestionChars: typeof max === "number" && max > 0 ? Math.min(max, MAX_QUESTION_CHARS) : MAX_QUESTION_CHARS,
  };
}

// ---------------------------------------------------------------------------
// Request
// ---------------------------------------------------------------------------

export type AskBody = ReturnType<typeof buildAskBody>;

export type AssistantFailure = "rate_limited" | "busy" | "not_configured" | "invalid" | "network" | "server";

/** Failure outside the event stream (HTTP error, lost connection); `code` drives the message. */
export class AssistantRequestError extends Error {
  readonly code: AssistantFailure;
  /** Seconds from `Retry-After`. */
  readonly retryAfter: number | null;

  constructor(code: AssistantFailure, retryAfter: number | null = null) {
    super(code);
    this.name = "AssistantRequestError";
    this.code = code;
    this.retryAfter = retryAfter;
  }
}

async function failureOf(response: Response): Promise<AssistantRequestError> {
  const seconds = Number(response.headers.get("retry-after"));
  const retryAfter = Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : null;
  if (response.status === 429) return new AssistantRequestError("rate_limited", retryAfter);
  if (response.status === 422) return new AssistantRequestError("invalid");
  if (response.status === 503) {
    let code: unknown = null;
    try {
      code = ((await response.json()) as { code?: unknown } | null)?.code;
    } catch {
      // Non-JSON error page from a proxy: a plain server error.
    }
    if (code === "assistant_not_configured") return new AssistantRequestError("not_configured");
    if (code === "assistant_busy") return new AssistantRequestError("busy", retryAfter);
  }
  return new AssistantRequestError("server");
}

export interface AskOptions {
  signal: AbortSignal;
  onEvent: (event: AssistantEvent) => void;
  /** The server sends a heartbeat every 10 s; a longer silence means the connection is dead. */
  idleTimeoutMs?: number;
}

/**
 * Sends the question and reports the answer's events until the stream ends.
 * Failures are `AssistantRequestError`; the caller's own abort is rethrown as it came.
 */
export async function askAssistant(
  body: AskBody,
  { signal, onEvent, idleTimeoutMs = 45_000 }: AskOptions,
): Promise<void> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal.addEventListener("abort", abort, { once: true });
  if (signal.aborted) abort();
  let idle = setTimeout(abort, idleTimeoutMs);

  try {
    const response = await fetch(`${apiBaseUrl()}/assistant/ask`, {
      method: "POST",
      headers: { Accept: "text/event-stream", "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
      signal: controller.signal,
    });
    if (!response.ok) throw await failureOf(response);
    if (!response.body || !(response.headers.get("content-type") ?? "").startsWith("text/event-stream")) {
      throw new AssistantRequestError("server");
    }

    const parser = createSseParser(onEvent);
    // One streaming decoder: a Turkish letter can be split between two network chunks.
    const decoder = new TextDecoder();
    const reader = response.body.getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      clearTimeout(idle);
      idle = setTimeout(abort, idleTimeoutMs);
      parser.feed(decoder.decode(value, { stream: true }));
    }
    parser.feed(decoder.decode());
    parser.end();
  } catch (error) {
    if (signal.aborted || error instanceof AssistantRequestError) throw error;
    throw new AssistantRequestError("network");
  } finally {
    clearTimeout(idle);
    signal.removeEventListener("abort", abort);
    // Drops the connection when we stopped reading early; a no-op after a complete answer.
    controller.abort();
  }
}

// ---------------------------------------------------------------------------
// Messages
// ---------------------------------------------------------------------------

const GENERIC_ERROR = "Yanıt alınamadı. Lütfen tekrar deneyin.";
const NETWORK_ERROR = "Asistana ulaşılamadı. İnternet bağlantınızı kontrol edip tekrar deneyin.";
/** For answers cut before the server's own disclaimer arrived. */
export const PARTIAL_ANSWER_NOTE = "Yanıt yarım kaldı ve kaynakları gösterilemiyor. Yatırım tavsiyesi değildir.";

/** "45 saniye", "12 dakika", "3 saat": the daily limit can be hours away. */
export function waitText(seconds: number): string {
  if (seconds < 90) return `${seconds} saniye`;
  const minutes = Math.ceil(seconds / 60);
  return minutes < 90 ? `${minutes} dakika` : `${Math.ceil(minutes / 60)} saat`;
}

export function assistantErrorMessage(error: unknown): string {
  if (!(error instanceof AssistantRequestError)) return GENERIC_ERROR;
  const wait = error.retryAfter ? `${waitText(error.retryAfter)} sonra` : "Biraz sonra";
  switch (error.code) {
    case "rate_limited":
      return `Soru sınırına ulaşıldı. ${wait} tekrar deneyin.`;
    case "busy":
      return `Asistan şu an yoğun. ${wait} tekrar deneyin.`;
    case "not_configured":
      return "Asistan şu an kapalı.";
    case "invalid":
      return "Soru boş ya da geçersiz.";
    case "network":
      return NETWORK_ERROR;
    case "server":
      return GENERIC_ERROR;
  }
}

const TOOL_LABELS: Record<string, string> = {
  methodology: "Hesaplama yöntemi okunuyor…",
  quote: "Fiyat verisi alınıyor…",
  ratios: "Finansal oranlar alınıyor…",
  statements: "Finansal tablolar okunuyor…",
  scorecard: "Analiz karnesi hesaplanıyor…",
  technical: "Teknik göstergeler alınıyor…",
  kap: "KAP bildirimleri aranıyor…",
  kap_search: "KAP bildirim metinlerinde aranıyor…",
  kap_read: "KAP bildiriminin tamamı okunuyor…",
  news: "Haberler aranıyor…",
  dividends: "Temettü geçmişi okunuyor…",
  macro: "Makro veriler alınıyor…",
  calendar: "Ekonomik takvim okunuyor…",
  ranking: "Hisseler sıralanıyor…",
  verify: "Kaynaklar kontrol ediliyor…",
};

/** Read out by VoiceOver when an answer settles; the stream itself is not announced. */
export function settledAnnouncement(turn: Turn): string | null {
  if (turn.state === "error") return turn.error;
  if (turn.state !== "done" && turn.state !== "refused") return null;
  const cited = turn.citations.filter((citation) => citation.cited).length;
  return cited > 0 ? `Yanıt hazır, ${cited} kaynak.` : "Yanıt hazır.";
}

/** What the server is doing right now, for the waiting line. */
export function progressLabel(tool: string | null): string {
  if (tool === null) return "Soru inceleniyor…";
  return Object.hasOwn(TOOL_LABELS, tool) ? TOOL_LABELS[tool] : "Veri alınıyor…";
}

// ---------------------------------------------------------------------------
// Citations
// ---------------------------------------------------------------------------

/** Where a source opens. The app's KAP list cannot show one record or a date range, so those open on the site. */
export function citationTarget(url: string): AppPathTarget | null {
  if (/^\/events\?(?:[^#]*&)?(?:event|since|until)=/.test(url)) return { kind: "browser", url: `${SITE_ORIGIN}${url}` };
  return resolveAppPath(url);
}

export const CITATION_KIND_LABELS: Record<CitationKind, string> = {
  page: "Sayfa",
  kap: "KAP",
  methodology: "Yöntem",
  news: "Haber",
  external: "Bağlantı",
};

/** Sources in number order: the ones the answer refers to, and the rest that was looked at. */
export function splitCitations(citations: readonly Citation[]): { cited: Citation[]; others: Citation[] } {
  const sorted = [...citations].sort((a, b) => a.id - b.id);
  return { cited: sorted.filter((c) => c.cited), others: sorted.filter((c) => !c.cited) };
}

// ---------------------------------------------------------------------------
// Conversation
// ---------------------------------------------------------------------------

export type TurnState = "streaming" | "done" | "refused" | "error" | "stopped";

export interface Turn {
  id: number;
  question: string;
  answer: string;
  state: TurnState;
  tool: string | null;
  citations: Citation[];
  disclaimer: string;
  error: string | null;
}

export function applyAssistantEvent(turn: Turn, event: AssistantEvent): Turn {
  // Chunks still in flight after "stop" must not revive the answer.
  if (turn.state !== "streaming") return turn;
  switch (event.type) {
    case "meta":
      return turn;
    case "status":
      return { ...turn, tool: event.tool };
    case "delta":
      return { ...turn, answer: turn.answer + event.text };
    case "discard":
      return { ...turn, answer: "" };
    case "replace":
      // The server checked the citations and sends the final text at once.
      return { ...turn, answer: event.text };
    case "done":
      return {
        ...turn,
        state: event.refused ? "refused" : "done",
        tool: null,
        citations: event.citations,
        disclaimer: event.disclaimer,
      };
    case "error":
      return { ...turn, state: "error", tool: null, error: event.detail || GENERIC_ERROR };
  }
}

/** Earlier questions sent along with a new one: only the completed answers, as on the website. */
export function historyOf(turns: readonly Turn[]): HistoryTurn[] {
  return turns
    .filter((turn) => turn.state === "done" && turn.answer)
    .flatMap((turn): HistoryTurn[] => [
      { role: "user", content: turn.question },
      { role: "assistant", content: turn.answer },
    ]);
}

export interface Conversation {
  getTurns: () => readonly Turn[];
  subscribe: (listener: () => void) => () => void;
  /** False when nothing was sent: the question is too short or an answer is still coming. */
  ask: (question: string, context: AskContext) => boolean;
  /** Asks a failed or stopped question again, in place of the old turn. */
  retry: (id: number, context: AskContext) => boolean;
  stop: () => void;
  reset: () => void;
}

export function createConversation(send: typeof askAssistant = askAssistant): Conversation {
  let turns: readonly Turn[] = [];
  let nextId = 1;
  let active: AbortController | null = null;
  const listeners = new Set<() => void>();

  const setTurns = (next: readonly Turn[]) => {
    turns = next;
    for (const listener of listeners) listener();
  };
  const update = (id: number, change: (turn: Turn) => Turn) =>
    setTurns(turns.map((turn) => (turn.id === id ? change(turn) : turn)));
  const isStreaming = () => turns.some((turn) => turn.state === "streaming");

  const start = (question: string, context: AskContext, previous: readonly Turn[]): boolean => {
    const body = buildAskBody(question, context, historyOf(previous));
    if (body.question.length < MIN_QUESTION_CHARS || isStreaming()) return false;
    const id = nextId++;
    const controller = new AbortController();
    active = controller;
    setTurns([
      ...previous,
      {
        id,
        question: body.question,
        answer: "",
        state: "streaming",
        tool: null,
        citations: [],
        disclaimer: "",
        error: null,
      },
    ]);
    const fail = (message: string) =>
      update(id, (turn) => (turn.state === "streaming" ? { ...turn, state: "error", tool: null, error: message } : turn));
    void send(body, {
      signal: controller.signal,
      onEvent: (event) => update(id, (turn) => applyAssistantEvent(turn, event)),
    }).then(
      // A stream that ended without "done" or "error" was cut on the way.
      () => fail(NETWORK_ERROR),
      (error: unknown) => fail(assistantErrorMessage(error)),
    );
    return true;
  };

  return {
    getTurns: () => turns,
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    ask: (question, context) => start(question, context, turns),
    retry(id, context) {
      const turn = turns.find((item) => item.id === id);
      if (!turn) return false;
      return start(
        turn.question,
        context,
        turns.filter((item) => item.id !== id),
      );
    },
    stop() {
      // The turn is settled first, so the abort's rejection finds nothing left to report.
      setTurns(turns.map((turn) => (turn.state === "streaming" ? { ...turn, state: "stopped", tool: null } : turn)));
      active?.abort();
      active = null;
    },
    reset() {
      setTurns([]);
      active?.abort();
      active = null;
    },
  };
}

/** Lives as long as the app: opening a source closes the sheet, and the answer must still be there. */
export const conversation = createConversation();
