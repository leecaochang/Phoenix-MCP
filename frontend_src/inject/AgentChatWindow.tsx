import { ErrorBoundary } from "../components/ErrorBoundary";
/** Global Agent Chat window, mounted outside the Phoenix MCP panel so it can float over
 * the whole HA UI. Lazy-loaded by inject/agentchat.ts on first open. Mirrors the
 * QuickAdd pattern: a fixed, click-through host with its own shadow root carrying
 * the panel CSS (so :host theme variables cascade to the window), into which the
 * real AgentCliWindow is mounted. All data comes from the same admin API the panel
 * uses, authenticated via the page hass.
 */
import { useEffect, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { api, setHass } from "../api";
import { isI18nReady, loadTranslations, registerLanguageRoot, resolveLanguage, syncTranslations, t } from "../i18n";
import { AgentCliWindow, focusAgentCliPopup } from "../components/AgentCliWindow";
import type { AgentCliInstance, AccessKeyRecord } from "../types";
import { JS_BUILD } from "../version";
import { getAgentCliOwner, patchDurable as patchAgentCliDurable } from "../utils/agentcli_state";
import {
  AGENTCHAT_REVIEW_CLOSED_EVENT,
  AGENTCHAT_REVIEW_DECIDED_EVENT,
  AGENTCHAT_REVIEW_OPENED_EVENT,
} from "../utils/agentchat_review";
import { DIALOG_CLOSED_EVENT, DIALOG_OPENED_EVENT, announcedDialog, openDialogs } from "../utils/dialog_presence";
import PANEL_CSS from "../phoenix-mcp-panel.css?inline";
import THEMES_CSS from "../themes.css?inline";
import { ensurePhoenixFont } from "../ui/fonts";
import { applyThemeClass, resolveThemeClass } from "../ui/theme";
import { ActionButton } from "../ui/ActionButton";

function getHass(): any {
  return (document.querySelector("home-assistant") as any)?.hass ?? null;
}

interface BootData {
  accessKeys: AccessKeyRecord[];
  instances: AgentCliInstance[];
  memoryChars: number;
}

/** My Workspace's Agent Chat slot and dock state, from the Phoenix MCP panel while it is open. */
export interface AgentChatDock {
  /** The slot while My Workspace shows it; null while Chat should float. */
  slot: HTMLElement | null;
  /** Agent Chat belongs in My Workspace. */
  docked: boolean;
  /** Add Agent Chat to My Workspace, or float it again. */
  toggle: () => void;
}

function Boot({
  accessKeyId, onClose, summonVersion, focusRequest, dock,
}: {
  accessKeyId: string;
  onClose: () => void;
  summonVersion: number;
  focusRequest: number;
  dock: AgentChatDock | null;
}) {
  const [data, setData] = useState<BootData | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  // Why the first load failed; a failed later one keeps what the window already shows.
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.listAccessKeys(), api.getAgentCliProviders(), api.getSettings()])
      .then(([accessKeys, prov, settings]) => {
        if (cancelled) return;
        if (settings.kill_switch) {
          onClose();
          return;
        }
        setLoadError("");
        setData({ accessKeys, instances: prov.instances, memoryChars: settings.agentcli_memory_chars });
      })
      // A restart or a dropped connection is often over a moment later, so the window stays.
      .catch((e) => { if (!cancelled) setLoadError(e instanceof Error && e.message ? e.message : t("agentchat.requestFailed")); });
    return () => { cancelled = true; };
  }, [reloadKey, onClose]);

  // Under "auto" the language follows the HA profile, which can change while
  // this window is open. HA re-renders in place rather than reloading, so
  // without a poll the window keeps the language it opened with. Cheap: a
  // string compare until it actually differs.
  useEffect(() => {
    const id = window.setInterval(() => {
      void syncTranslations(getHass()).then((changed) => {
        if (changed) setReloadKey((k) => k + 1);
      });
    }, 2000);
    return () => window.clearInterval(id);
  }, []);

  // Keep the account list fresh if it changes in Settings while open, and the
  // access key list fresh if an access key is revoked elsewhere while this window is open
  // (AgentCliWindow below reselects/clears on an access key list change).
  useEffect(() => {
    const refresh = () => setReloadKey((k) => k + 1);
    window.addEventListener("phx-agentcli-providers-changed", refresh);
    window.addEventListener("phx-access-keys-changed", refresh);
    return () => {
      window.removeEventListener("phx-agentcli-providers-changed", refresh);
      window.removeEventListener("phx-access-keys-changed", refresh);
    };
  }, []);

  if (!data) {
    // Brief: the window appears once its data has loaded, or says why it could not.
    if (!loadError) return null;
    return (
      <div className="card" style={{ position: "fixed", top: 72, right: 16, maxWidth: 360, pointerEvents: "auto" }}>
        <p className="banner banner-error" role="alert">{loadError}</p>
        <ActionButton icon="refresh" label={t("conversations.retry")} className="btn btn-outline"
          onClick={() => { setLoadError(""); setReloadKey((k) => k + 1); }} />
        <ActionButton icon="close" label={t("common.close")} className="btn btn-text" onClick={onClose} />
      </div>
    );
  }
  return (
    <AgentCliWindow
      accessKeys={data.accessKeys}
      instances={data.instances}
      memoryChars={data.memoryChars}
      initialAccessKeyId={accessKeyId || data.accessKeys[0]?.id || ""}
      onClose={onClose}
      hass={getHass()}
      getHass={getHass}
      summonVersion={summonVersion}
      focusRequest={focusRequest}
      dockMount={dock?.slot ?? null}
      dock={dock ? { docked: dock.docked, toggle: dock.toggle } : null}
    />
  );
}

