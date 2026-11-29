/**
 * How the Health workspace reaches Agent Chat. The injected chat and the panel are separate
 * bundles, so they share only window events and one window-held hand-off: a prompt waiting
 * for the chat to open. Health starts only in the Health workspace; Ask the Agent then takes
 * the chat over with the Health access and the Health model.
 *
 * Any script on the page can write the hand-off, so it names only the access and the text.
 * Agent Chat asks the server whether that access is this administrator's, and takes the
 * account and model from Health Settings, before it runs anything.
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

export interface HealthPromptDetail {
  grantId: string;
  text: string;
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
