/**
 * The Logs workspace's shared selection and the Log Details window that shows
 * it. Choosing an audit entry or a conversation in its log fills Log Details,
 * opening or unfolding it, and focus stays in the log. The details say which
 * log the record came from and step through that log's records in its shown
 * order. A refresh of the log keeps the chosen record and its open sections.
 */

import { createContext, useContext, useEffect, useState, useSyncExternalStore } from "react";
import { api } from "../api";
import { useAccessKeyList } from "../utils/access_key_list";
import { readSticky, writeSticky } from "../utils/stickySelection";
import type { AuditEntry, ConversationSummary } from "../types";
import { AuditEntryDetail, auditEntryKey } from "../components/AuditEntry";
import { ConversationDetail, EntryDetail, conversationTitle, label, outcomeIcon, outcomeSignal, rowStatus } from "../components/ConversationRecord";
import { DetailBar, StatusBlock } from "../components/DetailParts";
import { localeDateTime, localeNumber, t, tn } from "../i18n";
import { ActionButton } from "../ui/ActionButton";

export type LogRecord =
  | {
    kind: "audit";
    entry: AuditEntry;
    /** The log's entries in their shown order, for Previous and Next. */
    ordered: AuditEntry[];
    /** The access key's current name for an entry, as the log shows it. */
    nameOf: (entry: AuditEntry) => string;
  }
  | {
    kind: "conversation";
    entry: ConversationSummary;
    ordered: ConversationSummary[];
    accessKeyNames: Record<string, string>;
  };

export type LogKind = LogRecord["kind"];

function keyOf(record: LogRecord, entry: LogRecord["entry"] = record.entry): string {
  return record.kind === "audit" ? auditEntryKey(entry as AuditEntry) : (entry as ConversationSummary).id;
}

/**
 * A request Needs Attention asked the Audit Log to show. The window narrows
 * itself to that one request and shows the filter, so it is plain why the list
 * is short and a click clears it.
 */
export class AuditFocus {
  private value: string | null = null;
  private listeners = new Set<() => void>();
  private version = 0;
  /** Called when a request is asked for, so the shell can bring the Audit Log into view. */
  onFocus: (() => void) | null = null;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };
  getVersion = (): number => this.version;
  /** The request asked for since the last take(), if any. */
  take = (): string | null => {
    const value = this.value;
    this.value = null;
    return value;
  };

  ask(requestId: string): void {
    this.value = requestId;
    this.version++;
    for (const listener of this.listeners) listener();
    this.onFocus?.();
  }
}

export const AuditFocusContext = createContext<AuditFocus | null>(null);

