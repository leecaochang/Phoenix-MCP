/**
 * One recorded conversation as evidence: identity, prompt, the ordered routing,
 * tool, approval, change, notice and error events as steps on a rail, the
 * response, omissions and technical data, each with copy controls. Shown in Log
 * Details with the parts Finding Details uses. Recorded text is rendered as
 * inert text; nothing recorded is executed.
 */

import { useEffect, useMemo, useState, type MouseEvent, type ReactNode } from "react";
import yaml from "js-yaml";
import { api, currentHass } from "../api";
import type { ConversationEntry, ConversationEvent, ConversationSummary } from "../types";
import { hasMessage, labelPrefix, t, tn } from "../i18n";
import { localeDateTime, localeNumber } from "../i18n/format";
import { friendlyToolName } from "../utils";
import { chatNoticeText } from "../utils/chat_notice";
import { Icon, type IconName } from "../ui/Icon";
import { CopyBox } from "../ui/CopyButton";
import { ActionButton } from "../ui/ActionButton";
import { DetailFacts, DetailFold, DetailNote, DetailSection } from "./DetailParts";

const LABEL_KEYS: Record<string, Record<string, string>> = {
  "source": {
    "agentcli": "conversations.source.agentcli",
    "voice": "conversations.source.voice",
    "ai_task": "conversations.source.ai_task",
    "ai_image": "conversations.source.ai_image",
    "assist": "conversations.source.assist",
    "mcp": "conversations.source.mcp",
    "home_companion": "conversations.source.home_companion",
    "health": "conversations.source.health"
  },
  "coverage": {
    "full_turn": "conversations.coverage.full_turn",
    "partial_conversation": "conversations.coverage.partial_conversation",
    "tool_exchange": "conversations.coverage.tool_exchange"
  },
  "event": {
    "assistant_text": "conversations.event.assistant_text",
    "tool_call": "conversations.event.tool_call",
    "tool_result": "conversations.event.tool_result",
    "change": "conversations.event.change",
    "approval_requested": "conversations.event.approval_requested",
    "approval_resolved": "conversations.event.approval_resolved",
    "routing": "conversations.event.routing",
    "turn_outcome": "conversations.event.turn_outcome",
    "error": "conversations.event.error",
    "notice": "conversations.event.notice",
    "continue_required": "conversations.event.continue_required",
    "pictures_sent": "conversations.event.pictures_sent",
    "revised_prompt": "conversations.event.revised_prompt",
    "picture_saved": "conversations.event.picture_saved",
    "pictures_refused": "conversations.event.pictures_refused"
  },
  "outcome": {
    "completed": "conversations.outcome.completed",
    "failed": "conversations.outcome.failed",
    "denied": "conversations.outcome.denied",
    "pending_approval": "conversations.outcome.pending_approval",
    "cancelled": "conversations.outcome.cancelled",
    "interrupted": "conversations.outcome.interrupted",
    "unknown": "conversations.outcome.unknown",
    "running": "conversations.outcome.running",
    "allowed": "conversations.outcome.allowed",
    "invalid_request": "conversations.outcome.invalid_request",
    "not_found": "conversations.outcome.not_found",
    "rate_limited": "conversations.outcome.rate_limited",
    "not_implemented": "conversations.outcome.not_implemented",
    "no_tools": "conversations.outcome.no_tools",
    "paused": "conversations.outcome.paused",
    "partial": "conversations.outcome.partial",
    "rejected": "conversations.outcome.rejected",
    "modification_requested": "conversations.outcome.modification_requested",
    "expired": "conversations.outcome.expired",
    "approved": "conversations.outcome.approved"
  },
  "responseStatus": {
    "produced": "conversations.responseStatus.produced",
    "unavailable": "conversations.responseStatus.unavailable",
    "client_unavailable": "conversations.responseStatus.client_unavailable",
    "failed": "conversations.responseStatus.failed",
    "cancelled": "conversations.responseStatus.cancelled",
    "interrupted": "conversations.responseStatus.interrupted",
    "recording_stopped": "conversations.responseStatus.recording_stopped",
    "size_limit": "conversations.responseStatus.size_limit"
  },
  "omission": {
    "privacy": "conversations.omission.privacy",
    "sanitization": "conversations.omission.sanitization",
    "size_limit": "conversations.omission.size_limit"
  }
};

export function label(group: string, value: string): string {
  const key = LABEL_KEYS[group]?.[value] ?? "conversations.unknown";
  return hasMessage(key) ? t(key) : t("conversations.unknown");
}

