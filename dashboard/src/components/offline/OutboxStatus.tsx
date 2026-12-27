"use client";

import { useState } from "react";
import { CloudUpload, TriangleAlert } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useOnlineStatus } from "@/hooks/use-network-status";
import { useOutbox } from "@/hooks/use-outbox";
import { useLocale } from "@/lib/locale-context";
import { adoptServerNote, deleteNote, saveNote } from "@/lib/notes/notes-store";
import type { OutboxEntry, Resolution } from "@/lib/offline-outbox/core";
import { enqueueMutation, flushOutbox, resolveOutboxEntry } from "@/lib/offline-outbox/runtime";

/**
 * "2 değişiklik gönderilmeyi bekliyor" while queued changes wait for the
 * connection, and every conflict or rejected change with the user's choices.
 * Nothing in the queue disappears without the user seeing it.
 */
export function OutboxStatus() {
  const { t } = useLocale();
  const online = useOnlineStatus();
  const { entries, pending, conflicts, rejected } = useOutbox();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);

  if (pending + conflicts + rejected === 0) return null;
  const problems = entries.filter((entry) => entry.status !== "pending");

  const whatOf = (entry: OutboxEntry) =>
    entry.entity.startsWith("note:") ? t("outbox.what.note", { label: entry.label }) : t("outbox.what.alert", { label: entry.label });

  const describe = (entry: OutboxEntry) => {
    const what = whatOf(entry);
    return entry.status === "conflict" ? t("outbox.conflict", { what }) : t("outbox.rejected", { what, reason: entry.error ?? "—" });
  };

  /** Undo of "use the server's" / "discard": the visitor's version is queued again. */
  const bringBack = async (entry: OutboxEntry) => {
    if (entry.kind === "note.put" && typeof entry.payload?.text === "string") return saveNote(entry.target, entry.payload.text);
    if (entry.kind === "note.delete") return deleteNote(entry.target);
    const version = entry.current?.version;
    const { entity, target, payload, deviceKey, label } = entry;
    // An edit of a rule that is gone on the server creates it again (as "keep mine" does).
    const kind = entry.kind === "alert.update" && entry.current === null ? "alert.create" : entry.kind;
    const base = kind === "alert.create" ? null : typeof version === "number" ? version : entry.base;
    await enqueueMutation({ entity, kind, target, payload, base, deviceKey, label });
  };

  const sendNow = async () => {
    setBusy(true);
    try {
      const summary = await flushOutbox();
      if (summary === null || summary.transient) toast.error(t("outbox.sendFailed"));
    } finally {
      setBusy(false);
    }
  };

  const resolve = async (entry: OutboxEntry, resolution: Resolution) => {
    setBusy(true);
    try {
      await resolveOutboxEntry(entry.id, resolution);
      if (resolution !== "keep-mine") {
        if (entry.entity.startsWith("note:")) adoptServerNote(entry.target, resolution === "use-server" ? entry.current ?? null : undefined);
        void queryClient.invalidateQueries({ queryKey: ["me"] });
        toast(t("outbox.dropped", { what: whatOf(entry) }), {
          duration: 10_000,
          action: { label: t("watchlist.undo"), onClick: () => void bringBack(entry).catch(() => toast.error(t("outbox.failed"))) },
        });
      }
    } catch {
      toast.error(t("outbox.failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="border-b border-border bg-muted/40 px-4 py-2 text-xs md:px-6">
      <div className="mx-auto max-w-7xl space-y-1.5">
        {pending > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p role="status" className="flex items-center gap-2 text-foreground">
              <CloudUpload className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
              {pending === 1 ? t("outbox.pendingOne") : t("outbox.pendingMany", { count: pending })}
              {!online ? <span className="text-muted-foreground">· {t("outbox.whenOnline")}</span> : null}
            </p>
            {online ? (
              <Button variant="link" disabled={busy} aria-busy={busy} onClick={() => void sendNow()}>
                {busy ? t("outbox.sending") : t("outbox.sendNow")}
              </Button>
            ) : null}
          </div>
        ) : null}
        {problems.length > 0 ? (
          <ul aria-label={t("outbox.problemsLabel")} className="space-y-1.5">
            {problems.map((entry) => (
              <li key={entry.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                <p role="alert" className="flex min-w-0 items-start gap-2 text-foreground">
                  <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" aria-hidden="true" />
                  <span className="min-w-0 text-pretty">{describe(entry)}</span>
                </p>
                <div className="flex shrink-0 gap-3">
                  {entry.status === "conflict" ? (
                    <>
                      <Button variant="link" disabled={busy} onClick={() => void resolve(entry, "keep-mine")}>
                        {t("outbox.keepMine")}
                      </Button>
                      <Button variant="link" disabled={busy} onClick={() => void resolve(entry, "use-server")}>
                        {t("outbox.useServer")}
                      </Button>
                    </>
                  ) : (
                    <Button variant="link" disabled={busy} onClick={() => void resolve(entry, "discard")}>
                      {t("outbox.discard")}
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </div>
  );
}
