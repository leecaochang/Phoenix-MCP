/**
 * The in-context buttons read the guardrails once per page load, and again before
 * each window opens. A rule set since then (in the panel or another tab) must
 * show on the button once its window is opened, a rule removed since then must
 * leave it, and a rule saved in the window must repaint the button.
 */
import { afterEach, expect, it, vi } from "vitest";
import { BTN_CLASS } from "../inject/dom";
import type { RuleMode, RuleTable } from "../types";
import { announceRulesChanged } from "../utils/guardrails";

const stored = vi.hoisted(() => ({
  rules: { entities: {}, devices: {}, areas: {}, integrations: {}, domains: {} } as RuleTable,
  reads: 0,
  failures: 0,
}));

vi.mock("../api", () => ({
  setHass: vi.fn(),
  api: {
    getRules: async () => {
      stored.reads += 1;
      if (stored.failures > 0) { stored.failures -= 1; throw new Error("unavailable"); }
      return { rules: structuredClone(stored.rules), unreadable: null, integration_names: {} };
    },
  },
}));
vi.mock("../utils/card_harvest", () => ({ syncCardCatalog: vi.fn() }));
vi.mock("../i18n", () => ({
  loadTranslations: async () => true,
  syncTranslations: async () => false,
  resolveLanguage: () => "en",
  t: (key: string) => key,
}));
vi.mock("../inject/RulePopover", () => ({ RULE_POPOVER_TAG: "phx-rule-popover-test-build" }));

const EMPTY = (): RuleTable => ({ entities: {}, devices: {}, areas: {}, integrations: {}, domains: {} });
const setRule = (level: keyof RuleTable, key: string, mode: RuleMode | null) => {
  if (mode) stored.rules[level][key] = mode; else delete stored.rules[level][key];
};

afterEach(() => {
  const host = window as unknown as { __phxMesaInjectActive?: { dispose: () => void } };
  host.__phxMesaInjectActive?.dispose();
  delete (window as unknown as Record<string, unknown>).__phxMesaInjectCompatibility;
  document.body.innerHTML = "";
  stored.rules = EMPTY();
  stored.reads = 0;
  stored.failures = 0;
  vi.useRealTimers();
  vi.resetModules();
});

function start(path: string) {
  vi.useFakeTimers();
  window.history.replaceState({}, "", path);
  const ha = document.createElement("home-assistant");
  Object.assign(ha, { hass: { user: { id: "admin", is_admin: true }, states: {} } });
  document.body.appendChild(ha);
  return ha.attachShadow({ mode: "open" });
}

async function boot() {
  await import("../inject/index");
  await vi.advanceTimersByTimeAsync(200);
}

function entityRow(entityId: string) {
  const sr = start("/config/entities");
  const table = document.createElement("ha-data-table");
  sr.appendChild(table);
  const root = table.attachShadow({ mode: "open" });
  root.innerHTML = '<div role="row"><div role="cell"><ha-entity-id-icon></ha-entity-id-icon></div></div>';
  const row = root.querySelector<HTMLElement>('[role="row"]')!;
  Object.assign(row, { rowId: entityId });
  return row;
}

const modal = () => document.querySelector("phx-rule-popover-test-build");
const state = (row: ParentNode) => row.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`)!.dataset.phxState;

it("shows a rule set elsewhere once its window is opened", async () => {
  const row = entityRow("light.made_elsewhere");
  await boot();
  expect(state(row)).toBe("none");

  setRule("entities", "light.made_elsewhere", "confirm");
  row.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`)!.click();
  await vi.advanceTimersByTimeAsync(200);
  expect(modal()?.getAttribute("level")).toBe("entities");
  expect(modal()?.getAttribute("key")).toBe("light.made_elsewhere");
  expect(state(row)).toBe("confirm");
});

it("drops a rule removed elsewhere once its window is opened", async () => {
  setRule("entities", "light.removed_elsewhere", "hide");
  const row = entityRow("light.removed_elsewhere");
  await boot();
  expect(state(row)).toBe("hide");

  setRule("entities", "light.removed_elsewhere", null);
  row.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`)!.click();
  await vi.advanceTimersByTimeAsync(200);
  expect(modal()).not.toBeNull();
  expect(state(row)).toBe("none");
});

it("repaints the button when its window saves a rule", async () => {
  const row = entityRow("light.saved");
  await boot();
  row.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`)!.click();
  await vi.advanceTimersByTimeAsync(200);
  setRule("entities", "light.saved", "read_only");
  const before = stored.reads;
  announceRulesChanged("popover");
  await vi.advanceTimersByTimeAsync(200);
  expect(state(row)).toBe("read_only");
  // One change, one read.
  expect(stored.reads).toBe(before + 1);
});

it("gives a row back its full width when Home Assistant reuses it for something that is not an entity", async () => {
  const row = entityRow("light.a");
  await boot();
  const cell = row.querySelector('[role="cell"]')!;
  expect(cell.hasAttribute("data-phx-widen")).toBe(true);
  Object.assign(row, { rowId: "group header" });
  await vi.advanceTimersByTimeAsync(2500);
  expect(row.querySelector(`.${BTN_CLASS}`)).toBeNull();
  expect(cell.hasAttribute("data-phx-widen")).toBe(false);
});

