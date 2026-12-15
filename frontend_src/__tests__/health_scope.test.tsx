/**
 * Checkup Scope: what each item is part of, the filters, the Included and Excluded buttons on every row, rows
 * another exclusion covers, and saves that write the whole list in turn.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const calls = vi.hoisted(() => ({ getEntityTree: vi.fn(), getHealthExclusions: vi.fn(), putHealthExclusions: vi.fn() }));
const home = vi.hoisted(() => ({ hass: null as unknown }));
vi.mock("../api", () => ({ api: calls, currentHass: () => home.hass }));

import type { EntityTree, HealthExclusions } from "../types";
import { buildScope, rowsInView, scopeRows, type HomeRegistries } from "../utils/health_scope";
import { HealthScopeWindow } from "../views/HealthScopeView";

const NONE: HealthExclusions = { areas: [], labels: [], integrations: [], devices: [], entities: [] };
const entity = (entity_id: string, friendly_name: string, more: object = {}) =>
  ({ entity_id, friendly_name, device_id: null, area_id: null, area_name: null, labels: [], platform: null, ...more });
const device = (device_id: string, name: string, entities: string[], area: [string, string] | null = null) =>
  ({ device_id, name, parent_device_id: null, area_id: area?.[0] ?? null, area_name: area?.[1] ?? null, entities });

/** A hub with a bulb connected through it in the kitchen, and a door sensor in the garage with a label of its own. */
const TREE = {
  light: {
    devices: { bulb: device("bulb", "Kitchen Lamp", ["light.lamp"], ["kitchen", "Kitchen"]) }, deviceless_entities: [],
    entity_details: { "light.lamp": entity("light.lamp", "Lamp Light", { device_id: "bulb", area_id: "kitchen", area_name: "Kitchen", platform: "hue" }) },
  },
  sensor: {
    devices: { hub: device("hub", "Bridge", ["sensor.bridge"]) }, deviceless_entities: ["sensor.door"],
    entity_details: {
      "sensor.bridge": entity("sensor.bridge", "Bridge Uptime", { device_id: "hub", platform: "hue" }),
      "sensor.door": entity("sensor.door", "Door Battery", { area_id: "garage", area_name: "Garage", labels: [{ id: "outdoor", name: "Outdoor" }], platform: "zha" }),
    },
  },
} as unknown as EntityTree;
const HOME: HomeRegistries = {
  areas: { kitchen: { name: "Kitchen" }, garage: { name: "Garage" }, attic: { name: "Attic" } },
  devices: { bulb: { area_id: "kitchen", via_device_id: "hub", config_entries: ["e1"], labels: [] }, hub: { config_entries: ["e1"], labels: ["core"] } },
  labels: [{ label_id: "outdoor", name: "Outdoor" }, { label_id: "core", name: "Core" }, { label_id: "spare", name: "Spare" }],
  entries: [{ entry_id: "e1", domain: "hue" }, { entry_id: "e2", domain: "zha" }],
  integrationNames: { hue: "Philips Hue" },
};
const hass = () => ({
  areas: HOME.areas, devices: HOME.devices,
  callWS: async ({ type }: { type: string }) => ({
    "config/label_registry/list": HOME.labels, "config_entries/get": HOME.entries, "manifest/list": [{ domain: "hue", name: "Philips Hue" }],
  })[type],
});

const names = () => [...document.querySelectorAll("tbody .tree-friendly")].map((el) => el.textContent);
const scope = (name: string) => within(screen.getByRole("group", { name: `Scope for ${name}` }));
const button = (name: string, choice: "Included" | "Excluded") => scope(name).getByRole("button", { name: new RegExp(`${choice}$`) });
const filter = async (choice: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name: "Filter" }));
  fireEvent.click(await screen.findByRole("menuitemradio", { name: choice }).catch(() => screen.findByRole("menuitemcheckbox", { name: choice })));
};
const list = () => screen.getByRole("combobox");
const start = async (exclusions: Partial<HealthExclusions> = {}) => {
  calls.getHealthExclusions.mockResolvedValue({ ...NONE, ...exclusions });
  render(<HealthScopeWindow />);
  await screen.findByRole("table", { name: "Checkup Scope" });
};

beforeEach(() => {
  home.hass = hass();
  calls.getEntityTree.mockReset().mockResolvedValue(TREE);
  calls.getHealthExclusions.mockReset();
  calls.putHealthExclusions.mockReset().mockImplementation(async (next: HealthExclusions) => next);
});

