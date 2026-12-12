/**
 * The Approvals workspace's windows: Approvals lists the requests (with a
 * Show menu, search and the configurable table, and tick boxes while
 * approving several at once), Review shows the chosen request's exact change
 * with Approve and Reject, and Request Details shows its metadata, inputs and
 * result. Their shared state is `shell/approvals.tsx`.
 */

import { Fragment, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import type { ApprovalRecord, ApprovalStatus, BatchApproveResult } from "../types";
import { ApprovalChange } from "../components/ApprovalChange";
import { ErrorMsg, Loading, ResultCount, StatusRegion } from "../components/common";
import { YamlView, toYaml } from "../components/YamlView";
import { displayedLanguage, hasMessage, localeNumber, t, tn, type Params } from "../i18n";
import { APPROVALS_PAGE, APPROVALS_SCOPES, MAX_BATCH_APPROVALS, isOverdue, needsSecretValue, useApprovals, type ApprovalsScope, type ApprovalsState } from "../shell/approvals";
import { useToolbarTools, type Tool, type ToolGroup } from "../shell/tools";
import { useWorkspaceReset } from "../shell/windowTools";
import { ActionButton } from "../ui/ActionButton";
import { useClickAway } from "../ui/useClickAway";
import { Icon, type IconName } from "../ui/Icon";
import { ConfigTable, type Column } from "../ui/table/ConfigTable";
import { useRowLimit } from "../ui/table/rowLimit";
import { approvalStatusLabel, formatDateTime, friendlyToolName } from "../utils";
import { approvalListTitle, approvalOutcome, diffSummary, friendlyReason } from "../utils/approval_text";
import { asksForModification, localizedApprovalReason } from "../utils/approval_reason";
import { friendlyApprovalSummary } from "../utils/approval_summary";
import { isImeKey } from "../utils/ime";
import { FilterInput } from "../components/FilterInput";
import { useSplit } from "../ui/split";
import { DetailBar, DetailFacts, DetailFold, StatusBlock, type DetailFact, type StatusTone } from "../components/DetailParts";

/** What each Show choice lists, for the Help window. */
const SCOPE_HELP_KEYS: Record<ApprovalsScope, string> = {
  pending: "approvals.scopePendingHelp",
  history: "approvals.scopeHistoryHelp",
  all: "approvals.scopeAllHelp",
  approved: "approvals.scopeApprovedHelp",
  rejected: "approvals.scopeRejectedHelp",
  failed: "approvals.scopeFailedHelp",
  expired: "approvals.scopeExpiredHelp",
  cancelled: "approvals.scopeCancelledHelp",
};

const SCOPE_LABEL_KEYS: Record<ApprovalsScope, string> = {
  pending: "approvals.tabPending",
  history: "approvals.tabHistory",
  all: "approvals.scopeAll",
  approved: "approvals.filterApproved",
  rejected: "approvals.filterRejected",
  failed: "approvals.filterFailed",
  expired: "approvals.filterExpired",
  cancelled: "approvals.filterCancelled",
};

const STATUS_LABEL_KEYS: Record<ApprovalStatus, string> = {
  pending: "approvals.statusPending",
  approved: "approvals.statusApproved",
  failed: "approvals.statusFailed",
  rejected: "approvals.statusRejected",
  expired: "approvals.statusExpired",
  cancelled: "approvals.statusCancelled",
};

/** The status block's colour for each status: amber while waiting, green approved, red refused or failed, grey closed. */
const STATUS_TONES: Record<ApprovalStatus, StatusTone> = {
  pending: "warning",
  approved: "success",
  failed: "error",
  rejected: "error",
  expired: "neutral",
  cancelled: "neutral",
};

const STATUS_ICONS: Record<ApprovalStatus, IconName> = {
  pending: "pending",
  approved: "success",
  failed: "error",
  rejected: "statusRejected",
  expired: "statusExpired",
  cancelled: "statusCancelled",
};

/** A request's status as an icon and its name; a running request reads as Being processed. */
/** A decided request's status in words: a rejection with the operator's text reads as a modification. */
function statusWords(record: ApprovalRecord): string {
  if (asksForModification(record.status, record.closure_reason)) return t("approvals.statusModification");
  return STATUS_LABEL_KEYS[record.status] ? t(STATUS_LABEL_KEYS[record.status]) : record.status;
}

/** A decided request's tone and icon: a requested modification is a caution, not a refusal. */
function statusLook(record: ApprovalRecord): { key: string; tone: StatusTone; icon: IconName } {
  if (asksForModification(record.status, record.closure_reason)) return { key: "modification", tone: "warning", icon: "warning" };
  return { key: record.status, tone: STATUS_TONES[record.status], icon: STATUS_ICONS[record.status] };
}

function ApprovalStatusLabel({ record, claimed }: { record: ApprovalRecord; claimed: boolean }) {
  const look = statusLook(record);
  const status = claimed ? "processing" : look.key;
  return (
    <span className={`phx-outcome approval-status-${status}`}>
      <Icon name={claimed ? "processing" : look.icon} size={14} />
      {claimed ? t("approvals.processing") : statusWords(record)}
    </span>
  );
}

/** The current time, refreshed every 30 seconds while a request is pending. */
function useNow(pending: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!pending) return;
    setNow(Date.now());
    const id = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(id);
  }, [pending]);
  return now;
}

