"use client";

import { useEffect, useRef } from "react";
import { Check, LayoutGrid, Plus, Redo2, RotateCcw, TriangleAlert, Undo2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWidgetI18n } from "./i18n";
import { useLayoutsUnsaved } from "./store";
import type { LayoutEditor } from "./use-layout-editor";

/** Whether the focused element just left the page, so the focus can be handed on. */
function focusIsLost(): boolean {
  return !document.activeElement || document.activeElement === document.body;
}

/** "Customize" in a page header. While editing it gives way to the edit bar, which has the one "Done". */
export function EditLayoutButton({ editor, compact = false, className }: { editor: LayoutEditor; /** Icon only below sm. */ compact?: boolean; className?: string }) {
  const { t } = useWidgetI18n();
  const label = (text: string) => (compact ? <span className="max-sm:sr-only">{text}</span> : text);
  const ref = useRef<HTMLButtonElement>(null);
  const wasEditing = useRef(editor.editing);
  useEffect(() => {
    // "Done" went away with the bar: its focus comes back here, without scrolling.
    if (wasEditing.current && !editor.editing && focusIsLost()) ref.current?.focus({ preventScroll: true });
    wasEditing.current = editor.editing;
  }, [editor.editing]);
  if (editor.editing) return null;
  return (
    <Button ref={ref} variant="outline" disabled={editor.pending} onClick={() => editor.setEditing(true)} title={t("edit.buttonLabel")} className={className}>
      <LayoutGrid aria-hidden />
      {label(t("edit.button"))}
      {editor.customized ? <span aria-hidden className="size-1.5 rounded-full bg-primary" /> : null}
      {editor.customized ? <span className="sr-only">({t("edit.customized")})</span> : null}
    </Button>
  );
}

/**
 * The editing toolbar: add, undo/redo, reset, done. It starts above the board
 * and stays at the top of the window while the page scrolls, so undo and
 * "Done" are at hand on a long page (globals.css keeps cards scrolled into
 * view clear of it). Phones get the buttons alone in one row; the hint goes
 * above them and scrolls away.
 */
export function EditBar({ editor, widgets, onAdd, onReset, hint }: { editor: LayoutEditor; widgets: number; onAdd: () => void; onReset: () => void; hint: string }) {
  const { t } = useWidgetI18n();
  const unsaved = useLayoutsUnsaved();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // "Customize" went away when this appeared: keyboard users continue from the bar.
    if (focusIsLost()) ref.current?.focus({ preventScroll: true });
  }, []);
  const warning = (
    <span className="inline-flex items-start gap-1.5 font-medium text-destructive">
      <TriangleAlert aria-hidden className="mt-px size-3.5 shrink-0" />
      {t("edit.unsaved")}
    </span>
  );
  return (
    <>
    <p role={unsaved ? "alert" : undefined} className="mb-2 text-xs leading-relaxed text-muted-foreground sm:hidden">{unsaved ? warning : hint}</p>
    <div
      ref={ref}
      role="toolbar"
      tabIndex={-1}
      aria-label={t("edit.toolbar")}
      className="sticky top-2 z-[35] mb-4 flex items-center justify-between gap-3 popover-surface px-3 py-2 max-sm:px-2"
    >
      <div className="flex min-w-0 flex-col leading-tight max-sm:sr-only">
        <span className="text-xs font-semibold text-foreground">
          {t("edit.mode")} <span className="font-normal text-muted-foreground">· {t("edit.count", { count: widgets })}</span>
        </span>
        <span role={unsaved ? "alert" : undefined} className="text-2xs leading-snug text-muted-foreground max-sm:hidden">{unsaved ? warning : hint}</span>
      </div>
      <div className="flex shrink-0 items-center gap-1 max-sm:w-full max-sm:justify-between">
        <Button variant="outline" onClick={onAdd} className="px-2.5">
          <Plus aria-hidden />
          <span className="max-sm:sr-only">{t("edit.add")}</span>
        </Button>
        <span aria-hidden className="mx-0.5 h-5 w-px bg-border max-sm:hidden" />
        <Button variant="ghost" size="icon" onClick={editor.undo} disabled={!editor.canUndo} aria-label={t("edit.undo")} title={`${t("edit.undo")} (⌘Z)`}>
          <Undo2 aria-hidden />
        </Button>
        <Button variant="ghost" size="icon" onClick={editor.redo} disabled={!editor.canRedo} aria-label={t("edit.redo")} title={`${t("edit.redo")} (⇧⌘Z)`}>
          <Redo2 aria-hidden />
        </Button>
        {editor.reset ? (
          <Button variant="ghost" onClick={onReset} title={t("edit.reset")} disabled={!editor.customized} className="px-2.5">
            <RotateCcw aria-hidden />
            <span className="max-lg:sr-only">{t("edit.reset")}</span>
          </Button>
        ) : null}
        <span aria-hidden className="mx-0.5 h-5 w-px bg-border max-sm:hidden" />
        <Button onClick={() => editor.setEditing(false)}>
          <Check aria-hidden />
          {t("edit.done")}
        </Button>
      </div>
    </div>
    </>
  );
}
