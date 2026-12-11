/**
 * The Changes workspace's shared state for its three windows: the recorded
 * changes (Changes), the chosen change's saved Before and After (Comparison),
 * and the other changes recorded for the same item (Item History). It lives at
 * shell level because a closed window's content is unmounted, while a restore
 * or a config-changed event must still reach every open window.
 *
 * Feed loading, live updates and access key names keep the former Changes
 * view's behaviour. Restoring re-checks the item's latest change before it
 * applies, so a confirmation made against an older history cannot replace a
 * newer edit unseen.
 */

import { EDITION_RESTORABLE_TYPES } from "../edition/active";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { readSticky, writeSticky } from "../utils/stickySelection";
import { api } from "../api";
import type { VersionRecord, VersionSummary } from "../types";
import { t } from "../i18n";
import { formatDateTime } from "../utils";
import { dashboardDisplayName } from "../utils/dashboard_names";
import { useLatestRequest } from "../utils/latest_request";
import { useNotify } from "../ui/notify";

// Resource types whose before/after payload is a raw text blob ({content, ...})
// rather than a structured config; these render as a line diff, not YAML.
// esphome_yaml must be listed: its payload has the same {content, bytes} shape,
// and the structured path would dump it as YAML, burying the whole file inside a
// "content: |-" block, hiding the too-large marker and offering Restore on a
// snapshot the backend would refuse.
export const RAW_CONTENT_TYPES = new Set(["yaml_config", "file", "esphome_yaml", "blueprint"]);
// Configuration file versions are history only: their text is shown, but
// Phoenix never writes it back, so they offer no Restore, unless the edition restores them.
const HISTORY_ONLY_TYPES = new Set(["yaml_config", "file", "esphome_yaml"].filter((type) => !EDITION_RESTORABLE_TYPES.includes(type)));

/** Extract the raw-text snapshot from a version side, or null. content is null
 * when the snapshot was too large to store (a non-restorable marker). */
export function rawSide(value: Record<string, unknown> | null): { content: string | null; bytes?: number } | null {
  if (value == null) return null;
  return {
    content: typeof value.content === "string" ? (value.content as string) : null,
    bytes: typeof value.bytes === "number" ? (value.bytes as number) : undefined,
  };
}

/** The item a change belongs to, as the list names it. */
export function changeLabel(v: { alias: string | null; resource_id: string; resource_type: string }): string {
  return v.alias ? dashboardDisplayName(v.alias, v.resource_type) : v.resource_id;
}

export type RestoreSide = "before" | "after";
/** The list a change was chosen from: Changes, or the chosen item's Item History. */
export type ChangesList = "changes" | "history";

/** Why the server refuses a side whatever the item holds now, by the slug it reports. */
const REFUSAL_KEYS: Record<string, string> = {
  yaml_tags: "adminError.restoreYamlTags",
  audit_only: "changes.refusalAuditOnly",
  template_incompatible: "changes.refusalTemplateIncompatible",
  entity_missing: "changes.refusalEntityMissing",
};

/** Whether a side of a change can be restored, and the reason when it cannot; `history` is null until the item's is read. */
export function restoreAvailability(record: VersionRecord, history: VersionSummary[] | null, side: RestoreSide): { ok: true } | { ok: false; reason: string } {
  if (HISTORY_ONLY_TYPES.has(record.resource_type)) return { ok: false, reason: t("changes.historyOnly") };
  const value = side === "before" ? record.before : record.after;
  if (value == null) return { ok: false, reason: t(side === "before" ? "changes.noBefore" : "changes.noAfter") };
  if (RAW_CONTENT_TYPES.has(record.resource_type) && rawSide(value)?.content == null) return { ok: false, reason: t("changes.tooLarge") };
  const refusal = record.restore_refusals?.[side];
  if (refusal) return { ok: false, reason: t(REFUSAL_KEYS[refusal] ?? "adminError.restoreNotApplicable") };
  // Restore names the item's newest change for the stale check, so neither side is offered before it is known.
  if (!history) return { ok: false, reason: t("common.loading") };
  // The newest change's After is the item's current state, so restoring it changes nothing.
  if (side === "after" && history[0]?.id === record.id) return { ok: false, reason: t("changes.alreadyLatest") };
  return { ok: true };
}