function useExpiresLabel(expiresAt: string, status: ApprovalStatus): string | null {
  const now = useNow(status === "pending");
  if (status !== "pending") return null;
  const expiresMs = Date.parse(expiresAt);
  if (Number.isNaN(expiresMs)) return null;
  const remaining = expiresMs - now;
  if (remaining <= 0) return t("approvals.expiresExpired");
  const mins = Math.round(remaining / 60_000);
  if (mins < 60) return t("approvals.expiresMinutes", { mins });
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  return t("approvals.expiresHours", { hours, mins: remMins });
}

function ExpiresIn({ record }: { record: ApprovalRecord }) {
  return <>{useExpiresLabel(record.expires_at, record.status) ?? ""}</>;
}

/**
 * Reports what a batch run did, as three separate facts. "Approved 6" alone
 * would read as success on a run that stopped at item 7, and "failed" alone
 * would hide the six that applied. The remaining count is the one an operator
 * acts on: those are untouched and still pending, not lost.
 */
function BatchResultMsg({ result, onDismiss }: { result: BatchApproveResult; onDismiss: () => void }) {
  const failed = result.failed;
  return (
    <div className={`approvals-batch-result ${failed ? "is-error" : "is-ok"}`} data-guide="window.approvals#select-multiple">
      <div className="approvals-batch-result-text">
        <span>{t("approvals.batchApplied", { count: result.applied.length })}</span>
        {result.failures && result.failures.length > 0 && (
          <span>{t("approvals.batchFailedEach", { count: result.failures.length, reason: batchStopReason(result.failures[0]) })}</span>
        )}
        {failed && !result.failures && (
          <span>
            {t("approvals.batchStopped", {
              tool: friendlyToolName(failed.tool_name ?? ""),
              reason: batchStopReason(failed),
            })}
          </span>
        )}
        {result.remaining.length > 0 && (
          <span>{t("approvals.batchRemaining", { count: result.remaining.length })}</span>
        )}
      </div>
      <ActionButton icon="close" label={t("common.close")} className="btn btn-ghost" help="help.batchResultClose" onClick={onDismiss} />
    </div>
  );
}

/** Why a batch stopped, in the operator's language: the refusal's own key, else the record's reason slug. */
function batchStopReason(failed: NonNullable<BatchApproveResult["failed"]>): string {
  if (failed.message_key && hasMessage(failed.message_key)) return t(failed.message_key, failed.message_params as Params | undefined);
  return failed.message || localizedApprovalReason(failed.error);
}

/** Tools a window offers on the toolbar, or inline when it is not in the shell. */
function InlineTools({ groups }: { groups: ToolGroup[] }) {
  const tools = groups.flatMap((g) => g.tools);
  if (!tools.length) return null;
  return (
    <div className="phx-window-actions">
      {tools.map((tool: Tool) => (
        <ActionButton key={tool.id} icon={tool.icon} label={tool.label} help={tool.help} disabled={tool.disabled} pressed={tool.pressed}
          onClick={() => tool.onSelect?.()} className="btn btn-outline btn-sm" />
      ))}
    </div>
  );
}

/** Newest request first, as every table with a time sorts by default. */
const NEWEST_REQUEST = { column: "requested", dir: "desc" } as const;
const keyOf = (r: ApprovalRecord): string => r.id;
const neverClaimed = (): boolean => false;

