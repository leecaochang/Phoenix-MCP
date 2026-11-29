/* eslint-disable @typescript-eslint/no-explicit-any */
/**
 * In-context MESA profile injector.
 *
 * Loaded on every HA page via the frontend extra-module mechanism, only when
 * the admin enabled `mesa_inject_enabled` (the Python side registers it
 * conditionally). It scans HA's native config pages (MutationObservers on the
 * body and on each table's open shadow root, plus a poll) and adds a compact
 * "+" / check control (create / already profiled) for authoring a MESA profile:
 *  - Entity scope: one control per ROW of the data tables on the pages in
 *    `ENTITY_PAGE_PREFIXES` (./dom), plus People list items.
 *  - Device, area and integration scope: one control in a detail page's HEADER,
 *    keyed from the URL, not a DOM id. Navigating between two pages of the same
 *    kind reuses the DOM, so these share a stale-key check.
 * Domain scope has no surface (HA has no per-domain page); it is authored in the
 * panel's MESA tab. Rules: admin only; sandboxed (a caught error disables this
 * session's injector, never HA); feature-detected (an unrecognised DOM injects
 * nothing, the intended behaviour on older or changed HA frontends); the heavy
 * modal (React + ProfileEditor) is lazy-imported on first click.
 */

import { api, setHass } from "../api";
import { JS_BUILD } from "../version";
import { purgeAgentCliStorage } from "../utils/agentcli_state";
import { syncCardCatalog } from "../utils/card_harvest";
import { onDashboardPage } from "../utils/dashboard_page";
import { loadTranslations, resolveLanguage, syncTranslations, t } from "../i18n";
import { applyProfileButton, BTN_CLASS, deepQueryAll, extractEntityId, isSelfMutation, nameInsertionPoint, onEntityPage, pageRoot, personEntityId, SUBPAGE_SURFACES, WIDEN_STYLE_ID } from "./dom";
import { claimInjectController, type InjectController } from "./ownership";
import { blockInjectSession, injectSessionBlocked, startInjectSession } from "./compatibility";
import type { QuickAddScope } from "./QuickAdd";

const LOG = "[Phoenix MCP inject]";
const POLL_MS = 2000;
const DEBOUNCE_MS = 150;
const SCOPE_RETRY_MS = 30_000;

// The scopes this injector decorates, taken from the modal it opens rather
// than restated, so a level the modal accepts can never be unreachable here.
type Scope = QuickAddScope;

// One set per scope, keyed by the union: a scope added without its set is a
// build error rather than a button that never lights up. Each holds the keys
// that already have a stored profile, which is what picks the glyph.
const profiled: Record<Scope, Set<string>> = {
  entity: new Set(),
  device: new Set(),
  area: new Set(),
  integration: new Set(),
};
/** How far each scope's list has come; a scope not here has not been asked for. */
const scopeReads = new Map<Scope, "reading" | "done">();
let opening = false;
/** The observer on each shadow root still in the page. */
const observedRoots = new Map<ShadowRoot, MutationObserver>();
const observers = new Set<MutationObserver>();
const timeouts = new Set<number>();
const intervals = new Set<number>();
const listeners: Array<{ type: string; handler: EventListener }> = [];
let disposed = false;
let identityGeneration = 0;
let debounceTimer: number | undefined;

function trackedTimeout(fn: () => void, delay: number): number {
  const id = window.setTimeout(() => {
    timeouts.delete(id);
    if (!disposed) fn();
  }, delay);
  timeouts.add(id);
  return id;
}

function trackedInterval(fn: () => void, delay: number): number {
  const id = window.setInterval(() => { if (!disposed) fn(); }, delay);
  intervals.add(id);
  return id;
}

function log(...args: unknown[]): void {
  // Quiet by default; visible with verbose console logging.
  // eslint-disable-next-line no-console
  console.debug(LOG, ...args);
}

