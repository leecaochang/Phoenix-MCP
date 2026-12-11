/**
 * The Conversation Log window: recorded conversations in a configurable
 * table, newest first, with server-side search and filters, refreshed every
 * five seconds while visible unless updates are paused. Choosing a conversation shows its evidence in
 * Log Details. Clearing the log asks first and names what it removes.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useStickyState } from "../utils/stickySelection";
import { api } from "../api";
import type { AccessKeyRecord, ConversationSummary } from "../types";
import { BusyButton } from "../components/BusyButton";
import { RefreshIcon, ResultCount, StatusRegion } from "../components/common";
import { SignalIcon, conversationTitle, label, outcomeIcon, outcomeSignal, rowStatus } from "../components/ConversationRecord";
import { displayedLanguage, localeDateTime, localeDateTimeShort, localeNumber, t } from "../i18n";
import { useWindowVisible, useWorkspaceVisible } from "../shell/visibility";
import { useLogSelection } from "../shell/logDetails";
import { useOnToolbar, useToolbarTools } from "../shell/tools";
import { pauseUpdatesTool, useLogSettingsTool } from "../shell/settings";
import { ActionButton } from "../ui/ActionButton";
import { InlineConfirm } from "../ui/InlineConfirm";
import { ConfigTable, type Column } from "../ui/table/ConfigTable";
import { shownCount, useRowLimit } from "../ui/table/rowLimit";
import { useTableSettings } from "../ui/table/settings";
import { FilterInput } from "../components/FilterInput";

/** The server's own order, newest first; any other sort covers only the loaded conversations. */
const SERVER_SORT = { column: "latest", dir: "desc" } as const;

/** What each filter choice means, for the Help window. */
const SOURCE_HELP: Record<string, string> = {
  agentcli: "conversations.sourceHelp.agentcli",
  voice: "conversations.sourceHelp.voice",
  ai_task: "conversations.sourceHelp.ai_task",
  ai_image: "conversations.sourceHelp.ai_image",
  assist: "conversations.sourceHelp.assist",
  mcp: "conversations.sourceHelp.mcp",
  home_companion: "conversations.sourceHelp.home_companion",
  health: "conversations.sourceHelp.health",
};
const OUTCOME_HELP: Record<string, string> = {
  completed: "conversations.outcomeHelp.completed",
  failed: "conversations.outcomeHelp.failed",
  denied: "conversations.outcomeHelp.denied",
  pending_approval: "conversations.outcomeHelp.pending_approval",
  cancelled: "conversations.outcomeHelp.cancelled",
  interrupted: "conversations.outcomeHelp.interrupted",
  unknown: "conversations.outcomeHelp.unknown",
  running: "conversations.outcomeHelp.running",
};

const NO_KEYS: AccessKeyRecord[] = [];
const keyOf = (entry: ConversationSummary): string => entry.id;