function listColumns(isClaimed: ApprovalsState["isClaimed"]): Column<ApprovalRecord>[] {
  return [
    { id: "request", label: t("approvals.colRequest"), width: 220, maxWidth: 360, sortValue: (r) => approvalListTitle(r.diff), cell: (r) => approvalListTitle(r.diff), title: (r) => approvalListTitle(r.diff) },
    { id: "status", label: t("approvals.metaStatus"), width: 140, sortValue: (r) => (isClaimed(r) ? t("approvals.processing") : approvalStatusLabel(r.status, r.closure_reason)), cell: (r) => <ApprovalStatusLabel record={r} claimed={isClaimed(r)} /> },
    { id: "accessKey", label: t("approvals.colAccessKey"), width: 140, hidden: true, sortValue: (r) => r.access_key_name, cell: (r) => r.access_key_name },
    { id: "tool", label: t("approvals.metaTool"), width: 170, hidden: true, sortValue: (r) => friendlyToolName(r.tool_name), cell: (r) => <code>{friendlyToolName(r.tool_name)}</code> },
    { id: "requested", label: t("approvals.colRequested"), width: 160, hidden: true, sortValue: (r) => r.created_at, cell: (r) => formatDateTime(r.created_at) },
    { id: "expires", label: t("approvals.metaExpires"), width: 120, hidden: true, sortValue: (r) => r.expires_at, cell: (r) => <ExpiresIn record={r} /> },
    { id: "resolved", label: t("approvals.statusResolved"), width: 160, hidden: true, sortValue: (r) => r.resolved_at ?? "", cell: (r) => (r.resolved_at ? formatDateTime(r.resolved_at) : "") },
    { id: "reason", label: t("approvals.resolvedReason"), width: 220, maxWidth: 360, hidden: true, sortValue: (r) => friendlyReason(r), cell: (r) => friendlyReason(r), title: (r) => friendlyReason(r) || undefined },
  ];
}