// Opt-in diagnostics: localStorage["phx-inject-debug"] = "1" then reload.
// Logs injector state changes for duplicate-button and profile-state debugging.
const DEBUG: boolean = (() => {
  try {
    return localStorage.getItem("phx-inject-debug") === "1";
  } catch {
    return false;
  }
})();
function dbg(...args: unknown[]): void {
  // eslint-disable-next-line no-console
  if (DEBUG) console.info(LOG, ...args);
}

function getHass(): any {
  return (document.querySelector("home-assistant") as any)?.hass ?? null;
}

/** Where a button is going, which is the only thing that changes about it.
 *
 *  "cell" is a data-table row, where it shares a narrow icon column with the
 *  entity icon. "toolbar" is a detail page's action row, where it sits beside
 *  Home Assistant's own 48px icon buttons and a 26px control reads as debris.
 */
type Placement = "cell" | "toolbar";

function buildButton(scope: Scope, key: string, placement: Placement = "cell"): HTMLButtonElement {
  const btn = document.createElement("button");
  btn.className = BTN_CLASS;
  btn.type = "button";
  btn.dataset.phxKey = key; // used to detect a stale button when the target changes
  btn.dataset.phxPlace = placement; // so a scan can tell a fallback from the real thing
  const toolbar = placement === "toolbar";
  // Fixed compact size: in a cell it shares the narrow icon column (often with
  // the name too), so a variable-width label would overlap the name. Margin on
  // both sides keeps it off the icon. The MESA/create meaning is in the tooltip.
  Object.assign(btn.style, {
    cursor: "pointer",
    boxSizing: "border-box",
    width: toolbar ? "34px" : "26px",
    height: toolbar ? "34px" : "30px",
    minWidth: toolbar ? "34px" : "26px",
    flex: "0 0 auto",
    padding: "0",
    border: "1px solid var(--divider-color)",
    borderRadius: toolbar ? "8px" : "6px",
    font: "inherit",
    fontSize: toolbar ? "16px" : "15px",
    fontWeight: "700",
    lineHeight: "1",
    // In the toolbar the neighbours carry their own generous padding, so the
    // wide cell margin would read as a gap rather than as grouping.
    margin: toolbar ? "0 4px" : "0 10px",
    alignSelf: toolbar ? "center" : "auto",
    // Sit above HA's icon/name, whose padded hit areas otherwise overlap and
    // "steal" clicks meant for this button.
    position: "relative",
    zIndex: "20",
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    verticalAlign: "middle",
    overflow: "hidden",
  } as CSSStyleDeclaration);
  btn.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    openModal(scope, key).catch((err) => {
      log("modal open failed", err);
      tellOperator(t("inject.openFailed"));
    });
  });
  applyButtonState(btn, scope, key);
  return btn;
}

/** Show a message in Home Assistant's own toast: this page has no Phoenix surface to show it in. */
function tellOperator(message: string): void {
  document.querySelector("home-assistant")?.dispatchEvent(new CustomEvent("hass-notification", { detail: { message } }));
}

/** What to call this target in the button's tooltip.
 *
 *  A device id is an opaque 32-character registry value, so the raw key says
 *  nothing and the tooltip has to ask Home Assistant what the device is called,
 *  preferring the operator's own rename the way HA's own UI does. Every other
 *  scope's key is already the readable thing an admin recognises, and falling
 *  back to the key keeps the label useful when the lookup finds nothing.
 */
function displayKey(scope: Scope, key: string): string {
  if (scope !== "device") return key;
  try {
    const device = getHass()?.devices?.[key];
    return device?.name_by_user || device?.name || key;
  } catch {
    return key;
  }
}

/** Set the +/MESA appearance and label for the target's current profiled state. */
function applyButtonState(btn: HTMLButtonElement, scope: Scope, key: string): void {
  const has = profiled[scope].has(key);
  const shown = displayKey(scope, key);
  const label = has
    ? t("inject.profileSet", { key: shown })
    : t("inject.profileCreate", { key: shown });
  const before = btn.dataset.phxState;
  if (applyProfileButton(btn, has, label)) {
    dbg("glyph flip", key, `${before ?? "(new)"} -> ${has ? "has" : "new"}`, "has=", has);
  }
}