describe("what an item is part of", () => {
  const model = buildScope(TREE, HOME);
  const excludedWith = (rules: Partial<HealthExclusions>) => Object.fromEntries(scopeRows(model, { ...NONE, ...rules })
    .filter((row) => !row.own && row.by !== null).map((row) => [row.id, row.by]));

  it("follows the area, label, integration, device and hub, as the scan does", () => {
    expect(excludedWith({ areas: ["garage"] })).toEqual({ "sensor.door": "Garage" });
    expect(excludedWith({ labels: ["outdoor"] })).toEqual({ "sensor.door": "Outdoor" });
    expect(excludedWith({ integrations: ["hue"] })).toEqual({ bulb: "Philips Hue", hub: "Philips Hue", "light.lamp": "Philips Hue", "sensor.bridge": "Philips Hue" });
    expect(excludedWith({ devices: ["bulb"] })).toEqual({ "light.lamp": "Kitchen Lamp" });
    // Through the hub, and through the hub's own label.
    expect(excludedWith({ devices: ["hub"] })).toEqual({ bulb: "Bridge", "light.lamp": "Bridge", "sensor.bridge": "Bridge" });
    expect(Object.keys(excludedWith({ labels: ["core"] })).sort()).toEqual(["bulb", "hub", "light.lamp", "sensor.bridge"]);
    expect(excludedWith({ entities: ["light.lamp"] })).toEqual({});
  });

  it("ends on devices that connect through each other", () => {
    const loop = buildScope(TREE, { ...HOME, devices: { ...HOME.devices, hub: { via_device_id: "bulb" } } });
    expect(scopeRows(loop, { ...NONE, devices: ["bulb"] }).find((row) => row.id === "hub")?.by).toBe("Kitchen Lamp");
  });

  it("keeps a row for an excluded item the home no longer lists", () => {
    const rows = rowsInView(scopeRows(model, { ...NONE, devices: ["gone"] }), "excluded", "");
    expect(rows.map((row) => [row.id, row.name, row.own])).toEqual([["gone", "gone", true]]);
  });
});

