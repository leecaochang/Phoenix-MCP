/**
 * The review's text in the panel's language: a report written in another language offers Translate;
 * once translated, its reasons, causes and summary show translated, with who translated them and a
 * Show Original switch; text the server could not check shows as written. Both buttons are Findings
 * tools after Clear Scan Results: on the toolbar in the shell, never in the Summary card.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const getHealthReport = vi.fn();
const translateHealth = vi.fn();

vi.mock("../api", () => ({
  currentHass: () => null,
  ApiError: class extends Error {},
  api: new Proxy({}, {
    get: (_target, name) => (name === "getHealthReport" ? (...a: unknown[]) => getHealthReport(...a)
      : name === "translateHealth" ? (...a: unknown[]) => translateHealth(...a)
        : name === "getHealthGrant" ? async () => ({ active: true, id: "g1", expires_at: "2099-01-01T00:00:00Z", scan: null })
          : name === "getHealthScan" ? async () => ({ running: false, progress: null })
            : async () => ({})),
  }),
}));

import { HealthProvider } from "../shell/health";
import { ToolRegistry, ToolRegistryContext, WindowPlaceContext } from "../shell/tools";
import { HealthFindingsWindow, HealthSummaryWindow } from "../views/HealthView";
import { translatedReport } from "../utils/health_translation";
import type { HealthFinding, HealthReport, HealthTranslation } from "../types";

function finding(ref: string, reason: string): HealthFinding {
  return {
    ref, section: "devices", problem: "device_offline", severity: "high", object_kind: "device", object_id: `dev_${ref}`,
    name: `Device ${ref}`, params: {}, area: null, since: null, evidence: {}, fix: null, manual: null,
    agent_hidden: false, affects: [], ignored: false, new: false, fixable: false, verdict: "real",
    triage: { verdict: "real", reason },
  } as HealthFinding;
}

function report(language: string, translation: HealthTranslation | null = null): HealthReport {
  return {
    scan: { id: "s1", started_at: "2026-11-22T08:00:00Z", finished_at: "2026-11-22T08:00:03Z", started_by: "u1", cancelled: false,
      coverage: {}, excluded: 0, language, triage: { by: "model", causes: [{ refs: ["a", "b"], cause: "Die Bridge startete neu." }] } },
    summary: { text: "x", sent: {}, model: "m", items: { high: [{ text: "Zwei Geräte sind offline.", refs: ["a"] }] } },
    findings: [finding("a", "Offline seit 02:42."), finding("b", "Offline seit 02:43.")], resolved: [], high: 2,
    settings: { battery_high_days: 14, battery_medium_days: 60, battery_empty_level: 10, offline_grace_minutes: 60,
      automation_idle_days: 90, database_window_days: 1, sections: {}, security_enabled: true, instance_id: "", model: "" },
    translation,
  };
}

const translation: HealthTranslation = {
  model: "claude-sonnet-5-5", total: 4, kept: 3,
  texts: { "Offline seit 02:42.": "Offline since 02:42.", "Die Bridge startete neu.": "The bridge restarted.",
    "Zwei Geräte sind offline.": "Two devices are offline." },
};

beforeEach(() => {
  getHealthReport.mockReset();
  translateHealth.mockReset();
  window.sessionStorage.clear();
});

describe("Translating the review", () => {
  it("replaces each translated text and leaves the rest as written", () => {
    const shown = translatedReport(report("de"), translation.texts);
    expect(shown.findings.map((f) => f.triage?.reason)).toEqual(["Offline since 02:42.", "Offline seit 02:43."]);
    expect(shown.scan?.triage?.causes?.[0].cause).toBe("The bridge restarted.");
    expect(shown.summary?.items?.high?.[0].text).toBe("Two devices are offline.");
  });

  it("offers Translate when the review is in another language, and sends it", async () => {
    getHealthReport.mockResolvedValue(report("de"));
    translateHealth.mockResolvedValue({ language: "en", translation });
    render(<HealthProvider enabled active><HealthSummaryWindow /><HealthFindingsWindow /></HealthProvider>);
    expect(await screen.findByText("The review is written in Deutsch.")).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Translate into English" });
    expect(button).toHaveAttribute("data-help", "help.healthTranslate");
    getHealthReport.mockResolvedValue(report("de", translation));
    fireEvent.click(button);
    await waitFor(() => expect(translateHealth).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Translated from Deutsch by claude-sonnet-5-5\./)).toBeInTheDocument();
    expect(screen.getByText(/One note failed the check and is shown as written\./)).toBeInTheDocument();
    expect(screen.getByText("Two devices are offline.")).toBeInTheDocument();
  });

  it("shows the text as written on Show Original, and translated again on a second press", async () => {
    getHealthReport.mockResolvedValue(report("de", translation));
    render(<HealthProvider enabled active><HealthSummaryWindow /><HealthFindingsWindow /></HealthProvider>);
    const original = await screen.findByRole("button", { name: "Show Original" });
    fireEvent.click(original);
    expect(await screen.findByText("Zwei Geräte sind offline.")).toBeInTheDocument();
    expect(screen.getByText("Shown as written, in Deutsch.")).toBeInTheDocument();
    expect(original).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(original);
    expect(await screen.findByText("Two devices are offline.")).toBeInTheDocument();
  });

  it("puts Translate and Show Original after Clear Scan Results on the toolbar, not in the Summary card", async () => {
    getHealthReport.mockResolvedValue(report("de"));
    const registry = new ToolRegistry();
    const tools = () => registry.groupsFor("health", ["healthSummary", "healthFindings"]).flatMap((g) => g.tools.map((tool) => ({ ...tool, group: g.id })));
    const ids = () => tools().filter((tool) => tool.group === "healthAccess").map((tool) => tool.id);
    const { container } = render(
      <ToolRegistryContext.Provider value={registry}>
        <HealthProvider enabled active>
          <WindowPlaceContext.Provider value={{ workspace: "health", window: "healthSummary" }}><HealthSummaryWindow /></WindowPlaceContext.Provider>
          <WindowPlaceContext.Provider value={{ workspace: "health", window: "healthFindings" }}><HealthFindingsWindow /></WindowPlaceContext.Provider>
        </HealthProvider>
      </ToolRegistryContext.Provider>,
    );
    expect(await screen.findByText("The review is written in Deutsch.")).toBeInTheDocument();
    await waitFor(() => expect(ids().slice(-2)).toEqual(["clear", "translate"]));
    expect(tools().filter((tool) => tool.group === "healthScan").map((tool) => tool.id)).toEqual(["rescan"]);
    const translate = () => tools().find((tool) => tool.id === "translate");
    expect(translate()!.label).toBe("Translate into English");
    expect(container.querySelector(".phx-health-summary-card button")).toBeNull();
    getHealthReport.mockResolvedValue(report("de", translation));
    translateHealth.mockResolvedValue({ language: "en", translation });
    translate()!.onSelect!();
    await waitFor(() => expect(ids().slice(-2)).toEqual(["clear", "showOriginal"]));
    expect(tools().find((tool) => tool.id === "showOriginal")!.pressed).toBe(false);
    expect(container.querySelector(".phx-health-summary-card button")).toBeNull();
  });

  it("says nothing when the review is in the panel's language", async () => {
    getHealthReport.mockResolvedValue(report("en"));
    render(<HealthProvider enabled active><HealthSummaryWindow /><HealthFindingsWindow /></HealthProvider>);
    expect(await screen.findByText("Zwei Geräte sind offline.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Translate/ })).toBeNull();
  });
});