function decorateRow(row: HTMLElement): void {
  const entityId = extractEntityId(row);
  // Virtualized tables can reuse a row for another entity. Its click closure
  // must be replaced along with the visible profile state.
  for (const button of row.querySelectorAll<HTMLButtonElement>(`.${BTN_CLASS}`)) {
    if (button.dataset.phxKey !== entityId) button.remove();
  }
  if (!entityId) return;
  const buttons = row.querySelectorAll<HTMLButtonElement>(`.${BTN_CLASS}`);
  if (buttons.length) {
    if (buttons.length > 1) dbg("DUPLICATE buttons", entityId, "count=", buttons.length);
    applyButtonState(buttons[0], "entity", entityId);
    return;
  }
  const point = nameInsertionPoint(row);
  if (!point) return; // icon not rendered yet; a later scan will retry
  dbg("insert button", entityId, "has=", profiled.entity.has(entityId));
  // Mark this cell so only decorated (entity) cells get the wider column, never
  // the full-width group-header rows.
  point.parent.setAttribute("data-phx-widen", "1");
  point.parent.insertBefore(buildButton("entity", entityId), point.before);
}

/** Widen the first (icon) column of a data table so the button has room and does
 *  not collide with the name. Injected once per table shadow root. Targets both
 *  the header and body first cells so the columns stay aligned. This is the one
 *  deliberately invasive bit (it overrides HA's column width), so it is kept
 *  narrowly scoped and easy to remove if HA changes the table. */
function ensureColumnWidth(sr: ShadowRoot): void {
  if (sr.querySelector(`#${WIDEN_STYLE_ID}`)) return;
  const style = document.createElement("style");
  style.id = WIDEN_STYLE_ID;
  // Body: only decorated cells (marked with data-phx-widen), so the full-width
  // group-header rows (e.g. "Ungrouped") are left alone. Header: the first
  // column header, to keep the columns aligned.
  style.textContent =
    "[data-phx-widen],.mdc-data-table__header-cell:first-child{" +
    "width:96px !important;min-width:96px !important;max-width:96px !important;flex:0 0 96px !important;}";
  sr.appendChild(style);
}

// The subpage scopes, each resolving its key from the URL. Explicit rather than
// an else-branch, so a new surface can never silently claim the wrong scope by
// falling through to another scope's scanner.
function scan(): void {
  releaseDetachedRoots();
  // Each scope's list is read once, by the first page that can show its buttons: most pages cannot.
  // Nothing paints until it arrives, so a profiled target does not start with the Create glyph.
  const scope = pageScope();
  if (!scope) return;
  if (scopeReads.get(scope) !== "done") {
    if (!scopeReads.has(scope)) {
      scopeReads.set(scope, "reading");
      readScope(scope);
    }
    return;
  }
  if (onEntityPage()) {
    scanDataTables();
    if (disposed) return;
    if (/^\/config\/person(?:\/|$)/.test(window.location.pathname)) scanPeople();
    return;
  }
  for (const { scope, keyFromPath } of SUBPAGE_SURFACES) {
    const key = keyFromPath();
    if (key) {
      scanSubpage(scope, key);
      return;
    }
  }
}

/** Undo only the list-item slot switch this injector enabled. */
function restorePeopleMeta(row: Element): void {
  if (!row.hasAttribute("data-phx-meta")) return;
  row.removeAttribute("hasmeta");
  row.removeAttribute("data-phx-meta");
}

/**
 * HA's People page renders list items rather than entity data-table rows: MWC
 * `ha-list-item` rows, or `ha-list-item-button` (storage people) and
 * `ha-list-item-base` (YAML people) rows on frontends after its list migration.
 * The newer rows always render their `end` slot.
 */