/** An API error's status and code, read without importing ApiError (tests mock the api module). */
function isNotFound(e: unknown): boolean {
  return typeof (e as { status?: unknown })?.status === "number" && (e as { status: number }).status === 404;
}
function errorCode(e: unknown): string | undefined {
  const code = (e as { code?: unknown })?.code;
  return typeof code === "string" ? code : undefined;
}

export const CHANGES_PAGE = 100;
/** How many changes one read asks for while a filter reads the rest of the history: the server's limit. */
const CHANGES_FILTER_READ = 500;
const FEED_POLL_MS = 5_000;
/** How many changes' saved Before and After are kept once read. */
const RECORDS_KEPT = 20;

/** The item a change belongs to, to tell one item's history from another's. */
const itemOf = (v: { resource_type: string; resource_id: string }): string => `${v.resource_type}|${v.resource_id}`;

// hass.connection.subscribeEvents, typed loosely (the panel receives an untyped
// hass). Returns an unsubscribe function, or null if unavailable.
type Unsub = () => void;
type Connection = { subscribeEvents?: (cb: () => void, ev: string) => Promise<Unsub> };
async function subscribeConfigChanged(conn: Connection | undefined, cb: () => void): Promise<Unsub | null> {
  if (!conn?.subscribeEvents) return null;
  try {
    return await conn.subscribeEvents(cb, "phoenix_mcp_config_changed");
  } catch {
    return null;
  }
}

export interface ChangesState {
  feed: VersionSummary[];
  loading: boolean;
  loadingMore: boolean;
  error: string | null;
  hasMore: boolean;
  /** How many changes are recorded in all, loaded or not. */
  total: number;
  refresh: () => void;
  loadMore: () => void;
  /** Read the changes not loaded yet, for a filter that looks through all of them. */
  loadRest: () => void;
  /** access_key_id to the key's current name, active and archived keys alike. */
  names: Map<string, string>;

  selectedId: string | null;
  /** Choose a change; `order` is the list it was chosen from, in its shown order, for Previous and Next. */
  select: (id: string | null, order?: readonly string[], list?: ChangesList) => void;
  /**
   * A list's shown order, each time it changes (Load More, a new sort), so Previous and Next reach rows added
   * since the choice; only the list the change was chosen from counts.
   */
  follow: (list: ChangesList, order: readonly string[]) => void;
  /** The change before (-1) or after (1) the chosen one in the list it was chosen from; null at either end. */
  neighbour: (delta: -1 | 1) => string | null;
  step: (delta: -1 | 1) => void;
  /** The chosen change with its saved Before and After. */
  record: VersionRecord | null;
  recordLoading: boolean;
  recordError: string | null;
  /** Every recorded change of the chosen change's item, newest first; null until they are read. */
  history: VersionSummary[] | null;

  /** The side being confirmed, with the item's latest change when Restore was chosen. */
  confirm: { side: RestoreSide; latestId: string | null } | null;
  askRestore: (side: RestoreSide) => void;
  cancelRestore: () => void;
  restore: () => Promise<void>;
  restoring: boolean;
  restoreError: string | null;
}

const ChangesContext = createContext<ChangesState | null>(null);

/** The Changes workspace's state; null outside its provider. */
export function useChanges(): ChangesState | null {
  return useContext(ChangesContext);
}

