/**
 * The Guardrails window groups every device and entity by domain, area or
 * integration, narrows them with Filter, and saves a rule the moment a mode is
 * chosen: each row sets its own level and key, choosing the active mode again
 * removes the rule, and a failed save puts the row back and says why. A row
 * without its own rule says what it inherits and from where, and an unreadable
 * rules file is reported above the tree.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import type { EntityTree, RuleTable, RulesResponse } from "../types";

const mocks = vi.hoisted(() => ({
  getEntityTree: vi.fn(),
  getRules: vi.fn(),
  setRule: vi.fn(),
  removeRule: vi.fn(),
}));

vi.mock("../api", () => ({
  currentHass: () => null,
  api: {
    getEntityTree: mocks.getEntityTree,
    getRules: mocks.getRules,
    setRule: mocks.setRule,
    removeRule: mocks.removeRule,
  },
}));

import { GuardrailsWindow } from "../views/GuardrailsView";
import { EMPTY_RULES } from "../utils/guardrails";
import { t } from "../i18n";

const detail = (entity_id: string, friendly_name: string, device_id: string | null, area_id: string | null,
  area_name: string | null, platform: string | null) => ({
  entity_id, friendly_name, device_id, area_id, area_name, labels: [], platform,
});

// The lamp has entities in two domains; the desk lamp has no device and no area.
const TREE: EntityTree = {
  light: {
    devices: {
      dev_lamp: { device_id: "dev_lamp", parent_device_id: "dev_hub", name: "Lamp", area_id: "hall", area_name: "Hall", entities: ["light.lamp"] },
    },
    deviceless_entities: ["light.desk"],
    entity_details: {
      "light.lamp": detail("light.lamp", "Lamp light", "dev_lamp", "hall", "Hall", "hue"),
      "light.desk": detail("light.desk", "Desk lamp", null, null, null, "template"),
    },
  },
  sensor: {
    devices: {
      dev_hub: { device_id: "dev_hub", parent_device_id: null, name: "Hub", area_id: "office", area_name: "Office", entities: ["sensor.hub_status"] },
      dev_lamp: { device_id: "dev_lamp", parent_device_id: "dev_hub", name: "Lamp", area_id: "hall", area_name: "Hall", entities: ["sensor.lamp_power"] },
    },
    deviceless_entities: [],
    entity_details: {
      "sensor.hub_status": detail("sensor.hub_status", "Hub status", "dev_hub", "office", "Office", "hue"),
      "sensor.lamp_power": detail("sensor.lamp_power", "Lamp power", "dev_lamp", "hall", "Hall", "hue"),
    },
  },
};

function rules(partial: Partial<RuleTable> = {}, unreadable: string | null = null): RulesResponse {
  return { rules: { ...EMPTY_RULES, ...partial }, unreadable, integration_names: { hue: "Philips Hue", template: "Template" } };
}

const tree = () => screen.getByRole("group", { name: "Guardrails" });
const expand = (name: string) => fireEvent.click(within(tree()).getByRole("button", { name: `Expand ${name}` }));
const control = (name: string, mode: string) => within(tree()).getByRole("button", { name: `Guardrail for ${name}: ${mode}` });
const selectors = () => within(tree()).queryAllByRole("group", { name: /^Guardrail for / }).map((g) => g.getAttribute("aria-label"));
const groupHeaders = () => Array.from(tree().querySelectorAll(":scope > .tree-domain-group > .tree-node .tree-friendly")).map((n) => n.textContent);
// Filter's menu groups the list; its items are named for one of each kind.
const MENU_ITEM: Record<string, string> = { Domains: "Domain", Areas: "Area", Integrations: "Integration" };
const groupBy = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name: "Filter" }));
  fireEvent.click(screen.getByRole("menuitemradio", { name: MENU_ITEM[name] }));
};

async function open(response: RulesResponse = rules()) {
  mocks.getRules.mockResolvedValue(response);
  render(<GuardrailsWindow />);
  await screen.findByRole("group", { name: "Guardrails" });
}

describe("Guardrails window", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getEntityTree.mockResolvedValue(TREE);
    mocks.setRule.mockImplementation(async (level, key, mode) => ({ level, key, mode }));
    mocks.removeRule.mockImplementation(async (level, key) => ({ level, key, mode: null }));
  });

  it("groups by domain first, with each device under every domain it has entities in", async () => {
    await open();
    expect(screen.getByRole("combobox", { name: "All Domains" })).toBeTruthy();
    expect(groupHeaders()).toEqual(["light", "sensor"]);
    expect(selectors()).toEqual(["Guardrail for light", "Guardrail for sensor"]);
    expand("light");
    expand("sensor");
    // Devices first, then the entities with no device.
    expect(selectors()).toEqual([
      "Guardrail for light", "Guardrail for Lamp", "Guardrail for Desk lamp",
      "Guardrail for sensor", "Guardrail for Hub", "Guardrail for Lamp",
    ]);
    const lamps = within(tree()).getAllByRole("button", { name: "Expand Lamp" });
    fireEvent.click(lamps[0]);
    fireEvent.click(lamps[1]);
    expect(within(tree()).getByText("light.lamp")).toBeTruthy();
    expect(within(tree()).getByText("sensor.lamp_power")).toBeTruthy();
  });

  it("groups by area, with the entities that have none last and no control of their own", async () => {
    await open();
    groupBy("Areas");
    expect(groupHeaders()).toEqual(["Hall", "Office", "No Area"]);
    expect(selectors()).toEqual(["Guardrail for Hall", "Guardrail for Office"]);
    expand("No Area");
    expect(within(tree()).getByText("Desk lamp")).toBeTruthy();
    expand("Hall");
    expand("Lamp");
    expect(within(tree()).getByText("light.lamp")).toBeTruthy();
    expect(within(tree()).getByText("sensor.lamp_power")).toBeTruthy();
  });

  it("groups by integration under its display name and domain, and remembers the choice", async () => {
    await open();
    groupBy("Integrations");
    expect(groupHeaders()).toEqual(["Philips Hue", "Template"]);
    expect(within(tree()).getByText("hue")).toBeTruthy();
    expand("Philips Hue");
    expect(selectors()).toEqual(["Guardrail for Philips Hue", "Guardrail for Hub", "Guardrail for Lamp", "Guardrail for Template"]);
    expect(window.sessionStorage.length).toBeGreaterThan(0);
  });

  it("narrows the tree to what Filter matches, opening the groups to show it, and says when nothing does", async () => {
    await open();
    const filter = screen.getByRole("textbox", { name: "Filter guardrails" });
    fireEvent.change(filter, { target: { value: "desk" } });
    expect(groupHeaders()).toEqual(["light"]);
    expect(selectors()).toEqual(["Guardrail for light", "Guardrail for Desk lamp"]);

    // A device's name brings all of its entities.
    fireEvent.change(filter, { target: { value: "hub" } });
    expect(groupHeaders()).toEqual(["sensor"]);
    expect(within(tree()).getByText("sensor.hub_status")).toBeTruthy();

    // An entity ID typed with its dot.
    fireEvent.change(filter, { target: { value: "sensor.lamp_power" } });
    expect(selectors()).toEqual(["Guardrail for sensor", "Guardrail for Lamp", "Guardrail for Lamp power"]);

    fireEvent.change(filter, { target: { value: "garage" } });
    expect(groupHeaders()).toEqual([]);
    expect(screen.getByRole("status").textContent).toBe("No domains, devices, entities, or stored grants match this filter.");

    fireEvent.click(screen.getByRole("button", { name: "Clear Text" }));
    expect(groupHeaders()).toEqual(["light", "sensor"]);
  });

  it("sets a domain, device or entity rule at its own level and key, and removes one chosen again", async () => {
    await open(rules({ entities: { "light.desk": "hide" } }));
    fireEvent.click(control("light", "Confirm"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenLastCalledWith("domains", "light", "confirm"));
    expect(control("light", "Confirm").getAttribute("aria-pressed")).toBe("true");

    expand("light");
    fireEvent.click(control("Lamp", "Read-Only"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenLastCalledWith("devices", "dev_lamp", "read_only"));

    expand("Lamp");
    fireEvent.click(control("Lamp light", "Allow"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenLastCalledWith("entities", "light.lamp", "allow"));

    expect(control("Desk lamp", "Hide").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(control("Desk lamp", "Hide"));
    await waitFor(() => expect(mocks.removeRule).toHaveBeenCalledWith("entities", "light.desk"));
    expect(control("Desk lamp", "Inherit").getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(control("light", "Inherit"));
    await waitFor(() => expect(mocks.removeRule).toHaveBeenLastCalledWith("domains", "light"));
    expect(mocks.setRule).toHaveBeenCalledTimes(3);
  });

  it("sets an area or integration rule from its group", async () => {
    await open();
    groupBy("Areas");
    fireEvent.click(control("Hall", "Hide"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenLastCalledWith("areas", "hall", "hide"));
    groupBy("Integrations");
    fireEvent.click(control("Philips Hue", "Confirm"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenLastCalledWith("integrations", "hue", "confirm"));
  });

  it("says what each row inherits and from where, naming devices, areas and integrations", async () => {
    await open(rules({ devices: { dev_hub: "confirm" }, areas: { hall: "hide" }, integrations: { template: "read_only" }, domains: { sensor: "allow" } }));
    expand("light");
    expand("Lamp");
    // The lamp's main parent comes before its area.
    const lampLight = within(tree()).getByText("light.lamp").closest(".tree-node")!;
    expect(lampLight.querySelector(".rule-note")?.textContent).toBe("Inherits Confirm from the device Hub");
    expect(within(tree()).getByText("Inherits Read-Only from the Template integration")).toBeTruthy();
    // A group header has nothing above it.
    expect(within(tree()).getAllByText("Allow by default").length).toBe(1);
    expect(within(tree()).getByText("Allow")).toBeTruthy();
  });

  it("gives a child device row its main parent's rule before its area's, as rules.py does", async () => {
    await open(rules({ devices: { dev_hub: "confirm" }, areas: { hall: "hide" } }));
    expand("light");
    const lamp = within(tree()).getByRole("group", { name: "Guardrail for Lamp" }).closest(".tree-node")!;
    expect(lamp.querySelector(".rule-note")?.textContent).toBe("Inherits Confirm from the device Hub");
  });

  it("names the area and domain an entity inherits from, and shows a row's own rule instead", async () => {
    await open(rules({ areas: { hall: "hide" }, domains: { light: "confirm" }, entities: { "light.lamp": "read_only" } }));
    expand("light");
    expand("Lamp");
    expect(within(tree()).getByText("Inherits Hide from the Hall area")).toBeTruthy();
    expect(within(tree()).getByText("Inherits Confirm from the light domain")).toBeTruthy();
    const own = tree().querySelector(".rule-note-read_only:not(.rule-note-inherited)");
    expect(own?.textContent).toBe("Read-Only");
  });

  it("says a converted switch inherits from the type it was turned into", async () => {
    mocks.getEntityTree.mockResolvedValue({ ...TREE, switch: { devices: {}, deviceless_entities: ["switch.plug"], entity_details: {
      "switch.plug": { ...detail("switch.plug", "Plug", null, null, null, "demo"),
        converted_to: [{ entity_id: "fan.plug", device_id: null, area_id: null, platform: "switch_as_x" }] } } } });
    await open(rules({ domains: { fan: "hide" } }));
    expand("switch");
    expect(within(tree()).getByText("switch.plug").closest(".tree-node")!.querySelector(".rule-note")?.textContent)
      .toBe("Inherits Hide from the fan domain");
  });

  it("puts a row back and says why when its rule cannot be saved", async () => {
    mocks.setRule.mockRejectedValueOnce(new Error("The rule could not be saved, so the previous rules still apply."));
    await open(rules({ domains: { light: "confirm" } }));
    fireEvent.click(control("light", "Hide"));
    expect(await screen.findByRole("alert")).toHaveTextContent("The rule could not be saved, so the previous rules still apply.");
    expect(control("light", "Confirm").getAttribute("aria-pressed")).toBe("true");
    expect(control("light", "Hide").getAttribute("aria-pressed")).toBe("false");

    // The next save that works clears the message.
    fireEvent.click(control("light", "Allow"));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(control("light", "Allow").getAttribute("aria-pressed")).toBe("true");
  });

  it("warns above the tree, and on every row without a rule of its own, while the rules file cannot be read", async () => {
    await open(rules({}, "rules.json is not valid JSON"));
    expect(screen.getByRole("alert")).toHaveTextContent(t("rules.unreadableBanner"));
    expand("light");
    expect(within(tree()).getAllByText(t("rules.unreadableShort")).length).toBeGreaterThan(1);
    // Nothing can be changed until the file is repaired, so the controls say so.
    expect(control("light", "Hide")).toBeDisabled();
    fireEvent.click(control("light", "Hide"));
    expect(mocks.setRule).not.toHaveBeenCalled();
  });

  it("says when the guardrails cannot be loaded", async () => {
    mocks.getEntityTree.mockRejectedValueOnce(new Error("Home Assistant is not answering."));
    mocks.getRules.mockResolvedValue(rules());
    render(<GuardrailsWindow />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Home Assistant is not answering.");
    expect(screen.queryByRole("group", { name: "Guardrails" })).toBeNull();
  });

  it("narrows the list to one group from the list beside Filter, and Reset shows every domain again", async () => {
    await open();
    groupBy("Areas");
    const only = screen.getByRole("combobox", { name: "All Areas" }) as HTMLSelectElement;
    // Only groups that can carry a guardrail are offered, each with its entity count.
    expect(Array.from(only.options).map((o) => o.textContent)).toEqual(["All Areas", "Hall (2 entities)", "Office (1 entity)"]);
    fireEvent.change(only, { target: { value: "office" } });
    expect(groupHeaders()).toEqual(["Office"]);
    expect(screen.getByRole("button", { name: "Filter" })).toHaveClass("is-active");
    fireEvent.click(screen.getByRole("button", { name: "Filter" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Reset" }));
    expect(groupHeaders()).toEqual(["light", "sensor"]);
    expect(screen.getByRole("combobox", { name: "All Domains" })).toBeTruthy();
  });

  it("chooses a row from its name or its control, with the Permissions Tree's border", async () => {
    await open();
    const row = (key: string) => tree().querySelector(`[data-rule-row="${key}"]`)!;
    fireEvent.click(within(tree()).getByText("light"));
    expect(row("domains:light")).toHaveClass("tree-node-revealed");
    expect(row("domains:sensor")).not.toHaveClass("tree-node-revealed");
    fireEvent.click(control("sensor", "Confirm"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenCalledWith("domains", "sensor", "confirm"));
    expect(row("domains:sensor")).toHaveClass("tree-node-revealed");
    expect(row("domains:light")).not.toHaveClass("tree-node-revealed");
  });

  it("sets every row a press drags across to the same guardrail", async () => {
    await open();
    const start = control("light", "Read-Only");
    fireEvent.pointerDown(start, { button: 0, isPrimary: true, pointerId: 7 });
    const next = control("sensor", "Read-Only").closest("[role='group']")!;
    fireEvent.pointerEnter(next, { pointerId: 7, buttons: 1 });
    fireEvent.pointerUp(document, { pointerId: 7 });
    await waitFor(() => expect(mocks.setRule).toHaveBeenCalledWith("domains", "sensor", "read_only"));
    expect(mocks.setRule).toHaveBeenCalledWith("domains", "light", "read_only");
    // Once released, passing over a row sets nothing.
    mocks.setRule.mockClear();
    fireEvent.pointerEnter(control("light", "Hide").closest("[role='group']")!, { pointerId: 7, buttons: 0 });
    expect(mocks.setRule).not.toHaveBeenCalled();
  });

  it("keeps a later accepted save when an earlier overlapping save is rejected", async () => {
    mocks.setRule.mockReset();
    let failFirst!: (e: Error) => void;
    mocks.setRule.mockImplementationOnce(() => new Promise((_, rej) => { failFirst = rej; }));
    mocks.setRule.mockImplementation(async (level, key, mode) => ({ level, key, mode }));
    await open();
    fireEvent.click(control("light", "Hide"));
    fireEvent.click(control("sensor", "Confirm"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenCalledTimes(2));
    // What the server holds once both have answered.
    mocks.getRules.mockResolvedValue(rules({ domains: { sensor: "confirm" } }));
    failFirst(new Error("save failed"));
    await screen.findByRole("alert");
    expect(control("sensor", "Confirm").getAttribute("aria-pressed")).toBe("true");
    expect(control("light", "Hide").getAttribute("aria-pressed")).toBe("false");
  });

  it("names an area group for the area, even when its device's entity has no area of its own", async () => {
    mocks.getEntityTree.mockResolvedValue({
      sensor: {
        devices: { dev_fan: { device_id: "dev_fan", parent_device_id: null, name: "Fan", area_id: "attic_1", area_name: "Attic", entities: ["sensor.fan_speed"] } },
        deviceless_entities: [],
        entity_details: { "sensor.fan_speed": detail("sensor.fan_speed", "Fan speed", "dev_fan", null, null, "hue") },
      },
    });
    await open();
    groupBy("Areas");
    expect(groupHeaders()).toContain("Attic");
    expect(groupHeaders()).not.toContain("attic_1");
  });

  it("lists a guardrail on an area nothing listed belongs to, by the area's name, so it can be changed", async () => {
    mocks.getRules.mockResolvedValue({ ...rules({ areas: { attic_9: "hide" } }), area_names: { attic_9: "Attic" } });
    render(<GuardrailsWindow />);
    await screen.findByRole("group", { name: "Guardrails" });
    groupBy("Areas");
    expect(groupHeaders()).toContain("Attic");
    expect(within(tree()).getByText(t("rules.groupEmpty"))).toBeTruthy();
    fireEvent.click(control("Attic", "Read-Only"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenCalledWith("areas", "attic_9", "read_only"));
  });
});
