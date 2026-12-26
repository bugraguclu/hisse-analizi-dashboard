import { IS_DEMO } from "./demo.ts";

/**
 * Server-side list of the companies on Borsa İstanbul (ticker → name), for the
 * sitemap, page titles and share images. One request to the API every few hours
 * per server; an unreachable API never fails or delays a page for long: the last
 * list is kept, and without one the caller gets an empty map after its wait.
 */

export type CompanyNames = ReadonlyMap<string, string>;

const FRESH_MS = 6 * 60 * 60 * 1000;
const RETRY_MS = 60 * 1000;
const REQUEST_TIMEOUT_MS = 8000;
const TICKER_RE = /^[A-Z0-9]{2,10}$/;

function companiesUrl(): string {
  const base = process.env.API_URL?.trim() || process.env.NEXT_PUBLIC_API_URL?.trim() || "http://localhost:8000";
  return `${base.replace(/\/+$/, "")}/market/companies/all`;
}

export function parseCompanies(payload: unknown): Map<string, string> {
  const rows = (payload as { companies?: unknown } | null)?.companies;
  const names = new Map<string, string>();
  if (!Array.isArray(rows)) return names;
  for (const row of rows as Array<{ symbol?: unknown; name?: unknown } | null>) {
    const symbol = typeof row?.symbol === "string" ? row.symbol.trim().toUpperCase() : "";
    if (TICKER_RE.test(symbol)) names.set(symbol, typeof row?.name === "string" ? row.name.trim() : "");
  }
  return names;
}

export function createCompanyDirectory({
  fetchImpl = (url: string, init: RequestInit) => fetch(url, init),
  now = () => Date.now(),
}: {
  fetchImpl?: (url: string, init: RequestInit) => Promise<Response>;
  now?: () => number;
} = {}) {
  let names: CompanyNames = new Map();
  let nextRefresh = 0;
  let pending: Promise<void> | null = null;

  async function refresh(): Promise<void> {
    try {
      const response = await fetchImpl(companiesUrl(), { cache: "no-store", signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const loaded = parseCompanies(await response.json());
      if (loaded.size === 0) throw new Error("empty company list");
      names = loaded;
      nextRefresh = now() + FRESH_MS;
    } catch (error) {
      nextRefresh = now() + RETRY_MS;
      console.error("Company list could not be loaded:", error instanceof Error ? error.message : error);
    }
  }

  /** The list; waits at most `waitMs`, and only while none has been loaded yet. */
  return async function companyNames(waitMs: number): Promise<CompanyNames> {
    if (!pending && now() >= nextRefresh) {
      pending = refresh().finally(() => {
        pending = null;
      });
    }
    if (names.size === 0 && pending) {
      let timer: ReturnType<typeof setTimeout> | undefined;
      await Promise.race([
        pending,
        new Promise<void>((resolve) => {
          timer = setTimeout(resolve, waitMs);
        }),
      ]);
      clearTimeout(timer);
    }
    return names;
  };
}

const directory = createCompanyDirectory();

export async function companyNames(waitMs: number): Promise<CompanyNames> {
  return IS_DEMO ? new Map() : directory(waitMs);
}