function scanPeople(): void {
  for (const page of deepQueryAll("ha-config-person", pageRoot())) {
    const sr = page.shadowRoot;
    if (!sr) continue;
    observeRoot(sr);
    for (const row of sr.querySelectorAll<HTMLElement>("ha-list-item-button, ha-list-item-base, ha-list-item")) {
      const mwcRow = row.localName === "ha-list-item";
      const entityId = personEntityId(row, getHass()?.states ?? {});
      const existing = row.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`);
      if (existing && existing.dataset.phxKey !== entityId) existing.remove();
      if (!entityId) {
        restorePeopleMeta(row);
        continue;
      }
      // MWC list items omit the meta slot entirely unless hasMeta is enabled.
      // Track only the injector's own change so disposal preserves HA's setting.
      if (mwcRow && !(row as HTMLElement & { hasMeta?: boolean }).hasMeta && !row.hasAttribute("hasmeta")) {
        row.setAttribute("data-phx-meta", "");
        row.setAttribute("hasmeta", "");
      }
      if (existing?.isConnected) {
        applyButtonState(existing, "entity", entityId);
        continue;
      }
      const button = buildButton("entity", entityId);
      button.slot = mwcRow ? "meta" : "end";
      row.appendChild(button);
    }
  }
}

function scanDataTables(): void {
  for (const table of deepQueryAll("ha-data-table", pageRoot())) {
    const sr = (table as HTMLElement).shadowRoot;
    if (!sr) continue;
    observeRoot(sr);
    ensureColumnWidth(sr);
    const rows = sr.querySelectorAll<HTMLElement>('[role="row"]');
    for (const row of Array.from(rows)) {
      if (row.classList.contains("mdc-data-table__header-row")) continue;
      try {
        decorateRow(row);
      } catch (e) {
        log("row decorate failed", e);
        disableForSession();
        return;
      }
    }
  }
}

/** A detail page: put the control in the header's ACTION row, beside the page's
 *  own edit and overflow buttons. The key comes from the URL, so there is no
 *  DOM id to extract.
 *
 *  Those actions are LIGHT-DOM children of hass-subpage carrying
 *  slot="toolbar-icon", which the component projects to the right of the
 *  toolbar; adding one more is the same mechanism Home Assistant's own pages
 *  use. The title is the FALLBACK, for a subpage with no actions of its own.
 *
 *  The stale-button check is load-bearing: navigating between two pages of the
 *  same kind reuses the DOM, so a button left from the previously viewed target
 *  would keep its old key and edit the wrong profile. It looks in BOTH
 *  placements, so a page that gains or loses its action row between scans
 *  cannot strand a copy in the other one. */
function scanSubpage(scope: Exclude<Scope, "entity">, key: string): void {
  for (const sp of deepQueryAll("hass-subpage", pageRoot())) {
    const host = sp as HTMLElement;
    const sr = host.shadowRoot;
    if (!sr) continue;
    const title = sr.querySelector<HTMLElement>(".main-title");
    // BOTH spellings, because the slot name is Home Assistant's: "toolbar-icon"
    // (singular) in the HA version this targets, but matching the plural too
    // means a rename in one direction degrades to the title fallback rather than
    // to a missing control. querySelector returns the first in DOCUMENT order, so
    // a page mixing them still yields its leading action.
    // Phoenix's own button shares the slot and sits first, so it is left out: removing
    // a stale one below would otherwise leave nothing to insert the new one before.
    const firstAction = host.querySelector<HTMLElement>(
      `:scope > [slot="toolbar-icon"]:not(.${BTN_CLASS}), :scope > [slot="toolbar-icons"]:not(.${BTN_CLASS})`,
    );
    if (!title && !firstAction) continue;
    // Direct children only on the host: a data-table subpage has injected row
    // buttons deeper inside, and a loose descendant search would adopt one.
    const existing =
      host.querySelector<HTMLButtonElement>(`:scope > .${BTN_CLASS}`) ??
      title?.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`) ??
      null;
    // Home Assistant renders the header's action buttons asynchronously, the same
    // way it renders row icons (see nameInsertionPoint), so an early scan can find
    // no action row and legitimately fall back to the title. A key-only
    // comparison would make that fallback permanent, so placement is part of "is
    // this button still right".
    // "cell" is what the title fallback builds (it wants the compact styling),
    // so the names must agree here or every scan would rebuild the button.
    const preferred: Placement = firstAction ? "toolbar" : "cell";
    if (existing && existing.dataset.phxKey === key && existing.dataset.phxPlace === preferred) {
      applyButtonState(existing, scope, key);
      return;
    }
    if (existing) existing.remove();
    observeRoot(sr);
    if (firstAction) {
      const btn = buildButton(scope, key, "toolbar");
      // Whatever the page's own actions use, so this lands in the same slot
      // rather than in a name only one HA version answers to.
      btn.slot = firstAction.getAttribute("slot") || "toolbar-icon";
      // Before the page's own actions: the overflow menu is conventionally
      // last, so appending would put this after it.
      host.insertBefore(btn, firstAction);
    } else if (title) {
      title.appendChild(buildButton(scope, key));
    }
    return; // only the active subpage
  }
}

