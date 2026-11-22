/**
 * How Agent Chat and the Health workspace reach each other. The injected chat and
 * the panel are separate bundles, so they share only window events and two
 * window-held hand-offs: a prompt waiting for the chat to open, and an access
 * request waiting for the Health workspace to mount and show its consent.
 */

/** Asks Agent Chat to enter Health mode and send a prompt about these findings. */
export const HEALTH_PROMPT_EVENT = "phx-agentcli-health-prompt";
/** Fired whenever this administrator's Health access starts, changes or ends. */
export const HEALTH_GRANT_EVENT = "phx-health-grant-changed";
/** Asks the Health workspace to show its consent dialog. */
export const HEALTH_ACCESS_EVENT = "phx-health-request-access";

export interface HealthPromptDetail {
  grantId: string;
  expiresAt: string | null;
  text: string;
}

export interface HealthGrantDetail {
  active: boolean;
  id: string | null;
  expires_at: string | null;
}

interface Bridge {
  __phxHealthPrompt?: HealthPromptDetail | null;
  __phxHealthAccess?: "scan" | "access" | null;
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

/** Ask the Health workspace for the consent dialog, then optionally a scan. */
export function requestHealthAccess(then: "scan" | "access"): void {
  bridge.__phxHealthAccess = then;
  window.dispatchEvent(new CustomEvent(HEALTH_ACCESS_EVENT));
}

export function takeHealthAccessRequest(): "scan" | "access" | null {
  const then = bridge.__phxHealthAccess ?? null;
  bridge.__phxHealthAccess = null;
  return then;
}

export const HEALTH_PATH = "/phoenix-mcp/health";

/** Show the Health workspace, from the panel or from any other Home Assistant page. */
export function showHealthWorkspace(): void {
  if (window.location.pathname !== HEALTH_PATH) window.history.pushState(null, "", HEALTH_PATH);
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
}
