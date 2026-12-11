/**
 * The guardrail window the in-context buttons open on Home Assistant's own pages.
 * It shows the target's own rule, and for an entity or a device what Inherit gives
 * it, naming devices and areas as Home Assistant names them. A change saves at once
 * and is announced to the injector; a failed save puts the control back. The window
 * loads its own strings when its copy of the catalog is empty, and its custom
 * element closes itself when it names no target.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

// The window mounts the panel's CSS as inline strings; stub them so the test does
// not depend on Vite's ?inline CSS handling.
vi.mock("../phoenix-mcp-panel.css?inline", () => ({ default: "" }));
vi.mock("../themes.css?inline", () => ({ default: "" }));

// Real t(), but whether the catalog is loaded and the loading itself are steerable,
// so both halves of the window's own string loading can be tested.
vi.mock("../i18n", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../i18n")>();
  return { ...actual, hasMessage: vi.fn(() => true), loadTranslations: vi.fn(async () => true) };
});

const mocks = vi.hoisted(() => ({
  getRules: vi.fn(),
  getEntityRule: vi.fn(),
  getDeviceRule: vi.fn(),
  setRule: vi.fn(),
  removeRule: vi.fn(),
}));

vi.mock("../api", () => ({ api: mocks, setHass: vi.fn() }));

import { BUTTON_LEVELS, parseButtonLevel, RULE_POPOVER_TAG, RulePopoverApp } from "../inject/RulePopover";
import { hasMessage, loadTranslations } from "../i18n";
import type { EffectiveRule, RuleLevel, RuleTable } from "../types";
import { EMPTY_RULES } from "../utils/guardrails";

const DEVICE_ID = "0a79f96eaa7cb72d762280a0bafbfaed";
const PARENT_ID = "5f1e0c9d8b7a6f5e4d3c2b1a09f8e7d6";

function rules(partial: Partial<RuleTable> = {}) {
  return { rules: { ...EMPTY_RULES, ...partial }, unreadable: null, integration_names: {} };
}

function effective(inherited: EffectiveRule) {
  return { mode: inherited.mode, level: inherited.level, key: inherited.key, inherited };
}

/** Home Assistant's page, with the registries the window names things from. */
function homeAssistant() {
  document.body.innerHTML = "<home-assistant></home-assistant>";
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (document.querySelector("home-assistant") as any).hass = {
    language: "en",
    devices: { [PARENT_ID]: { name: "Zigbee bridge", name_by_user: "Hall hub" } },
    areas: { hall: { name: "Hallway" } },
  };
}

function popover(level: RuleLevel, ruleKey: string, label = ruleKey) {
  const onClose = vi.fn();
  render(<RulePopoverApp level={level} ruleKey={ruleKey} label={label} onClose={onClose} />);
  return { onClose };
}

/** Every guardrail change the window announces, which is how the buttons and the panel hear of it. */
const announced = vi.fn();
window.addEventListener("phx-rules-changed", announced);

const control = (label: string, mode: string) => screen.getByRole("button", { name: `Guardrail for ${label}: ${mode}` });