export function ApprovalsListWindow() {
  const a = useApprovals();
  const rowLimit = useRowLimit(APPROVALS_PAGE);
  const listQuery = `${a?.scope}|${a?.search}`;
  const resetRows = rowLimit.reset;
  useEffect(() => { resetRows(); }, [listQuery, resetRows]);
  // Resetting the workspace clears what it had chosen, as it clears the arrangement.
  useWorkspaceReset(() => a?.select(null));
  const groups: ToolGroup[] = a ? [{
    id: "approvals",
    label: t("shell.tabApprovals"),
    tools: [
      ...(a.batchMode
        ? [
          { id: "approveSelected", label: t("approvals.approveSelected", { count: a.pickedCount }), icon: "approveSelected" as IconName, help: "help.approveSelected", disabled: a.pickedCount === 0 || a.batchBusy, onSelect: () => { void a.approveSelected(); } },
          { id: "cancelSelection", label: t("approvals.cancelSelection"), icon: "undo" as IconName, help: "help.cancelSelection", disabled: a.batchBusy, onSelect: a.endBatch },
        ]
        : [{ id: "selectMultiple", label: t("approvals.selectMultiple"), icon: "selectMultiple" as IconName, help: "help.selectMultiple", disabled: !a.canBatch, onSelect: a.startBatch }]),
    ],
  }] : [];
  const onToolbar = useToolbarTools(groups);
  // A search that leaves no request in the list, once read, leaves nothing chosen: Review and Request
  // Details clear. (A request opened from a link may be shown with no list row; that one stays.)
  const clearChosen = !!a && !!a.search.trim() && !a.loading && !(a.hasMore && !a.error) && a.shown.length === 0 && !!a.current;
  useEffect(() => { if (clearChosen) a?.select(null); }, [clearChosen, a]);
  // The headings are translated, so a change of language rebuilds them.
  const language = displayedLanguage();
  const isClaimed = a?.isClaimed ?? neverClaimed;
  const columns = useMemo(() => listColumns(isClaimed), [isClaimed, language]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!a) return null;

  const reading = !!a.search.trim() && a.hasMore && !a.error;
  // Select Multiple acts on the whole list, so it shows the whole list: nothing ticked stays out of sight.
  const moreLoaded = !a.batchMode && rowLimit.hidden(a.shown.length);
  const empty = a.search.trim() ? t("approvals.emptySearch") : a.scope === "pending" ? t("approvals.emptyPending") : t("approvals.emptyHistory");
  const scopeLabel = (scope: ApprovalsScope) => (scope === "pending" && a.scope === "pending" && a.pendingTotal > 0
    ? t("approvals.tabPendingCount", { count: a.pendingTotal })
    : t(SCOPE_LABEL_KEYS[scope]));
  return (
    <div className="phx-list-view approvals-list-view">
      {!onToolbar && <InlineTools groups={groups} />}
      <div className="phx-filters"><div className="filter-row">
        <select className="input input-auto" data-guide="window.approvals#show" data-help="help.approvalsShow" aria-label={t("approvals.show")} value={a.scope} onChange={(e) => a.setScope(e.target.value as ApprovalsScope)}>
          {APPROVALS_SCOPES.map((scope) => <option key={scope} value={scope} data-help={SCOPE_HELP_KEYS[scope]}>{scopeLabel(scope)}</option>)}
        </select>
        <FilterInput onClear={() => a.setSearch("")} type="search" className="input" data-guide="window.approvals#search" data-help="help.approvalsSearch" placeholder={t("approvals.searchPlaceholder")} aria-label={t("approvals.searchAria")}
          value={a.search} onChange={(e) => a.setSearch(e.target.value)} />
        <ResultCount count={a.shown.length} query={listQuery} loading={a.loading || reading} />
      </div></div>
      {/* How many requests are ticked, said as each is ticked. */}
      <span className="sr-only" role="status">{a.batchMode ? tn("approvals.pickedCount", a.pickedCount) : ""}</span>
      {a.error && <ErrorMsg msg={a.error} />}
      <StatusRegion>{a.batchResult && <BatchResultMsg result={a.batchResult} onDismiss={a.dismissBatchResult} />}</StatusRegion>
      {(a.loading || reading) && !a.shown.length && <Loading />}
      {/* Ticking requests for a batch reads about Select Multiple; choosing one, about the list. */}
      <div className="approvals-table" data-guide={a.batchMode ? "window.approvals#select-multiple" : "window.approvals#list"}>
      <ConfigTable
        id="approvals"
        label={t("shell.tabApprovals")}
        defaultSort={NEWEST_REQUEST}
        columns={columns}
        rows={a.shown}
        maxRows={a.batchMode ? null : rowLimit.limit}
        rowKey={keyOf}
        selectedKey={a.current?.id ?? null}
        onSelect={(r, ordered) => a.select(r, ordered.map((o) => o.id))}
        onOrder={(ordered) => a.follow(ordered.map((o) => o.id))}
        rowLabel={(r) => [approvalListTitle(r.diff), a.isClaimed(r) ? t("approvals.processing") : approvalStatusLabel(r.status, r.closure_reason), a.batchMode && a.picked.has(r.id) && t("approvals.rowPicked")].filter(Boolean).join(t("common.listSeparator"))}
        rowHelp="help.approvalsRow"
        empty={a.loading || reading ? null : empty}
        selection={a.batchMode ? {
          picked: a.picked,
          selectable: (r) => a.selectableIds.includes(r.id) && (a.picked.has(r.id) || a.pickedCount < MAX_BATCH_APPROVALS),
          onToggle: a.togglePick,
          onToggleAll: a.toggleAll,
          all: a.allPicked,
          label: (r) => t("approvals.selectOne", { tool: approvalListTitle(r.diff) }),
          allLabel: t("approvals.selectAll"),
          help: "help.batchPick",
          allHelp: "help.batchPickAll",
        } : undefined}
      />
      </div>
      {(a.hasMore || moreLoaded) && (
        <div className="phx-table-footer">
          <ActionButton icon="loadMore" label={t("common.loadMore")} guide="window.approvals#load-more" helpText={t("help.loadMore", { count: localeNumber(rowLimit.step ?? APPROVALS_PAGE) })} busy={a.loadingMore}
            onClick={() => { if (a.hasMore && (a.batchMode || a.shown.length < (rowLimit.limit ?? 0) + (rowLimit.step ?? 0))) a.loadMore(); rowLimit.more(); }} />
        </div>
      )}
    </div>
  );
}

