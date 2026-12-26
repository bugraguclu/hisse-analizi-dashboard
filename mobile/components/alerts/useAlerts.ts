import { useCallback, useMemo, useRef, useState } from "react";
import { useFocusEffect } from "expo-router";
import { snapshotCache } from "../../lib/cache";
import {
  createAlertsApi,
  fetchAlertsRunning,
  mergeAlertRules,
  readAlertConflict,
  type AlertRule,
  type AlertRuleInput,
  type RulePatches,
} from "../../lib/alertsApi";
import { deviceRequest, newIdempotencyKey } from "../../lib/device";
import { useResource } from "../../lib/useResource";

const alertsApi = createAlertsApi(deviceRequest, newIdempotencyKey);

const RULES_CACHE_KEY = "alerts_rules";
/** Alerts are checked about once a minute on the server. */
const POLL_MS = 60_000;
const FOREGROUND_STALE_MS = 10_000;

/** The device's alerts and the ones that fired, kept fresh while the screen is open. */
export function useAlerts() {
  const [patches, setPatches] = useState<RulePatches>({});

  const rules = useResource({
    key: "alerts:rules",
    cacheKey: RULES_CACHE_KEY,
    foregroundStaleMs: FOREGROUND_STALE_MS,
    fetcher: async (signal) => {
      const loaded = await alertsApi.list(signal);
      // Every write starts a new load and aborts the running one, so a load that finishes
      // already contains all earlier writes.
      if (!signal.aborted) setPatches({});
      return loaded;
    },
  });
  const triggered = useResource({
    key: "alerts:triggered",
    cacheKey: "alerts_triggered",
    foregroundStaleMs: FOREGROUND_STALE_MS,
    fetcher: (signal) => alertsApi.triggered(signal),
  });
  const running = useResource({ key: "alerts:running", fetcher: fetchAlertsRunning });

  const list = useMemo(() => mergeAlertRules(rules.data ?? [], patches), [patches, rules.data]);

  const reloadRules = rules.reload;
  const reloadTriggered = triggered.reload;
  const reloadRunning = running.reload;
  const reload = useCallback(() => {
    reloadRules();
    reloadTriggered();
    reloadRunning();
  }, [reloadRules, reloadRunning, reloadTriggered]);

  const latest = useRef({ rules, triggered });
  latest.current = { rules, triggered };
  useFocusEffect(
    useCallback(() => {
      const timer = setInterval(() => {
        const now = latest.current;
        // Without data the screen shows an error with a retry; polling would make it flicker.
        if (now.rules.data && !now.rules.refreshing) now.rules.reload();
        if (now.triggered.data && !now.triggered.refreshing) now.triggered.reload();
      }, POLL_MS);
      return () => clearInterval(timer);
    }, []),
  );

  /** Shows a write's result at once, then reloads; a conflict puts the server's copy in the list. */
  const track = useCallback(
    async (id: string, run: () => Promise<AlertRule | null>): Promise<AlertRule | null> => {
      try {
        const result = await run();
        setPatches((current) => ({ ...current, [id]: result }));
        // The saved copy would bring back the old list on the next offline start.
        void snapshotCache.clear(RULES_CACHE_KEY);
        return result;
      } catch (error) {
        const conflict = readAlertConflict(error);
        if (conflict) {
          setPatches((current) => ({ ...current, [id]: conflict.kind === "changed" ? conflict.current : null }));
        }
        throw error;
      } finally {
        // Also after a failure: a write whose answer was lost may have been applied.
        reloadRules();
      }
    },
    [reloadRules],
  );

  const create = useCallback(
    (id: string, input: AlertRuleInput) => track(id, () => alertsApi.create(id, input)),
    [track],
  );
  const update = useCallback(
    (rule: AlertRule, input: AlertRuleInput) => track(rule.id, () => alertsApi.update(rule, input)),
    [track],
  );
  const setEnabled = useCallback(
    (rule: AlertRule, enabled: boolean) => track(rule.id, () => alertsApi.setEnabled(rule, enabled)),
    [track],
  );
  const remove = useCallback(
    (rule: AlertRule) =>
      track(rule.id, async () => {
        await alertsApi.remove(rule);
        return null;
      }),
    [track],
  );

  return { list, rules, triggered, running: running.data, reload, create, update, setEnabled, remove };
}
