import type { Locale } from "./i18n";

const TEXT = {
  timeout: { tr: "Sunucu zamanında yanıt vermedi.", en: "The server took too long to respond.", fr: "Le serveur n'a pas répondu à temps." },
  network: { tr: "Sunucuya ulaşılamadı. Bağlantınızı kontrol edin.", en: "Could not reach the server. Check your connection.", fr: "Serveur injoignable. Vérifiez votre connexion." },
  rateLimited: { tr: "Çok fazla istek gönderildi. Biraz sonra tekrar deneyin.", en: "Too many requests. Please try again shortly.", fr: "Trop de requêtes. Réessayez dans un instant." },
  unavailable: { tr: "Veri şu anda alınamıyor.", en: "The data is not available right now.", fr: "Les données sont momentanément indisponibles." },
  rejected: { tr: "İstek kabul edilmedi.", en: "The request was not accepted.", fr: "La demande n'a pas été acceptée." },
  generic: { tr: "İşlem tamamlanamadı.", en: "Something went wrong.", fr: "L'opération n'a pas abouti." },
} satisfies Record<string, Record<Locale, string>>;

/**
 * What to tell the visitor about a failed request (`ApiError` or `DeviceApiError`). The server
 * explains a refused request in Turkish only, so that text is shown to Turkish readers alone.
 */
export function errorText(error: unknown, locale: Locale): string {
  if (!(error instanceof Error)) return TEXT.generic[locale];
  const { status, code } = error as Error & { status?: number | null; code?: string | null };
  if (code === "timeout" || status === 408) return TEXT.timeout[locale];
  if (code === "network" || status === null) return TEXT.network[locale];
  if (status === undefined) return TEXT.generic[locale];
  if (status === 429) return TEXT.rateLimited[locale];
  if (status >= 500) return TEXT.unavailable[locale];
  return locale === "tr" && error.message ? error.message : TEXT.rejected[locale];
}
