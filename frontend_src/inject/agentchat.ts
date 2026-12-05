/* eslint-disable @typescript-eslint/no-explicit-any */
/**
 * Global Agent Chat bootstrap.
 *
 * Loaded on every HA page (via the frontend extra-module mechanism) only when the
 * admin turned on `agentcli_global`. It exposes `window.__phxAgentChat` so the
 * Phoenix MCP panel can open/close a chat window that floats over the whole HA
 * UI. The heavy window (React + AgentCliWindow + panel CSS) is lazy-imported on
 * first open, so the always-loaded footprint here is tiny.
 *
 * Design rules (mirroring the profile injector):
 *  - Admin only: does nothing unless `hass.user.is_admin`.
 *  - Shift+A toggles it when Home Assistant keyboard shortcuts are enabled.
 *  - If this never becomes ready (hass not found, user not an admin), the panel
 *    sees no `window.__phxAgentChat` and falls back to its own panel-only window.
 */

import { PAGE_SUSPEND } from "../edition/active";
import { JS_BUILD } from "../version";
import { registerAgentChatShortcut } from "../utils/agentchat_shortcut";
import { onDashboardPage } from "../utils/dashboard_page";
import { claimInjectController, type InjectController } from "./ownership";
import {
  setAgentCliOwner, agentCliOpenPatch, purgeAgentCliStorage,
  getDurable as getAgentCliDurable,
  patchDurable as patchAgentCliDurable,
} from "../utils/agentcli_state";

const LOG = "[Phoenix MCP agentchat]";

function getHass(): any {
  return (document.querySelector("home-assistant") as any)?.hass ?? null;
}

let winMod: typeof import("./AgentChatWindow") | null = null;
let disposed = false;
let identityGeneration = 0;
const timeouts = new Set<number>();
let unregisterShortcut: (() => void) | null = null;
let bridge: {
  ready: boolean;
  open: typeof summon;
  restore: typeof restore;
  close: typeof close;
  toggle: typeof toggle;
  isVisible: () => boolean;
  setDock: typeof setDock;
} | null = null;
/** The newest dock state from the panel, applied once the window module has loaded. */
let latestDock: import("./AgentChatWindow").AgentChatDock | null = null;

function trackedTimeout(fn: () => void, delay: number): number {
  const id = window.setTimeout(() => {
    timeouts.delete(id);
    if (disposed) return;
    // These run on every Home Assistant page, so a failure here never reaches it.
    try { fn(); } catch (e) {
      // eslint-disable-next-line no-console
      console.debug(LOG, "deferred step failed", e);
    }
  }, delay);
  timeouts.add(id);
  return id;
}

async function ensureMod(): Promise<typeof import("./AgentChatWindow")> {
  if (!winMod) {
    const module = await import("./AgentChatWindow");
    if (!winMod) {
      winMod = module;
      // The panel may have sent its dock state before the window module loaded.
      module.setAgentChatDock(latestDock);
    }
  }
  return winMod;
}

async function open(accessKeyId?: string): Promise<void> {
  try {
    const generation = identityGeneration;
    const module = await ensureMod();
    if (!disposed && generation === identityGeneration && getHass()?.user?.is_admin) module.showAgentChat(accessKeyId);
  } catch (e) {
    // eslint-disable-next-line no-console
    console.debug(LOG, "open failed", e);
  }
}

async function summon(accessKeyId?: string): Promise<void> {
  if (disposed) return;
  // If the mounted chat lives in its popup, this button press is the browser
  // user gesture that can bring that window forward. Do it synchronously before
  // any async import boundary or durable geometry update consumes the gesture.
  if (accessKeyId === undefined && winMod?.focusAgentChatPopup()) return;
  const durable = getAgentCliDurable();
  patchAgentCliDurable(agentCliOpenPatch(durable, accessKeyId, {
    w: window.innerWidth,
    h: window.innerHeight,
  }));
  await open(accessKeyId);
}

async function restore(): Promise<void> {
  if (disposed) return;
  // Shift+A is a visibility toggle, so reopening restores the last dragged
  // location instead of behaving like the header button's centered summon.
  patchAgentCliDurable(agentCliOpenPatch(getAgentCliDurable()));
  await open();
}

function close(): void {
  // If the window module was never loaded, there is nothing open to close.
  winMod?.hideAgentChat();
}

/**
 * The Phoenix MCP panel's My Workspace slot for Agent Chat, or null when the
 * panel offers none. The window module loads only once a slot asks for Chat.
 */