const _scanReasons = new Set<string>();
let _scanCount = 0;
let _scanWindow = 0;
function debouncedScan(reason = "?"): void {
  if (disposed) return;
  _scanReasons.add(reason);
  if (debounceTimer !== undefined) {
    window.clearTimeout(debounceTimer);
    timeouts.delete(debounceTimer);
  }
  debounceTimer = trackedTimeout(() => {
    debounceTimer = undefined;
    if (DEBUG) {
      const now = Date.now();
      _scanCount++;
      if (now - _scanWindow >= 1000) {
        dbg("scans last ~1s:", _scanCount, "triggers:", [..._scanReasons]);
        _scanCount = 0;
        _scanWindow = now;
        _scanReasons.clear();
      }
    }
    safe(scan);
  }, DEBOUNCE_MS);
}

/** Observe a table's shadow root so virtualized row changes repaint promptly. */
function observeRoot(sr: ShadowRoot): void {
  if (observedRoots.has(sr)) return;
  try {
    const observer = new MutationObserver((records) => {
      // Ignore the injector's own button/style writes so applyButtonState's
      // glyph swap cannot ping-pong with HA's row re-render into an endless
      // loop after a profile is added or deleted.
      if (!isSelfMutation(records)) debouncedScan("table-observer");
    });
    observer.observe(sr, {
      childList: true,
      subtree: true,
    });
    observedRoots.set(sr, observer);
  } catch (e) {
    log("observe failed", e);
  }
}

/** Stop watching tables Home Assistant has taken out of the page; one put back is observed again. */
function releaseDetachedRoots(): void {
  for (const [sr, observer] of observedRoots) {
    if (sr.host.isConnected) continue;
    observer.disconnect();
    observedRoots.delete(sr);
  }
}

/** Resolves false when the list could not be read. */
async function refreshProfiled(): Promise<boolean> {
  const generation = identityGeneration;
  try {
    const response = await api.listMesaProfiles({ all: true });
    const set = new Set(response.profiles.map((profile) => profile.entity_id));
    if (disposed || generation !== identityGeneration) return true;
    replaceProfiled("entity", set);
    dbg("refreshProfiled done, entities=", set.size, [...set].slice(0, 12));
    return true;
  } catch (e) {
    log("profile list refresh failed", e);
    return false;
  }
}

/** Swap a scope's key set in place: the Record is const so its entries are the
 *  stable identity every button reads through. */
function replaceProfiled(scope: Scope, keys: Iterable<string>): void {
  const set = profiled[scope];
  set.clear();
  for (const key of keys) set.add(key);
}

/** The scoped levels each fetch one unpaginated list, unlike entity profiles.
 *  A failure leaves the previous set alone rather than emptying it, so a
 *  transient error does not blank every button on the page. */
const SCOPED_REFRESH: Record<Exclude<Scope, "entity">, () => Promise<string[]>> = {
  device: async () => (await api.listMesaDevices()).devices.map((d) => d.device_id),
  area: async () => (await api.listMesaAreas()).areas.map((a) => a.area_id),
  integration: async () => (await api.listMesaIntegrations()).integrations.map((i) => i.integration),
};