let host: HTMLDivElement | null = null;
let persistenceOwner: string | null = null;
let reloadStrings: (() => void) | null = null;
let root: Root | null = null;
let themeObserver: MutationObserver | null = null;
let activeAccessKeyId = "";
let summonVersion = 0;
let focusRequest = 0;
/** What had focus on the Home Assistant page when the window opened, given back when it closes. */
let opener: HTMLElement | null = null;
let reviewResumeFrame: number | null = null;
let dockState: AgentChatDock | null = null;
/** Why the window is off the screen: an approval review, or each dialog it would cover. */
const away = new Set<unknown>();
const REVIEW = "review";

function stepAside(reason: unknown): void {
  away.add(reason);
  if (reviewResumeFrame !== null) {
    window.cancelAnimationFrame(reviewResumeFrame);
    reviewResumeFrame = null;
  }
  // Do not merely hide the React window inside this full-viewport fixed host.
  // iOS WebKit can retain a painted tile for that outer compositing layer while
  // HA swaps panels, producing duplicate buttons and scrambled modal content.
  // Detaching the host removes the layer while preserving the mounted React
  // tree, conversation, stream, and event listeners.
  host?.remove();
}

function stepBack(reason: unknown): void {
  if (!away.delete(reason) || away.size > 0) return;
  if (reviewResumeFrame !== null) window.cancelAnimationFrame(reviewResumeFrame);
  // Let the panel close its modal and AgentCliWindow commit its pill/restored
  // mode before recreating the global compositing layer on the next frame.
  reviewResumeFrame = window.requestAnimationFrame(() => {
    reviewResumeFrame = null;
    if (host && !host.isConnected && away.size === 0) document.body.appendChild(host);
  });
}

const suspendForApprovalReview = () => stepAside(REVIEW);
const resumeAfterApprovalReview = () => stepBack(REVIEW);

/** A dialog the window would cover: not one of its own, and not while it sits docked in My Workspace. */
function covers(dialog: HTMLElement): boolean {
  return !dockState?.slot && !dialog.closest(".agentcli-window");
}

function dialogOpened(event: Event): void {
  const dialog = announcedDialog(event);
  if (dialog && covers(dialog)) stepAside(dialog);
}