export class LogSelection {
  private value: LogRecord | null = null;
  /** Each log's rows in their last shown order, so a record chosen from elsewhere lands on its row. */
  private shown = new Map<LogKind, LogRecord["entry"][]>();
  /** Logs that have already said they show no row, so reading nothing again clears no later choice. */
  private empty = new Set<LogKind>();
  private listeners = new Set<() => void>();
  private version = 0;
  /** Called after a selection, so the shell can bring Log Details into view. */
  onSelect: (() => void) | null = null;
  /** Called after Previous or Next, so the shell can size Log Details to the new record. */
  onStep: (() => void) | null = null;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };
  getVersion = (): number => this.version;
  get = (): LogRecord | null => this.value;

  /** The chosen record's key when it came from this log. */
  selectedKey = (kind: LogKind): string | null => (this.value?.kind === kind ? keyOf(this.value) : null);

  set(value: LogRecord | null, reveal = true): void {
    this.value = value;
    // Remembered for this tab, so coming back from a Home Assistant page chooses the same record again.
    writeSticky("log", value ? `${value.kind}:${keyOf(value)}` : null);
    this.version++;
    for (const listener of this.listeners) listener();
    if (value && reveal) this.onSelect?.();
  }

  /**
   * After the Conversation Log refreshes: show the chosen conversation's newer
   * copy and keep the stepping order current, without moving anything.
   */
  follow(fresh: ConversationSummary[]): void {
    const v = this.value;
    if (v?.kind !== "conversation") return;
    const byId = new Map(fresh.map((e) => [e.id, e]));
    const entry = byId.get(v.entry.id) ?? v.entry;
    const ordered = v.ordered.map((e) => byId.get(e.id)).filter((e): e is ConversationSummary => !!e);
    if (entry === v.entry && ordered.length === v.ordered.length && ordered.every((e, i) => e === v.ordered[i])) return;
    this.set({ ...v, entry, ordered }, false);
  }

  /**
   * The log's rows in their current shown order, so Previous and Next reach new rows and follow a re-sort.
   * With nothing chosen yet, the record this tab had chosen before is chosen again once its row is shown;
   * `make` builds the record as the log's own choice would. A log that has finished reading (`settled`)
   * and has come to show no row at all has nothing chosen, so Log Details clears; a conversation opened
   * from the Audit Log while its own log shows none stays.
   */
  reorder(kind: LogRecord["kind"], ordered: LogRecord["entry"][], make?: (entry: LogRecord["entry"]) => LogRecord, settled = true): void {
    this.shown.set(kind, ordered);
    const v = this.value;
    if (ordered.length) this.empty.delete(kind);
    else if (settled) {
      const before = this.empty.has(kind);
      this.empty.add(kind);
      if (before) return;
      if (v?.kind === kind) {
        this.set(null, false);
        return;
      }
    }
    if (!v && make) {
      const remembered = readSticky("log");
      const prefix = `${kind}:`;
      const entry = remembered?.startsWith(prefix)
        ? ordered.find((e) => keyOf({ kind, entry: e } as LogRecord) === remembered.slice(prefix.length)) : undefined;
      if (entry) this.set(make(entry), false);
      return;
    }
    if (v?.kind !== kind) return;
    if (ordered.length === v.ordered.length && ordered.every((e, i) => keyOf(v, e) === keyOf(v, v.ordered[i]))) return;
    this.set({ ...v, ordered } as LogRecord, false);
  }

  /**
   * Choose a conversation found from another log. When the Conversation Log has its row loaded, the
   * row is chosen, so the log highlights it and Previous and Next follow its order.
   */
  openConversation(entry: ConversationSummary, accessKeyNames: Record<string, string>): void {
    const shown = (this.shown.get("conversation") ?? []) as ConversationSummary[];
    const row = shown.find((e) => e.id === entry.id);
    this.set({ kind: "conversation", entry: row ?? entry, ordered: row ? shown : [entry], accessKeyNames });
  }

  /** Step to the previous or next record in the log's shown order. */
  step(offset: -1 | 1): void {
    const v = this.value;
    if (!v) return;
    const at = v.ordered.findIndex((e) => keyOf(v, e) === keyOf(v));
    // A record the log's filter now hides has no neighbours to step to.
    if (at < 0) return;
    const next = v.ordered[at + offset];
    if (!next) return;
    this.set({ ...v, entry: next } as LogRecord, false);
    this.onStep?.();
  }
}

export const LogSelectionContext = createContext<LogSelection | null>(null);
const noSubscribe = () => () => {};
const noVersion = () => 0;

/** The shared selection, following its changes; null outside the shell. */
export function useLogSelection(): LogSelection | null {
  const selection = useContext(LogSelectionContext);
  useSyncExternalStore(selection?.subscribe ?? noSubscribe, selection?.getVersion ?? noVersion);
  return selection;
}

/**
 * A conversation's name and status block, as Finding Details opens a finding: what was asked, then the
 * outcome and when, with how many turns, tool calls and changes it holds under them.
 */