describe("RulePopoverApp", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(hasMessage).mockReturnValue(true);
    homeAssistant();
    mocks.getRules.mockResolvedValue(rules());
    mocks.getEntityRule.mockResolvedValue(effective({ mode: "allow", level: null, key: null }));
    mocks.getDeviceRule.mockResolvedValue(effective({ mode: "allow", level: null, key: null }));
    mocks.setRule.mockImplementation(async (level, key, mode) => ({ level, key, mode }));
    mocks.removeRule.mockImplementation(async (level, key) => ({ level, key, mode: null }));
  });

  it("shows an entity's own rule and what it inherits, naming the area as Home Assistant does", async () => {
    mocks.getRules.mockResolvedValue(rules({ entities: { "light.desk": "confirm" } }));
    mocks.getEntityRule.mockResolvedValue(effective({ mode: "hide", level: "areas", key: "hall" }));
    popover("entities", "light.desk", "Desk lamp");
    expect(await screen.findByRole("dialog")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Guardrail for Desk lamp" })).toBeTruthy();
    await waitFor(() => expect(control("Desk lamp", "Confirm").getAttribute("aria-pressed")).toBe("true"));
    expect(screen.getByText("Inherits Hide from the Hallway area")).toBeTruthy();
    expect(screen.getByText("Guardrails apply to every access key and every agent.")).toBeTruthy();
    expect(mocks.getEntityRule).toHaveBeenCalledWith("light.desk");
    expect(mocks.getDeviceRule).not.toHaveBeenCalled();
  });

  it("shows Inherit pressed and Allow by default for an entity with no rule anywhere", async () => {
    popover("entities", "light.desk", "Desk lamp");
    await waitFor(() => expect(control("Desk lamp", "Inherit").getAttribute("aria-pressed")).toBe("true"));
    expect(screen.getByText("Allow by default")).toBeTruthy();
  });

  it("names a device by its name, never its opaque ID, and names the main parent it inherits from", async () => {
    mocks.getDeviceRule.mockResolvedValue(effective({ mode: "read_only", level: "devices", key: PARENT_ID }));
    popover("devices", DEVICE_ID, "Pantry Light ZB");
    expect(await screen.findByRole("heading", { name: "Guardrail for Pantry Light ZB" })).toBeTruthy();
    expect(await screen.findByText("Inherits Read-Only from the device Hall hub")).toBeTruthy();
    expect(mocks.getDeviceRule).toHaveBeenCalledWith(DEVICE_ID);
    expect(document.body.textContent).not.toContain(DEVICE_ID);
    expect(document.body.textContent).not.toContain(PARENT_ID);
  });

  it("falls back to a key Home Assistant cannot name", async () => {
    mocks.getEntityRule.mockResolvedValue(effective({ mode: "confirm", level: "areas", key: "attic" }));
    popover("entities", "light.attic");
    expect(await screen.findByText("Inherits Confirm from the attic area")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Guardrail for light.attic" })).toBeTruthy();
  });

  it("shows only the own rule for an area or an integration, with no inherited line", async () => {
    mocks.getRules.mockResolvedValue(rules({ areas: { hall: "hide" }, integrations: { hue: "confirm" } }));
    popover("areas", "hall", "Hallway");
    await waitFor(() => expect(control("Hallway", "Hide").getAttribute("aria-pressed")).toBe("true"));
    expect(document.querySelector(".rule-popover-inherit")).toBeNull();
    expect(mocks.getEntityRule).not.toHaveBeenCalled();
    expect(mocks.getDeviceRule).not.toHaveBeenCalled();
  });

  it("saves the mode chosen at the target's level and key, then announces it", async () => {
    popover("integrations", "hue", "hue");
    await waitFor(() => expect(control("hue", "Inherit").getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(control("hue", "Read-Only"));
    await waitFor(() => expect(announced).toHaveBeenCalledTimes(1));
    expect(mocks.setRule).toHaveBeenCalledWith("integrations", "hue", "read_only");
    expect(control("hue", "Read-Only").getAttribute("aria-pressed")).toBe("true");
  });

  it("removes the rule when its active mode is chosen again", async () => {
    mocks.getRules.mockResolvedValue(rules({ devices: { [DEVICE_ID]: "hide" } }));
    popover("devices", DEVICE_ID, "Pantry Light ZB");
    await waitFor(() => expect(control("Pantry Light ZB", "Hide").getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(control("Pantry Light ZB", "Hide"));
    await waitFor(() => expect(announced).toHaveBeenCalledTimes(1));
    expect(mocks.removeRule).toHaveBeenCalledWith("devices", DEVICE_ID);
    expect(mocks.setRule).not.toHaveBeenCalled();
    expect(control("Pantry Light ZB", "Inherit").getAttribute("aria-pressed")).toBe("true");
  });

  it("puts the control back and says why when a save fails, and announces nothing", async () => {
    mocks.getRules.mockResolvedValue(rules({ entities: { "light.desk": "allow" } }));
    mocks.setRule.mockRejectedValueOnce(new Error("The rule could not be saved, so the previous rules still apply."));
    popover("entities", "light.desk", "Desk lamp");
    await waitFor(() => expect(control("Desk lamp", "Allow").getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(control("Desk lamp", "Hide"));
    expect(await screen.findByRole("alert")).toHaveTextContent("The rule could not be saved, so the previous rules still apply.");
    expect(control("Desk lamp", "Allow").getAttribute("aria-pressed")).toBe("true");
    expect(announced).not.toHaveBeenCalled();
  });

  it("says why when the rules cannot be read, with Close still offered", async () => {
    mocks.getRules.mockRejectedValueOnce(new Error("Phoenix MCP is not answering."));
    const { onClose } = popover("entities", "light.desk", "Desk lamp");
    expect(await screen.findByRole("alert")).toHaveTextContent("Phoenix MCP is not answering.");
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("offers no control while the target's own rule is unknown, so Inherit cannot remove a rule unseen", async () => {
    mocks.getRules.mockRejectedValueOnce(new Error("Phoenix MCP is not answering."));
    popover("entities", "light.desk", "Desk lamp");
    await screen.findByRole("alert");
    expect(screen.queryByRole("group", { name: "Guardrail for Desk lamp" })).toBeNull();
  });

  it("closes from its Close button and from Escape", async () => {
    const { onClose } = popover("entities", "light.desk", "Desk lamp");
    await waitFor(() => expect(control("Desk lamp", "Inherit")).toBeTruthy());
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("loads its own strings when this module's copy of the catalog is empty", async () => {
    // The lazy chunk can load as a second copy of the injector modules, which stands
    // down and never loads translations: the window owns its strings.
    vi.mocked(hasMessage).mockReturnValue(false);
    popover("entities", "light.desk", "Desk lamp");
    await screen.findByRole("dialog");
    expect(loadTranslations).toHaveBeenCalledTimes(1);
    expect(vi.mocked(loadTranslations).mock.calls[0][0]).toMatchObject({ language: "en" });
  });

  it("can be closed while its strings are still loading, so it never blocks the page", async () => {
    vi.mocked(hasMessage).mockReturnValue(false);
    let loaded!: (value: boolean) => void;
    vi.mocked(loadTranslations).mockReturnValueOnce(new Promise((resolve) => { loaded = resolve; }));
    const { onClose } = popover("entities", "light.desk", "Desk lamp");
    expect(screen.getByRole("dialog", { name: "Desk lamp" })).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    await act(async () => loaded(true));
    expect(screen.getByRole("heading", { name: "Guardrail for Desk lamp" })).toBeTruthy();
  });

  it("goes back to the rule the server holds when two saves in a row fail", async () => {
    const fail: ((e: Error) => void)[] = [];
    mocks.setRule.mockImplementation(() => new Promise((_, reject) => { fail.push(reject); }));
    popover("entities", "light.desk", "Desk lamp");
    await waitFor(() => expect(control("Desk lamp", "Inherit").getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(control("Desk lamp", "Allow"));
    fireEvent.click(control("Desk lamp", "Hide"));
    await act(async () => fail[0](new Error("first")));
    // The newer save is still on its way, so nothing is put back or reported yet.
    expect(control("Desk lamp", "Hide").getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByRole("alert")).toBeNull();
    await act(async () => fail[1](new Error("second")));
    expect(screen.getByRole("alert")).toHaveTextContent("second");
    expect(control("Desk lamp", "Inherit").getAttribute("aria-pressed")).toBe("true");
  });

  it("shows what the server holds after a save whose answer was lost", async () => {
    popover("entities", "light.desk", "Desk lamp");
    await waitFor(() => expect(control("Desk lamp", "Inherit").getAttribute("aria-pressed")).toBe("true"));
    mocks.setRule.mockRejectedValueOnce(new Error("Home Assistant is not answering."));
    mocks.getRules.mockResolvedValue(rules({ entities: { "light.desk": "hide" } }));
    fireEvent.click(control("Desk lamp", "Hide"));
    await screen.findByRole("alert");
    await waitFor(() => expect(control("Desk lamp", "Hide").getAttribute("aria-pressed")).toBe("true"));
  });

  it("does not load strings again when the catalog is already loaded", async () => {
    popover("entities", "light.desk", "Desk lamp");
    await screen.findByRole("dialog");
    await waitFor(() => expect(control("Desk lamp", "Inherit")).toBeTruthy());
    expect(loadTranslations).not.toHaveBeenCalled();
  });
});

describe("parseButtonLevel", () => {
  it("accepts the levels a button stands on and reads anything else as an entity", () => {
    expect(BUTTON_LEVELS).toEqual(["entities", "devices", "areas", "integrations"]);
    for (const level of BUTTON_LEVELS) expect(parseButtonLevel(level)).toBe(level);
    // Home Assistant has no page for a domain.
    expect(parseButtonLevel("domains")).toBe("entities");
    expect(parseButtonLevel("Devices")).toBe("entities");
    expect(parseButtonLevel(null)).toBe("entities");
  });
});

describe("guardrail window element", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(hasMessage).mockReturnValue(true);
    homeAssistant();
    mocks.getRules.mockResolvedValue(rules());
    mocks.getEntityRule.mockResolvedValue(effective({ mode: "allow", level: null, key: null }));
    mocks.getDeviceRule.mockResolvedValue(effective({ mode: "allow", level: null, key: null }));
    mocks.setRule.mockImplementation(async (level, key, mode) => ({ level, key, mode }));
  });

  afterEach(() => {
    for (const el of document.querySelectorAll(RULE_POPOVER_TAG)) el.remove();
  });

  async function mount(attributes: Record<string, string>): Promise<HTMLElement> {
    const el = document.createElement(RULE_POPOVER_TAG);
    for (const [name, value] of Object.entries(attributes)) el.setAttribute(name, value);
    await act(async () => { document.body.appendChild(el); });
    return el;
  }

  const inShadow = (el: HTMLElement) => within(el.shadowRoot as unknown as HTMLElement);

  it("is defined once under its build-suffixed tag", () => {
    expect(RULE_POPOVER_TAG).toMatch(/^phx-rule-popover-[a-z0-9-]+$/);
    expect(customElements.get(RULE_POPOVER_TAG)).toBeTruthy();
  });

  it("removes itself when it names no target", async () => {
    const el = await mount({ level: "entities", label: "Nothing" });
    expect(el.isConnected).toBe(false);
    expect(mocks.getRules).not.toHaveBeenCalled();
  });

  it("covers the page in its own shadow root and opens the target named by its attributes", async () => {
    const el = await mount({ level: "devices", key: DEVICE_ID, label: "Pantry Light ZB" });
    expect(el.style.position).toBe("fixed");
    expect(el.shadowRoot).toBeTruthy();
    await waitFor(() => expect(inShadow(el).getByRole("heading", { name: "Guardrail for Pantry Light ZB" })).toBeTruthy());
    expect(mocks.getDeviceRule).toHaveBeenCalledWith(DEVICE_ID);
  });

  it("reads an unknown level as an entity and a missing label as the key", async () => {
    const el = await mount({ level: "domains", key: "light.desk" });
    await waitFor(() => expect(inShadow(el).getByRole("heading", { name: "Guardrail for light.desk" })).toBeTruthy());
    expect(mocks.getEntityRule).toHaveBeenCalledWith("light.desk");
  });

  it("takes itself out of the page when closed", async () => {
    const el = await mount({ level: "entities", key: "light.desk", label: "Desk lamp" });
    const close = await waitFor(() => inShadow(el).getByRole("button", { name: "Close" }));
    await act(async () => { fireEvent.click(close); });
    expect(el.isConnected).toBe(false);
    expect(document.querySelector(RULE_POPOVER_TAG)).toBeNull();
  });

  it("says the rules file cannot be read and offers no change while it cannot", async () => {
    mocks.getRules.mockResolvedValue({ ...rules(), unreadable: "the file is corrupt" });
    popover("entities", "light.desk", "Desk lamp");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(control("Desk lamp", "Hide")).toBeDisabled();
    fireEvent.click(control("Desk lamp", "Hide"));
    expect(mocks.setRule).not.toHaveBeenCalled();
  });
});