it("opens a detail page's window on its own level and key, read again before opening", async () => {
  start("/config/integrations/integration/hue");
  const page = document.createElement("hass-subpage");
  document.body.appendChild(page);
  page.attachShadow({ mode: "open" }).innerHTML = '<div class="main-title"></div>';
  page.innerHTML = '<ha-icon-button slot="toolbar-icon"></ha-icon-button>';
  await boot();
  expect(state(page)).toBe("none");
  setRule("integrations", "hue", "confirm");
  page.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`)!.click();
  await vi.advanceTimersByTimeAsync(200);
  expect(modal()?.getAttribute("level")).toBe("integrations");
  expect(modal()?.getAttribute("key")).toBe("hue");
  expect(state(page)).toBe("confirm");
});

it("shows only the target's own rule, never one it inherits", async () => {
  setRule("domains", "light", "hide");
  setRule("integrations", "hue", "confirm");
  const row = entityRow("light.inherits");
  await boot();
  expect(state(row)).toBe("none");
});

it("reads no rules on a page that can show no button", async () => {
  start("/lovelace/0");
  await boot();
  await vi.advanceTimersByTimeAsync(5000);
  expect(stored.reads).toBe(0);
});

it("reads the rules once, on the first page that can show its buttons", async () => {
  start("/lovelace/0");
  await boot();
  window.history.replaceState({}, "", "/config/integrations/integration/hue");
  window.dispatchEvent(new Event("location-changed"));
  await vi.advanceTimersByTimeAsync(5000);
  expect(stored.reads).toBe(1);
});

it("opens one window for two quick clicks, and a failed open tells the operator", async () => {
  const row = entityRow("light.made_elsewhere");
  await boot();
  const button = row.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`)!;
  button.click();
  button.click();
  await vi.advanceTimersByTimeAsync(200);
  await vi.dynamicImportSettled();
  await vi.advanceTimersByTimeAsync(200);
  expect(document.querySelectorAll("phx-rule-popover-test-build")).toHaveLength(1);

  modal()!.remove();
  const toasts: string[] = [];
  document.querySelector("home-assistant")!.addEventListener("hass-notification", (e) => toasts.push((e as CustomEvent).detail.message));
  vi.spyOn(document.body, "appendChild").mockImplementationOnce(() => { throw new Error("fixture"); });
  button.click();
  await vi.advanceTimersByTimeAsync(200);
  await vi.dynamicImportSettled();
  expect(toasts).toEqual(["inject.openFailed"]);

  // The failure leaves the button working.
  button.click();
  await vi.advanceTimersByTimeAsync(200);
  await vi.dynamicImportSettled();
  expect(modal()).not.toBeNull();
});

it("replaces the button when Home Assistant reuses a detail page for another target", async () => {
  start("/config/integrations/integration/hue");
  const page = document.createElement("hass-subpage");
  document.body.appendChild(page);
  page.attachShadow({ mode: "open" }).innerHTML = '<div class="main-title"></div>';
  page.innerHTML = '<ha-icon-button slot="toolbar-icon"></ha-icon-button>';
  await boot();
  expect(page.querySelector<HTMLButtonElement>(`.${BTN_CLASS}`)!.dataset.phxKey).toBe("hue");

  // The page stays in the DOM with Phoenix's button first in the slot; only the URL moves.
  window.history.pushState({}, "", "/config/integrations/integration/mqtt");
  window.dispatchEvent(new Event("location-changed"));
  await vi.advanceTimersByTimeAsync(200);

  const buttons = page.querySelectorAll<HTMLButtonElement>(`.${BTN_CLASS}`);
  expect([...buttons].map((button) => button.dataset.phxKey)).toEqual(["mqtt"]);
  expect((window as unknown as { __phxMesaInjectCompatibility?: { blocked: boolean } }).__phxMesaInjectCompatibility?.blocked).toBe(false);
});

it("reads the rules again after a failed first read, so a target with a rule does not keep the empty look", async () => {
  const row = entityRow("light.held");
  setRule("entities", "light.held", "confirm");
  stored.failures = 1;
  await boot();
  expect(state(row)).toBe("none");
  await vi.advanceTimersByTimeAsync(10_000);
  expect(stored.reads).toBe(1);
  await vi.advanceTimersByTimeAsync(25_000);
  expect(stored.reads).toBe(2);
  expect(state(row)).toBe("confirm");
});

it("stops watching a table Home Assistant removed, and watches it again when it returns", async () => {
  const disconnect = vi.spyOn(MutationObserver.prototype, "disconnect");
  const row = entityRow("light.a");
  await boot();
  const table = (row.getRootNode() as ShadowRoot).host;
  const parent = table.parentNode!;
  disconnect.mockClear();
  table.remove();
  await vi.advanceTimersByTimeAsync(2500);
  expect(disconnect).toHaveBeenCalledOnce();
  const observe = vi.spyOn(MutationObserver.prototype, "observe");
  parent.appendChild(table);
  await vi.advanceTimersByTimeAsync(2500);
  expect(observe).toHaveBeenCalledWith(table.shadowRoot, expect.anything());
});
