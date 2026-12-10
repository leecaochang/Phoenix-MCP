/**
 * How the Health workspace reaches Agent Chat. The injected chat and the panel are separate
 * bundles, so they share only window events and one window-held hand-off: a prompt waiting
 * for the chat to open. Health starts only in the Health workspace; Ask the Agent then takes
 * the chat over with the Health access and the Health model.
 *
 * Any script on the page can write the hand-off, so it names only the access, the text and, for a
 * ready fix, the approvals it queued. Agent Chat asks the server whether that access is this
 * administrator's, and takes the account and model from Health Settings, before it runs anything;
 * it shows only an approval the server says that access queued and that still waits.
 */

/** Asks Agent Chat to enter Health mode and send a prompt about these findings. */
export const HEALTH_PROMPT_EVENT = "phx-agentcli-health-prompt";
/** Fired with the saved Health settings whenever a Health Settings window or Agent Chat saves them. */
export const HEALTH_SETTINGS_EVENT = "phx-health-settings-changed";
/** Fired whenever this administrator's Health access starts, changes or ends. */
export const HEALTH_GRANT_EVENT = "phx-health-grant-changed";

/** Whether an id is a Health access's, which alone may run a Health conversation. */
export function isHealthGrantId(id: unknown): id is string {
  return typeof id === "string" && id.startsWith("health_");
}

/** A fix the Health workspace queued itself: what the chat says about it, and the approvals to decide. */
export interface HealthFixDetail {
  approvals: string[];
  reply: string;
  /** The request as a later message carries it to the model, where what the chat shows holds a personal name. */
  agentRequest?: string;
  /** The fix was not queued: why, in the reader's language. The chat shows it as an error, never as a reply. */
  error?: string;
}

export interface HealthPromptDetail {
  grantId: string;
  /** The question for the agent, or, with a fix, the request the chat shows as yours. */
  text: string;
  /** A ready fix: the chat shows the request, the reply and the approvals, and asks no model. */
  fix?: HealthFixDetail;
}

export interface HealthGrantDetail {
  active: boolean;
  id: string | null;
  expires_at: string | null;
}

interface Bridge {
  __phxHealthPrompt?: HealthPromptDetail | null;
}

const bridge = window as unknown as Bridge;

/** Leave a prompt for Agent Chat and tell it; a chat that opens later takes it on mount. */
export function offerHealthPrompt(detail: HealthPromptDetail): void {
  bridge.__phxHealthPrompt = detail;
  window.dispatchEvent(new CustomEvent(HEALTH_PROMPT_EVENT, { detail }));
}

export function takeHealthPrompt(): HealthPromptDetail | null {
  const detail = bridge.__phxHealthPrompt ?? null;
  bridge.__phxHealthPrompt = null;
  return detail;
}

export const HEALTH_PATH = "/phoenix-mcp/health";