function ConversationHeading({ entry }: { entry: ConversationSummary }) {
  const status = rowStatus(entry);
  const title = conversationTitle(entry);
  const counts = [entry.turns ? t("conversations.turns", { count: localeNumber(entry.turns.length) }) : "",
    entry.tool_count > 0 ? tn("conversations.toolCount", entry.tool_count) : "",
    entry.change_count ? tn("conversations.changeCount", entry.change_count) : "",
    entry.tool_count > 0 ? t("conversations.execution", { outcome: label("outcome", entry.execution_status) }) : ""].filter(Boolean);
  return (
    <>
      <h3 className="phx-detail-name">{title}</h3>
      <StatusBlock tone={outcomeSignal(status)} icon={outcomeIcon(status)}
        words={[label("outcome", status), localeDateTime(entry.latest_at ?? entry.started_at)]}
        notes={counts.length ? [counts.join(" \u00b7 ")] : []} />
    </>
  );
}

/**
 * View Conversation, for an audit entry whose request a conversation holds: it opens that conversation here,
 * on its Conversation Log row when that row is loaded. Nothing shows until the lookup finds one.
 */
function ViewConversationButton({ requestId, selection }: { requestId: string; selection: LogSelection }) {
  const accessKeys = useAccessKeyList();
  const [linked, setLinked] = useState<{ requestId: string; entry: ConversationSummary | null } | null>(null);
  useEffect(() => {
    if (!requestId) return;
    let cancelled = false;
    api.getConversations({ request_id: requestId, limit: 1 })
      .then((r) => { if (!cancelled) setLinked({ requestId, entry: r.entries[0] ?? null }); })
      .catch(() => { if (!cancelled) setLinked({ requestId, entry: null }); });
    return () => { cancelled = true; };
  }, [requestId]);
  const conversation = requestId && linked?.requestId === requestId ? linked.entry : null;
  if (!conversation) return null;
  return <ActionButton icon="viewConversation" label={t("audit.viewConversation")} help="help.viewConversation" className="btn btn-outline btn-sm"
    onClick={() => selection.openConversation(conversation, Object.fromEntries(accessKeys.map((k) => [k.id, k.name])))} />;
}

export function LogDetailsContent() {
  const selection = useLogSelection();
  const value = selection?.get() ?? null;
  if (!selection || !value) return <p className="phx-window-empty">{t("workspace.logDetailsEmpty")}</p>;
  const at = value.ordered.findIndex((e) => keyOf(value, e) === keyOf(value));
  const nav = (
    <div className="phx-log-details-nav" data-guide="window.logDetails#step">
      {value.kind === "audit" && <ViewConversationButton requestId={value.entry.request_id} selection={selection} />}
      <ActionButton icon="previous" label={t("workspace.previousRecord")} help="help.previousRecord" inactive={at <= 0} onClick={() => selection.step(-1)} className="btn btn-outline btn-sm" />
      <ActionButton icon="next" label={t("workspace.nextRecord")} help="help.nextRecord" inactive={at < 0 || at >= value.ordered.length - 1} onClick={() => selection.step(1)} className="btn btn-outline btn-sm" />
    </div>
  );
  // The top row names the log the record came from, and a conversation's source, as Finding Details names a category.
  const head = value.kind === "audit"
    ? <span role="heading" aria-level={3}>{t("audit.detailTitle")}</span>
    : <><span role="heading" aria-level={3}>{t("conversations.conversation")}</span><span>{label("source", value.entry.source)}</span></>;
  return (
    <div className="phx-log-details phx-detail">
      <DetailBar head={head} nav={nav} />
      {value.kind === "audit"
        ? <div className="log-group" data-guide="window.logDetails#audit-entry"><AuditEntryDetail key={auditEntryKey(value.entry)} entry={value.entry} accessKeyName={value.nameOf(value.entry)} /></div>
        : (
          <div className="phx-log-record" key={value.entry.id} data-guide="window.logDetails#conversation">
            <ConversationHeading entry={value.entry} />
            {value.entry.turns
              ? <ConversationDetail entry={value.entry} accessKeyNames={value.accessKeyNames} />
              : <EntryDetail id={value.entry.id} revision={value.entry.updated_at} accessKeyNames={value.accessKeyNames} />}
          </div>
        )}
    </div>
  );
}
