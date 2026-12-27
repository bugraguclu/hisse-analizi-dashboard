export type ShareOutcome = "shared" | "dismissed" | "copied" | "failed";

/**
 * Hands a link to the system share sheet when `share` is given, otherwise copies it.
 * Closing the sheet is not an error; a sheet that cannot open falls back to copying.
 */
export async function shareLink(
  link: { title: string; url: string },
  { share, copy }: { share?: (link: { title: string; url: string }) => Promise<void>; copy?: (text: string) => Promise<void> },
): Promise<ShareOutcome> {
  if (share) {
    try {
      await share(link);
      return "shared";
    } catch (error) {
      const name = (error as { name?: unknown } | null)?.name;
      // InvalidStateError: a second tap while the sheet is already open.
      if (name === "AbortError" || name === "InvalidStateError") return "dismissed";
    }
  }
  if (!copy) return "failed";
  try {
    await copy(link.url);
    return "copied";
  } catch {
    return "failed";
  }
}
