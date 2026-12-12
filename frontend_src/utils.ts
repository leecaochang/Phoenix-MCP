import { asksForModification } from "./utils/approval_reason";
import type { AccessKeyRecord, AgentCliInstance } from "./types";
import { localeDate, localeDateTime, t } from "./i18n";

export const HIGH_RISK_DOMAINS = new Set([
  "homeassistant", "recorder", "system_log", "hassio",
  "backup", "notify", "persistent_notification", "mqtt",
]);

// Mirrors const.py's RULE_APPROVED_EXECUTOR: the non-dispatchable executor key
// every call a Confirm guardrail held is stored under as its approval's tool_name,
// whatever real tool triggered it. Shown verbatim it reads like a tool a client
// could call, so any display of a tool_name or an "approval:<tool_name>:<id>"
// resource string maps it to a readable label instead. Records from before the
// guardrails carry the MESA executor's name, which reads the same way.
const RULE_APPROVED_EXECUTOR = "call_service_rule_approved";
const GATED_EXECUTORS = [RULE_APPROVED_EXECUTOR, "call_service_mesa_approved"];
const GATED_LABEL = () => t("common.ruleGatedAction");

/**
 * The name a model is shown by. A local OpenAI-compatible server (llama.cpp) may list a model by
 * its file path, so it shows the file name without the folder, the .gguf extension or a shard
 * suffix; requests keep the id.
 */
export function modelLabel(kind: string | undefined, id: string): string {
  // Ollama's default tag says nothing a person needs; any other tag, such as a quantization, stays.
  if (kind === "local_decision") return id.replace(/:latest$/, "") || id;
  // Only a file path: "publisher/model" ids from other servers stay whole, or two publishers' builds would look alike.
  if (kind !== "local_openai" || !/^(?:\/|[A-Za-z]:[\\/])|\.gguf$/i.test(id)) return id;
  const name = id.split(/[/\\]/).pop()?.replace(/\.gguf$/i, "").replace(/-\d{5}-of-\d{5}$/, "");
  return name || id;
}

/**
 * The model declared, or showed in a real turn, that it cannot call tools. Every Phoenix
 * conversation (Agent Chat, Health, the voice agent, data generation) calls tools, so a model
 * list shows such a model but does not offer it.
 */
export function cannotCallTools(account: Pick<AgentCliInstance, "capabilities"> | undefined, model: string): boolean {
  return account?.capabilities?.[model]?.tools === false;
}

/** A model's name in a list of models to converse with, saying so when it cannot call tools. */
export function chatModelLabel(account: Pick<AgentCliInstance, "kind" | "capabilities"> | undefined, model: string): string {
  const name = modelLabel(account?.kind, model);
  return cannotCallTools(account, model) ? t("settings.agentcliModelNoTools", { model: name }) : name;
}

/** Readable label for an approval's tool_name, humanizing the guardrail executor. */
export function friendlyToolName(toolName: string): string {
  return GATED_EXECUTORS.includes(toolName) ? GATED_LABEL() : toolName;
}

/** Readable label for an audit entry's "approval:<tool_name>:<id>" resource
 *  string, humanizing an embedded guardrail executor. Any other resource string
 *  passes through unchanged. */
export function friendlyResource(resource: string): string {
  // Defensive: an audit entry persisted before the backend coerced resource to a
  // string could carry a non-string value. Coerce so .startsWith and rendering
  // never throw.
  const res = typeof resource === "string" ? resource : String(resource ?? "");
  const executor = GATED_EXECUTORS.find((name) => res.startsWith(`approval:${name}:`));
  return executor ? `approval:${GATED_LABEL()}:${res.slice(`approval:${executor}:`.length)}` : res;
}

/** A Resource filter typed against the shown text, in the stored form the server matches. */
export function resourceFilterValue(text: string): string {
  const label = GATED_LABEL();
  const at = text.toLowerCase().indexOf(label.toLowerCase());
  return at < 0 ? text : text.slice(0, at) + RULE_APPROVED_EXECUTOR + text.slice(at + label.length);
}

