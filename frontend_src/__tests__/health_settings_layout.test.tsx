/**
 * Settings > Health Checkup is laid out as every Settings window is: each setting is a row
 * with its name on the left and its control on the same line at the right, dropdowns and
 * number fields are the shared fixed-width controls (number fields with their own minus and
 * plus), the sections are switches folded under their title, and a threshold saves clamped to its range.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const getHealthSettings = vi.fn();
const putHealthSettings = vi.fn();
const getAgentCliProviders = vi.fn();
const getAgentCliModels = vi.fn();

vi.mock("../api", () => ({
  api: {
    getHealthSettings: (...a: unknown[]) => getHealthSettings(...a),
    putHealthSettings: (...a: unknown[]) => putHealthSettings(...a),
    getAgentCliProviders: (...a: unknown[]) => getAgentCliProviders(...a),
    getAgentCliModels: (...a: unknown[]) => getAgentCliModels(...a),
  },
  currentHass: () => null,
}));

import { HealthSettingsBody } from "../views/HealthView";

const SETTINGS = { battery_high_days: 14, battery_medium_days: 60, battery_empty_level: 10, offline_grace_minutes: 60,
  automation_idle_days: 90, database_window_days: 1, sections: { logs: false }, instance_id: "i-claude", model: "" };

beforeEach(() => {
  for (const fn of [getHealthSettings, putHealthSettings, getAgentCliProviders, getAgentCliModels]) fn.mockReset();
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
      "Offline after (minutes)", "Automation idle after (days)"]) {
      const field = screen.getByRole("spinbutton", { name });
      expect(field.closest(".phx-number")).not.toBeNull();
      expect(field.closest(".toggle-row")).toHaveTextContent(name);
    }
    expect(screen.getByRole("heading", { name: "Batteries" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Other checks" })).toBeInTheDocument();
    const sections = screen.getByText("Sections to scan");
    expect(sections.tagName).toBe("SUMMARY");
    expect(sections.closest("details")).not.toHaveAttribute("open");
    fireEvent.click(sections);
    const logs = screen.getByRole("checkbox", { name: "Logs" });
    expect(logs).not.toBeChecked();
    expect(logs.closest(".toggle-switch")).not.toBeNull();
    expect(logs.closest(".toggle-row")).toHaveTextContent("Logs");
    fireEvent.click(logs);
    await waitFor(() => expect(putHealthSettings).toHaveBeenCalledWith({ sections: { logs: true } }));
  });

  it("saves a threshold clamped to its range when the field is left", async () => {
    render(<HealthSettingsBody />);
    const empty = await screen.findByRole("spinbutton", { name: "Empty at (%)" });
    fireEvent.change(empty, { target: { value: "80" } });
    fireEvent.blur(empty);
    await waitFor(() => expect(putHealthSettings).toHaveBeenCalledWith({ battery_empty_level: 50 }));
  });
});
