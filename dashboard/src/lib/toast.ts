import { toast as sonner, type ExternalToast } from "sonner";
import { NOTICE } from "./timing.ts";

type Message = Parameters<typeof sonner>[0];

function timed(kind: "info" | "error", options?: ExternalToast): ExternalToast {
  return { duration: options?.action ? NOTICE.action : NOTICE[kind], ...options };
}

/** Sonner's `toast` with the site's durations (lib/timing.ts): longer for errors, longest when there is a button. */
export const toast = Object.assign((message: Message, options?: ExternalToast) => sonner(message, timed("info", options)), {
  success: (message: Message, options?: ExternalToast) => sonner.success(message, timed("info", options)),
  warning: (message: Message, options?: ExternalToast) => sonner.warning(message, timed("error", options)),
  error: (message: Message, options?: ExternalToast) => sonner.error(message, timed("error", options)),
  dismiss: sonner.dismiss,
});
