"use client";

import { Sparkles } from "lucide-react";
import { useAssistantStatus } from "@/components/assistant/client";
import { useOptionalShell } from "@/components/layout/shell-context";
import { buttonVariants } from "@/components/ui/button";
import type { Locale } from "@/lib/i18n";
import { useLocale } from "@/lib/locale-context";
import { cn } from "@/lib/utils";

const ASK_ABOUT: Record<Locale, (query: string) => string> = {
  tr: (query) => `Asistana sor: “${query}”`,
  en: (query) => `Ask the assistant: “${query}”`,
  fr: (query) => `Demander à l'assistant : « ${query} »`,
};

/**
 * Atlas search with no match: hand the typed text to the AI assistant instead of a dead end.
 * Renders nothing while the assistant is not available (no key, static demo).
 */
export function AtlasAskFallback({ query }: { query: string }) {
  const { locale } = useLocale();
  const shell = useOptionalShell();
  const enabled = useAssistantStatus().data?.enabled === true;
  const trimmed = query.trim();
  if (!shell || !enabled || trimmed.length < 3) return null;
  const shown = trimmed.length > 60 ? `${trimmed.slice(0, 59)}…` : trimmed;
  return (
    <button
      type="button"
      onClick={() => shell.openAssistant(trimmed)}
      className={cn(buttonVariants({ variant: "outline", size: "lg" }), "mt-4 h-auto min-h-9 max-w-full whitespace-normal py-2 pointer-coarse:min-h-11")}
    >
      <Sparkles className="text-primary" aria-hidden="true" />
      <span className="min-w-0 break-words">{ASK_ABOUT[locale](shown)}</span>
    </button>
  );
}