describe("Checkup Scope", () => {
  it("lists every kind together by name, with the list beside Filter off until a kind is chosen", async () => {
    await start();
    expect(names()).toEqual(["Attic", "Bridge", "Bridge Uptime", "Core", "Door Battery", "Garage", "Kitchen", "Kitchen Lamp", "Lamp Light", "Outdoor", "Philips Hue", "Spare", "zha"]);
    expect(screen.getAllByRole("columnheader").map((th) => th.textContent)).toEqual(expect.arrayContaining(["Name", "Scope"]));
    expect(list()).toBeDisabled();
    expect(list()).toHaveDisplayValue("All Items");
    await filter("Included");
    expect(list()).toBeDisabled();
    await filter("Labels");
    expect(list()).toBeEnabled();
    // Every label in the system, also one nothing uses.
    expect([...list().querySelectorAll("option")].map((o) => o.textContent)).toEqual(["All Labels", "Core (2 entities)", "Outdoor (1 entity)", "Spare (0 entities)"]);
    expect(names()).toEqual(["Core", "Outdoor", "Spare"]);
  });

  it("narrows a kind to one item and what it holds, and entities to a domain", async () => {
    await start();
    await filter("Areas");
    fireEvent.change(list(), { target: { value: "kitchen" } });
    expect(names()).toEqual(["Kitchen", "Kitchen Lamp", "Lamp Light"]);
    await filter("Entities");
    expect(list()).toHaveDisplayValue("All Entities");
    fireEvent.change(list(), { target: { value: "sensor" } });
    expect(names()).toEqual(["Bridge Uptime", "Door Battery"]);
  });

  it("excludes an item and everything in it, whose own buttons then do nothing", async () => {
    await start();
    expect(button("Garage", "Included")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(button("Garage", "Excluded"));
    // At once, before the save is answered.
    expect(button("Garage", "Excluded")).toHaveAttribute("aria-pressed", "true");
    expect(button("Door Battery", "Excluded")).toHaveAttribute("aria-pressed", "true");
    expect(button("Door Battery", "Included")).toBeDisabled();
    expect(screen.getByText("Excluded with Garage")).toBeInTheDocument();
    await waitFor(() => expect(calls.putHealthExclusions).toHaveBeenLastCalledWith({ ...NONE, areas: ["garage"] }));
    await filter("Excluded (2)");
    // The item that was excluded, then what goes with it.
    expect(names()).toEqual(["Garage", "Door Battery"]);
    fireEvent.click(button("Garage", "Included"));
    await waitFor(() => expect(calls.putHealthExclusions).toHaveBeenLastCalledWith(NONE));
    expect(names()).toEqual([]);
    expect(screen.getByText("Nothing matches.")).toBeInTheDocument();
  });

  it("hides an excluded item a search does not match", async () => {
    await start({ areas: ["garage"] });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "kitchen" } });
    expect(names()).toEqual(["Kitchen", "Kitchen Lamp"]);
    await waitFor(() => expect([...document.querySelectorAll('.sr-only[role="status"]')].map((el) => el.textContent).join("")).toMatch(/2 results/i), { timeout: 3000 });
  });

  it("sorts by scope from its header", async () => {
    await start({ labels: ["spare"] });
    fireEvent.click(screen.getByRole("button", { name: "Scope" }));
    expect(names()[0]).toBe("Spare");
  });

  it("saves quick changes in turn, each with everything chosen so far", async () => {
    let answer: (() => void) | undefined;
    calls.putHealthExclusions.mockImplementationOnce((next: HealthExclusions) => new Promise((resolve) => { answer = () => resolve(next); }));
    await start();
    fireEvent.click(button("Attic", "Excluded"));
    await waitFor(() => expect(calls.putHealthExclusions).toHaveBeenCalledTimes(1));
    fireEvent.click(button("Core", "Excluded"));
    fireEvent.click(button("Spare", "Excluded"));
    expect(calls.putHealthExclusions).toHaveBeenCalledTimes(1);
    answer!();
    // The one in between is part of the last, so it never goes out by itself.
    await waitFor(() => expect(calls.putHealthExclusions).toHaveBeenLastCalledWith({ ...NONE, areas: ["attic"], labels: ["core", "spare"] }));
    expect(calls.putHealthExclusions).toHaveBeenCalledTimes(2);
    expect(button("Attic", "Excluded")).toHaveAttribute("aria-pressed", "true");
  });

  it("goes back to what the server holds when a save fails, and says so", async () => {
    calls.putHealthExclusions.mockRejectedValueOnce(new Error("No connection"));
    await start();
    fireEvent.click(button("Attic", "Excluded"));
    expect(await screen.findByText(/No connection/)).toBeInTheDocument();
    await waitFor(() => expect(button("Attic", "Included")).toHaveAttribute("aria-pressed", "true"));
  });

  it("keeps what its other copy excluded", async () => {
    calls.getHealthExclusions.mockResolvedValue(NONE);
    render(<><section aria-label="health"><HealthScopeWindow /></section><section aria-label="my"><HealthScopeWindow /></section></>);
    const choice = async (region: string, name: string) => within(await within(screen.getByRole("region", { name: region }))
      .findByRole("group", { name: `Scope for ${name}` })).getByRole("button", { name: /Excluded$/ });
    fireEvent.click(await choice("health", "Attic"));
    await waitFor(async () => expect(await choice("my", "Attic")).toHaveAttribute("aria-pressed", "true"));
    fireEvent.click(await choice("my", "Spare"));
    await waitFor(() => expect(calls.putHealthExclusions).toHaveBeenLastCalledWith({ ...NONE, areas: ["attic"], labels: ["spare"] }));
  });

  it("shows a page of a long home at a time, with the count and Load More", async () => {
    home.hass = null;
    const entity_details = Object.fromEntries(Array.from({ length: 250 }, (_, i) => {
      const id = `sensor.s${String(i).padStart(3, "0")}`;
      return [id, entity(id, `Sensor ${String(i).padStart(3, "0")}`)];
    }));
    calls.getEntityTree.mockResolvedValue({ sensor: { devices: {}, deviceless_entities: [], entity_details } });
    await start();
    expect(names()).toHaveLength(100);
    expect(screen.getByText("Showing 100 of 250")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Load More" }));
    fireEvent.click(screen.getByRole("button", { name: "Load More" }));
    expect(screen.getByText("Showing 250 of 250")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load More" })).toBeNull();
    // A new search starts again from the first page, and a short list keeps its count.
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "sensor" } });
    await waitFor(() => expect(names()).toHaveLength(100));
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "sensor 007" } });
    expect(await screen.findByText("Showing 1 of 1")).toBeInTheDocument();
  });
});
