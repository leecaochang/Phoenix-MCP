/**
 * Your Guardrails lists every guardrail set, most specific level first, each by its
 * name and ID. Its row control changes or removes the guardrail, and the Guardrails
 * window, which reads the same copy, shows the change at once. Choosing a row shows
 * that target in the Guardrails window: grouped so its own row exists, and filtered
 * to it. With nothing set it says so; an unreadable file is reported above the table.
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

import { GuardrailListWindow } from "../views/GuardrailListView";
import { GuardrailsWindow } from "../views/GuardrailsView";
import { GuardrailsDataProvider } from "../shell/guardrails";
import { EMPTY_RULES } from "../utils/guardrails";

const detail = (entity_id: string, friendly_name: string, device_id: string | null, area_id: string | null,
  area_name: string | null, platform: string | null) => ({
  entity_id, friendly_name, device_id, area_id, area_name, labels: [], platform,
});

const TREE: EntityTree = {
  light: {
    devices: {
      dev_lamp: { device_id: "dev_lamp", parent_device_id: null, name: "Lamp", area_id: "hall", area_name: "Hall", entities: ["light.lamp"] },
    },
    deviceless_entities: ["light.desk"],
    entity_details: {
      "light.lamp": detail("light.lamp", "Lamp light", "dev_lamp", "hall", "Hall", "hue"),
      "light.desk": detail("light.desk", "Desk lamp", null, null, null, "template"),
    },
  },
};

function rules(partial: Partial<RuleTable> = {}, unreadable: string | null = null): RulesResponse {
  return { rules: { ...EMPTY_RULES, ...partial }, unreadable, integration_names: { hue: "Philips Hue", template: "Template" } };
}

const SET = rules({
  domains: { lock: "confirm" },
  areas: { hall: "read_only" },
  entities: { "light.desk": "hide" },
  devices: { dev_lamp: "allow" },
  integrations: { hue: "confirm" },
});

const table = () => screen.getByRole("grid", { name: "Your Guardrails" });
const bodyRows = () => within(table()).getAllByRole("row").filter((r) => r.hasAttribute("data-row"));
const rowFor = (key: string) => table().querySelector<HTMLElement>(`tr[data-row="${key}"]`)!;
const cells = (row: HTMLElement) => Array.from(row.querySelectorAll("td")).map((c) => c.textContent?.trim());
const listControl = (name: string, mode: string) => within(table()).getByRole("button", { name: `Guardrail for ${name}: ${mode}` });

async function openBoth(response: RulesResponse) {
  mocks.getRules.mockResolvedValue(response);
  render(
    <GuardrailsDataProvider>
      <GuardrailListWindow />
      <GuardrailsWindow />
    </GuardrailsDataProvider>,
  );
  await screen.findByRole("group", { name: "Guardrails" });
}

describe("Your Guardrails", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getEntityTree.mockResolvedValue(TREE);
    mocks.setRule.mockImplementation(async (level, key, mode) => ({ level, key, mode }));
    mocks.removeRule.mockImplementation(async (level, key) => ({ level, key, mode: null }));
  });

  it("lists every guardrail set, most specific level first, by name and ID", async () => {
    await openBoth(SET);
    const rows = bodyRows().map(cells);
    // The name over what it is and its ID; a domain is known by its ID alone.
    expect(rows.map((r) => r[0])).toEqual([
      "Desk lampEntity · light.desk",
      "LampDevice · dev_lamp",
      "HallArea · hall",
      "Philips HueIntegration · hue",
      "lockDomain",
    ]);
    expect(listControl("Desk lamp", "Hide").getAttribute("aria-pressed")).toBe("true");
  });

  it("loads the shared copy once for both windows", async () => {
    await openBoth(SET);
    expect(mocks.getRules).toHaveBeenCalledTimes(1);
    expect(mocks.getEntityTree).toHaveBeenCalledTimes(1);
  });

  it("changes a guardrail from its row, and the Guardrails window shows the change", async () => {
    await openBoth(SET);
    fireEvent.click(listControl("Hall", "Confirm"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenCalledWith("areas", "hall", "confirm"));
    expect(listControl("Hall", "Confirm").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Filter" }));
    fireEvent.click(screen.getByRole("menuitemradio", { name: "Area" }));
    const tree = screen.getByRole("group", { name: "Guardrails" });
    expect(within(tree).getByRole("button", { name: "Guardrail for Hall: Confirm" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("removes a guardrail when its active button is chosen again, and the row leaves the table", async () => {
    await openBoth(SET);
    fireEvent.click(listControl("Desk lamp", "Hide"));
    await waitFor(() => expect(mocks.removeRule).toHaveBeenCalledWith("entities", "light.desk"));
    expect(table().querySelector('tr[data-row="entities:light.desk"]')).toBeNull();
  });

  it("choosing a row's control does not also choose the row", async () => {
    await openBoth(SET);
    const filter = screen.getByRole("textbox", { name: "Filter guardrails" }) as HTMLInputElement;
    fireEvent.click(listControl("Hall", "Allow"));
    await waitFor(() => expect(mocks.setRule).toHaveBeenCalled());
    expect(filter.value).toBe("");
  });

  it("shows a chosen row in the Guardrails window, grouped, narrowed and chosen", async () => {
    await openBoth(SET);
    const filter = screen.getByRole("textbox", { name: "Filter guardrails" }) as HTMLInputElement;
    fireEvent.click(rowFor("areas:hall"));
    // An area shows on its own under Area, with nothing typed in the filter box.
    const only = await screen.findByRole("combobox", { name: "All Areas" }) as HTMLSelectElement;
    await waitFor(() => expect(only.value).toBe("hall"));
    expect(filter.value).toBe("");
    const tree = screen.getByRole("group", { name: "Guardrails" });
    expect(tree.querySelector('[data-rule-row="areas:hall"]')).toHaveClass("tree-node-revealed");
    fireEvent.click(rowFor("entities:light.desk"));
    // An entity or device keeps the grouping, shows every group, and is found by the filter box.
    await waitFor(() => expect(filter.value).toBe("light.desk"));
    expect((screen.getByRole("combobox", { name: "All Areas" }) as HTMLSelectElement).value).toBe("");
    expect(tree.querySelector('[data-rule-row="entities:light.desk"]')).toHaveClass("tree-node-revealed");
  });

  it("shows every device of a revealed area, unfolded to its devices", async () => {
    await openBoth(SET);
    fireEvent.click(rowFor("areas:hall"));
    const tree = screen.getByRole("group", { name: "Guardrails" });
    await waitFor(() => expect(within(tree).getByRole("group", { name: "Guardrail for Lamp" })).toBeTruthy());
    // Only the hall is shown: the desk lamp, which has no area, is not.
    expect(within(tree).queryByText("No Area")).toBeNull();
  });

  it("leaves the Guardrails window as the reader set it when a guardrail changes after a row was shown there", async () => {
    await openBoth(SET);
    const filter = screen.getByRole("textbox", { name: "Filter guardrails" }) as HTMLInputElement;
    fireEvent.click(rowFor("entities:light.desk"));
    await waitFor(() => expect(filter.value).toBe("light.desk"));
    fireEvent.change(filter, { target: { value: "lamp" } });
    fireEvent.click(listControl("Hall", "Confirm"));
    await waitFor(() => expect(listControl("Hall", "Confirm").getAttribute("aria-pressed")).toBe("true"));
    expect(filter.value).toBe("lamp");
  });

  it("offers no change on any row while the file cannot be read", async () => {
    mocks.getRules.mockResolvedValue(rules({ domains: { lock: "confirm" } }, "The rules file is corrupt."));
    render(<GuardrailListWindow />);
    const hide = await screen.findByRole("button", { name: "Guardrail for lock: Hide" });
    expect(hide).toBeDisabled();
    fireEvent.click(hide);
    expect(mocks.setRule).not.toHaveBeenCalled();
  });

  it("says so when no guardrail is set", async () => {
    await openBoth(rules());
    // In the table's own empty row, as the other lists show theirs.
    expect(screen.getByText("No guardrails are set, so each access key alone decides what agents can do.")).toHaveClass("phx-table-empty");
    expect(bodyRows()).toEqual([]);
  });

  it("reports an unreadable file above the table", async () => {
    mocks.getRules.mockResolvedValue(rules({}, "The rules file is corrupt."));
    render(<GuardrailListWindow />);
    const alerts = await screen.findAllByRole("alert");
    expect(alerts.some((a) => /can't read the guardrails file/.test(a.textContent ?? ""))).toBe(true);
    // Nothing under it says that no guardrails are set.
    expect(screen.queryByText(/No guardrails are set/)).toBeNull();
  });
});