function ReasonRow({ a, locked, decisions, onCancel }: { a: ApprovalsState; locked: boolean; decisions: RefObject<HTMLDivElement | null>; onCancel: () => void }) {
  const input = useRef<HTMLInputElement | null>(null);
  useEffect(() => { input.current?.focus(); }, []);
  // A click anywhere else cancels, as Cancel does; the reason typed so far stays as the draft.
  // Approve and Reject are not "elsewhere": Reject closes the row itself, and Approve stays unavailable while it is open.
  const row = useRef<HTMLDivElement | null>(null);
  useClickAway(row, () => a.setRejecting(false), !locked && a.deciding === null, decisions);
  // Review can be open in two workspaces at once, each with a reason field of its own.
  const reasonId = useId();
  // Escape and Cancel close it from inside: Approve and Reject come back in its place, and focus goes to Reject
  // rather than being lost with the row.
  const cancel = () => {
    onCancel();
    a.setRejecting(false);
  };
  return (
    // In place of Approve and Reject, on one line: what to modify, then Cancel and Confirm.
    <div ref={row} className="approval-reject-row phx-review-reason" data-guide="window.review#reject">
      <input ref={input} id={reasonId} type="text" className="approval-reason-input" data-help="help.rejectReason" value={a.reason}
        aria-label={t("approvalSummary.action.optionalReason")}
        placeholder={t("approvalSummary.action.reasonPlaceholder")} readOnly={locked} aria-disabled={locked || undefined}
        onChange={(e) => a.setReason(e.target.value)}
        onKeyDown={(e) => {
          if (isImeKey(e)) return;
          if (e.key === "Enter") { e.preventDefault(); if (!locked) void a.reject(); }
          if (e.key === "Escape") { e.preventDefault(); cancel(); }
        }} />
      <ActionButton icon="undo" label={t("common.cancel")} help="help.cancelReject" busy={a.deciding !== null} onClick={cancel} className="btn btn-outline btn-sm" />
      {/* Empty, it rejects. With text it asks for that modification, and the agent proposes again. */}
      <ActionButton icon="check" label={t(a.reason.trim() ? "approvals.modify" : "approvals.confirmReject")}
        help={a.reason.trim() ? "help.modify" : "help.confirmReject"} busy={locked} onClick={() => { void a.reject(); }} className="btn btn-sm phx-decision-reject" />
    </div>
  );
}

/**
 * A Health plan: the fixes one Health checkup request proposed, each with a tickbox. Approve
 * Ticked runs the ticked fixes, carrying on past one that fails, and rejects the others as
 * left out of the plan. A firmware install never joins a plan, so none appears here.
 */
/** The requests of the chosen request's Health plan left out of Approve Selected, by plan; another plan starts with all picked. */
function usePlanPicks(planId: string | null | undefined): [ReadonlySet<string>, (id: string) => void] {
  const [state, setState] = useState<{ plan: string | null; out: ReadonlySet<string> }>({ plan: null, out: new Set() });
  const out = state.plan === (planId ?? null) ? state.out : new Set<string>();
  const toggle = (id: string) => setState({ plan: planId ?? null, out: (() => { const next = new Set(out); if (!next.delete(id)) next.add(id); return next; })() });
  return [out, toggle];
}

/** The Health plan's requests, each with a box to leave it out of Approve Selected, which sits in Review's top row. */
function HealthPlan({ a, record, leftOut, toggle }: { a: ApprovalsState; record: ApprovalRecord; leftOut: ReadonlySet<string>; toggle: (id: string) => void }) {
  const members = a.planOf(record);
  const busy = a.batchBusy || members.some((m) => a.locked(m));
  const titleId = useId();
  return (
    // Its parts take Review's shared rows: the heading level with the status line, Approve Selected with Approve and
    // Reject, the list beside the request. The list adds no height of its own, so Review is as tall as its request.
    <section className="phx-health-plan" aria-labelledby={titleId} data-guide="window.review#health-plan">
      <h4 id={titleId} className="phx-detail-label"><Icon name="approveSelected" size={14} />{tn("approvals.planTitle", members.length)}</h4>
      <div className="phx-review-actions"><PlanApprove a={a} record={record} leftOut={leftOut} /></div>
      <div className="phx-health-plan-list">
      <div className="phx-health-plan-body">
      <p className="phx-health-plan-intro">{t("approvals.planIntro")}</p>
      <StatusRegion>{a.batchResult && <BatchResultMsg result={a.batchResult} onDismiss={a.dismissBatchResult} />}</StatusRegion>
      <ul>
        {members.map((m) => (
          <li key={m.id} className={m.id === record.id ? "is-current" : undefined} aria-current={m.id === record.id ? "true" : undefined}>
            {/* The repair's name, then its switch on the right, as Phoenix's switches sit everywhere. */}
            <div className="toggle-row" data-help="help.planPick">
              <div className="toggle-label"><span>{approvalListTitle(m.diff)}</span></div>
              <label className="toggle-switch">
                <input type="checkbox" aria-label={approvalListTitle(m.diff)} checked={!leftOut.has(m.id)} disabled={busy} onChange={() => toggle(m.id)} />
                <span className="toggle-switch-track" />
              </label>
            </div>
          </li>
        ))}
      </ul>
      </div>
      </div>
    </section>
  );
}

