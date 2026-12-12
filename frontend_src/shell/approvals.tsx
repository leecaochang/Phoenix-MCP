/**
 * The Approvals workspace's shared state for its three windows: the request
 * list (Approvals), the request under review and the decisions on it (Review),
 * and its metadata, inputs and result (Request Details). It lives at shell
 * level because a closed window's content is unmounted, while a deep link, an
 * approval event or a decision must still reach Review.
 *
 * Loading, polling, deep links, claims, batch approval and the Agent Chat
 * review signals keep the former Approvals view's behaviour; a decided request
 * stays in Review with its outcome instead of disappearing.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { readSticky, writeSticky } from "../utils/stickySelection";
import { api } from "../api";
import type { ApprovalRecord, ApprovalStatus, BatchApproveResult } from "../types";
import { t } from "../i18n";
import { friendlyToolName } from "../utils";
import { AGENTCHAT_FOLLOW_UP_EVENT, followUpApprovalIds, notifyAgentChatReviewClosed, notifyAgentChatReviewDecided } from "../utils/agentchat_review";
import { clearReasonDraft, getReasonDraft, setReasonDraft } from "../utils/approval_reason_draft";
import { friendlyApprovalSummary } from "../utils/approval_summary";
import { diffSummary } from "../utils/approval_text";
import { useLatestRequest } from "../utils/latest_request";
import { matchesListSearch } from "../utils/list_search";

/** Which requests the list shows: Pending, History (every resolved one), All, or one resolved status. */
export type ApprovalsScope = "pending" | "history" | "all" | Exclude<ApprovalStatus, "pending">;
export const APPROVALS_SCOPES: readonly ApprovalsScope[] = ["pending", "history", "all", "approved", "rejected", "failed", "expired", "cancelled"];

const POLL_INTERVAL_MS = 10_000;
/** How long after a read of one request got no answer it is tried again. */
const RETRY_MS = 3_000;
export const APPROVALS_PAGE = 50;
/** The server's MAX_BATCH_APPROVALS: a larger batch is refused whole. */
export const MAX_BATCH_APPROVALS = 50;

/**
 * Whether an approval's diff asks the approver for a typed value: its `approver_input` is an
 * object (not an array) with a string `name`. The server and Agent Chat apply the same test.
 */
export function asksForValue(diff: unknown): boolean {
  if (typeof diff !== "object" || diff === null || Array.isArray(diff)) return false;
  const input = (diff as { approver_input?: unknown }).approver_input;
  return typeof input === "object" && input !== null && !Array.isArray(input)
    && typeof (input as { name?: unknown }).name === "string";
}

/** Approving this request needs a value the administrator types in Review. */
export function needsSecretValue(record: ApprovalRecord): boolean {
  return asksForValue(record.diff);
}

/** A pending request past its expiry, which the server closes as Expired instead of running. */
export function isOverdue(r: ApprovalRecord, now: number = Date.now()): boolean {
  const expires = Date.parse(r.expires_at);
  return r.status === "pending" && !Number.isNaN(expires) && expires <= now;
}

/**
 * Read one request for Review. Home Assistant refusing it means it is gone; no answer, or a server that
 * cannot answer now, says nothing about the request, so it is asked for again. Returns what stops it.
 */
function readRequest(id: string, found: (record: ApprovalRecord) => void, gone: () => void): () => void {
  let stopped = false;
  let retry: ReturnType<typeof setTimeout> | undefined;
  const read = () => {
    api.getApproval(id).then((record) => { if (!stopped) found(record); }, (e: unknown) => {
      if (stopped) return;
      const status = (e as { status?: unknown } | null)?.status;
      if (typeof status === "number" && status >= 400 && status < 500 && status !== 401 && status !== 429) gone();
      else retry = setTimeout(read, RETRY_MS);
    });
  };
  read();
  return () => { stopped = true; clearTimeout(retry); };
}

export interface ApprovalsState {
  scope: ApprovalsScope;
  setScope: (scope: ApprovalsScope) => void;
  search: string;
  setSearch: (search: string) => void;
  /** The loaded requests matching the search. */
  shown: ApprovalRecord[];
  loading: boolean;
  loadingMore: boolean;
  error: string | null;
  hasMore: boolean;
  /** The server's count of pending requests, not just the loaded ones. */
  pendingTotal: number;
  refresh: () => void;
  loadMore: () => void;
  /** Its saved action is running: from the claim event, or the record's own flag. */
  isClaimed: (record: ApprovalRecord) => boolean;

