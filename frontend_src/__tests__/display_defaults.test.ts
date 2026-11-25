/** A workspace's windows that show icons and text by default, and how the user's own choice is kept. */
import { describe, expect, it } from "vitest";
import { DisplayStore } from "../shell/dock/display";
import { WORKSPACES } from "../shell/workspaces";

const known = () => true;

describe("default icons and text", () => {
  it("applies with nothing saved, and again after a reset", () => {
    const display = new DisplayStore();
    display.setDefaults(["healthSummary", "healthFindings"]);
    display.restore(undefined, known);
    expect(display.hasLabels("healthSummary")).toBe(true);
    display.setLabels("healthSummary", false);
    display.restore(undefined, known);
    expect(display.hasLabels("healthSummary")).toBe(true);
  });

  it("keeps the user's choice, also when they turned every default off", () => {
    const display = new DisplayStore();
    display.setDefaults(["healthSummary"]);
    display.restore(undefined, known);
    display.setLabels("healthSummary", false);
    const saved = display.snapshot(new Set(["healthSummary"]));
    expect(saved).toEqual({ labels: [] });
    const reloaded = new DisplayStore();
    reloaded.setDefaults(["healthSummary"]);
    reloaded.restore(saved, known);
    expect(reloaded.hasLabels("healthSummary")).toBe(false);
  });

  it("saves nothing extra for a workspace without defaults", () => {
    const display = new DisplayStore();
    display.restore(undefined, known);
    expect(display.snapshot(new Set(["auditLog"]))).toEqual({});
  });

  it("covers every Health window", () => {
    expect([...(WORKSPACES.health.labels ?? [])].sort()).toEqual(WORKSPACES.health.windows.filter((id) => id.startsWith("health") || id === "settingsHealth").sort());
  });
});
