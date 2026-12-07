/**
 * Settings > Health Checkup is laid out as every Settings window is: each setting is a row
 * with its name on the left and its control on the same line at the right, dropdowns and
 * number fields are the shared fixed-width controls (number fields with their own minus and
 * plus), the sections are switches folded under their title, and a threshold saves clamped to its range.
 * With the Security Checkup on, the usual sign-in places are listed per user, each forgettable.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const getHealthSettings = vi.fn();
const putHealthSettings = vi.fn();
const getAgentCliProviders = vi.fn();
const getAgentCliModels = vi.fn();
const getHealthPlaces = vi.fn();
const forgetHealthPlaces = vi.fn();

vi.mock("../api", () => ({
  api: {
    getHealthSettings: (...a: unknown[]) => getHealthSettings(...a),
    putHealthSettings: (...a: unknown[]) => putHealthSettings(...a),
    getAgentCliProviders: (...a: unknown[]) => getAgentCliProviders(...a),
    getAgentCliModels: (...a: unknown[]) => getAgentCliModels(...a),
    getHealthPlaces: (...a: unknown[]) => getHealthPlaces(...a),
    forgetHealthPlaces: (...a: unknown[]) => forgetHealthPlaces(...a),
  },
  currentHass: () => null,
}));

import { HealthSettingsBody } from "../views/HealthView";

const PLACES = {
  learned: true,
  users: [
    { user_id: "u1", name: "Ann", places: [
      { address: "81.2.69.160", seen: "2026-11-20T08:00:00+00:00", location: { country: "GB", network: "Andrews & Arnold Ltd", asn: 20712 } },
      { address: "81.2.69.192", seen: "2026-11-21T08:00:00+00:00" }] },
    { user_id: "u2", name: "Bob", places: [{ address: "81.2.69.10", seen: "2026-11-22T08:00:00+00:00" }] },
  ],
};

const SETTINGS = { battery_high_days: 14, battery_medium_days: 60, battery_empty_level: 10, offline_grace_minutes: 60,
  automation_idle_days: 90, database_window_days: 1, sections: { logs: false }, instance_id: "i-claude", model: "" };

beforeEach(() => {
  for (const fn of [getHealthSettings, putHealthSettings, getAgentCliProviders, getAgentCliModels, getHealthPlaces, forgetHealthPlaces]) fn.mockReset();
  getHealthPlaces.mockResolvedValue(PLACES);
  forgetHealthPlaces.mockResolvedValue({ users: [], learned: false, forgotten: 3 });
  getHealthSettings.mockResolvedValue({ ...SETTINGS });
  putHealthSettings.mockImplementation(async (patch: object) => ({ ...SETTINGS, ...patch }));
  getAgentCliProviders.mockResolvedValue({ instances: [{ id: "i-claude", kind: "claude", name: "Anthropic", model: "claude-sonnet-5-5" }] });
  getAgentCliModels.mockResolvedValue({ models: ["claude-sonnet-5-5"] });
});

describe("Settings > Health Checkup layout", () => {
  it("puts every control on its name's row: dropdowns, number fields with minus and plus, and section switches", async () => {
    render(<HealthSettingsBody />);
    const account = await screen.findByRole("combobox", { name: "Provider account" });
    expect(account.closest(".toggle-row")).toHaveTextContent("Provider account");
    expect(screen.getByRole("combobox", { name: "Model" }).closest(".toggle-row")).not.toBeNull();
    expect(screen.getByRole("combobox", { name: "Database noise period" }).closest(".toggle-row")).not.toBeNull();
    for (const name of ["High if empty within (days)", "Medium if empty within (days)", "Empty at (%)",
      "Offline after (minutes)", "Idle after (days)"]) {
      const field = screen.getByRole("spinbutton", { name });
      expect(field.closest(".phx-number")).not.toBeNull();
      expect(field.closest(".toggle-row")).toHaveTextContent(name);
    }
    expect(screen.getByRole("heading", { name: "Batteries" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Other Checks" })).toBeInTheDocument();
    const sections = screen.getByText("Categories to Scan");
    expect(sections.tagName).toBe("SUMMARY");
    expect(sections.closest("details")).not.toHaveAttribute("open");
    fireEvent.click(sections);
    const logs = screen.getByRole("checkbox", { name: "Logs" });
    expect(logs).not.toBeChecked();
    expect(logs.closest(".toggle-switch")).not.toBeNull();
    expect(logs.closest(".toggle-row")).toHaveTextContent("Logs");
    fireEvent.click(logs);
    await waitFor(() => expect(putHealthSettings).toHaveBeenCalledWith({ sections: { logs: true } }));
    // The one section that contacts services outside the home starts off and says so in its help.
    const outsideLookups = screen.getByRole("checkbox", { name: "Outside lookups" });
    expect(outsideLookups).not.toBeChecked();
    expect(outsideLookups).toHaveAttribute("data-help", "help.healthSetOutside");
  });

  it("lists the usual sign-in places in a grid, by user and newest first, and forgets one in place", async () => {
    render(<HealthSettingsBody />);
    fireEvent.click(await screen.findByText("Usual Sign-In Places"));
    const grid = await screen.findByRole("table", { name: "Usual Sign-In Places" });
    expect(within(grid).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(
      expect.arrayContaining(["User", "Last Seen", "IP Address", "Country", "Provider", "Actions"]));
    const headers = within(grid).getAllByRole("columnheader").map((cell) => cell.textContent ?? "");
    expect(headers.indexOf("User")).toBeLessThan(headers.indexOf("Last Seen"));
    expect(headers.indexOf("Last Seen")).toBeLessThan(headers.indexOf("IP Address"));
    expect(headers.indexOf("Provider")).toBeLessThan(headers.indexOf("Actions"));
    // Ann before Bob, and Ann's newer address first.
    const rows = within(grid).getAllByRole("row").slice(1).map((row) => row.textContent ?? "");
    expect(rows.map((text) => text.match(/81\.2\.69\.\d+/)?.[0])).toEqual(["81.2.69.192", "81.2.69.160", "81.2.69.10"]);
    expect(rows[1]).toContain("United Kingdom");
    expect(rows[1]).toContain("Andrews & Arnold Ltd");
    // DB-IP is credited in the Guide, not beside the list.
    expect(screen.queryByText(/IP geolocation by/)).toBeNull();
    // No per-user Forget: one per row, and Forget All.
    expect(screen.queryByRole("button", { name: "Forget this user's places" })).toBeNull();
    // Forget asks once more in place: a red Forget beside Cancel, and a click elsewhere cancels.
    const row = () => within(grid).getAllByRole("row").find((r) => r.textContent?.includes("81.2.69.192"))!;
    fireEvent.click(within(row()).getByRole("button", { name: "Forget" }));
    expect(within(row()).getByRole("button", { name: "Cancel" })).toBeInTheDocument();
    fireEvent.pointerDown(document.body);
    await waitFor(() => expect(within(row()).queryByRole("button", { name: "Cancel" })).toBeNull());
    expect(forgetHealthPlaces).not.toHaveBeenCalled();
    fireEvent.click(within(row()).getByRole("button", { name: "Forget" }));
    const confirm = within(row()).getByRole("button", { name: "Forget" });
    expect(confirm).toHaveClass("btn-danger");
    fireEvent.click(confirm);
    await waitFor(() => expect(forgetHealthPlaces).toHaveBeenCalledWith({ user_id: "u1", address: "81.2.69.192" }));
  });

  it("forgets every place with Forget All", async () => {
    render(<HealthSettingsBody />);
    fireEvent.click(await screen.findByText("Usual Sign-In Places"));
    fireEvent.click(await screen.findByRole("button", { name: "Forget All" }));
    fireEvent.click(await screen.findByRole("button", { name: "Forget All" }));
    await waitFor(() => expect(forgetHealthPlaces).toHaveBeenLastCalledWith({}));
    expect(await screen.findByText(/No places remembered yet/)).toBeInTheDocument();
  });

  it("keeps every Health Settings window on the saved choice, after a save in another window or a change elsewhere", async () => {
    getAgentCliProviders.mockResolvedValue({ instances: [
      { id: "i-claude", kind: "claude", name: "Anthropic", model: "claude-sonnet-5-5" },
      { id: "i-ollama", kind: "ollama", name: "Ollama (local)", model: "qwen" }] });
    render(<><section aria-label="one"><HealthSettingsBody /></section><section aria-label="two"><HealthSettingsBody /></section></>);
    const one = await within(screen.getByRole("region", { name: "one" })).findByRole("combobox", { name: "Provider account" });
    const two = await within(screen.getByRole("region", { name: "two" })).findByRole("combobox", { name: "Provider account" });
    await waitFor(() => expect(two.querySelectorAll("option")).toHaveLength(3));
    fireEvent.change(one, { target: { value: "i-ollama" } });
    await waitFor(() => expect(two).toHaveValue("i-ollama"));
    // Changed elsewhere (another administrator, or the API): the windows read it again when the page has focus again.
    getHealthSettings.mockResolvedValue({ ...SETTINGS, instance_id: "i-claude" });
    fireEvent.focus(window);
    await waitFor(() => expect(one).toHaveValue("i-claude"));
    expect(two).toHaveValue("i-claude");
  });

  it("lists a model that cannot call tools but does not offer it, as the Health agent calls tools", async () => {
    getAgentCliProviders.mockResolvedValue({ instances: [{ id: "i-claude", kind: "ollama", name: "Ollama", model: "",
      capabilities: { "embed:latest": { tools: false } } }] });
    getAgentCliModels.mockResolvedValue({ models: ["embed:latest", "chat:latest"] });
    render(<HealthSettingsBody />);
    const option = await screen.findByRole("option", { name: "embed:latest (no tool calling)" }) as HTMLOptionElement;
    expect(option.disabled).toBe(true);
    expect((screen.getByRole("option", { name: "chat:latest" }) as HTMLOptionElement).disabled).toBe(false);
  });

  it("offers no places list while the Security Checkup is off", async () => {
    getHealthSettings.mockResolvedValue({ ...SETTINGS, security_enabled: false });
    render(<HealthSettingsBody />);
    await screen.findByRole("combobox", { name: "Provider account" });
    expect(screen.queryByText("Usual Sign-In Places")).toBeNull();
    expect(getHealthPlaces).not.toHaveBeenCalled();
  });

  it("saves a threshold clamped to its range when the field is left", async () => {
    render(<HealthSettingsBody />);
    const empty = await screen.findByRole("spinbutton", { name: "Empty at (%)" });
    fireEvent.change(empty, { target: { value: "80" } });
    fireEvent.blur(empty);
    await waitFor(() => expect(putHealthSettings).toHaveBeenCalledWith({ battery_empty_level: 50 }));
  });
});