// Approval status slugs arrive raw from the server (the approvals API and the
// Agent Chat stream both send the stored value), so anything rendering one
// resolves it through the catalog first: a raw "approved" in a translated
// sentence stays English in every locale. Unknown values pass through unchanged
// because Agent Chat parks its own already-translated in-flight markers
// ("approving...") in the same field.
const APPROVAL_STATUS_KEYS: Record<string, string> = {
  pending: "approvals.statusPending",
  approved: "approvals.statusApproved",
  failed: "approvals.statusFailed",
  rejected: "approvals.statusRejected",
  expired: "approvals.statusExpired",
  cancelled: "approvals.statusCancelled",
  resolved: "approvals.statusResolved",
  execution_failed: "agentchat.executionFailed",
};

/** Readable label for an approval status slug; unknown values pass through. With the stored reason, a
 *  rejection that asks for a modification reads as one. */
export function approvalStatusLabel(status: string, reason?: string | null): string {
  if (asksForModification(status, reason)) return t("approvals.statusModification");
  const key = APPROVAL_STATUS_KEYS[status];
  return key ? t(key) : status;
}

// Effort/thinking level slugs as the operator's language renders them. The chat
// dropdown and the settings card both name these, and a slug interpolated into a
// translated sentence stays English in every locale, so there is one map.
const EFFORT_LEVEL_KEYS: Record<string, string> = {
  off: "agentchat.levelOff", none: "agentchat.levelOff", on: "agentchat.levelOn",
  minimal: "agentchat.levelMinimal", low: "agentchat.levelLow",
  medium: "agentchat.levelMedium", high: "agentchat.levelHigh",
  xhigh: "agentchat.levelXHigh", max: "agentchat.levelMax",
};

export function effortLevelLabel(level: string): string {
  const key = EFFORT_LEVEL_KEYS[level];
  return key ? t(key) : level;
}

export function formatDate(iso: string | null): string {
  if (!iso) return t("common.never");
  return localeDate(iso);
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return t("common.never");
  return localeDateTime(iso);
}

export function accessKeyStatus(accessKey: AccessKeyRecord): string {
  if (accessKey.revoked) return "Revoked";
  if (accessKey.expires_at && new Date(accessKey.expires_at) <= new Date()) return "Expired";
  return "Active";
}

// The resolver's Permission verdict, for display. The raw value is what the
// audit payload and the REST API carry; these are the labels beside it.
export const PERMISSION_LABEL_KEYS: Record<string, string> = {
  WRITE: "perms.stateWrite",
  READ: "perms.stateRead",
  DENY: "perms.stateDeny",
  NO_ACCESS: "perms.stateNoAccess",
  NOT_FOUND: "perms.stateNotFound",
};

/** Display labels for accessKeyStatus()'s stable internal values. */
export const ACCESS_KEY_STATUS_KEYS: Record<string, string> = {
  Active: "accessKeys.statusActive",
  Expired: "accessKeys.statusExpired",
  Revoked: "accessKeys.statusRevoked",
};

export function accessKeyStatusLabel(status: string): string {
  const key = ACCESS_KEY_STATUS_KEYS[status];
  return key ? t(key) : status;
}

export async function copyToClipboard(text: string): Promise<void> {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch {
      // Some HTTP contexts expose the API but reject it at call time. Try the
      // older document command before reporting that copying is unavailable.
    }
  }

  let previousFocus = document.activeElement;
  while (previousFocus?.shadowRoot?.activeElement) previousFocus = previousFocus.shadowRoot.activeElement;
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  try {
    ta.focus();
    ta.select();
    if (typeof document.execCommand !== "function" || !document.execCommand("copy")) {
      throw new Error("Clipboard unavailable");
    }
  } finally {
    document.body.removeChild(ta);
    if (previousFocus instanceof HTMLElement && previousFocus.isConnected) previousFocus.focus();
  }
}