/**
 * A stored error event in the reader's language. Agent Chat errors keep the
 * code and params they were streamed with; a rejected tool call's reason is an
 * agent-facing validation message, so Summary says what happened and Details
 * keeps the reason itself.
 */
function storedErrorText(payload: Record<string, unknown>): string {
  if (payload.code === "tool_call_rejected") return t("conversations.toolCallRejected");
  return chatNoticeText(payload.code, String(payload.message ?? ""), payload.message_params);
}

function raw(value: unknown): string {
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

// How deep text holding JSON is opened: a tool result's text is one level, JSON quoted inside it a second.
const OPENED_JSON_DEPTH = 3;
/** Recorded data longer than this, as written, is shown as written: laying it out would stall the page. */
export const MAX_READABLE_DATA = 256 * 1024;

/**
 * Recorded data laid out to read, as YAML: text that holds a JSON object or list is shown as that
 * object, and text with line breaks keeps its lines. Only the view changes; Copy copies the record.
 * `recorded` is the data as written, when the caller already has it.
 */
export function readableData(value: unknown, recorded: string = raw(value)): string {
  if (recorded.length > MAX_READABLE_DATA) return recorded;
  const open = (item: unknown, depth: number): unknown => {
    if (typeof item === "string") {
      const trimmed = item.trim();
      if (depth < OPENED_JSON_DEPTH && /^[[{]/.test(trimmed)) {
        try {
          const parsed: unknown = JSON.parse(trimmed);
          if (parsed !== null && typeof parsed === "object") return open(parsed, depth + 1);
        } catch { /* Text that only starts like JSON stays text. */ }
      }
      return item;
    }
    if (Array.isArray(item)) return item.map((entry) => open(entry, depth));
    if (item !== null && typeof item === "object") return Object.fromEntries(Object.entries(item).map(([key, entry]) => [key, open(entry, depth)]));
    return item;
  };
  try {
    return yaml.dump(open(value, 0), { indent: 2, lineWidth: -1, noRefs: true, sortKeys: false }).trimEnd();
  } catch {
    return recorded;
  }
}

/**
 * Recorded text in a box with its copy button inside the box's top corner, for code and prose alike.
 * Long text folds under its length, except inside a fold of its own (inFold): opening that one already asked for it.
 * The fold holds the whole box, so the copy button is never on the fold's own row.
 */
export function TextEvidence({ value, code = false, inFold = false }: { value: unknown; code?: boolean; inFold?: boolean }) {
  // Laid out once per recorded value, not on every render of the row that holds it.
  const text = useMemo(() => raw(value), [value]);
  // Recorded data reads as YAML; a line of text, such as a tool call, is shown as written.
  const shown = useMemo(() => (code && typeof value !== "string" ? readableData(value, text) : text), [code, value, text]);
  const fold = (body: ReactNode) => (!inFold && shown.length > 1200 ? <details className="phx-fold"><summary data-help="help.fullText">{tn("conversations.fullText", shown.length, { count: localeNumber(shown.length) })}</summary>{body}</details> : body);
  return <div className={`conversation-evidence${code ? " is-code" : ""}`}>{fold(
    <CopyBox text={text} label={t("conversations.copy")} help="help.copyText">
      {code ? <pre>{shown}</pre> : <div className="conversation-prose">{text}</div>}
    </CopyBox>)}</div>;
}

export const OPERATION_KEYS: Record<string, string> = {
  get_state: "conversations.operation.state",
  call_service: "conversations.operation.action",
  get_automation: "conversations.operation.read",
  get_script: "conversations.operation.read",
  get_dashboard_config: "conversations.operation.read",
  create_automation: "conversations.operation.write",
  edit_automation: "conversations.operation.write",
  delete_automation: "conversations.operation.write",
  create_script: "conversations.operation.write",
  edit_script: "conversations.operation.write",
  delete_script: "conversations.operation.write",
  create_dashboard: "conversations.operation.write",
  edit_dashboard: "conversations.operation.write",
  delete_dashboard: "conversations.operation.write",
  set_dashboard_config: "conversations.operation.write",
  patch_dashboard: "conversations.operation.write",
  add_dashboard_card: "conversations.operation.write",
  edit_dashboard_card: "conversations.operation.write",
  delete_dashboard_card: "conversations.operation.write",
  search_entities: "conversations.operation.search",
  home_request: "conversations.operation.delegate",
};

export type Signal = "neutral" | "success" | "warning" | "error";
export function outcomeSignal(outcome: string): Signal {
  if (["failed", "denied", "rejected", "invalid_request", "not_found", "not_implemented"].includes(outcome)) return "error";
  if (["pending_approval", "modification_requested", "cancelled", "interrupted", "unknown", "paused", "partial", "expired", "rate_limited", "recording_stopped", "size_limit"].includes(outcome)) return "warning";
  if (["allowed", "approved", "completed", "produced", "ok"].includes(outcome)) return "success";
  return "neutral";
}
export function outcomeIcon(outcome: string): IconName {
  if (["denied", "rejected"].includes(outcome)) return "denied";
  if (outcomeSignal(outcome) === "error") return "error";
  if (["pending_approval", "running"].includes(outcome)) return "pending";
  if (["paused", "cancelled"].includes(outcome)) return "paused";
  if (outcomeSignal(outcome) === "warning") return "warning";
  return outcomeSignal(outcome) === "success" ? "success" : "info";
}
export function SignalIcon({ name, signal = "neutral" }: { name: IconName; signal?: Signal }) {
  return <Icon name={name} size={20} className={`conversation-icon conversation-signal-${signal}`} />;
}

/** What each step of a Health checkup asked a model, which names its entry in place of the data sent. */
const HEALTH_STEPS: Record<string, string> = {
  review: "conversations.healthStep.review", control: "conversations.healthStep.control",
  summary: "conversations.healthStep.summary", translate: "conversations.healthStep.translate",
  decision: "conversations.healthStep.decision", replacement: "conversations.healthStep.replacement",
  updates: "conversations.healthStep.updates",
};

/** A conversation's name: a Health step, its prompt, or an honest description of what is missing. */
export function conversationTitle(entry: ConversationSummary): string {
  const step = entry.source === "health" && entry.health_step ? HEALTH_STEPS[entry.health_step] : undefined;
  if (step) return t(step);
  return entry.excerpt || (entry.prompt_attachments ? t("conversations.attachmentPrompt") : entry.first_tool)
    || t(entry.coverage === "tool_exchange" ? "conversations.toolExchange" : "conversations.promptUnavailable");
}

export function rowStatus(entry: ConversationSummary): string {
  if (["failed", "cancelled", "interrupted", "paused"].includes(entry.status)) return entry.status;
  if (["error", "warning"].includes(outcomeSignal(entry.execution_status))) return entry.execution_status;
  return entry.status;
}

function unavailable(entry: ConversationEntry, field: "prompt" | "response"): string {
  const reason = entry.field_omissions?.[field] ?? (entry.omissions.includes("privacy") ? "privacy" : undefined);
  if (reason) return label("omission", reason);
  if (field === "prompt" && entry.coverage === "tool_exchange") return t("conversations.clientPromptUnavailable");
  return t(field === "prompt" ? "conversations.promptUnavailable" : "conversations.responseUnavailable");
}

function PromptEvidence({ value }: { value: unknown }) {
  if (!Array.isArray(value)) return <TextEvidence value={value} />;
  const text = value.filter(block => block && ["text", "input_text"].includes(block.type) && typeof block.text === "string").map(block => block.text).join("\n\n");
  const attachmentOnly = !text && value.some(block => block?.attachment === true);
  return <>{text && <TextEvidence value={text} />}{attachmentOnly && <p className="conversation-secondary">{t("conversations.attachmentPrompt")}</p>}<DetailFold icon="code" help="help.rawData" label={t("conversations.details")}><TextEvidence value={value} code inFold /></DetailFold></>;
}

function routeHeading(payload: Record<string, unknown> | null): string {
  const route = String(payload?.route);
  const key = route === "provider" ? "conversations.routeProvider"
    : route === "assist" ? "conversations.routeAssist"
    : route === "decision_provider" ? "conversations.routeDecision"
    : route === "decision_result" ? "conversations.routeDecisionResult"
    : route === "decision" ? "conversations.routeDecisionLocal" : route === "local" ? "conversations.routeLocal" : "conversations.event.routing";
  return typeof payload?.provider === "string" ? t("common.labelValue", { label: t(key), value: payload.provider }) : t(key);
}

const ROUTING_PURPOSE: Record<string, string> = {
  classify: "conversations.routing.classify", target: "conversations.routing.target",
  batch: "conversations.routing.batch", context: "conversations.routing.context",
  reference: "conversations.routing.reference", tool: "conversations.routing.tool",
  models: "conversations.routing.models",
};
const ROUTING_REASON: Record<string, string> = {
  no_match: "conversations.routing.noMatch", context_unavailable: "conversations.routing.contextUnavailable",
  context_unverified: "conversations.routing.contextUnverified", invalid_context: "conversations.routing.invalidContext",
  busy: "conversations.routing.busy", target_declined: "conversations.routing.targetDeclined",
};
function RoutingEvidence({ payload }: { payload: Record<string, unknown> }) {
  const operation = typeof payload.operation === "string" ? ROUTING_PURPOSE[payload.operation] : undefined;
  const reason = String(payload.selection_reason || payload.reason || "");
  const input = payload.input && typeof payload.input === "object" ? payload.input as Record<string, unknown> : null;
  return <>
    {operation && <p>{t(operation)}</p>}
    {payload.route === "provider" && <>
      {typeof payload.model === "string" && <p className="conversation-secondary">{labelPrefix(t("conversations.modelLabel"))}<code>{payload.model}</code></p>}
      {typeof payload.purpose === "string" && <p>{t(payload.purpose === "tool_results" ? "conversations.routing.toolResults" : "conversations.routing.conversation")}</p>}
      {typeof payload.text_characters === "number" && typeof payload.tool_call_count === "number"
        ? <p>{t("conversations.routing.output", { characters: localeNumber(payload.text_characters), tools: localeNumber(payload.tool_call_count) })}</p>
        : <p className="conversation-secondary">{t("conversations.routing.legacy")}</p>}
      {typeof payload.provider_detail === "string" && payload.provider_detail
        && <p className="conversation-error-message">{t("agentchat.providerDetail", { detail: payload.provider_detail })}</p>}
    </>}
    {payload.route === "decision_provider" && <>
      {typeof payload.http_status === "number"
        && <p className="conversation-error-message">{t("adminError.providerHttpStatus", { status: payload.http_status })}</p>}
      {typeof payload.provider_detail === "string" && payload.provider_detail
        && <p className="conversation-error-message">{t("agentchat.providerDetail", { detail: payload.provider_detail })}</p>}
    </>}
    {payload.route === "assist" && payload.matched === true && <p>{t("conversations.routing.assistMatched")}</p>}
    {ROUTING_REASON[reason] && <p>{t(ROUTING_REASON[reason])}</p>}
    {typeof input?.text === "string" && <details className="phx-fold">
      <summary data-help={payload.route === "provider" ? "help.textSent" : "help.textChecked"}>
        {tn(payload.route === "provider" ? "conversations.routing.sent" : "conversations.routing.input", input.text.length, { count: localeNumber(input.text.length) })}
      </summary>
      <TextEvidence value={input.text} inFold />
    </details>}
  </>;
}

/** The cameras and images a task sent to its provider, by entity ID. */
function PictureSources({ ids }: { ids: unknown[] }) {
  return <p className="conversation-picture-sources">{ids.filter((id): id is string => typeof id === "string")
    .map((id) => <code key={id}>{id}</code>)}</p>;
}

/** Home Assistant's Media panel, opened at the folder its AI Task integration saves pictures in. */
const MEDIA_FOLDER = "/media-browser/browser/app%2Cmedia-source%3A%2F%2Fai_task";
/** The folder's title in Home Assistant, which Home Assistant does not translate. */
const MEDIA_FOLDER_NAME = "AI generated images";

/** Open the Media panel inside Home Assistant, as its own links do, instead of reloading the page. */
function openMediaFolder(event: MouseEvent<HTMLAnchorElement>): void {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  window.history.pushState(null, "", MEDIA_FOLDER);
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
}

/** Home Assistant's file for a generated picture: a preview and a link, signed when shown, never stored. */
export function SavedPicture({ mediaId }: { mediaId: string }) {
  const name = /^media-source:\/\/ai_task\/image\/([^/\\]+)$/.exec(mediaId)?.[1] ?? null;
  const [url, setUrl] = useState<string | null>(null);
  const [gone, setGone] = useState(false);
  useEffect(() => {
    if (!name) return;
    let cancelled = false;
    const hass = currentHass() as { callWS?: (msg: object) => Promise<{ path?: unknown }> } | null;
    hass?.callWS?.({ type: "auth/sign_path", path: `/ai_task/image/${encodeURIComponent(name)}`, expires: 600 })
      .then((result) => { if (!cancelled && typeof result?.path === "string") setUrl(result.path); })
      .catch(() => undefined);
    return () => { cancelled = true; };
  }, [name]);
  if (!name) return <p className="conversation-secondary"><code>{mediaId}</code></p>;
  if (gone) return <p className="conversation-secondary">{t("conversations.pictureRemoved", { name })}</p>;
  return <div className="conversation-saved-picture">
    {url && <a href={url} target="_blank" rel="noopener noreferrer" aria-label={t("conversations.pictureOpen", { name })}
      data-help-text={t("help.pictureLink", { name })}>
      <img src={url} alt={t("conversations.pictureAlt", { name })} loading="lazy" onError={() => setGone(true)} />
    </a>}
    <p className="conversation-secondary">
      <a href={MEDIA_FOLDER} onClick={openMediaFolder} data-help-text={t("help.pictureFolderLink", { folder: MEDIA_FOLDER_NAME })}>{t("conversations.pictureMediaPath", { media: t("conversations.mediaPanel") })}</a>
      {" > "}{url ? <a href={url} target="_blank" rel="noopener noreferrer" data-help-text={t("help.pictureLink", { name })}><code>{name}</code></a> : <code>{name}</code>}
    </p>
  </div>;
}

/** A route's record without the text it sent or checked, which its own fold above already shows. */
function withoutSentText(payload: Record<string, unknown>): Record<string, unknown> {
  const input = payload.input && typeof payload.input === "object" ? payload.input as Record<string, unknown> : null;
  if (typeof input?.text !== "string") return payload;
  const { text: _text, ...rest } = input;
  const { input: _input, ...others } = payload;
  return Object.keys(rest).length ? { ...others, input: rest } : others;
}

function EventRow({ event, responseStatus }: { event: ConversationEvent; responseStatus?: ConversationEntry["response_status"] }) {
  const payload = event.payload && typeof event.payload === "object" && !Array.isArray(event.payload)
    ? event.payload as Record<string, unknown> : null;
  const name = typeof payload?.name === "string" ? payload.name : typeof payload?.tool_name === "string" ? payload.tool_name : "";
  const recordedOutcome = event.outcome || (typeof payload?.status === "string" ? payload.status : typeof payload?.outcome === "string" ? payload.outcome : typeof payload?.result === "string" ? payload.result : "");
  const candidate = recordedOutcome === "ok" ? "completed" : recordedOutcome === "pending" ? "pending_approval" : recordedOutcome;
  const outcome = event.modification ? "modification_requested" : LABEL_KEYS.outcome[candidate] ? candidate : "";
  const signal = event.kind === "error" ? (payload?.code === "cancelled" ? "warning" : "error")
    : event.kind === "approval_requested" || event.kind === "continue_required" ? "warning" : outcomeSignal(outcome);
  const icon: IconName = signal === "error" ? outcomeIcon(outcome || "failed")
    : event.kind === "tool_call" || event.kind === "assistant_text" ? "outgoing"
    : event.kind === "tool_result" ? (signal === "warning" ? outcomeIcon(outcome) : "incoming")
    : event.kind === "change" ? "change"
    : event.kind === "routing" ? "routing"
    : event.kind === "approval_requested" ? "pending"
    : event.kind === "continue_required" || payload?.code === "cancelled" ? "paused" : outcomeIcon(outcome);
  const heading = event.kind === "assistant_text" ? t(responseStatus ? "conversations.response" : "conversations.event.assistant_text")
    : event.kind === "routing" ? routeHeading(payload)
    : event.kind === "notice" && payload?.reason === "execution_unknown" ? t("conversations.executionUnknown")
    : event.kind === "tool_call" && OPERATION_KEYS[name] ? t(OPERATION_KEYS[name]) : label("event", event.kind);
  return <li className={`conversation-event conversation-event-${signal}`}>
    <SignalIcon name={icon} signal={signal} />
    <div className="conversation-event-body">
    <div className="conversation-event-heading">
      <span><strong>{heading}</strong>{name && <> <code>{friendlyToolName(name)}</code></>}</span>
      <time dateTime={event.timestamp}>{localeDateTime(event.timestamp)}</time>
    </div>
    {event.kind === "routing" && payload?.observation_only === true && <p className="conversation-secondary">{t("conversations.observationOnly")}</p>}
    {event.kind === "routing" && payload?.executed === false && payload?.observation_only !== true && <p className="conversation-secondary">{t("conversations.routingOnly")}</p>}
    {event.kind === "routing" && payload && <RoutingEvidence payload={payload} />}
    {responseStatus && <p className="conversation-secondary">{label("responseStatus", responseStatus)}</p>}
    {event.omission && <p className="conversation-secondary">{label("omission", event.omission)}</p>}
    {outcome && <p className={`conversation-outcome conversation-signal-${signal}`}>{event.kind === "routing" && ["provider", "decision_provider"].includes(String(payload?.route)) && outcome === "completed" ? t("conversations.routing.requestCompleted") : label("outcome", outcome)}</p>}
    {event.kind === "error" && typeof payload?.message === "string" && <div className="conversation-prose conversation-error-message">{storedErrorText(payload)}</div>}
    {event.kind === "error" && typeof payload?.provider_detail === "string" && payload.provider_detail
      && <div className="conversation-prose conversation-error-message">{t("agentchat.providerDetail", { detail: payload.provider_detail })}</div>}
    {event.payload !== null && event.payload !== undefined
      ? event.kind === "assistant_text" ? <TextEvidence value={event.payload} />
      : (event.kind === "pictures_sent" || event.kind === "pictures_refused") && Array.isArray(payload?.entity_ids) ? <PictureSources ids={payload.entity_ids} />
      : event.kind === "revised_prompt" && typeof payload?.text === "string" ? <TextEvidence value={payload.text} />
      : event.kind === "picture_saved" && typeof payload?.media_content_id === "string" ? <SavedPicture mediaId={payload.media_content_id} /> : event.kind === "tool_call" && payload ? <TextEvidence value={`${name} ${raw(payload.arguments ?? {})}`} code />
      : event.kind === "tool_result" && event.operator_payload != null ? <>
          <p className="conversation-secondary">{t("conversations.hiddenFromAgent")}</p>
          <DetailFold icon="code" help="help.operatorCopy" label={t("conversations.details")}>
            <TextEvidence value={event.operator_payload} code inFold />
          </DetailFold>
          <DetailFold icon="code" help="help.agentCopy" label={t("conversations.agentCopy")}>
            <TextEvidence value={event.payload} code inFold />
          </DetailFold>
        </>
      : <DetailFold icon={event.kind === "change" ? "change" : "code"} help={event.kind === "change" ? "help.changeEvidence" : "help.rawData"}
          label={t(event.kind === "change" ? "conversations.changeEvidence" : "conversations.details")}>
          <TextEvidence value={event.kind === "routing" && payload ? withoutSentText(payload) : event.payload} code inFold />
        </DetailFold>
      : <p className="conversation-secondary">{t("conversations.payloadUnavailable")}</p>}
    </div>
  </li>;
}

interface TimelineItem { event: ConversationEvent; index: number; children: TimelineItem[]; result?: ConversationEvent; }

/** Pair only explicit operation IDs; timestamps never establish parentage. */
function timeline(events: ConversationEvent[]): TimelineItem[] {
  const roots: TimelineItem[] = [];
  const calls = new Map<string, TimelineItem>();
  events.forEach((event, index) => {
    const item: TimelineItem = { event, index, children: [] };
    if (event.kind === "tool_result" && event.tool_id && calls.has(event.tool_id)) {
      calls.get(event.tool_id)!.result = event;
      return;
    }
    const parent = event.kind === "tool_call" ? event.parent_tool_id : event.tool_id;
    const owner = parent ? calls.get(parent) : undefined;
    (owner ? owner.children : roots).push(item);
    if (event.kind === "tool_call" && event.tool_id) calls.set(event.tool_id, item);
  });
  return roots;
}

/** The tool calls whose approval was answered with a request to modify it. */
function modifiedCalls(events: ConversationEvent[]): ReadonlySet<string> {
  const asked = new Set(events.filter((e) => e.modification).map((e) => e.approval_id));
  return new Set(events.flatMap((e) => (e.kind === "approval_requested" && e.tool_id && asked.has(e.approval_id) ? [e.tool_id] : [])));
}

/** A call's request for approval, folded to its label like the call's other data and opening straight onto the record. */
function ApprovalRequestFold({ event }: { event: ConversationEvent }) {
  return <DetailFold icon="pending" help="help.rawData" label={label("event", event.kind)}>
    {event.omission && <p className="conversation-secondary">{label("omission", event.omission)}</p>}
    {event.payload !== null && event.payload !== undefined ? <TextEvidence value={event.payload} code inFold />
      : <p className="conversation-secondary">{t("conversations.payloadUnavailable")}</p>}
  </DetailFold>;
}

/** A call's result, folded to its label and opening straight onto the record, under its status and time. */
function ToolResultFold({ result, outcome }: { result: ConversationEvent; outcome: string }) {
  return <DetailFold icon="incoming" help="help.toolResult" label={t("conversations.toolResult")}>
    <div className="conversation-result-heading">
      <span className={`conversation-outcome conversation-signal-${outcomeSignal(outcome)}`}>{label("outcome", outcome)}</span>
      <time dateTime={result.timestamp}>{localeDateTime(result.timestamp)}</time>
    </div>
    {result.omission && <p className="conversation-secondary">{label("omission", result.omission)}</p>}
    {result.payload === null || result.payload === undefined ? <p className="conversation-secondary">{t("conversations.payloadUnavailable")}</p>
      : result.operator_payload != null ? <>
          <p className="conversation-secondary">{t("conversations.hiddenFromAgent")}</p>
          <TextEvidence value={result.operator_payload} code inFold />
          <DetailFold icon="code" help="help.agentCopy" label={t("conversations.agentCopy")}>
            <TextEvidence value={result.payload} code inFold />
          </DetailFold>
        </>
      : <TextEvidence value={result.payload} code inFold />}
  </DetailFold>;
}

function TimelineRow({ item, finalIndex, running, modified, responseStatus }: { item: TimelineItem; finalIndex: number; running: boolean; modified: ReadonlySet<string>; responseStatus: ConversationEntry["response_status"] }) {
  if (item.event.kind !== "tool_call") return <EventRow event={item.event} responseStatus={item.index === finalIndex ? responseStatus : undefined} />;
  const payload = item.event.payload as Record<string, unknown> | null;
  const name = typeof payload?.name === "string" ? payload.name : "";
  const recorded = item.result?.outcome ?? (running ? "running" : "unknown");
  // A request that waited inside its own call ends it rejected; the decision says which kind it was.
  const outcome = recorded === "rejected" && item.event.tool_id && modified.has(item.event.tool_id) ? "modification_requested" : recorded;
  const signal = outcomeSignal(outcome);
  const heading = OPERATION_KEYS[name] ? t(OPERATION_KEYS[name]) : label("event", "tool_call");
  const routed = item.children[0]?.event.kind === "routing";
  const nested = item.children.slice(routed ? 1 : 0);
  const requests = nested.filter((child) => child.event.kind === "approval_requested");
  const steps = nested.filter((child) => child.event.kind !== "approval_requested");
  return <li className={`conversation-event conversation-event-${signal}`}>
    <SignalIcon name={outcomeIcon(outcome)} signal={signal} />
    <div className="conversation-event-body">
      <div className="conversation-event-heading"><span><strong>{heading}</strong> <code>{name}</code></span><time dateTime={item.event.timestamp}>{localeDateTime(item.event.timestamp)}</time></div>
      <p className={`conversation-outcome conversation-signal-${signal}`}>{label("outcome", outcome)}</p>
      {item.event.omission && <p className="conversation-secondary">{label("omission", item.event.omission)}</p>}
      {payload && <div role="group" aria-label={t("conversations.parameters")}><TextEvidence value={`${name} ${raw(payload.arguments ?? {})}`} code /></div>}
      {routed && <ul className="conversation-route-inline"><EventRow event={item.children[0].event} /></ul>}
      {steps.length > 0 && <ol className="conversation-timeline conversation-nested">{steps.map(child => <TimelineRow key={child.index} item={child} finalIndex={finalIndex} running={running} modified={modified} responseStatus={responseStatus} />)}</ol>}
      {requests.map((child) => <ApprovalRequestFold key={child.index} event={child.event} />)}
      {item.result && <ToolResultFold result={item.result} outcome={outcome} />}
    </div>
  </li>;
}

export function EntryDetail({ id, revision, accessKeyNames }: { id: string; revision: string; accessKeyNames: Record<string, string> }) {
  const [entry, setEntry] = useState<ConversationEntry | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    api.getConversation(id).then(value => { if (active) { setEntry(value); setError(""); } })
      .catch(() => { if (active) setError(t("conversations.detailFailed")); });
    return () => { active = false; };
  }, [id, revision, retry]);
  if (error) return <div role="alert">{error} <ActionButton icon="refresh" label={t("conversations.retry")} className="btn btn-text" help="help.retryEntry" onClick={() => setRetry(n => n + 1)} /></div>;
  if (!entry) return <p role="status" data-loading="">{t("common.loading")}</p>;
  const finalTextIndex = entry.events.reduce((last, event, index) => event.kind === "assistant_text" && event.payload === entry.response ? index : last, -1);
  const accessKeyName = accessKeyNames[String(entry.metadata.access_key_id ?? "")] ?? entry.metadata.access_key_name;
  const identityFields = [
    { key: "access_key_name", title: "conversations.accessKeyLabel", value: accessKeyName },
    { key: "provider", title: "conversations.providerLabel", value: entry.metadata.provider },
    { key: "model", title: "conversations.modelLabel", value: entry.metadata.model },
  ];
  return <div className="conversation-detail">
    <DetailFacts className="conversation-identity"
      facts={identityFields.map(({ key, title, value }) => ({ key, label: t(title), value: typeof value === "string" ? value : t("conversations.identityUnavailable") }))} />
    {entry.coverage === "tool_exchange" && <p className="conversation-secondary">{t("conversations.groupingUnavailable")}</p>}
    {entry.omissions.map(reason => <DetailNote key={reason}>{label("omission", reason)}</DetailNote>)}
    <DetailSection icon="incoming" label={t("conversations.prompt")}>
      {entry.prompt !== null ? <PromptEvidence value={entry.prompt} /> : <p className="conversation-secondary">{unavailable(entry, "prompt")}</p>}
    </DetailSection>
    <DetailSection icon="actionStep" label={t("conversations.activity")}>
      {entry.events.length ? <ol className="conversation-timeline">{timeline(entry.events).map(item => <TimelineRow key={item.index} item={item} finalIndex={finalTextIndex} running={entry.status === "running"} modified={modifiedCalls(entry.events)} responseStatus={entry.response_status} />)}</ol>
        : <p className="conversation-secondary">{t("conversations.noActivity")}</p>}
    </DetailSection>
    {!!entry.omitted_events && <DetailNote>{tn("conversations.omittedEvents", entry.omitted_events, { count: localeNumber(entry.omitted_events) })}</DetailNote>}
    {finalTextIndex < 0 && <DetailSection icon="outgoing" label={t("conversations.response")}>
      <p className={`conversation-response-status conversation-signal-${outcomeSignal(entry.response_status)}`}><SignalIcon name={outcomeIcon(entry.response_status)} signal={outcomeSignal(entry.response_status)} /><span>{label("responseStatus", entry.response_status)}</span></p>
      {entry.response !== null ? <TextEvidence value={entry.response} /> : <p className="conversation-secondary">{unavailable(entry, "response")}</p>}
    </DetailSection>}
    <DetailFold icon="code" className="conversation-technical" help="help.technicalDetails" label={t("conversations.technical")}>
      <p className="conversation-secondary">{t("conversations.deliveryUnverified")}</p><TextEvidence value={{
      entry_id: entry.id, source: entry.source, ...entry.metadata, access_key_name: accessKeyName, started_at: entry.started_at, updated_at: entry.updated_at,
      coverage: entry.coverage, status: entry.status, execution_outcome: entry.execution_status, response_outcome: entry.response_status,
      tool_count: entry.tool_count, change_count: entry.change_count, omissions: entry.omissions,
    }} code inFold /></DetailFold>
  </div>;
}

export function ConversationDetail({ entry, accessKeyNames }: { entry: ConversationSummary; accessKeyNames: Record<string, string> }) {
  const [visible, setVisible] = useState(25);
  const turns = entry.turns ?? [entry];
  return <div className="conversation-turns">
    {entry.history_missing && <DetailNote>{t("conversations.historyMissing")}</DetailNote>}
    {turns.slice(0, visible).map(turn => <section className="conversation-turn" key={turn.id} aria-label={turn.excerpt || t("conversations.prompt")}>
      {/* One turn's time and outcome are the status block's; only several turns need their own. */}
      {turns.length > 1 && <div className="conversation-turn-heading"><time dateTime={turn.started_at}>{localeDateTime(turn.started_at)}</time><span className={`conversation-signal-${outcomeSignal(rowStatus(turn))}`}>{label("outcome", rowStatus(turn))}</span></div>}
      <EntryDetail id={turn.id} revision={turn.updated_at} accessKeyNames={accessKeyNames} />
    </section>)}
    {visible < turns.length && <ActionButton icon="loadMore" label={t("common.loadMore")} className="btn btn-ghost" help="help.loadMoreTurns" onClick={() => setVisible(n => n + 25)} />}
  </div>;
}