  /** The request in Review, as most recently loaded. */
  current: ApprovalRecord | null;
  /** Choose a request; `order` is the list it was chosen from, in its shown order, for Previous and Next. */
  select: (record: ApprovalRecord | null, order?: readonly string[]) => void;
  /** The list's shown order, each time it changes (Load More, a new sort), so Previous and Next reach rows added since the choice. */
  follow: (order: readonly string[]) => void;
  /** The request before (-1) or after (1) the chosen one in that list; null at either end. */
  neighbour: (delta: -1 | 1) => ApprovalRecord | null;
  step: (delta: -1 | 1) => void;
  /** A decision on this request is running here, or its action is running anywhere. */
  locked: (record: ApprovalRecord) => boolean;
  deciding: "approve" | "reject" | null;
  decisionError: string | null;
  rejecting: boolean;
  setRejecting: (open: boolean) => void;
  /** The rejection reason for the request in Review, shared with Agent Chat's Reject. */
  reason: string;
  setReason: (reason: string) => void;
  /** `secretValue` is what the administrator typed for a request that asks for a value. */
  approve: (secretValue?: string) => Promise<void>;
  reject: () => Promise<void>;

  batchMode: boolean;
  /** At least two pending requests that are not running are shown. */
  canBatch: boolean;
  startBatch: () => void;
  endBatch: () => void;
  picked: ReadonlySet<string>;
  selectableIds: string[];
  pickedCount: number;
  allPicked: boolean;
  togglePick: (id: string) => void;
  toggleAll: () => void;
  batchBusy: boolean;
  batchResult: BatchApproveResult | null;
  dismissBatchResult: () => void;
  approveSelected: () => Promise<void>;
  /** The pending requests of this request's Health plan, in the order they were queued; empty outside one. */
  planOf: (record: ApprovalRecord) => ApprovalRecord[];
  /** Approve the ticked fixes of a plan, carrying on past failures, and reject the rest. */
  decidePlan: (approve: string[], leaveOut: string[]) => Promise<void>;
}

const ApprovalsContext = createContext<ApprovalsState | null>(null);

/** The Approvals workspace's state; null outside its provider. */
export function useApprovals(): ApprovalsState | null {
  return useContext(ApprovalsContext);
}

