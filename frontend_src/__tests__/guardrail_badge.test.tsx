/**
 * The guardrail badge on an Access Keys tree row shows the rule the row is held
 * to: its own, or the first one above it in the order rules.py reads them
 * (device, main parent device, area, integration, domain). Allow, by rule or by
 * default, shows nothing, and an unreadable rules file reads Hide everywhere, as rules.py does.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";

import type { EntityTree, RuleTable, RulesResponse } from "../types";

const mocks = vi.hoisted(() => ({ getRules: vi.fn() }));

vi.mock("../api", () => ({ api: { getRules: mocks.getRules } }));

import { GuardrailBadge, GuardrailsContext, useGuardrails } from "../components/GuardrailBadge";
import { EMPTY_RULES } from "../utils/guardrails";

const detail = (entity_id: string, device_id: string | null, area_id: string | null, platform: string | null) => ({
  entity_id, friendly_name: entity_id, device_id, area_id, area_name: area_id, labels: [], platform,
});

// The lamp is a child of the hub; the hub's integration is read from its entity.
const TREE: EntityTree = {
  light: {
    devices: {
      dev_lamp: { device_id: "dev_lamp", parent_device_id: "dev_hub", name: "Lamp", area_id: "hall", area_name: "Hall", entities: ["light.lamp"] },
    },
    deviceless_entities: ["light.desk"],
    entity_details: {
      "light.lamp": detail("light.lamp", "dev_lamp", "hall", "hue"),
      "light.desk": detail("light.desk", null, null, "template"),
    },
  },
  sensor: {
    devices: {
      dev_hub: { device_id: "dev_hub", parent_device_id: null, name: "Hub", area_id: "office", area_name: "Office", entities: ["sensor.hub"] },
    },
    deviceless_entities: [],
    entity_details: { "sensor.hub": detail("sensor.hub", "dev_hub", "office", "hue") },
  },
};

function table(partial: Partial<RuleTable>): RuleTable {
  return { ...EMPTY_RULES, ...partial };
}

function respond(rules: RuleTable, unreadable: string | null = null): RulesResponse {
  return { rules, unreadable, integration_names: {} };
}

function Provider({ tree, children }: { tree: EntityTree | null; children: ReactNode }) {
  const guardrails = useGuardrails(tree);
  return (
    <GuardrailsContext.Provider value={guardrails}>
      <div data-testid="ready">{guardrails ? "yes" : "no"}</div>
      {children}
    </GuardrailsContext.Provider>
  );
}

const ROWS: [string, ReactNode][] = [
  ["light.lamp", <GuardrailBadge entityId="light.lamp" />],
  ["light.desk", <GuardrailBadge entityId="light.desk" />],
  ["sensor.hub", <GuardrailBadge entityId="sensor.hub" />],
  ["dev_lamp", <GuardrailBadge deviceId="dev_lamp" />],
  ["dev_hub", <GuardrailBadge deviceId="dev_hub" />],
  ["light", <GuardrailBadge domain="light" />],
  ["sensor", <GuardrailBadge domain="sensor" />],
];

/** Renders one badge per row and returns each row's shown rule ("" for none). */
async function badges(rules: RulesResponse, tree: EntityTree | null = TREE): Promise<Record<string, string>> {
  mocks.getRules.mockResolvedValue(rules);
  render(
    <Provider tree={tree}>
      {ROWS.map(([id, badge]) => <div key={id} data-testid={id}>{badge}</div>)}
    </Provider>,
  );
  await waitFor(() => expect(mocks.getRules).toHaveBeenCalled());
  if (tree) await waitFor(() => expect(screen.getByTestId("ready").textContent).toBe("yes"));
  return Object.fromEntries(ROWS.map(([id]) => [id, screen.getByTestId(id).querySelector("[aria-hidden]")?.textContent ?? ""]));
}