async function refreshScoped(scope: Exclude<Scope, "entity">): Promise<boolean> {
  const generation = identityGeneration;
  try {
    const keys = await SCOPED_REFRESH[scope]();
    if (disposed || generation !== identityGeneration) return true;
    replaceProfiled(scope, keys);
    return true;
  } catch (e) {
    log(`${scope} profile list refresh failed`, e);
    return false;
  }
}

/** The scope this page's buttons belong to, if it can show any. */
function pageScope(): Scope | null {
  if (onEntityPage()) return "entity";
  return SUBPAGE_SURFACES.find(({ keyFromPath }) => keyFromPath())?.scope ?? null;
}

/** Read one scope's profiled keys again. */
function refreshScope(scope: Scope): Promise<boolean> {
  return scope === "entity" ? refreshProfiled() : refreshScoped(scope);
}

/** A scope's first read, then paint. A failed one paints what is known and is tried again later,
 *  so a profiled target does not keep the Create glyph until the page is reloaded. */
function readScope(scope: Scope): void {
  const generation = identityGeneration;
  void refreshScope(scope).then((read) => {
    if (generation !== identityGeneration) return;
    scopeReads.set(scope, "done");
    if (!read) trackedTimeout(() => readScope(scope), SCOPE_RETRY_MS);
    safe(scan);
  });
}

async function openModal(scope: Scope, key: string): Promise<void> {
  // The first click on a slow link waits for the editor's chunk; a second click must not stack another editor.
  if (disposed || opening) return;
  opening = true;
  try {
    await openEditor(scope, key);
  } finally {
    opening = false;
  }
}

async function openEditor(scope: Scope, key: string): Promise<void> {
  const generation = identityGeneration;
  // The sets are read once per page load, so a profile made since then in the
  // panel or another tab would open here in create mode, and its Save would
  // fail because the profile exists. Read the scope again before choosing the
  // mode; a failed read keeps the previous set, as it does everywhere else.
  const [{ QUICK_ADD_TAG }] = await Promise.all([import("./QuickAdd"), refreshScope(scope)]);
  if (disposed || generation !== identityGeneration || !getHass()?.user?.is_admin) return;
  // The button that was clicked, and any other on the page, shows the fresh state.
  debouncedScan("opened");
  const el = document.createElement(QUICK_ADD_TAG);
  el.setAttribute("data-phx-mesa-modal", "");
  el.setAttribute("scope", scope);
  el.setAttribute("key", key);
  // The editor renders the locked target and its own title from this, because
  // it has no picker source here to look a name up in. Without it a device
  // profile opened from an HA page is titled with a 32-character hex id.
  el.setAttribute("label", displayKey(scope, key));
  if (profiled[scope].has(key)) el.setAttribute("has-profile", "1");
  el.addEventListener("phx-mesa-saved", () => {
    dbg("phx-mesa-saved", scope, key);
    refreshScope(scope).then(() => debouncedScan("saved"));
  });
  document.body.appendChild(el);
}

function disableForSession(): void {
  blockInjectSession(JS_BUILD);
  controller.dispose();
}

function safe(fn: () => void): void {
  if (disposed) return;
  try {
    fn();
  } catch (e) {
    log("error", e);
    disableForSession();
  }
}

function installListeners(): void {
  for (const ev of ["location-changed", "popstate", "hashchange"]) {
    const handler = () => debouncedScan(ev);
    window.addEventListener(ev, handler);
    listeners.push({ type: ev, handler });
  }
  // Coarse observer for navigation/panel swaps (shadow-internal changes are
  // covered by the per-table observers and the poll).
  try {
    const observer = new MutationObserver(() => debouncedScan("body-observer"));
    observer.observe(document.body, {
      childList: true,
      subtree: true,
    });
    observers.add(observer);
  } catch (e) {
    log("body observe failed", e);
  }
  trackedInterval(() => debouncedScan("poll"), POLL_MS);
}