function dialogClosed(event: Event): void {
  const dialog = announcedDialog(event);
  if (dialog) stepBack(dialog);
}

function watchApprovalReview(): void {
  window.addEventListener(AGENTCHAT_REVIEW_OPENED_EVENT, suspendForApprovalReview);
  window.addEventListener(AGENTCHAT_REVIEW_CLOSED_EVENT, resumeAfterApprovalReview);
  window.addEventListener(AGENTCHAT_REVIEW_DECIDED_EVENT, resumeAfterApprovalReview);
  window.addEventListener(DIALOG_OPENED_EVENT, dialogOpened);
  window.addEventListener(DIALOG_CLOSED_EVENT, dialogClosed);
  // A dialog already open when the window appears is stepped aside from too.
  for (const dialog of coveredDialogs()) away.add(dialog);
}

/** The dialogs open now that the floating window would cover. */
function coveredDialogs(): HTMLElement[] {
  return [...openDialogs()].filter((dialog) => dialog.isConnected && covers(dialog));
}

function unwatchApprovalReview(): void {
  window.removeEventListener(AGENTCHAT_REVIEW_OPENED_EVENT, suspendForApprovalReview);
  window.removeEventListener(AGENTCHAT_REVIEW_CLOSED_EVENT, resumeAfterApprovalReview);
  window.removeEventListener(AGENTCHAT_REVIEW_DECIDED_EVENT, resumeAfterApprovalReview);
  window.removeEventListener(DIALOG_OPENED_EVENT, dialogOpened);
  window.removeEventListener(DIALOG_CLOSED_EVENT, dialogClosed);
  away.clear();
  if (reviewResumeFrame !== null) {
    window.cancelAnimationFrame(reviewResumeFrame);
    reviewResumeFrame = null;
  }
}

function paintAgentChat(): void {
  // Painted before the strings arrive, the window would show catalog keys.
  if (!isI18nReady()) return;
  root?.render(
    <ErrorBoundary key={persistenceOwner} onClose={hideAgentChat}>
    <Boot
      accessKeyId={activeAccessKeyId}
      onClose={hideAgentChat}
      summonVersion={summonVersion}
      focusRequest={focusRequest}
      dock={dockState}
    />
    </ErrorBoundary>,
  );
}

/**
 * Follow My Workspace's Agent Chat slot. A slot on screen shows Chat in it,
 * opening Chat if it was closed; without one, an open Chat floats again. The
 * conversation stays mounted throughout.
 */
export function setAgentChatDock(next: AgentChatDock | null): void {
  dockState = next;
  // A slot never opens Chat: a Chat closed elsewhere stays closed in My Workspace.
  if (!host) return;
  paintAgentChat();
  // A dialog opened over the docked window is covered once the window floats again.
  for (const dialog of coveredDialogs()) stepAside(dialog);
}

export function isAgentChatVisible(): boolean {
  return host !== null;
}

export function focusAgentChatPopup(): boolean {
  return focusAgentCliPopup();
}

// Same resolution order as PhoenixPanelElement._applyThemeClass: the panel's
// Light/Dark/Auto setting (persisted to localStorage, readable from any HA
// page) wins; Auto follows HA's dark-mode flag; with neither available, no
// class is set and the CSS prefers-color-scheme default decides. The panel
// element itself cannot be queried for its resolved class here: HA mounts
// panels behind several nested shadow roots, so document.querySelector
// never reaches it.
function pageDarkMode(): boolean | undefined {
  try { return getHass()?.themes?.darkMode; } catch { return undefined; }
}

function applyTheme(): void {
  if (!host) return;
  applyThemeClass(host, resolveThemeClass(pageDarkMode()));
}