/** Approve Selected for a Health plan: runs the ticked requests and rejects the rest. */
function PlanApprove({ a, record, leftOut }: { a: ApprovalsState; record: ApprovalRecord; leftOut: ReadonlySet<string> }) {
  const members = a.planOf(record);
  const busy = a.batchBusy || members.some((m) => a.locked(m));
  const ticked = members.filter((m) => !leftOut.has(m.id));
  return (
    <ActionButton icon="approveSelected" label={t("approvals.planApprove", { count: localeNumber(ticked.length) })} help="help.planApprove"
      guide="window.review#health-plan" busy={busy} disabled={members.length === 0}
      onClick={() => { void a.decidePlan(ticked.map((m) => m.id), members.filter((m) => leftOut.has(m.id)).map((m) => m.id)); }}
      className="btn btn-sm phx-decision-approve" />
  );
}

/** Where Review keeps the split between a request and its Health plan, shared by every plan. */
const REVIEW_SPLIT_ID = "review.planSplit";

export function ReviewWindow() {
  const a = useApprovals();
  const decisions = useRef<HTMLDivElement | null>(null);
  const title = useRef<HTMLHeadingElement | null>(null);
  const r = a?.current;
  const now = useNow(r?.status === "pending");
  const [leftOut, toggle] = usePlanPicks(r?.plan_id);
  // The value a request asks for lives only in this field until Approve sends it, and is
  // cleared when another request is shown or this one is decided.
  const [secretValue, setSecretValue] = useState("");
  const secretId = useId();
  const secretHintId = useId();
  useEffect(() => { setSecretValue(""); }, [r?.id, r?.status]);
  const split = useSplit({ id: REVIEW_SPLIT_ID, label: t("approvals.planSplitLabel"), help: "help.planSplit" });
  // Deciding removes Approve and Reject, with focus on one of them: focus goes to the request's
  // title, from where the outcome below is the next thing read.
  const decided = r ? `${r.id}:${r.status !== "pending"}` : "";
  // Cancel or Escape in the reason row brings Approve and Reject back: focus goes to Reject, not to the page.
  const refocusReject = useRef(false);
  useLayoutEffect(() => {
    if (!refocusReject.current || a?.rejecting) return;
    refocusReject.current = false;
    decisions.current?.querySelector<HTMLElement>(".phx-decision-reject")?.focus();
  });
  useLayoutEffect(() => {
    const head = title.current;
    if (!head || !decided.endsWith(":true")) return;
    const active = (head.getRootNode() as Document | ShadowRoot).activeElement;
    if (!active || active === document.body) head.focus({ preventScroll: true });
  }, [decided]);
  if (!a || !r) return <p className="phx-window-empty">{t("workspace.reviewEmpty")}</p>;

  const pending = r.status === "pending";
  // Past its expiry the server only closes it as Expired, so Approve is not offered; Reject closes it now.
  const overdue = isOverdue(r, now);
  const claimed = a.isClaimed(r);
  const locked = a.locked(r);
  // The summary sentence says what deciding does, which some requests depend on (a recovery, for one).
  const summary = friendlyApprovalSummary(r.diff);
  // A waiting request of a Health plan shares Review with the plan.
  const plan = pending && a.planOf(r).length > 1;
  // While modifying or rejecting, the text box with Cancel and Confirm takes the place of Approve and Reject.
  const asksValue = needsSecretValue(r);
  const approve = () => { if (!asksValue || secretValue) void a.approve(asksValue ? secretValue : undefined); };
  const actions = pending && (a.rejecting ? <ReasonRow a={a} locked={locked} decisions={decisions} onCancel={() => { refocusReject.current = true; }} /> : (
    <div ref={decisions} className="phx-review-actions" role="group" aria-label={t("workspace.review")}>
      {!overdue && asksValue && (
        // A visible label, since a placeholder goes while typing; password managers are told to leave the field alone,
        // as the value is for this one request.
        <div className="phx-review-secret">
          <label htmlFor={secretId} className="approval-reason-label">{t("approvals.secretValueLabel", { name: r.diff.approver_input?.name ?? "" })}</label>
          <input id={secretId} type="password" className="approval-reason-input" autoComplete="new-password" spellCheck={false}
            data-1p-ignore="true" data-lpignore="true" data-bwignore="true" data-form-type="other"
            data-help="help.approvalSecretValue" data-guide="window.review#value" value={secretValue}
            aria-describedby={secretValue ? undefined : secretHintId}
            readOnly={locked} aria-disabled={locked || undefined}
            onChange={(e) => setSecretValue(e.target.value)}
            onKeyDown={(e) => {
              if (isImeKey(e)) return;
              if (e.key === "Enter") { e.preventDefault(); if (!locked) approve(); }
            }} />
          {!secretValue && <span id={secretHintId} className="sr-only">{t("adminError.approvalSecretValueMissing")}</span>}
        </div>
      )}
      {!overdue && <ActionButton icon="check" label={t("approvals.approve")} help="help.approve" guide="window.review#approve" busy={locked || a.rejecting}
        disabled={asksValue && !secretValue} describedBy={asksValue && !secretValue ? secretHintId : undefined}
        onClick={approve} className="btn btn-sm phx-decision-approve" />}
      {/* Nothing can be modified once a request has expired: it is only closed. */}
      {overdue
        ? <ActionButton icon="reject" label={t("approvals.rejectExpired")} help="help.rejectExpired" guide="window.review#reject" busy={locked} onClick={() => { void a.reject(); }} className="btn btn-sm phx-decision-reject" />
        : <ActionButton icon="reject" label={t("approvals.reject")} help="help.reject" guide="window.review#reject" busy={locked} pressed={a.rejecting} onClick={() => a.setRejecting(!a.rejecting)} className="btn btn-sm phx-decision-reject" />}
    </div>
  ));
  const details = (<>
      {a.decisionError && <ErrorMsg msg={a.decisionError} />}
      <div className="phx-review-change" data-guide="window.review#change"><ApprovalChange record={r} /></div>
  </>);
  const heading = <h3 ref={title} className="phx-review-title phx-detail-name" tabIndex={-1} aria-live="polite">{approvalListTitle(r.diff)}</h3>;
  // Previous and Next step through the list the request was chosen from, as in Log Details.
  const nav = (
    <div className="phx-log-details-nav" data-guide="window.review#step">
      <ActionButton icon="previous" label={t("workspace.previousRecord")} help="help.previousRecord" inactive={!a.neighbour(-1)} onClick={() => a.step(-1)} className="btn btn-outline btn-sm" />
      <ActionButton icon="next" label={t("workspace.nextRecord")} help="help.nextRecord" inactive={!a.neighbour(1)} onClick={() => a.step(1)} className="btn btn-outline btn-sm" />
    </div>
  );
  // Who asked, in the top row where Finding Details names a finding's category.
  const head = <><span>{r.access_key_name}</span>{r.oauth_app && <span>{oauthAppLabel(r)}</span>}</>;
  // The status block, as Finding Details' verdict: the state and its time on one line, then what deciding does
  // or, once decided, how it ended.
  const status = (
    <StatusBlock tone={claimed ? "neutral" : statusLook(r).tone} icon={claimed ? "processing" : statusLook(r).icon}
      guide={pending ? "window.review#context" : "topic.approvalLifecycle#outcomes"}
      words={[
        claimed ? t("approvals.processing") : statusWords(r),
        pending ? <ExpiresIn record={r} /> : formatDateTime(r.resolved_at || r.created_at),
      ]}
      headline={pending ? summary.body : approvalOutcome(r)} live />
  );
  if (plan) {
    // A waiting request of a Health plan: the request and its plan side by side on shared rows, so each row of one
    // column lines up with the other's (title and plan heading, Approve and Reject and Approve Selected, the
    // request's text and the plan's), split by a movable divider.
    return (
      <div className="phx-review phx-detail has-plan">
        <div ref={split.boxRef} style={split.style} className="phx-review-grid">
          <p className="phx-detail-head phx-review-head">{head}</p>
          {nav}
          {heading}
          {split.divider}
          <Fragment key={r.id}>
            <div className="phx-review-acts">{actions}</div>
            <div className="phx-review-request">{status}{details}</div>
            <HealthPlan a={a} record={r} leftOut={leftOut} toggle={toggle} />
          </Fragment>
        </div>
      </div>
    );
  }
  return (
    // Not keyed by the request: stepping updates the head in place, so Previous and Next keep focus.
    <div className="phx-review phx-detail">
      {/* Request Details is closed and reopened from Workspace Options, like any other
          window; Review has no tools of its own. */}
      <DetailBar head={head} nav={nav} />
      {heading}
      <Fragment key={r.id}>{actions}{status}{details}</Fragment>
    </div>
  );
}