describe("guardrail badge", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows nothing anywhere when there are no rules", async () => {
    const shown = await badges(respond(EMPTY_RULES));
    expect(Object.values(shown).every((text) => text === "")).toBe(true);
    expect(document.querySelector(".rule-badge")).toBeNull();
  });

  it("shows an entity's own rule, named for screen readers", async () => {
    const shown = await badges(respond(table({ entities: { "light.desk": "hide" } })));
    expect(shown["light.desk"]).toBe("Hide");
    expect(shown["light.lamp"]).toBe("");
    const badge = screen.getByTestId("light.desk").querySelector(".rule-badge")!;
    expect(badge.className).toContain("rule-badge-hide");
    expect(badge.getAttribute("title")).toBe("Guardrail: Hide");
    expect(badge.querySelector(".sr-only")?.textContent).toBe("Guardrail: Hide");
  });

  it("lets an entity's own Allow stand over a stricter rule above it, and shows nothing for it", async () => {
    const shown = await badges(respond(table({ entities: { "light.lamp": "allow" }, domains: { light: "hide" } })));
    expect(shown["light.lamp"]).toBe("");
    expect(shown["light.desk"]).toBe("Hide");
    expect(shown.light).toBe("Hide");
  });

  it("gives an entity its device's rule, before the main parent's", async () => {
    const shown = await badges(respond(table({ devices: { dev_lamp: "confirm", dev_hub: "hide" } })));
    expect(shown["light.lamp"]).toBe("Confirm");
    expect(shown.dev_lamp).toBe("Confirm");
    expect(shown["sensor.hub"]).toBe("Hide");
    expect(shown.dev_hub).toBe("Hide");
    expect(shown["light.desk"]).toBe("");
  });

  it("gives a child device and its entities the main parent's rule", async () => {
    const shown = await badges(respond(table({ devices: { dev_hub: "read_only" } })));
    expect(shown["light.lamp"]).toBe("Read-Only");
    expect(shown.dev_lamp).toBe("Read-Only");
  });

  it("reads the area after the devices", async () => {
    const shown = await badges(respond(table({ areas: { hall: "confirm", office: "hide" }, devices: { dev_hub: "read_only" } })));
    expect(shown["light.lamp"]).toBe("Read-Only");
    expect(shown["sensor.hub"]).toBe("Read-Only");
    const areaOnly = table({ areas: { hall: "confirm" } });
    vi.clearAllMocks();
    cleanup();
    const again = await badges(respond(areaOnly));
    expect(again["light.lamp"]).toBe("Confirm");
    expect(again.dev_lamp).toBe("Confirm");
    expect(again["light.desk"]).toBe("");
  });

  it("reads the integration after the area, for entities and for devices through their entities", async () => {
    const shown = await badges(respond(table({ integrations: { hue: "confirm", template: "hide" } })));
    expect(shown["light.lamp"]).toBe("Confirm");
    expect(shown["sensor.hub"]).toBe("Confirm");
    expect(shown["light.desk"]).toBe("Hide");
    expect(shown.dev_hub).toBe("Confirm");
    expect(shown.dev_lamp).toBe("Confirm");
  });

  it("reads the domain last, and never gives a device its entities' domain", async () => {
    const shown = await badges(respond(table({ domains: { light: "read_only" }, integrations: { hue: "allow" } })));
    expect(shown["light.desk"]).toBe("Read-Only");
    expect(shown["light.lamp"]).toBe("");
    expect(shown.light).toBe("Read-Only");
    expect(shown.sensor).toBe("");
    expect(shown.dev_lamp).toBe("");
  });

  it("gives a converted switch the stricter rule of what it was turned into, unless it has its own", async () => {
    const tree: EntityTree = { ...TREE, switch: { devices: {}, deviceless_entities: ["switch.plug"], entity_details: {
      "switch.plug": { ...detail("switch.plug", null, null, "demo"), converted_to: [
        { entity_id: "fan.plug", device_id: null, area_id: null, platform: "switch_as_x" },
        { entity_id: "lock.plug", device_id: "dev_lamp", area_id: "hall", platform: "switch_as_x" }] } } } };
    const shown = async (partial: Partial<RuleTable>) => {
      cleanup();
      mocks.getRules.mockResolvedValue(respond(table(partial)));
      render(<Provider tree={tree}><div data-testid="plug"><GuardrailBadge entityId="switch.plug" /></div></Provider>);
      await waitFor(() => expect(screen.getByTestId("ready").textContent).toBe("yes"));
      return screen.getByTestId("plug").querySelector("[aria-hidden]")?.textContent ?? "";
    };
    expect(await shown({ domains: { fan: "hide" } })).toBe("Hide");
    expect(await shown({ domains: { fan: "hide", lock: "confirm" } })).toBe("Hide");
    expect(await shown({ entities: { "lock.plug": "read_only" } })).toBe("Read-Only");
    // The converted entity's device belongs to a main device, which counts for it as for any entity.
    expect(await shown({ devices: { dev_hub: "confirm" } })).toBe("Confirm");
    expect(await shown({ domains: { fan: "confirm", switch: "hide" } })).toBe("Hide");
    expect(await shown({ domains: { fan: "hide" }, entities: { "switch.plug": "allow" } })).toBe("");
    expect(await shown({ domains: { light: "hide" } })).toBe("");
  });

  it("shows Hide on every row while the rules file cannot be read, as rules.py does", async () => {
    const shown = await badges(respond(table({ entities: { "light.desk": "allow" } }), "rules.json is not valid JSON"));
    expect(Object.values(shown)).toEqual(ROWS.map(() => "Hide"));
  });

  it("shows nothing until there is a tree, and nothing when the rules cannot be read", async () => {
    const shown = await badges(respond(table({ domains: { light: "hide" } })), null);
    expect(Object.values(shown).every((text) => text === "")).toBe(true);
    expect(screen.getByTestId("ready").textContent).toBe("no");

    cleanup();
    vi.clearAllMocks();
    mocks.getRules.mockRejectedValue(new Error("offline"));
    render(<Provider tree={TREE}><div data-testid="row"><GuardrailBadge domain="light" /></div></Provider>);
    await waitFor(() => expect(mocks.getRules).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId("ready").textContent).toBe("no");
    expect(screen.getByTestId("row").textContent).toBe("");
  });

  it("shows nothing outside a tree that provides the rules", () => {
    render(<div data-testid="alone"><GuardrailBadge entityId="light.desk" /></div>);
    expect(screen.getByTestId("alone").textContent).toBe("");
    expect(mocks.getRules).not.toHaveBeenCalled();
  });

  it("follows a rule changed elsewhere on the page instead of keeping its first read", async () => {
    const { announceRulesChanged } = await import("../utils/guardrails");
    const shown = await badges(respond(EMPTY_RULES));
    expect(shown["light.desk"]).toBe("");
    mocks.getRules.mockResolvedValue(respond(table({ entities: { "light.desk": "hide" } })));
    announceRulesChanged("popover");
    await waitFor(() => expect(screen.getByTestId("light.desk").textContent).toContain("Hide"));
  });
});