// The window persists across HA navigation and theme flips, so a one-shot
// read at open goes stale. Re-resolve when the Phoenix MCP panel broadcasts its
// theme toggle (same-document CustomEvent; localStorage "storage" events
// only fire in OTHER tabs) and when HA re-applies its theme variables to
// <html> (which is how its dark-mode flip lands in the DOM).
function watchTheme(): void {
  window.addEventListener("phx-theme-changed", applyTheme);
  themeObserver = new MutationObserver(applyTheme);
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["style", "class"],
  });
}

function unwatchTheme(): void {
  window.removeEventListener("phx-theme-changed", applyTheme);
  themeObserver?.disconnect();
  themeObserver = null;
}

export function hideAgentChat(): void {
  // The panel's own close button persists open:false itself (closeAgentCli),
  // but this window's close button (and the load-failure fallback below) call
  // straight here with no other path through the panel, so this is the only
  // place that clears the flag for THIS window. Without it open:true stays in
  // storage and a later reload reopens the window (the panel's own
  // restore-on-mount reads that same flag).
  patchAgentCliDurable({ open: false }, persistenceOwner);
  unwatchApprovalReview();
  unwatchTheme();
  if (reloadStrings) {
    window.removeEventListener("phx-language-changed", reloadStrings);
    reloadStrings = null;
  }
  // Focus inside the window shows on the page as focus on its host.
  const hadFocus = !!host && document.activeElement === host;
  root?.unmount();
  root = null;
  host?.remove();
  host = null;
  activeAccessKeyId = "";
  summonVersion = 0;
  const back = opener;
  opener = null;
  if (hadFocus && back?.isConnected) back.focus();
}

/** The focused element, looking inside shadow roots, as Home Assistant's own elements use them. */
function deepActive(doc: Document): Element | null {
  let at: Element | null = doc.activeElement;
  while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
  return at && at !== doc.body ? at : null;
}

export function showAgentChat(accessKeyId?: string): void {
  if (accessKeyId !== undefined) activeAccessKeyId = accessKeyId;
  focusRequest += 1;
  if (host) {
    // Keep the mounted chat and its live conversation intact. A fresh render of
    // the same Boot tree only changes this signal; AgentCliWindow uses it to
    // unfold a visible minimized pill without restarting an in-flight turn.
    summonVersion += 1;
    paintAgentChat();
    return;
  }
  const was = deepActive(document);
  opener = was instanceof HTMLElement ? was : null;
  const hass = getHass();
  setHass(hass);
  persistenceOwner = getAgentCliOwner();
  // This bundle loads on any HA page, so it fetches its own catalog. The first
  // paint waits for it, or for its failure; paintAgentChat() no-ops if the
  // window was closed before then.
  void loadTranslations(hass, resolveLanguage(hass)).then((committed) => {
    if (committed) paintAgentChat();
  });
  // The panel's language dropdown lives in a different element and can be used
  // while this window is open, so re-fetch on its event the same way the theme
  // is re-resolved below.
  reloadStrings = () => void loadTranslations(getHass(), resolveLanguage(getHass())).then((committed) => {
    if (committed) paintAgentChat();
  });
  window.addEventListener("phx-language-changed", reloadStrings);
  host = document.createElement("div");
  // Fixed, full-viewport, but click-through and transparent: only the window
  // itself (pointer-events:auto) is interactive, so the HA page behind stays live.
  host.style.cssText =
    "position:fixed; inset:0; pointer-events:none; z-index:2147483000; background:transparent;";
  host.dataset.jsBuild = JS_BUILD;  // devtools-visible marker of the loaded chunk
  applyTheme();
  watchTheme();
  watchApprovalReview();
  ensurePhoenixFont(document);
  const shadow = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = PANEL_CSS + THEMES_CSS + "\n.agentcli-window{pointer-events:auto;}";
  shadow.appendChild(style);
  const mount = document.createElement("div");
  mount.style.pointerEvents = "none";
  shadow.appendChild(mount);
  registerLanguageRoot(mount);
  if (away.size === 0) document.body.appendChild(host);
  root = createRoot(mount);
  paintAgentChat();
}