export function ApprovalsProvider({ scope, onScopeChange, onCountChange, refreshSignal = 0, claimedApprovals, openApprovalId, onConsumedDeepLink, active = true, onReveal, children }: {
  scope: ApprovalsScope;
  onScopeChange: (scope: ApprovalsScope) => void;
  /** Called when requests are decided, so the toolbar's pending count can refresh. */
  onCountChange?: () => void;
  /** Bumped on each Home Assistant approval event: the list reloads at once. */
  refreshSignal?: number;
  /** Requests whose saved action is running, from the claim event. */
  claimedApprovals?: ReadonlySet<string>;
  /** A request to open from a notification or Agent Chat link. */
  openApprovalId?: string | null;
  /** Called once the linked request is shown, so the route can be cleared. */
  onConsumedDeepLink?: () => void;
  /** The workspace is on screen: Pending polls only then, and leaving it ends a review opened from a link. */
  active?: boolean;
  /** Bring Review into view for a request opened from a link. */
  onReveal?: () => void;
  children: ReactNode;
}) {
  // Two sources, deliberately: the live claim event (instant, but only for a
  // panel that was open when it fired) and the row's own in_progress from the
  // API (covers a page loaded or reloaded mid-execution). Only a pending request
  // can be running: a claim still held after it was decided says nothing.
  const isClaimed = useCallback((r: ApprovalRecord) => r.status === "pending" && (Boolean(r.in_progress) || Boolean(claimedApprovals?.has(r.id))), [claimedApprovals]);
  const [records, setRecords] = useState<ApprovalRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Why a batch or plan failed, kept apart from a failed load so a background update does not clear it.
  const [actionError, setActionError] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [rawOffset, setRawOffset] = useState(0);
  // Pre-slice total from the pending fetch, not the loaded rows: the list pages,
  // so counting them would under-report the queue.
  const [pendingTotal, setPendingTotal] = useState(0);
  const [search, setSearch] = useState("");

  // Every loader writes the same rows, offset and paging state and is started
  // from many places with no ordering between them, so one generation covers
  // them all: a response a newer request has superseded is dropped.
  const beginLoad = useLatestRequest();

  const pendingWindow = useRef(APPROVALS_PAGE);
  // How far the other scopes' list has been read, so an update of the first page leaves later pages' paging alone.
  const othersRead = useRef(0);
  const loadPending = useCallback(async (offset = 0, quiet = false) => {
    if (offset > 0) pendingWindow.current = Math.max(pendingWindow.current, offset + APPROVALS_PAGE);
    const isLatest = beginLoad();
    if (!quiet) { setError(null); setActionError(null); }
    try {
      const approvals: ApprovalRecord[] = [];
      let nextOffset = 0;
      let total = 0;
      let pages = 0;
      do {
        const resp = await api.listApprovals({ status: "pending", limit: APPROVALS_PAGE, offset: nextOffset });
        if (!isLatest()) return;
        approvals.push(...resp.approvals);
        total = resp.total;
        pages += 1;
        nextOffset += resp.approvals.length;
        if (!resp.approvals.length) break;
      } while (nextOffset < total && pages < Math.ceil(pendingWindow.current / APPROVALS_PAGE));
      setError(null);
      setRecords([...new Map(approvals.map((record) => [record.id, record])).values()]);
      setRawOffset(nextOffset);
      setPendingTotal(total);
      setHasMore(nextOffset < total);
    } catch (e: unknown) {
      if (!isLatest()) return;
      // A quiet update keeps what is shown: the next one retries, and a restart is announced by the shell.
      if (!quiet) setError(e instanceof Error ? e.message : t("approvals.loadFailed"));
    } finally {
      if (isLatest()) {
        setLoading(false);
        setLoadingMore(false);
      }
    }
  }, [beginLoad]);

  // History and the other scopes page by offset; History leaves pending requests out.
  const loadOthers = useCallback(async (offset: number, quiet = false) => {
    const isLatest = beginLoad();
    if (!quiet) { setError(null); setActionError(null); }
    try {
      const resp = await api.listApprovals({
        status: scope === "history" || scope === "all" ? undefined : scope,
        limit: APPROVALS_PAGE,
        offset,
      });
      if (!isLatest()) return;
      setError(null);
      const page = scope === "history" ? resp.approvals.filter((r) => r.status !== "pending") : resp.approvals;
      setRecords((prev) => {
        if (offset === 0 && !quiet) return page;
        // A quiet update of the first page keeps the pages already loaded below it.
        const seen = new Set(prev.map((r) => r.id));
        const fresh = new Map(page.map((r) => [r.id, r] as const));
        const kept = prev.map((r) => fresh.get(r.id) ?? r);
        return offset === 0 ? [...page.filter((r) => !seen.has(r.id)), ...kept] : [...prev, ...page.filter((r) => !seen.has(r.id))];
      });
      const read = offset + resp.approvals.length;
      // With later pages loaded, the first page says nothing about whether more remain.
      if (!(quiet && offset === 0 && othersRead.current > read)) {
        othersRead.current = read;
        setRawOffset(read);
        setHasMore(read < resp.total);
      }
    } catch (e: unknown) {
      if (!isLatest()) return;
      if (!quiet) setError(e instanceof Error ? e.message : t("approvals.loadFailed"));
    } finally {
      if (isLatest()) {
        setLoading(false);
        setLoadingMore(false);
      }
    }
  }, [scope, beginLoad]);

  const reload = useCallback((): Promise<void> => (scope === "pending" ? loadPending() : loadOthers(0)), [scope, loadPending, loadOthers]);
  // A decision can end after Show changed: what follows it reads the list shown then, not the one it began in.
  const shownList = useRef({ scope, reload });
  shownList.current = { scope, reload };

  // (Re)load when the scope changes.
  useEffect(() => {
    setLoading(true);
    pendingWindow.current = APPROVALS_PAGE;
    othersRead.current = 0;
    setRecords([]);
    void reload();
  }, [reload]);

  // Every scope updates itself while the workspace is on screen, so there is no Refresh
  // button; approval events make a new or decided request instant.
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => {
      if (document.hidden) return;
      if (scope === "pending") void loadPending(0, true);
      else void loadOthers(0, true);
    }, POLL_INTERVAL_MS);
    return () => clearInterval(id);
  }, [scope, loadPending, loadOthers, active]);

  const lastSignal = useRef(refreshSignal);
  useEffect(() => {
    if (refreshSignal === lastSignal.current) return;
    lastSignal.current = refreshSignal;
    void reload();
  }, [refreshSignal, reload]);

  const refresh = useCallback(() => {
    setLoading(true);
    void reload();
  }, [reload]);

  const loadMore = useCallback(() => {
    if (loadingMore) return;
    setLoadingMore(true);
    if (scope === "pending") void loadPending(rawOffset);
    else void loadOthers(rawOffset);
  }, [loadingMore, scope, loadPending, loadOthers, rawOffset]);

  // Search looks through every request, not only the pages loaded, so older ones are found
  // and a page of results fills up.
  useEffect(() => {
    if (search.trim() && hasMore && !loading && !loadingMore && !error) loadMore();
  }, [search, hasMore, loading, loadingMore, error, loadMore]);

  const shown = useMemo(() => records.filter((r) => matchesListSearch(
    `${r.access_key_name} ${r.oauth_app?.name ?? ""} ${r.tool_name} ${friendlyToolName(r.tool_name)} ${friendlyApprovalSummary(r.diff).title} ${diffSummary(r.diff)} ${r.closure_reason ?? ""}`, search)), [records, search]);

  // ---- Review -------------------------------------------------------------

  const [selected, setSelected] = useState<ApprovalRecord | null>(null);
  // The chosen request outlives the panel: coming back from a Home Assistant page chooses it again once
  // the list it is in has loaded.
  const remembered = useRef(readSticky("approvals"));
  useEffect(() => {
    if (selected) {
      remembered.current = null;
      writeSticky("approvals", selected.id);
    } else if (!remembered.current) {
      writeSticky("approvals", null);
    }
  }, [selected?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (selected || !remembered.current) return;
    const found = records.find((r) => r.id === remembered.current);
    if (found) setSelected(found);
  }, [records]); // eslint-disable-line react-hooks/exhaustive-deps
  // The request opened from a link, until it is decided or left: leaving it
  // tells Agent Chat its review closed, as closing the former dialog did.
  const [linkedId, setLinkedId] = useState<string | null>(null);
  const consumedDeepLink = useRef<string | null>(null);
  const [rejecting, setRejecting] = useState(false);
  // The decisions still running here, by request: several can be, one per request.
  const [deciding, setDeciding] = useState<ReadonlyMap<string, "approve" | "reject">>(() => new Map());
  const [decisionError, setDecisionError] = useState<{ id: string; message: string } | null>(null);
  const [reason, setReasonState] = useState("");

  // A reload brings a newer copy of the request in Review (a claim, for one).
  const current = selected ? records.find((r) => r.id === selected.id && r.status === selected.status) ?? selected : null;

  const [order, setOrder] = useState<readonly string[]>([]);
  const select = useCallback((record: ApprovalRecord | null, chosenFrom?: readonly string[]) => {
    setSelected(record);
    if (chosenFrom) setOrder(chosenFrom);
    setRejecting(false);
  }, []);
  const chosen = useRef<string | null>(null);
  chosen.current = selected?.id ?? null;
  // Previous and Next walk the rows the list shows now: a filter that hides the chosen request leaves
  // it on screen with nowhere to step, and a list the filter empties clears it (in the list window).
  const listOrder = useRef<readonly string[]>([]);
  const follow = useCallback((next: readonly string[]) => {
    listOrder.current = next;
    if (!chosen.current) return;
    setOrder((prev) => (prev.length === next.length && prev.every((id, i) => id === next[i]) ? prev : next));
  }, []);
  /**
   * Showing different requests takes the chosen one with it: the list has
   * nothing chosen afterwards, so Review and Request Details must not still
   * hold the request it had. A request opened from a link
   * changes the scope itself and keeps its choice.
   */
  const chooseScope = useCallback((next: ApprovalsScope) => {
    if (next !== scope) select(null);
    onScopeChange(next);
  }, [scope, select, onScopeChange]);

  const neighbour = (delta: -1 | 1): ApprovalRecord | null => {
    const at = selected ? order.indexOf(selected.id) : -1;
    const id = at >= 0 ? order[at + delta] : undefined;
    return (id && records.find((r) => r.id === id)) || null;
  };
  const step = (delta: -1 | 1) => {
    const next = neighbour(delta);
    if (next) select(next);
  };

  // Seeded from (and mirrored to) the shared draft store, so the reason typed in
  // Review is also what Agent Chat's Reject sends for the same request.
  const selectedId = selected?.id ?? null;
  useEffect(() => { setReasonState(selectedId ? getReasonDraft(selectedId) : ""); }, [selectedId]);
  const setReason = useCallback((text: string) => {
    setReasonState(text);
    if (selectedId) setReasonDraft(selectedId, text);
  }, [selectedId]);

  useEffect(() => {
    if (!linkedId || (selectedId === linkedId && active)) return;
    notifyAgentChatReviewClosed(linkedId);
    setLinkedId(null);
  }, [linkedId, selectedId, active]);
  const linkedRef = useRef(linkedId);
  linkedRef.current = linkedId;
  useEffect(() => () => { if (linkedRef.current) notifyAgentChatReviewClosed(linkedRef.current); }, []);

  // A request in Review that is decided elsewhere (Agent Chat, another admin,
  // expiry) shows its new state instead of still offering Approve and Reject.
  const reconcileSignal = useRef(refreshSignal);
  useEffect(() => {
    if (refreshSignal === reconcileSignal.current) return;
    reconcileSignal.current = refreshSignal;
    if (!selected || selected.status !== "pending") return;
    const id = selected.id;
    return readRequest(id, (rec) => {
      if (rec.status === "pending") return;
      notifyAgentChatReviewDecided(id);
      setLinkedId((cur) => (cur === id ? null : cur));
      setSelected((cur) => (cur?.id === id ? rec : cur));
      setRejecting(false);
      onCountChange?.();
    }, () => {
      // Gone: nothing is left to review.
      notifyAgentChatReviewDecided(id);
      setLinkedId((cur) => (cur === id ? null : cur));
      setSelected((cur) => (cur?.id === id ? null : cur));
    });
  }, [refreshSignal, selected, onCountChange]);

  // After a modification, the agent's new request comes into Review on its own. Only while Approvals is on
  // screen, its list shows waiting requests, and nothing but the modified request is chosen. Nothing else
  // moves: no workspace, window, filter or focus.
  const followable = active && (scope === "pending" || scope === "all");
  const followableRef = useRef(followable);
  followableRef.current = followable;
  useEffect(() => {
    let stop: (() => void) | undefined;
    const onFollowUp = (event: Event) => {
      const ids = followUpApprovalIds(event);
      if (!ids) return;
      const free = () => followableRef.current && (chosen.current === null || chosen.current === ids.previousId);
      if (!free()) return;
      stop?.();
      stop = readRequest(ids.approvalId, (rec) => {
        // Checked again: the operator may have chosen another request while this one was read.
        if (rec.status === "pending" && free()) select(rec, listOrder.current);
      }, () => { /* Gone already: nothing to choose. */ });
    };
    window.addEventListener(AGENTCHAT_FOLLOW_UP_EVENT, onFollowUp);
    return () => { window.removeEventListener(AGENTCHAT_FOLLOW_UP_EVENT, onFollowUp); stop?.(); };
  }, [select]);

  const revealRef = useRef(onReveal);
  revealRef.current = onReveal;
  // Fetch a linked request, but do not clear its URL yet: Home Assistant can
  // replace this panel while routing, and the replacement must finish the same request.
  useEffect(() => {
    if (!openApprovalId) {
      consumedDeepLink.current = null;
      return;
    }
    return readRequest(openApprovalId, (rec) => {
      onScopeChange(rec.status === "pending" ? "pending" : "history");
      setLinkedId(rec.id);
      setSelected(rec);
      setRejecting(false);
      revealRef.current?.();
    }, () => {
      notifyAgentChatReviewClosed(openApprovalId);
      // A stale or unknown id cannot be opened, so it is safe to discard.
      consumedDeepLink.current = openApprovalId;
      onConsumedDeepLink?.();
    });
  }, [openApprovalId, onConsumedDeepLink, onScopeChange]);

  // Clear the route only after the requested record is in Review, so the panel
  // mount itself cannot consume the first navigation.
  useEffect(() => {
    if (!openApprovalId || selectedId !== openApprovalId || linkedId !== openApprovalId || consumedDeepLink.current === openApprovalId) return;
    consumedDeepLink.current = openApprovalId;
    onConsumedDeepLink?.();
  }, [linkedId, onConsumedDeepLink, openApprovalId, selectedId]);

  const locked = useCallback((r: ApprovalRecord) => deciding.has(r.id) || isClaimed(r), [deciding, isClaimed]);

  const resolved = useCallback((updated: ApprovalRecord) => {
    clearReasonDraft(updated.id);
    setSelected((cur) => (cur?.id === updated.id ? updated : cur));
    // Another request chosen meanwhile keeps the rejection being written for it.
    if (chosen.current === updated.id) setRejecting(false);
    const { scope: now, reload: read } = shownList.current;
    setRecords((prev) => (now === "pending" ? prev.filter((r) => r.id !== updated.id) : prev.map((r) => (r.id === updated.id ? updated : r))));
    if (now === "pending") void read();
    onCountChange?.();
    notifyAgentChatReviewDecided(updated.id);
    setLinkedId((cur) => (cur === updated.id ? null : cur));
  }, [onCountChange]);

  const decide = useCallback(async (kind: "approve" | "reject", secretValue?: string) => {
    const r = current;
    if (!r || r.status !== "pending" || locked(r)) return;
    const text = reason.trim();
    setDeciding((prev) => new Map(prev).set(r.id, kind));
    setDecisionError(null);
    try {
      const updated = kind === "approve"
        ? await (secretValue === undefined ? api.approveApproval(r.id) : api.approveApproval(r.id, secretValue))
        : await api.rejectApproval(r.id, text ? { reason: text } : {});
      resolved(updated);
    } catch (e: unknown) {
      setDecisionError({ id: r.id, message: e instanceof Error ? e.message : t(kind === "approve" ? "approvals.approveFailed" : "approvals.rejectFailed") });
    } finally {
      setDeciding((prev) => { const next = new Map(prev); next.delete(r.id); return next; });
    }
  }, [current, locked, reason, resolved]);

  // ---- Batch approval -----------------------------------------------------

  const [batchMode, setBatchMode] = useState(false);
  // Ids rather than records, so a refresh that replaces the record objects does
  // not drop a tick; ids that vanish are filtered at use.
  const [picked, setPicked] = useState<ReadonlySet<string>>(() => new Set());
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchResult, setBatchResult] = useState<BatchApproveResult | null>(null);

  // A request already being executed cannot be batched: the server would answer
  // 409 on its claim and halt the run on something the operator never chose.
  // An overdue one would halt it the same way, as Expired.
  // One that asks for a value is approved on its own, in Review, where the value is typed.
  const selectableIds = useMemo(() => shown.filter((r) => r.status === "pending" && !isClaimed(r) && !isOverdue(r) && !needsSecretValue(r))
    .map((r) => r.id), [shown, isClaimed]);
  const pickedCount = selectableIds.filter((id) => picked.has(id)).length;
  // Select All stops at the batch limit, so a list grown by Load More still sends a batch the server accepts.
  const allPicked = selectableIds.length > 0 && pickedCount === Math.min(selectableIds.length, MAX_BATCH_APPROVALS);
  // Batching one thing is meaningless, so selection starts from two selectable requests.
  const canBatch = selectableIds.length > 1;

  // The result describes ONE completed run: retire it once a request it does not
  // describe arrives, or it reads as describing rows that came since. Rows
  // leaving the list (the run's own, as reloads and approval events catch up)
  // do not retire it.
  const resultKnown = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!batchResult) {
      resultKnown.current = null;
    } else if (resultKnown.current === null) {
      resultKnown.current = new Set([
        ...records.map((r) => r.id),
        ...batchResult.applied.map((a) => a.approval_id),
        ...(batchResult.failed ? [batchResult.failed.approval_id] : []),
        ...batchResult.remaining,
      ]);
    } else if (records.some((r) => !resultKnown.current!.has(r.id))) {
      setBatchResult(null);
      resultKnown.current = null;
    }
  }, [batchResult, records]);

  const approveSelected = useCallback(async () => {
    // Send in the order shown, so "stopped at" names the row the operator can see.
    const ids = selectableIds.filter((id) => picked.has(id));
    if (ids.length === 0 || batchBusy) return;
    setBatchBusy(true);
    setBatchResult(null);
    setActionError(null);
    try {
      const result = await api.batchApproveApprovals(ids);
      setBatchResult(result);
      // Keep only what was left untouched ticked, so a second run retries
      // exactly the remainder once the operator has dealt with the cause.
      setPicked(new Set(result.remaining));
      if (!result.remaining.length) setBatchMode(false);
      await shownList.current.reload();
      onCountChange?.();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : t("approvals.approveFailed"));
    } finally {
      setBatchBusy(false);
    }
  }, [selectableIds, picked, batchBusy, onCountChange]);

  const planOf = useCallback((record: ApprovalRecord) => (record.plan_id
    ? records.filter((r) => r.plan_id === record.plan_id && r.status === "pending" && !isOverdue(r))
      // ISO timestamps order correctly as plain strings.
      .sort((x, y) => (x.created_at < y.created_at ? -1 : x.created_at > y.created_at ? 1 : 0))
    : []), [records]);

  const decidePlan = useCallback(async (approveIds: string[], leaveOut: string[]) => {
    if (batchBusy || (approveIds.length === 0 && leaveOut.length === 0)) return;
    setBatchBusy(true);
    setBatchResult(null);
    let failure: unknown = null;
    try {
      if (approveIds.length) setBatchResult(await api.batchApproveApprovals(approveIds, true));
      // Unticked fixes are closed as the operator's choice, with a reason the agent can read.
      // One that fails to close does not leave the ones after it pending.
      for (const id of leaveOut) {
        try {
          await api.rejectApproval(id, { reason: "left_out_of_plan" });
        } catch (e) {
          failure ??= e;
        }
      }
    } catch (e) {
      failure = e;
    }
    try {
      // Read again whatever happened, so the list shows what is still pending.
      await shownList.current.reload();
      onCountChange?.();
      // After the reload, which clears the error shown.
      if (failure !== null) setActionError(failure instanceof Error ? failure.message : t("approvals.approveFailed"));
    } finally {
      setBatchBusy(false);
    }
  }, [batchBusy, onCountChange]);

  const value: ApprovalsState = {
    scope, setScope: chooseScope, search, setSearch, shown, loading, loadingMore, error: error ?? actionError, hasMore, pendingTotal, refresh, loadMore, isClaimed,
    current, select, follow, neighbour, step, locked,
    deciding: (current && deciding.get(current.id)) ?? null,
    decisionError: current && decisionError?.id === current.id ? decisionError.message : null,
    rejecting, setRejecting, reason, setReason,
    approve: (secretValue?: string) => decide("approve", secretValue),
    reject: () => decide("reject"),
    batchMode, canBatch,
    startBatch: () => { if (canBatch) { setPicked(new Set()); setBatchMode(true); } },
    endBatch: () => { setBatchMode(false); setPicked(new Set()); },
    picked, selectableIds, pickedCount, allPicked,
    togglePick: (id) => setPicked((prev) => {
      const next = new Set(prev);
      if (!next.delete(id) && selectableIds.filter((s) => next.has(s)).length < MAX_BATCH_APPROVALS) next.add(id);
      return next;
    }),
    toggleAll: () => setPicked(allPicked ? new Set() : new Set(selectableIds.slice(0, MAX_BATCH_APPROVALS))),
    batchBusy, batchResult, dismissBatchResult: () => setBatchResult(null), approveSelected,
    planOf, decidePlan,
  };
  return <ApprovalsContext.Provider value={value}>{children}</ApprovalsContext.Provider>;
}