export function ConversationsView({ accessKeys = NO_KEYS }: { accessKeys?: AccessKeyRecord[] }) {
  const accessKeyNames = useMemo(() => Object.fromEntries(accessKeys.map(key => [key.id, key.name])), [accessKeys]);
  const [entries, setEntries] = useState<ConversationSummary[]>([]);
  const rowLimit = useRowLimit();
  const [total, setTotal] = useState(0);
  const [limit, setLimit] = useState(25);
  // Filters outlive a reload of the page, kept for this tab.
  const [search, setSearch] = useStickyState("conversations:search", "");
  const [debouncedSearch, setDebouncedSearch] = useState(search);
  const [source, setSource] = useStickyState("conversations:source", "");
  const [outcome, setOutcome] = useStickyState("conversations:outcome", "");
  const [days, setDays] = useStickyState("conversations:days", "");
  // Unknown until the first read, so the "recording is off" banner never flashes while the log loads.
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [available, setAvailable] = useState(true);
  const [loading, setLoading] = useState(false);
  // Whether the log has been read once: before that, an empty list means nothing yet.
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [confirmClear, setConfirmClear] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [filtersOpen, setFiltersOpen] = useStickyState("conversations:filtersOpen", false);
  // Hidden filters, the text search included, stop applying and come back as they were.
  const filtersApply = !useOnToolbar() || filtersOpen;
  const generation = useRef(0);
  const clearingRef = useRef(false);
  const logSelection = useLogSelection();
  // My Workspace can hold this log too, with other filters: only the one on screen moves the shared choice.
  const onScreenRef = useRef(true);
  onScreenRef.current = useWorkspaceVisible();
  const selectionRef = useRef(logSelection);
  selectionRef.current = logSelection;
  useEffect(() => { const timer = window.setTimeout(() => setDebouncedSearch(search), 300); return () => clearTimeout(timer); }, [search]);
  // A renamed access key shows its current name in Log Details too.
  useEffect(() => {
    const shown = selectionRef.current?.get();
    if (shown?.kind === "conversation" && JSON.stringify(shown.accessKeyNames) !== JSON.stringify(accessKeyNames)) selectionRef.current!.set({ ...shown, accessKeyNames }, false);
  }, [accessKeyNames]);
  const load = useCallback(async (quiet = false) => {
    if (clearingRef.current) return;
    const own = ++generation.current;
    if (!quiet) setLoading(true);
    try {
      const params = filtersApply
        ? { grouped: true, search: debouncedSearch, source, outcome, since: days ? new Date(Date.now() - Number(days) * 86400000).toISOString() : undefined }
        : { grouped: true, search: "", source: "", outcome: "", since: undefined };
      const result = await api.getConversations({ ...params, limit: Math.min(100, limit) });
      for (let offset = 100; offset < Math.min(limit, result.total); offset += 100) {
        if (own !== generation.current) return;
        const page = await api.getConversations({ ...params, limit: Math.min(100, limit - offset), offset });
        result.entries.push(...page.entries);
      }
      if (own !== generation.current) return;
      const unique = [...new Map(result.entries.map(entry => [entry.id, entry])).values()];
      setEntries(unique); setLoaded(true); setTotal(result.total); setEnabled(result.enabled); setAvailable(result.available); setError("");
      // The conversation shown in Log Details follows its newer copy.
      if (onScreenRef.current) selectionRef.current?.follow(unique);
    } catch {
      // A failed background update keeps what is shown, as in the Audit Log; the next one or Refresh retries.
      if (own === generation.current && !quiet) setError(t("conversations.loadFailed"));
    }
    finally { if (own === generation.current) setLoading(false); }
  }, [limit, debouncedSearch, source, outcome, days, filtersApply]);
  const windowVisible = useWindowVisible();
  const [paused, setPaused] = useState(false);
  const updatingRef = useRef(true);
  updatingRef.current = windowVisible && !paused;
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => { if (!document.hidden && updatingRef.current) void load(true); }, 5000);
    const invalidate = () => { generation.current++; };
    return () => { clearInterval(timer); invalidate(); };
  }, [load]);
  const logSettings = useLogSettingsTool();
  const resetPage = () => setLimit(25);
  // The search is one of the filters: it shows and hides with them, and counts while hidden.
  const activeFilters = filtersApply ? [source, outcome, days, search.trim()].filter(Boolean).length : 0;
  const clearFilters = () => { setSource(""); setOutcome(""); setDays(""); setSearch(""); resetPage(); };
  // In the workspace shell, Filters and Clear Conversation History move to the toolbar; the log
  // updates itself, so Refresh is offered only while updates are paused.
  const onToolbar = useToolbarTools([{
    id: "conversationLog",
    label: t("conversations.title"),
    tools: [
      { id: "filters", label: activeFilters ? t("logs.filtersCount", { count: localeNumber(activeFilters) }) : t("logs.filters"), short: t("logs.filters"), icon: "filter", help: "help.filters",
        pressed: filtersOpen, badge: activeFilters || undefined, shared: { id: "filters", label: t("logs.filters"), countLabel: "logs.filtersCount" },
        onSelect: () => setFiltersOpen((open) => !open), onSet: setFiltersOpen },
      pauseUpdatesTool(paused, setPaused),
      // Refresh sits to the right of Pause Updates, and only while paused.
      ...(paused ? [{ id: "refresh", label: t("workspace.refreshWindow", { window: t("conversations.title") }), short: t("common.refresh"), icon: "refresh" as const, help: "help.refreshPaused",
        shared: { id: "refresh", label: t("common.refresh") }, onSelect: () => { void load(); } }] : []),
      ...logSettings,
      // Neutral until it asks to confirm, like the other destructive buttons.
      // An empty filtered list says nothing about the rest of the history, which Clear removes too.
      { id: "clear", label: t("conversations.clear"), short: t("conversations.clearShort"), icon: "delete", help: "help.clearConversations", disabled: clearing || (!entries.length && !activeFilters), onSelect: () => setConfirmClear(true) },
    ],
  }]);
  const showFilters = !onToolbar || filtersOpen;
  const confirmBanner = confirmClear && (
    <InlineConfirm label={t("conversations.clear")} tone="danger" confirmLabel={t("conversations.clear")} confirmIcon="delete"
      confirmClassName="btn btn-danger btn-sm" cancelLabel={t("common.cancel")} help={t("help.confirmClearConversations")} busy={clearing}
      onConfirm={() => void clear()} onCancel={() => setConfirmClear(false)}>
      <p>{t("conversations.clearConfirm")}</p>
    </InlineConfirm>
  );
  async function clear() {
    clearingRef.current = true; ++generation.current; setClearing(true);
    try {
      await api.clearConversations(); setEntries([]); setTotal(0); setConfirmClear(false); setError("");
      // Cleared evidence must not stay open in Log Details.
      if (selectionRef.current?.get()?.kind === "conversation") selectionRef.current.set(null, false);
    } catch { setError(t("conversations.clearFailed")); }
    finally { clearingRef.current = false; setClearing(false); setLoading(false); }
  }

  // The headings are translated, so a change of language rebuilds them.
  const language = displayedLanguage();
  const columns = useMemo((): Column<ConversationSummary>[] => [
    // Time leads, as in the Audit Log; the id stays "latest" so saved sorts still apply.
    { id: "latest", label: t("audit.rowTime"), width: 150, sortValue: (e) => e.latest_at ?? e.started_at, cell: (e) => localeDateTimeShort(e.latest_at ?? e.started_at), title: (e) => localeDateTime(e.latest_at ?? e.started_at) },
    { id: "prompt", label: t("conversations.prompt"), width: 300, maxWidth: 360, sortValue: conversationTitle, cell: (e) => conversationTitle(e), title: conversationTitle, className: "conversation-summary-title" },
    { id: "outcome", label: t("audit.rowOutcome"), width: 170, sortValue: (e) => label("outcome", rowStatus(e)),
      cell: (e) => { const status = rowStatus(e); const signal = outcomeSignal(status); return <span className={`phx-outcome conversation-status conversation-signal-${signal}`}><SignalIcon name={outcomeIcon(status)} signal={signal} />{label("outcome", status)}</span>; } },
    { id: "source", label: t("conversations.sourceLabel"), width: 140, sortValue: (e) => label("source", e.source), cell: (e) => label("source", e.source) },
    { id: "turns", label: t("logs.turns"), width: 80, sortValue: (e) => e.turns?.length ?? 1, cell: (e) => localeNumber(e.turns?.length ?? 1) },
    { id: "tools", label: t("logs.toolCalls"), width: 100, sortValue: (e) => e.tool_count, cell: (e) => localeNumber(e.tool_count) },
    { id: "changes", label: t("shell.tabChanges"), width: 100, sortValue: (e) => e.change_count, cell: (e) => localeNumber(e.change_count) },
  ], [language]); // eslint-disable-line react-hooks/exhaustive-deps
  const [tableSettings] = useTableSettings("conversationLog");
  const partialSort = entries.length < total && !!tableSettings.sort && !(tableSettings.sort.column === SERVER_SORT.column && tableSettings.sort.dir === SERVER_SORT.dir);

  return <div className="view-root conversations-view phx-log-view">
    {enabled === false && <p className="banner" data-guide="window.conversationLog#recording">{t("conversations.disabledHelp")}</p>}
    <StatusRegion>{!available && <p className="banner banner-warning">{t("conversations.storageUnavailable")}</p>}</StatusRegion>
    {error && <p className="banner banner-error" role="alert">{error}</p>}
    {confirmBanner && <div className="log-group" data-guide="window.conversationLog#clear">{confirmBanner}</div>}
    <div className="phx-filters" hidden={!showFilters} data-guide="window.conversationLog#filters">
      <div className="filter-row">
        <select className="input input-auto" data-filter="source" data-help="help.conversationSource" aria-label={t("conversations.sourceFilter")} value={source} onChange={e => { setSource(e.target.value); resetPage(); }}>
          <option value="">{t("conversations.allSources")}</option>
          {["agentcli", "voice", "ai_task", "ai_image", "assist", "mcp", "home_companion", "health"].map(value => <option key={value} value={value} data-help={SOURCE_HELP[value]}>{label("source", value)}</option>)}
        </select>
        <select className="input input-auto" data-filter="outcome" data-help="help.conversationOutcome" aria-label={t("conversations.outcomeFilter")} value={outcome} onChange={e => { setOutcome(e.target.value); resetPage(); }}>
          <option value="">{t("conversations.allOutcomes")}</option>
          {["completed", "failed", "denied", "pending_approval", "cancelled", "interrupted", "unknown", "running"].map(value => <option key={value} value={value} data-help={OUTCOME_HELP[value]}>{label("outcome", value)}</option>)}
        </select>
        <select className="input input-auto" data-filter="days" data-help="help.conversationTime" aria-label={t("conversations.timeFilter")} value={days} onChange={e => { setDays(e.target.value); resetPage(); }}>
          <option value="">{t("conversations.allDates")}</option><option value="1">{t("conversations.day")}</option><option value="7">{t("conversations.week")}</option><option value="30">{t("conversations.month")}</option>
        </select>
        {activeFilters > 0 && <ActionButton icon="clearFilters" label={t("logs.clearFilters")} help="help.clearFilters" onClick={clearFilters} />}
      </div>
      {/* The search sits below the filters, in the same wrapper, as in the Audit Log. */}
      <div className="filter-row conversation-toolbar">
        <FilterInput onClear={() => { setSearch(""); resetPage(); }} className="input" type="search" data-help="help.conversationSearch" aria-label={t("conversations.search")} placeholder={t("conversations.search")} value={search}
          onChange={e => { setSearch(e.target.value); resetPage(); }} />
        {!onToolbar && <BusyButton className="btn btn-ghost btn-sm btn-icon" busy={loading} onClick={() => void load()} aria-label={t("common.refresh")} title={t("common.refresh")}><RefreshIcon /></BusyButton>}
      </div>
    </div>
    <div className="conversation-list" aria-busy={loading} data-guide="window.conversationLog#list">
      <ConfigTable
        id="conversationLog"
        maxRows={rowLimit.limit}
        label={t("conversations.title")}
        columns={columns}
        rows={entries}
        rowKey={keyOf}
        defaultSort={SERVER_SORT}
        selectedKey={logSelection?.selectedKey("conversation")}
        onOrder={(ordered) => logSelection?.reorder("conversation", ordered, (entry) => ({ kind: "conversation", entry: entry as typeof ordered[number], ordered, accessKeyNames }), loaded && !loading)}
        onSelect={(entry, ordered) => logSelection?.set({ kind: "conversation", entry, ordered, accessKeyNames })}
        rowLabel={(e) => [conversationTitle(e), label("outcome", rowStatus(e))].join(t("common.listSeparator"))}
        rowHelp="help.conversationRow"
        empty={!loading && <div className="conversation-empty"><h3>{t("conversations.empty")}</h3><p>{t("conversations.emptyHelp")}</p></div>}
      />
    </div>
    <ResultCount count={total} query={`${debouncedSearch}|${source}|${outcome}|${days}`} loading={loading} />
    <div className="phx-table-footer" data-guide="window.conversationLog#list">
      <span className="conversation-secondary">{t("conversations.showing", { shown: localeNumber(shownCount(entries.length, rowLimit.limit)), total: localeNumber(total) })}</span>
      {partialSort && <span className="conversation-secondary">{t("table.sortedLoaded")}</span>}
      {(entries.length < total || rowLimit.hidden(entries.length)) && <ActionButton icon="loadMore" label={t("common.loadMore")} helpText={t("help.loadMore", { count: localeNumber(rowLimit.step ?? 25) })} busy={loading}
        onClick={() => { if (!rowLimit.hidden(entries.length)) setLimit(n => n + 25); rowLimit.more(); }} />}
      {!onToolbar && <ActionButton icon="clearList" label={t("conversations.clear")} className="btn btn-text" onClick={() => setConfirmClear(true)} />}
    </div>
  </div>;
}