function setDock(next: import("./AgentChatWindow").AgentChatDock | null): void {
  latestDock = next;
  if (disposed) return;
  if (winMod) { winMod.setAgentChatDock(latestDock); return; }
  // Without a slot nothing needs the window module yet; it takes the latest state when it loads.
  if (!next?.slot) return;
  const generation = identityGeneration;
  void ensureMod().then((module) => {
    if (!disposed && generation === identityGeneration && getHass()?.user?.is_admin) module.setAgentChatDock(latestDock);
  }).catch(() => { /* the slot keeps its Open Agent Chat button */ });
}

async function toggle(): Promise<void> {
  if (winMod?.isAgentChatVisible()) {
    close();
    return;
  }
  await restore();
}

/** Start, trying again later if reading the page's Home Assistant state failed before the bridge was up. */
function startOrRetry(): void {
  try {
    start();
  } catch (e) {
    // eslint-disable-next-line no-console
    console.debug(LOG, "start failed", e);
    if (!bridge) trackedTimeout(startOrRetry, 2000);
  }
}

function start(): void {
  if (disposed) return;
  const hass = getHass();
  if (!hass?.user) {
    // The root and its partial hass object can exist before browser
    // authentication finishes. Wait for the user instead of permanently
    // falling back to the panel after an arbitrary startup deadline.
    trackedTimeout(startOrRetry, 250);
    return;
  }
  setAgentCliOwner(typeof hass.user.id === "string" ? hass.user.id : null);
  PAGE_SUSPEND?.releaseAbandoned();
  if (!hass.user.is_admin) {
    // What an admin's chat left in this browser is not for this user to read.
    purgeAgentCliStorage();
    trackedTimeout(startOrRetry, 2000);
    return;
  }
  const owner = hass.user.id;
  const watchIdentity = () => {
    // The next look is booked first, so a failure in this one does not end the watch.
    trackedTimeout(watchIdentity, 1000);
    const current = getHass();
    if (!current?.user?.is_admin || current.user.id !== owner) {
      controller.dispose();
      identityGeneration += 1;
      disposed = false;
      controllerHost[FLAG] = controller;
      startOrRetry();
    }
  };
  trackedTimeout(watchIdentity, 1000);
  bridge = {
    ready: true,
    open: summon,
    restore,
    close,
    toggle,
    isVisible: () => Boolean(winMod?.isAgentChatVisible()),
    setDock,
  };
  (window as any).__phxAgentChat = bridge;
  unregisterShortcut = registerAgentChatShortcut(getHass, toggle);
  // Opportunistic card-catalog harvest, as in the profile injector: only on a
  // dashboard page, whose Lovelace resources Home Assistant has already imported.
  // DYNAMICALLY imported and deferred to keep the always-loaded footprint tiny;
  // the harvester pulls in api.ts, which is far larger than everything here.
  // Rate-limited internally.
  trackedTimeout(() => {
    if (!onDashboardPage(getHass())) return;
    import("../utils/card_harvest")
      .then((m) => m.syncCardCatalog())
      .catch(() => { /* harvesting is best effort and never blocks the chat bridge */ });
  }, 3000);
  // The Phoenix MCP panel may already be rendering (this bootstrap polls for
  // hass, so it can win or lose that race); announce readiness so the panel
  // switches from its fallback window as state, not on a later unrelated re-render.
  window.dispatchEvent(new CustomEvent("phx-agentchat-ready"));
  // eslint-disable-next-line no-console
  console.debug(LOG, "ready", "build", JS_BUILD);
}

// A cache-busted replacement can enter an already-open page. The newest build
// disposes the prior shortcut, retry/harvest timers, bridge and mounted window
// before taking ownership.
const FLAG = "__phxAgentChatBootstrapped";
const controllerHost = window as unknown as Record<string, unknown>;
let controller: InjectController;
controller = {
  build: JS_BUILD,
  dispose: () => {
    if (disposed) return;
    disposed = true;
    for (const id of timeouts) window.clearTimeout(id);
    timeouts.clear();
    unregisterShortcut?.();
    unregisterShortcut = null;
    winMod?.hideAgentChat();
    if ((window as any).__phxAgentChat === bridge) delete (window as any).__phxAgentChat;
    bridge = null;
    if (controllerHost[FLAG] === controller) delete controllerHost[FLAG];
  },
};

if (!claimInjectController(controllerHost, FLAG, controller)) {
  disposed = true;
  // eslint-disable-next-line no-console
  console.debug(LOG, "an equal or newer build is already active; standing down");
} else {
  startOrRetry();
}