/**
 * Which Request Details sections the user left open. The window is built again
 * for each request, and folding a section is a standing choice about what to
 * read, so it holds for the requests after it.
 */
const sectionOpen: Record<string, boolean> = {};

/** A part of Request Details, folded as every details window folds; its body is built only while it is open. */
function Section({ id, label, icon, defaultOpen, guide, help, children }: { id: string; label: string; icon: IconName; defaultOpen: boolean; guide: string; help?: string; children: () => ReactNode }) {
  const [open, setOpen] = useState(sectionOpen[id] ?? defaultOpen);
  const toggle = (next: boolean) => { sectionOpen[id] = next; setOpen(next); };
  // Reset This Workspace forgets every section's choice, including those of sections not shown now.
  useWorkspaceReset(() => { for (const key of Object.keys(sectionOpen)) delete sectionOpen[key]; });
  return (
    <DetailFold icon={icon} label={label} help={help} guide={guide} open={open} defaultOpen={defaultOpen} onToggle={toggle} className="phx-request-section">
      {open && children()}
    </DetailFold>
  );
}

/** The app whose OAuth sign-in queued a request, as Log Details names it. */
function oauthAppLabel(r: ApprovalRecord): string {
  return r.oauth_app ? `${r.oauth_app.name || t("oauth.unnamedApp")} · ${r.oauth_app.host}` : "";
}