let startAttempts = 0;
function start(): void {
  if (disposed) return;
  const hass = getHass();
  if (!hass || !hass.user) {
    // HA can publish hass before the authenticated identity becomes available.
    trackedTimeout(() => safe(start), startAttempts++ < 40 ? 250 : POLL_MS);
    return;
  }
  if (!hass.user.is_admin) {
    // What an admin's chat left in this browser is not for this user to read.
    purgeAgentCliStorage();
    // Identity may change in a live HA session; remain dormant until admin login.
    trackedTimeout(() => safe(start), POLL_MS);
    return;
  }
  setHass(hass);
  // Opportunistic card-catalog harvest, only on a dashboard page: there Home
  // Assistant has already imported the Lovelace resources, which keeps the
  // catalog fresher than the panel alone can without running a resource on a page
  // that would not load it. Rate-limited internally and fire-and-forget: it must
  // never delay or fail the profile injection.
  if (onDashboardPage(hass)) void syncCardCatalog();
  // The first scan waits for the strings, so it paints its buttons with labels rather than raw keys.
  const generation = identityGeneration;
  void loadTranslations(hass, resolveLanguage(hass)).then(() => { if (generation === identityGeneration) safe(scan); });
  // These buttons are painted once per scan, so without this their labels stay
  // in the old language until the next full page load.
  const languageHandler = () => {
    void loadTranslations(getHass(), resolveLanguage(getHass())).then((committed) => {
      if (committed) safe(scan);
    });
  };
  window.addEventListener("phx-language-changed", languageHandler);
  listeners.push({ type: "phx-language-changed", handler: languageHandler });
  // "auto" tracks the HA profile language, which changes without a page load.
  const ownerId = hass.user.id;
  trackedInterval(() => {
    const current = getHass();
    if (!current?.user?.is_admin || current.user.id !== ownerId) {
      controller.dispose();
      identityGeneration += 1;
      for (const entries of Object.values(profiled)) entries.clear();
      scopeReads.clear();
      disposed = false;
      startAttempts = 0;
      controllerHost[ACTIVE_FLAG] = controller;
      setHass(null);
      safe(start);
      return;
    }
    void syncTranslations(current).then((changed) => { if (changed) safe(scan); });
  }, 5000);
  installListeners();
  // The build rides along because a redeploy can leave more than one copy of
  // this module in a page (see the stand-down guard below), and without it the
  // log cannot say WHICH build won and is driving the buttons.
  log("active", "build", JS_BUILD);
}

// HA can load a cache-busted replacement without unloading the old module. The
// newest build takes ownership and explicitly tears down the old build's
// observers, timers, listeners and DOM, so a live deploy does not require a full
// browser reload and two profile snapshots cannot fight over the same button.
const ACTIVE_FLAG = "__phxMesaInjectActive";
const controllerHost = window as unknown as Record<string, unknown>;
let controller: InjectController;
controller = {
  build: JS_BUILD,
  dispose: () => {
    if (disposed) return;
    disposed = true;
    if (debounceTimer !== undefined) window.clearTimeout(debounceTimer);
    for (const id of timeouts) window.clearTimeout(id);
    for (const id of intervals) window.clearInterval(id);
    for (const observer of observers) observer.disconnect();
    for (const observer of observedRoots.values()) observer.disconnect();
    for (const { type, handler } of listeners) window.removeEventListener(type, handler);
    timeouts.clear();
    intervals.clear();
    observers.clear();
    listeners.length = 0;
    observedRoots.clear();
    for (const element of deepQueryAll(`.${BTN_CLASS},#${WIDEN_STYLE_ID},[data-phx-mesa-modal]`)) element.remove();
    for (const element of deepQueryAll("[data-phx-widen]")) {
      element.removeAttribute("data-phx-widen");
    }
    for (const element of deepQueryAll("[data-phx-meta]")) restorePeopleMeta(element);
    if (controllerHost[ACTIVE_FLAG] === controller) delete controllerHost[ACTIVE_FLAG];
  },
};

if (claimInjectController(controllerHost, ACTIVE_FLAG, controller)) {
  startInjectSession(JS_BUILD);
  if (injectSessionBlocked()) controller.dispose();
  else safe(start);
} else {
  disposed = true;
  log("an equal or newer injector build is already active; standing down");
}