export function ChangesProvider({ hass, active = true, children }: {
  hass: unknown;
  /** The workspace is on screen: the feed polls only then. */
  active?: boolean;
  children: ReactNode;
}) {
  const notify = useNotify();
  const [feed, setFeed] = useState<VersionSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [total, setTotal] = useState(0);
  const hasMore = feed.length < total;
  const [names, setNames] = useState<Map<string, string>>(() => new Map());

  // access_key_id -> latest known name, so a renamed access key shows its new name here.
  // Covers archived access keys too, so a renamed-then-revoked access key resolves to its
  // final name rather than the one captured with the change.
  const loadNames = useCallback(async () => {
    try {
      const [activeKeys, archived] = await Promise.all([
        api.listAccessKeys(),
        api.listArchivedAccessKeys().catch(() => []),
      ]);
      const map = new Map<string, string>();
      for (const k of archived) map.set(k.id, k.name);
      for (const k of activeKeys) map.set(k.id, k.name);
      setNames(map);
    } catch {
      // Names fall back to the value captured with each change.
    }
  }, []);
  useEffect(() => { void loadNames(); }, [loadNames]);

  // offset === 0 always replaces the feed (a fresh top page), because the feed
  // is a live list; Load More passes the next offset and appends. The feed is
  // loaded from several places with no ordering between them, so a superseded
  // response is dropped rather than allowed to put an older page back.
  const beginLoad = useLatestRequest();
  // How far the server's feed has been read. A change recorded between reads repeats an old row
  // on the next page; that row is dropped, and feed.length falls behind this.
  const readTo = useRef(0);
  const loadFeed = useCallback(async (offset = 0, background = false, limit = CHANGES_PAGE) => {
    const isLatest = beginLoad();
    if (!background && offset === 0) setLoading(true);
    if (offset > 0) setLoadingMore(true);
    if (!background) setError(null);
    try {
      const resp = await api.listVersions({ limit, offset });
      if (!isLatest()) return;
      setError(null);
      setFeed((prev) => {
        if (offset > 0) {
          readTo.current = offset + resp.versions.length;
          const shown = new Set(prev.map((v) => v.id));
          return [...prev, ...resp.versions.filter((v) => !shown.has(v.id))];
        }
        // A background update with more pages loaded adds only the changes not shown yet, at the top, so the
        // pages below stay (they vanished every few seconds before). A foreground load starts over.
        if (background && prev.length > resp.versions.length) {
          const seen = new Set(prev.map((v) => v.id));
          const fresh = resp.versions.filter((v) => !seen.has(v.id));
          return fresh.length ? [...fresh, ...prev] : prev;
        }
        readTo.current = resp.versions.length;
        return resp.versions;
      });
      setTotal(resp.total);
    } catch (e: unknown) {
      if (!background && isLatest()) setError(e instanceof Error ? e.message : t("changes.loadFailed"));
    } finally {
      if (isLatest()) {
        // A background top-page refresh can supersede a foreground one; its
        // response satisfies the same request, so it releases the loading state too.
        if (offset === 0) setLoading(false);
        setLoadingMore(false);
      }
    }
  }, [beginLoad]);
  useEffect(() => { void loadFeed(0); }, [loadFeed]);

  // ---- The chosen change and its item's history ---------------------------

  // The chosen change outlives the panel: coming back from a Home Assistant page chooses it again.
  const [selectedId, setSelectedId] = useState<string | null>(() => readSticky("changes"));
  useEffect(() => { writeSticky("changes", selectedId); }, [selectedId]);
  const selectedRef = useRef(selectedId);
  selectedRef.current = selectedId;
  const [record, setRecord] = useState<VersionRecord | null>(null);
  const [recordLoading, setRecordLoading] = useState(false);
  const [recordError, setRecordError] = useState<string | null>(null);
  // Kept with the item it belongs to: the change before can be of another item, whose newest change says
  // nothing about what may be restored here.
  const [itemHistory, setItemHistory] = useState<{ item: string; versions: VersionSummary[] } | null>(null);
  const history = record && itemHistory?.item === itemOf(record) ? itemHistory.versions : null;
  const [confirm, setConfirm] = useState<ChangesState["confirm"]>(null);
  const [restoring, setRestoring] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  // A copy once read is kept, so stepping back to it, or to a neighbour fetched ahead, shows it at once
  // instead of a loading state. What was recorded never changes, but why Restore would refuse a side, and
  // the active content a restore would bring back, follow the item as it is now: choosing a change reads it
  // again, and Restore checks once more before it applies.
  const recordCache = useRef(new Map<string, VersionRecord>());
  const fetchRecord = useCallback((id: string): Promise<VersionRecord> => api.getVersion(id).then((r) => {
    const cache = recordCache.current;
    // A record holds the item's whole configuration twice, so only the ones read last are kept.
    cache.delete(id);
    cache.set(id, r);
    if (cache.size > RECORDS_KEPT) cache.delete(cache.keys().next().value!);
    return r;
  }), []);
  const beginRecord = useLatestRequest();
  useEffect(() => {
    if (!selectedId) {
      setRecord(null);
      return;
    }
    const isLatest = beginRecord();
    const cached = recordCache.current.get(selectedId);
    if (cached) setRecord(cached);
    setRecordLoading(!cached);
    setRecordError(null);
    fetchRecord(selectedId)
      .then((r) => {
        if (!isLatest()) return;
        setRecord(r);
        return api.listVersions({ resource_type: r.resource_type, resource_id: r.resource_id })
          .then((resp) => { if (isLatest()) setItemHistory({ item: itemOf(r), versions: resp.versions }); })
          // The next background update reads it again.
          .catch(() => undefined);
      })
      .catch((e: unknown) => {
        if (!isLatest()) return;
        setRecord(null);
        // Gone: evicted by the item's limit of 20 while the list still showed it. It leaves the list.
        if (isNotFound(e)) {
          recordCache.current.delete(selectedId);
          setFeed((prev) => prev.filter((v) => v.id !== selectedId));
          setRecordError(t("changes.versionGone"));
        } else {
          setRecordError(e instanceof Error ? e.message : t("changes.loadVersionFailed"));
        }
      })
      .finally(() => { if (isLatest()) setRecordLoading(false); });
  }, [selectedId, beginRecord, fetchRecord]);

  const beginHistory = useLatestRequest();
  const recordRef = useRef(record);
  recordRef.current = record;
  /** Reload the chosen change and its item's history, so the Restore choices and the stale check stay current. */
  const reloadHistory = useCallback(async () => {
    const r = recordRef.current;
    if (!r) return;
    const isLatest = beginHistory();
    void fetchRecord(r.id)
      .then((current) => { if (isLatest() && recordRef.current?.id === r.id) setRecord(current); })
      .catch(() => undefined);
    try {
      const resp = await api.listVersions({ resource_type: r.resource_type, resource_id: r.resource_id });
      if (isLatest() && recordRef.current?.id === r.id) setItemHistory({ item: itemOf(r), versions: resp.versions });
    } catch {
      // The history shown stays as it was; the restore check reads it again anyway.
    }
  }, [beginHistory, fetchRecord]);

  // Live: Phoenix fires phoenix_mcp_config_changed when an agent or a restore records a change.
  // Home Assistant hands the panel a new hass on every state change; the connection behind it stays.
  const connection = (hass as { connection?: Connection } | null)?.connection;
  useEffect(() => {
    let unsub: Unsub | null = null;
    let cancelled = false;
    void subscribeConfigChanged(connection, () => { void loadFeed(0, true); void reloadHistory(); })
      .then((u) => { if (cancelled) u?.(); else unsub = u; });
    return () => { cancelled = true; unsub?.(); };
  }, [connection, loadFeed, reloadHistory]);

  // Poll as a fallback (a dropped event or a reconnect) while the workspace is on screen.
  const historyMissing = useRef(false);
  historyMissing.current = !!record && !history;
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => {
      if (document.hidden) return;
      void loadFeed(0, true);
      if (historyMissing.current) void reloadHistory();
    }, FEED_POLL_MS);
    return () => clearInterval(id);
  }, [active, loadFeed, reloadHistory]);

  const [order, setOrder] = useState<readonly string[]>([]);
  const orderList = useRef<ChangesList>("changes");
  const select = useCallback((id: string | null, chosenFrom?: readonly string[], list: ChangesList = "changes") => {
    setSelectedId(id);
    if (chosenFrom) { setOrder(chosenFrom); orderList.current = list; }
    setConfirm(null);
    setRestoreError(null);
  }, []);
  const chosen = useRef<string | null>(null);
  chosen.current = selectedId;
  // Only while the chosen change is still in that list: a filter that hides it keeps the order it was chosen from.
  const follow = useCallback((list: ChangesList, next: readonly string[]) => {
    if (list !== orderList.current || !chosen.current || !next.includes(chosen.current)) return;
    setOrder((prev) => (prev.length === next.length && prev.every((id, i) => id === next[i]) ? prev : next));
  }, []);
  const neighbour = (delta: -1 | 1): string | null => {
    const at = selectedId ? order.indexOf(selectedId) : -1;
    return at >= 0 ? order[at + delta] ?? null : null;
  };
  // Read the changes on either side ahead of time, so Previous and Next show them at once.
  useEffect(() => {
    if (!selectedId) return;
    const at = order.indexOf(selectedId);
    if (at < 0) return;
    for (const id of [order[at - 1], order[at + 1]]) if (id && !recordCache.current.has(id)) fetchRecord(id).catch(() => undefined);
  }, [selectedId, order, fetchRecord]);
  const step = (delta: -1 | 1) => {
    const next = neighbour(delta);
    if (next) select(next);
  };

  const askRestore = useCallback((side: RestoreSide) => {
    // Not while the shown change is the previous choice, still on screen as the new one loads.
    if (!record || !history || record.id !== selectedRef.current || !restoreAvailability(record, history, side).ok) return;
    setRestoreError(null);
    setConfirm({ side, latestId: history[0]?.id ?? null });
  }, [record, history]);

  // A second press arrives before `restoring` has drawn.
  const restoreRunning = useRef(false);
  const restore = useCallback(async () => {
    const r = record;
    const c = confirm;
    if (!r || !c || restoreRunning.current) return;
    restoreRunning.current = true;
    const item = itemOf(r);
    // Choosing another change closes this confirmation; what it opened since is its own.
    const closeConfirm = () => { if (selectedRef.current === r.id) setConfirm(null); };
    const name = changeLabel(r);
    const side = t(c.side === "before" ? "common.before" : "common.after");
    setRestoring(true);
    setRestoreError(null);
    try {
      // The stale check: the item's latest change must still be the one seen when Restore was chosen.
      // The record is read again too: an edit made in Home Assistant records no change, yet can leave
      // active content to review that the confirmation did not name.
      const [versions, current] = await Promise.all([
        api.listVersions({ resource_type: r.resource_type, resource_id: r.resource_id }),
        fetchRecord(r.id),
      ]);
      const fresh = versions.versions;
      if (selectedRef.current !== r.id) return;
      setItemHistory({ item, versions: fresh });
      setRecord(current);
      const named = r.restore_active_content?.[c.side] ?? [];
      const unnamed = (current.restore_active_content?.[c.side] ?? []).some((item) => !named.includes(item));
      if ((fresh[0]?.id ?? null) !== c.latestId || unnamed || !restoreAvailability(current, fresh, c.side).ok) {
        closeConfirm();
        notify(t("changes.restoreStale", { name }), "error");
        return;
      }
      await api.restoreVersion(r.id, c.side, c.latestId);
      closeConfirm();
      notify(t("changes.restored", { name, side, time: formatDateTime(r.timestamp) }));
      await loadFeed(0, true);
      // A restore records a change of its own: show it. The restore is done, so a read that fails here is not its failure.
      const after = await api.listVersions({ resource_type: r.resource_type, resource_id: r.resource_id }).then((resp) => resp.versions, () => null);
      if (!after || selectedRef.current !== r.id) return;
      setItemHistory({ item, versions: after });
      // It joins the order Previous and Next step through, at the top where the list shows it.
      if (after[0] && after[0].id !== c.latestId && after[0].id !== r.id) select(after[0].id, [after[0].id, ...order.filter((id) => id !== after[0].id)]);
    } catch (e: unknown) {
      closeConfirm();
      // The server's own stale check: another change landed between the panel's check and the restore.
      if (errorCode(e) === "stale_version") {
        notify(t("changes.restoreStale", { name }), "error");
        void reloadHistory();
      } else {
        const message = e instanceof Error ? e.message : t("changes.restoreFailed");
        if (selectedRef.current === r.id) setRestoreError(message);
        // Comparison shows another change by now, so the failure names the item it belongs to.
        else notify(t("common.labelValue", { label: name, value: message }), "error");
      }
    } finally {
      restoreRunning.current = false;
      setRestoring(false);
    }
  }, [record, confirm, notify, loadFeed, select, reloadHistory, order, fetchRecord]);

  const value: ChangesState = {
    feed, loading, loadingMore, error, hasMore, total,
    refresh: () => { void loadFeed(0); void loadNames(); void reloadHistory(); },
    loadMore: () => { if (!loadingMore) void loadFeed(Math.max(feed.length, readTo.current)); },
    loadRest: () => { if (!loadingMore) void loadFeed(Math.max(feed.length, readTo.current), false, CHANGES_FILTER_READ); },
    names,
    selectedId, select, follow, neighbour, step, record, recordLoading, recordError, history,
    confirm, askRestore, cancelRestore: () => setConfirm(null), restore, restoring, restoreError,
  };
  return <ChangesContext.Provider value={value}>{children}</ChangesContext.Provider>;
}