export function RequestDetailsWindow() {
  const a = useApprovals();
  const r = a?.current;
  if (!a || !r) return <p className="phx-window-empty">{t("workspace.requestDetailsEmpty")}</p>;
  const pending = r.status === "pending";
  // Why a decided request ended, as one more row rather than a box of its own: Review's status block says how.
  const reasonLabel = asksForModification(r.status, r.closure_reason) ? "approvals.resolvedModification"
    : r.status === "rejected" ? "approvals.resolvedRejected" : r.status === "cancelled" ? "approvals.resolvedCancelled" : "approvals.resolvedReason";
  const facts: DetailFact[] = [
    { key: "key", label: t("approvals.metaAccessKey"), value: r.access_key_name },
    ...(r.oauth_app ? [{ key: "oauth", label: t("audit.rowOAuthApp"), value: oauthAppLabel(r) }] : []),
    { key: "tool", label: t("approvals.metaTool"), value: <code>{friendlyToolName(r.tool_name)}</code> },
    { key: "cap", label: t("approvals.metaCapability"), value: <code>{r.cap_name}</code> },
    { key: "created", label: t("approvals.metaCreated"), value: formatDateTime(r.created_at) },
    { key: "expires", label: t("approvals.metaExpires"), value: formatDateTime(r.expires_at) },
    ...(r.resolved_at ? [{ key: "resolved", label: t("approvals.statusResolved"), value: formatDateTime(r.resolved_at) }] : []),
    { key: "status", label: t("approvals.metaStatus"), value: <ApprovalStatusLabel record={r} claimed={a.isClaimed(r)} /> },
    ...(!pending && r.closure_reason ? [{ key: "reason", label: t(reasonLabel), value: friendlyReason(r) }] : []),
  ];
  return (
    <div className="phx-request-details phx-detail" key={r.id}>
      <Section id="request" icon="requestDetails" label={t("approvals.colRequest")} guide="window.requestDetails#request" help="help.requestSection" defaultOpen>
        {() => (
          <>
            <p className="phx-request-title">{diffSummary(r.diff) || friendlyToolName(r.tool_name)}</p>
            <DetailFacts facts={facts} />
          </>
        )}
      </Section>
      <Section id="args" icon="code" label={t("approvals.detailTabArgs")} guide="window.requestDetails#raw-args" help="help.argumentsSection" defaultOpen={false}>
        {() => <YamlView value={toYaml(r.args as Record<string, unknown>)} label={t("approvals.detailTabArgs")} />}
      </Section>
      {!pending && (
        <Section id="result" icon="incoming" label={t("approvals.detailTabResult")} guide="window.requestDetails#result" help="help.resultSection" defaultOpen>
          {() => (r.result == null
            ? <p className="conversation-secondary">{r.closure_reason
              ? t("approvals.noResult", { status: approvalStatusLabel(r.status, r.closure_reason), reason: friendlyReason(r) })
              : t("approvals.noResultRecorded", { status: approvalStatusLabel(r.status) })}</p>
            : <YamlView value={toYaml(r.result as Record<string, unknown>)} label={t("approvals.detailTabResult")} />)}
        </Section>
      )}
    </div>
  );
}
