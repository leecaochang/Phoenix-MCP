/**
 * The Health workspace's windows around their shared state: ranked and folded
 * findings, the consent dialog in front of every start of Health access, the
 * prompt Follow Up hands to Agent Chat, findings on devices a guardrail hides
 * kept from the agent, the off switch, and the reviewing model's verdicts: findings judged
 * probably fine fold into one row at the end, never hidden, and an administrator
 * can overrule any verdict.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const getHealthReport = vi.fn();
const getHealthGrant = vi.fn();
const startHealthGrant = vi.fn();
const changeHealthGrant = vi.fn();
const startHealthScan = vi.fn();
const getHealthScan = vi.fn();
const getHealthSeries = vi.fn();
const getHealthNotes = vi.fn();
const getHealthSettings = vi.fn();
const clearHealthResults = vi.fn();
const cancelHealthScan = vi.fn();
const setHealthVerdict = vi.fn();
const clearHealthVerdict = vi.fn();
const queueHealthFix = vi.fn();
const forgetHealthPlaces = vi.fn();
const queueHealthGroupFix = vi.fn();
const getEntityTree = vi.fn();
const getHealthExclusions = vi.fn();
const putHealthExclusions = vi.fn();
const checkHealthFinding = vi.fn();

// No Home Assistant connection unless a test gives one: no brand images, so each item shows its Phoenix icon.
const hassState: { value: unknown } = { value: null };
vi.mock("../api", () => ({
  currentHass: () => hassState.value,
  ApiError: class extends Error {
    messageKey?: string;
    constructor(_status: number, _code: string, message: string, messageKey?: string) { super(message); this.messageKey = messageKey; }
  },
  api: {
    getHealthReport: (...a: unknown[]) => getHealthReport(...a),
    getHealthGrant: (...a: unknown[]) => getHealthGrant(...a),
    startHealthGrant: (...a: unknown[]) => startHealthGrant(...a),
    changeHealthGrant: (...a: unknown[]) => changeHealthGrant(...a),
    startHealthScan: (...a: unknown[]) => startHealthScan(...a),
    getHealthScan: (...a: unknown[]) => getHealthScan(...a),
    getHealthSeries: (...a: unknown[]) => getHealthSeries(...a),
    getHealthNotes: (...a: unknown[]) => getHealthNotes(...a),
    getHealthSettings: (...a: unknown[]) => getHealthSettings(...a),
    clearHealthResults: (...a: unknown[]) => clearHealthResults(...a),
    cancelHealthScan: (...a: unknown[]) => cancelHealthScan(...a),
    setHealthVerdict: (...a: unknown[]) => setHealthVerdict(...a),
    clearHealthVerdict: (...a: unknown[]) => clearHealthVerdict(...a),
    queueHealthFix: (...a: unknown[]) => queueHealthFix(...a),
    forgetHealthPlaces: (...a: unknown[]) => forgetHealthPlaces(...a),
    queueHealthGroupFix: (...a: unknown[]) => queueHealthGroupFix(...a),
    getEntityTree: (...a: unknown[]) => getEntityTree(...a),
    getHealthExclusions: (...a: unknown[]) => getHealthExclusions(...a),
    putHealthExclusions: (...a: unknown[]) => putHealthExclusions(...a),
    checkHealthFinding: (...a: unknown[]) => checkHealthFinding(...a),
  },
}));

import { HealthProvider, useHealth } from "../shell/health";
import { PanelDataContext } from "../shell/PanelData";
import { workspaceEnabled, WORKSPACE_IDS } from "../shell/storage";
import { HealthDetailsWindow, HealthIgnoredWindow, HealthScopeWindow, HealthFindingsWindow, HealthSummaryWindow } from "../views/HealthView";
import { takeHealthPrompt } from "../utils/health_bridge";
import type { HealthFinding, HealthReport, HealthSeverity } from "../types";
import { TableSettingsContext, TableSettingsStore } from "../ui/table/settings";

/** Finding Details' verdict block: the words of its label (verdict, severity) and its problem line. */
function verdictLabel(details: HTMLElement): string[] {
  return [...(details.querySelector(".phx-status-block-label")?.children ?? [])].map((span) => span.textContent ?? "");
}

/** One of Finding Details' labelled parts, by kind: todo (What to Do) or why. */
function part(details: HTMLElement, kind: "todo" | "why"): HTMLElement | null {
  return details.querySelector<HTMLElement>(`.phx-detail-section.is-${kind} .phx-detail-body`);
}

function finding(ref: string, over: Partial<HealthFinding> = {}): HealthFinding {
  return {
    ref, section: "devices", problem: "device_offline", severity: "medium", object_kind: "device", object_id: `dev_${ref}`,
    name: `Device ${ref}`, params: {}, area: null, since: null, evidence: {}, fix: null, manual: null,
    agent_hidden: false, affects: [], ignored: false, new: false, fixable: false, ...over,
  };
}

const SETTINGS = { battery_high_days: 14, battery_medium_days: 60, battery_empty_level: 10, offline_grace_minutes: 60,
  automation_idle_days: 90, database_window_days: 1, sections: {}, security_enabled: true, instance_id: "", model: "" };

function report(findings: HealthFinding[]): HealthReport {
  return {
    scan: { id: "s1", started_at: "2026-11-22T08:00:00Z", finished_at: "2026-11-22T08:00:03Z", started_by: "u1", cancelled: false, coverage: {}, excluded: 0 },
    findings, resolved: [], high: findings.filter((f) => f.severity === "high" && !f.ignored).length, settings: SETTINGS,
  };
}

const NO_GRANT = { active: false, id: null, expires_at: null, scan: null };
// Access with most of its hour left, so a Follow Up goes ahead under it.
const GRANT = { active: true, id: "health_abc", expires_at: new Date(Date.now() + 50 * 60_000).toISOString(), scan: null };

function Badge() {
  return <output aria-label="badge">{useHealth()?.highCount}</output>;
}

function renderHealth(enabled = true) {
  return render(
    <HealthProvider enabled={enabled} active>
      <Badge />
      <section aria-label="Summary window"><HealthSummaryWindow /></section>
      <section aria-label="Findings"><HealthFindingsWindow /></section>
      <section aria-label="Details"><HealthDetailsWindow /></section>
    </HealthProvider>,
  );
}
const area = (name: string) => screen.getByRole("region", { name });
const rows = () => [...area("Findings").querySelectorAll<HTMLElement>("tbody tr[data-row]")];

beforeEach(() => {
  for (const fn of [getHealthReport, getHealthGrant, startHealthGrant, changeHealthGrant, startHealthScan, getHealthScan, getHealthSeries, getHealthSettings, setHealthVerdict, clearHealthVerdict, clearHealthResults, cancelHealthScan, queueHealthFix, queueHealthGroupFix, forgetHealthPlaces, getEntityTree, getHealthExclusions, putHealthExclusions]) fn.mockReset();
  clearHealthResults.mockResolvedValue({ cleared: true });
  cancelHealthScan.mockResolvedValue({ cancelled: true });
  setHealthVerdict.mockResolvedValue({});
  clearHealthVerdict.mockResolvedValue({});
  getHealthSettings.mockResolvedValue({ ...SETTINGS });
  getHealthGrant.mockResolvedValue(NO_GRANT);
  getHealthSeries.mockResolvedValue({ ref: "x", points: [], projection: [] });
  getHealthNotes.mockResolvedValue({ ref: "x" });
  startHealthScan.mockResolvedValue({ running: true, progress: null });
  getHealthScan.mockResolvedValue({ running: false, progress: null });
  takeHealthPrompt();
  window.sessionStorage.clear();
  hassState.value = null;
});

afterEach(() => { vi.restoreAllMocks(); });

describe("Health workspace", () => {
  it("lists findings most serious first, hides ignored ones, and folds more than eight of one kind into one row", async () => {
    const stats = Array.from({ length: 9 }, (_, i) => finding(`st${i}`, { section: "statistics", problem: "statistic_no_state", severity: "low", name: `sensor ${i}` }));
    getHealthReport.mockResolvedValue(report([
      finding("low1", { severity: "low", name: "Quiet plug" }),
      finding("hi1", { severity: "high", name: "Front door lock" }),
      finding("ign", { severity: "high", name: "Ignored hub", ignored: true }),
      ...stats,
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(rows()[0]).toHaveTextContent("Front door lock");
    expect(area("Findings")).not.toHaveTextContent("Ignored hub");
    expect(area("Findings")).toHaveTextContent("Nine findings");
    expect(screen.getByRole("status", { name: "badge" })).toHaveTextContent("1");

    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Nine findings"))!).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(within(details).getByRole("button", { name: "Follow Up on All 9" })).toBeInTheDocument());
    // Details explains the group and names no member; the row in Findings opens to show each one.
    expect(details).toHaveTextContent("All nine findings have the same issue. Select Follow Up on All 9 to act on them together, or expand this row to review each finding individually.");
    expect(within(details).queryByRole("button", { name: "sensor 3" })).toBeNull();
    expect(rows()).toHaveLength(3);
    const group = rows().find((r) => r.textContent?.includes("Nine findings"))!;
    expect(group).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(within(group).getByRole("button", { name: "Expand nine findings" }));
    await waitFor(() => expect(rows()).toHaveLength(12));
    expect(rows().find((r) => r.textContent?.includes("Nine findings"))).toHaveAttribute("aria-expanded", "true");
    // Members sort by name under their row, and each is chosen on its own.
    const members = rows().filter((r) => r.classList.contains("is-child"));
    expect(members.map((r) => r.getAttribute("aria-level"))).toEqual(Array(9).fill("2"));
    expect(members[0]).toHaveTextContent("sensor 0");
    fireEvent.click(within(members[3]).getAllByRole("cell")[1]);
    expect(within(details).getByRole("heading", { name: "sensor 3" })).toBeInTheDocument();
    // Left from a member goes back to its row; Left again folds it.
    fireEvent.keyDown(rows().find((r) => r.textContent?.includes("sensor 3"))!, { key: "ArrowLeft" });
    await waitFor(() => expect(details).toHaveTextContent("All nine findings have the same issue"));
    fireEvent.keyDown(rows().find((r) => r.textContent?.includes("Nine findings"))!, { key: "ArrowLeft" });
    await waitFor(() => expect(rows()).toHaveLength(3));
  });

  it("shows 100 rows at a time, with how many show and Load More, only when the list is longer", async () => {
    // A problem of its own each, so no two fold into one row.
    const many = Array.from({ length: 150 }, (_, i) => finding(`m${i}`, { problem: `problem_${i}`, name: `Device ${String(i).padStart(3, "0")}` }));
    getHealthReport.mockResolvedValue(report(many));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(100));
    expect(area("Findings")).toHaveTextContent("Showing 100 of 150");
    fireEvent.click(within(area("Findings")).getByRole("button", { name: "Load More" }));
    await waitFor(() => expect(rows()).toHaveLength(150));
    expect(area("Findings")).toHaveTextContent("Showing 150 of 150");
    expect(within(area("Findings")).queryByRole("button", { name: "Load More" })).toBeNull();
  });

  it("leaves out the footer when every row fits on one page", async () => {
    getHealthReport.mockResolvedValue(report([finding("one"), finding("two", { problem: "battery_low" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(area("Findings")).not.toHaveTextContent(/Showing/);
  });

  it("says what removing a left-over entity does under What to Do, once", async () => {
    getHealthReport.mockResolvedValue(report([finding("lo", { section: "devices", problem: "entity_left_over", severity: "low",
      object_kind: "entity", object_id: "sensor.gbeacon_distance", name: "GBeacon F5D0 Estimated distance", verdict: "real", verdict_by: "model",
      triage: { verdict: "real" }, fixable: true, fix: { kind: "entity_remove", tool: "remove_entity", target: "sensor.gbeacon_distance" } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details.querySelector(".phx-status-block-headline")).toHaveTextContent("Its integration no longer provides this entity"));
    expect(details.querySelector(".phx-detail-head .is-attention")).toHaveTextContent("Needs Attention");
    expect(verdictLabel(details)).toEqual(["Low"]);
    expect(part(details, "todo")).toHaveTextContent("Removing this left-over entity deletes its registry entry, and this can't be undone.");
    expect(details.textContent?.match(/Removing this left-over entity/g)).toHaveLength(1);
  });

  it("removes a whole group of left-over entities under one approval, and offers its Review", async () => {
    const leftOvers = Array.from({ length: 10 }, (_, i) => finding(`lo${i}`, {
      section: "devices", problem: "entity_left_over", severity: "low", name: `old sensor ${i}`, fixable: true,
      fix: { kind: "entity_remove", tool: "delete_entity", target: `sensor.old_${i}` } }));
    getHealthReport.mockResolvedValue(report(leftOvers));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthGroupFix.mockResolvedValue({ queued: [{ outcome: "pending_approval", approval_id: "appr_9", count: 10 }] });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const remove = await waitFor(() => within(details).getByRole("button", { name: "Remove All 10" }));
    fireEvent.click(remove);
    await waitFor(() => expect(queueHealthGroupFix).toHaveBeenCalledWith(leftOvers.map((f) => f.ref)));
    await waitFor(() => expect(details).toHaveTextContent("Waiting for your approval in Approvals."));
    expect(within(details).getByRole("button", { name: "Remove All 10" })).toBeDisabled();
    const pushed = vi.spyOn(window.history, "pushState");
    fireEvent.click(within(details).getByRole("button", { name: "Review" }));
    expect(pushed).toHaveBeenCalledWith(null, "", "/phoenix-mcp/approvals/appr_9");
    // One of them on its own offers the single removal, not the agent.
    fireEvent.keyDown(rows()[0], { key: "ArrowRight" });
    await waitFor(() => expect(rows()).toHaveLength(11));
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("old sensor 2"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(within(details).getByRole("button", { name: "Remove" })).toBeInTheDocument());
    expect(within(details).queryByRole("button", { name: /Follow Up/ })).toBeNull();
  });

  it("sets suggested areas only for the devices with one clear suggestion", async () => {
    const devices = Array.from({ length: 10 }, (_, i) => finding(`na${i}`, {
      section: "tidy", problem: "device_no_area", severity: "low", name: `plug ${i}`, fixable: true,
      fix: { kind: "device_area", tool: "set_device", target: `dev${i}`, ...(i < 6 ? { suggested: "kitchen" } : {}) } }));
    getHealthReport.mockResolvedValue(report(devices));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthGroupFix.mockResolvedValue({ queued: [{ outcome: "pending_approval", approval_id: "appr_a", count: 6 }] });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    fireEvent.click(await waitFor(() => within(details).getByRole("button", { name: "Set Suggested Areas (6)" })));
    await waitFor(() => expect(queueHealthGroupFix).toHaveBeenCalledWith(devices.slice(0, 6).map((f) => f.ref)));
    await waitFor(() => expect(details).toHaveTextContent("Waiting for your approval in Approvals."));
  });

  it("asks for consent before Check Again without Health access, then checks the finding under the new grant", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock" })]));
    startHealthGrant.mockResolvedValue(GRANT);
    checkHealthFinding.mockResolvedValue({ ref: "hi1", status: "fixed" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(await within(area("Details")).findByRole("button", { name: "Check Again" }));
    const dialog = await screen.findByRole("dialog", { name: "Start Health access?" });
    expect(checkHealthFinding).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Start Health Access" }));
    await waitFor(() => expect(checkHealthFinding).toHaveBeenCalledWith("hi1"));
    expect(startHealthGrant).toHaveBeenCalledTimes(1);
  });

  it("asks for consent before Follow Up, then sends the question under the new grant in the same step", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock", fixable: true, fix: { kind: "reload", tool: "reload_integration", target: "e1" } })]));
    startHealthGrant.mockResolvedValue(GRANT);
    getHealthSettings.mockResolvedValue({ ...SETTINGS, instance_id: "i-claude", model: "claude-sonnet-5-5" });
    const opened = vi.fn();
    window.addEventListener("phx-open-agentcli", opened);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(within(area("Details")).getByRole("button", { name: "Follow Up" }));

    const dialog = await screen.findByRole("dialog", { name: "Follow up with the Health agent?" });
    expect(startHealthGrant).not.toHaveBeenCalled();
    expect(takeHealthPrompt()).toBeNull();
    // Agreeing starts access, closes the dialog and opens Agent Chat with the question: no second click.
    fireEvent.click(within(dialog).getByRole("button", { name: "Follow Up" }));
    await waitFor(() => expect(startHealthGrant).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(opened).toHaveBeenCalledTimes(1));
    window.removeEventListener("phx-open-agentcli", opened);
    const prompt = takeHealthPrompt();
    // The prompt names only the access: the chat reads the Health model from Settings itself.
    expect(prompt).toEqual({ grantId: "health_abc", text: prompt!.text });
    expect(prompt!.text).toContain("Front door lock (hi1)");
  });

  it("hides the last results while scanning, cancels with the large heart button, and moves the scan and access actions to the toolbar", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock" })]));
    getHealthGrant.mockResolvedValue({ ...GRANT, scan: { id: "s2", grant_id: "health_abc", started_by: "u1", started_at: "2026-11-22T08:00:00Z",
      status: "running", sections: { integrations: "done", devices: "running", logs: "waiting" } } });
    getHealthScan.mockResolvedValue({ running: true, progress: { id: "s2", grant_id: "health_abc", started_by: "u1", started_at: "2026-11-22T08:00:00Z",
      status: "running", sections: { integrations: "done", devices: "running", logs: "waiting" } } });
    renderHealth();
    const summary = area("Summary window");
    const heart = await within(summary).findByRole("button", { name: "Scanning now... (Select to cancel)" });
    expect(heart).toHaveClass("phx-health-scan-button", "is-scanning");
    expect(heart.querySelector(".phx-pulsing-heart-trace")).not.toBeNull();
    expect(summary.querySelector(".spinner")).toBeNull();
    expect(summary.querySelector(".phx-health-progress-running svg")).not.toBeNull();
    expect(summary.querySelector(".phx-health-progress-done svg")).not.toBeNull();
    expect(summary).not.toHaveTextContent("No Health scan yet");
    expect(summary).toHaveTextContent("Health access statusOn until");
    expect(summary).not.toHaveTextContent("Front door lock");
    expect(area("Findings")).toHaveTextContent("Scanning now. The results appear when the scan finishes.");
    expect(summary.querySelector(".phx-window-toolbar")).toBeNull();
    expect(within(summary).getByRole("button", { name: "Rescan the Home" })).toBeDisabled();
    fireEvent.click(heart);
    // The button says it is cancelling at once, and keeps saying so until the scan is wrapped up.
    expect(within(summary).getByRole("button", { name: "Cancelling..." })).toBeDisabled();
    await waitFor(() => expect(cancelHealthScan).toHaveBeenCalled());
    expect(within(summary).getByRole("button", { name: "Cancelling..." })).toBeInTheDocument();
    // Cancelling also ends Health access, so the access state is read again.
    await waitFor(() => expect(getHealthGrant.mock.calls.length).toBeGreaterThan(1));
  });

  it("welcomes a home with no scan with one large Scan the Home button and no toolbar", async () => {
    getHealthReport.mockResolvedValue({ ...report([]), scan: null });
    renderHealth();
    const summary = area("Summary window");
    await waitFor(() => expect(summary).toHaveTextContent("No Health scan yet"));
    expect(summary).toHaveTextContent("Select Scan the Home to check this home for problems.");
    expect(summary.querySelector(".phx-window-toolbar")).toBeNull();
    expect(summary.querySelector(".phx-health-status")).toBeNull();
    const scan = within(summary).getByRole("button", { name: "Scan the Home" });
    expect(scan).toHaveClass("phx-health-scan-button");
    expect(within(summary).queryByRole("button", { name: "Clear Scan Results" })).toBeNull();
  });

  it("shows Health access, the last scan and a tile per severity once a scan exists", async () => {
    getHealthReport.mockResolvedValue({ ...report([finding("hi1", { severity: "high" }), finding("me1", { severity: "medium" })]),
      failure: { reason: "rate_limit", at: "2026-11-22T09:00:00Z" } });
    renderHealth();
    const summary = area("Summary window");
    await waitFor(() => expect(summary.querySelectorAll(".phx-health-tile")).toHaveLength(3));
    expect(summary).toHaveTextContent("Health access statusOff");
    expect(summary).toHaveTextContent("Last scan");
    // The last finished scan stays; why the newest one stopped is its own line.
    expect(summary.querySelector(".phx-health-failure")).toHaveTextContent("Scan failedThe provider is limiting requests. Try again later, or choose another provider account in Health Settings.");
    const tiles = [...summary.querySelectorAll(".phx-health-tile")].map((tile) => `${tile.textContent}${tile.classList.contains("is-zero") ? " zero" : ""}`);
    expect(tiles).toEqual(["1High", "1Medium", "0Low zero"]);
    // Rescan the Home is a toolbar tool, drawn in the window here, where there is no workspace toolbar.
    expect(within(summary).getByRole("button", { name: "Rescan the Home" })).toBeInTheDocument();
    expect(summary.querySelector(".phx-window-toolbar")).toBeNull();
    const findingsTools = [...area("Findings").querySelectorAll(".phx-window-actions button")].map((b) => b.getAttribute("aria-label") ?? b.textContent);
    expect(findingsTools.slice(-1)).toEqual(["Clear Scan Results"]);
    expect(findingsTools).not.toContain("Extend Health Access");
  });

  it("shows only a tile's findings in Findings when you select the tile, and Probably fine apart", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("hi1", { severity: "high", name: "Lock" }), finding("me1", { severity: "medium", name: "Plug" }),
      finding("hi2", { severity: "high", name: "Oven sensor", verdict: "expected" }),
    ]));
    renderHealth();
    const summary = area("Summary window");
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(within(summary).getByRole("button", { name: /0\s*Low/ })).toBeDisabled();
    fireEvent.click(within(summary).getByRole("button", { name: /1\s*High/ }));
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Lock");
    expect(within(area("Findings")).getByRole("combobox", { name: "Severity" })).toHaveValue("high");
    fireEvent.click(within(summary).getByRole("button", { name: /1\s*Probably Fine/ }));
    await waitFor(() => expect(within(area("Findings")).getByRole("combobox", { name: "Severity" })).toHaveValue("fine"));
    expect(rows()).toHaveLength(1);
    expect(rows()[0]).toHaveTextContent("Probably Fine");
    // The tile that is on turns the filter off again.
    const fineTile = within(summary).getByRole("button", { name: /1\s*Probably Fine/ });
    expect(fineTile).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(fineTile);
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(within(area("Findings")).getByRole("combobox", { name: "Severity" })).toHaveValue("");
    expect(fineTile).toHaveAttribute("aria-pressed", "false");
  });

  it("offers to extend and end Health access only while it runs, after the window's other tools", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high" })]));
    getHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await waitFor(() => expect(within(area("Findings")).getByRole("button", { name: "End Health Access" })).toBeInTheDocument());
    const names = [...area("Findings").querySelectorAll(".phx-window-actions button")].map((b) => b.getAttribute("aria-label") ?? b.textContent);
    expect(names.slice(-4)).toEqual(["Health Settings", "Extend Health Access", "End Health Access", "Clear Scan Results"]);
  });

  it("offers Re-open Access once access ended, Ignored Findings only when something is ignored, and no Select", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high" })]));
    startHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await waitFor(() => expect(within(area("Findings")).getByRole("button", { name: "Re-open Access" })).toBeInTheDocument());
    const names = [...area("Findings").querySelectorAll(".phx-window-actions button")].map((b) => b.getAttribute("aria-label") ?? b.textContent);
    expect(names).toEqual(["Filters", "Export", "Checkup Scope", "Health Settings", "Re-open Access", "Clear Scan Results"]);
    // Re-opening asks for consent, then starts access alone: no scan.
    fireEvent.click(within(area("Findings")).getByRole("button", { name: "Re-open Access" }));
    const dialog = await screen.findByRole("dialog", { name: "Start Health access?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Start Health Access" }));
    await waitFor(() => expect(startHealthGrant).toHaveBeenCalledTimes(1));
    expect(startHealthScan).not.toHaveBeenCalled();
  });

  it("shows Ignored Findings once a finding is ignored, before any scan", async () => {
    getHealthReport.mockResolvedValue({ ...report([finding("ig1", { ignored: true })]), scan: null });
    renderHealth();
    await waitFor(() => expect(within(area("Findings")).getByRole("button", { name: "Ignored Findings" })).toBeInTheDocument());
    expect(within(area("Findings")).queryByRole("button", { name: "Re-open Access" })).toBeNull();
  });

  it("adds an entity ID pattern the server keeps and removes it again", async () => {
    getEntityTree.mockResolvedValue({});
    getHealthExclusions.mockResolvedValue({ areas: [], labels: [], integrations: [], devices: [], entities: [], patterns: [] });
    putHealthExclusions.mockImplementation(async (next) => next);
    render(<HealthScopeWindow />);
    const field = await screen.findByRole("textbox", { name: "Entity ID patterns" });
    const add = screen.getByRole("button", { name: "Add Pattern" });
    // Not an entity ID pattern: no wildcard.
    fireEvent.change(field, { target: { value: "sensor.docker" } });
    expect(add).toBeDisabled();
    fireEvent.change(field, { target: { value: " Sensor.Docker_* " } });
    fireEvent.click(add);
    await waitFor(() => expect(putHealthExclusions).toHaveBeenLastCalledWith(expect.objectContaining({ patterns: ["sensor.docker_*"] })));
    const remove = await screen.findByRole("button", { name: "Remove sensor.docker_*" });
    fireEvent.click(remove);
    await waitFor(() => expect(putHealthExclusions).toHaveBeenLastCalledWith(expect.objectContaining({ patterns: [] })));
  });

  it("lists a long home a page at a time, with Load More for the rest", async () => {
    const entity_details = Object.fromEntries(Array.from({ length: 250 }, (_, i) => {
      const id = `sensor.s${String(i).padStart(3, "0")}`;
      return [id, { entity_id: id, friendly_name: `Sensor ${String(i).padStart(3, "0")}`, labels: [] }];
    }));
    getEntityTree.mockResolvedValue({ sensor: { devices: {}, entity_details } });
    getHealthExclusions.mockResolvedValue({ areas: [], labels: [], integrations: [], devices: [], entities: [] });
    render(<HealthScopeWindow />);
    const items = () => document.querySelectorAll(".phx-health-scope-list .toggle-row").length;
    await waitFor(() => expect(items()).toBe(200));
    const more = screen.getByRole("button", { name: "Load More" });
    expect(more).toHaveAttribute("data-help-text", "Show the next 50 items in this list.");
    fireEvent.click(more);
    expect(items()).toBe(250);
    expect(screen.queryByRole("button", { name: "Load More" })).toBeNull();
    // A new search starts again from the first page.
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "sensor" } });
    await waitFor(() => expect(items()).toBe(200));
  });

  it("starts Checkup Scope on All, where one search finds every kind, and a switch turned off leaves its item out", async () => {
    getEntityTree.mockResolvedValue({ light: {
      devices: { d1: { device_id: "d1", name: "Kitchen Lamp", area_id: "kitchen", area_name: "Kitchen" } },
      entity_details: { "light.kitchen": { entity_id: "light.kitchen", friendly_name: "Kitchen Light", area_id: "kitchen", area_name: "Kitchen", labels: [] },
        "light.bath_fan": { entity_id: "light.bath_fan", friendly_name: "Bathroom Fan", labels: [] } },
    } });
    getHealthExclusions.mockResolvedValue({ areas: [], labels: [], integrations: [], devices: ["d1"], entities: [] });
    putHealthExclusions.mockImplementation(async (next) => next);
    render(<HealthScopeWindow />);
    const kind = await screen.findByRole("combobox", { name: "Show" });
    expect(kind).toHaveValue("all");
    // All, then the two states (Disabled counts what the scan skips), then each kind.
    expect([...kind.querySelectorAll("option")].map((o) => o.textContent)).toEqual(
      ["All", "Enabled", "Disabled (1)", "Areas", "Labels", "Integrations", "Devices", "Entities"]);
    const rowsShown = () => [...document.querySelectorAll(".phx-health-scope-list .toggle-row")]
      .map((row) => [...row.querySelectorAll("span")].filter((span) => !span.children.length && span.textContent).map((span) => span.textContent).slice(0, 2).join(" / "));
    // Every kind together in one alphabetical list, never grouped by kind; each row names its kind.
    await waitFor(() => expect(rowsShown()).toEqual(["Bathroom Fan (light.bath_fan) / Entity", "Kitchen / Area", "Kitchen Lamp / Device",
      "Kitchen Light (light.kitchen) / Entity"]));
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "kitchen" } });
    expect(rowsShown()).toEqual(["Kitchen / Area", "Kitchen Lamp / Device", "Kitchen Light (light.kitchen) / Entity"]);
    // On while the checkup looks at it: the excluded device's switch is off, the others on.
    expect(screen.getByRole("checkbox", { name: "Kitchen Lamp" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Kitchen" })).toBeChecked();
    fireEvent.change(kind, { target: { value: "disabled" } });
    expect(rowsShown()).toEqual(["Kitchen Lamp / Device"]);
    fireEvent.change(kind, { target: { value: "enabled" } });
    expect(rowsShown()).toEqual(["Kitchen / Area", "Kitchen Light (light.kitchen) / Entity"]);
    // Turning a switch off excludes its item; turning one on includes it again.
    fireEvent.click(screen.getByRole("checkbox", { name: "Kitchen" }));
    await waitFor(() => expect(putHealthExclusions).toHaveBeenCalledWith(expect.objectContaining({ areas: ["kitchen"], devices: ["d1"] })));
    fireEvent.change(kind, { target: { value: "all" } });
    fireEvent.click(await screen.findByRole("checkbox", { name: "Kitchen Lamp" }));
    await waitFor(() => expect(putHealthExclusions).toHaveBeenLastCalledWith(expect.objectContaining({ areas: ["kitchen"], devices: [] })));
    // With nothing switched off, Disabled carries no count.
    fireEvent.click(await screen.findByRole("checkbox", { name: "Kitchen" }));
    await waitFor(() => expect(kind.querySelector('option[value="disabled"]')).toHaveTextContent(/^Disabled$/));
  });

  it("shows how far the model's review is, and asks for patience while it runs", async () => {
    getHealthReport.mockResolvedValue(report([]));
    const progress = { id: "s3", grant_id: "health_abc", started_by: "u1", started_at: "2026-11-22T08:00:00Z",
      status: "summarizing", review: 60, sections: { integrations: "done" } };
    getHealthGrant.mockResolvedValue({ ...GRANT, scan: progress });
    getHealthScan.mockResolvedValue({ running: true, progress });
    renderHealth();
    const summary = area("Summary window");
    expect(await within(summary).findByRole("button", { name: "Analyzing (60%) (Select to cancel)" })).toBeInTheDocument();
    // One sentence on each line.
    const patience = summary.querySelector(".phx-health-scan-patience")!;
    expect(patience.innerHTML).toBe("This might take several minutes.<br>Thanks for waiting.");
  });

  it("moves the review's percentage with time while one long call runs, and keeps creeping once its time is up", async () => {
    getHealthReport.mockResolvedValue(report([]));
    const started = new Date(Date.now() - 120_000).toISOString();
    const progress = { id: "s4", grant_id: "health_abc", started_by: "u1", started_at: started,
      status: "summarizing", review: 0, review_started: started, review_expected: 240, sections: {} };
    getHealthGrant.mockResolvedValue({ ...GRANT, scan: progress });
    getHealthScan.mockResolvedValue({ running: true, progress });
    renderHealth();
    expect(await within(area("Summary window")).findByRole("button", { name: /^Analyzing \(45%\)/ })).toBeInTheDocument();
    // Twice the time this model took last time: past 90%, still short of the end.
    const late = { ...progress, review_expected: 60 };
    getHealthScan.mockResolvedValue({ running: true, progress: late });
    expect(await within(area("Summary window")).findByRole("button", { name: /^Analyzing \(95%\)/ }, { timeout: 4000 })).toBeInTheDocument();
  });

  it("opens an automation's editor, or its list searched for it when Home Assistant gives no id", async () => {
    getHealthReport.mockResolvedValue(report([finding("a1", { section: "automations", problem: "automation_idle", severity: "low",
      object_kind: "automation", object_id: "automation.porch_lights", name: "Porch lights", params: { days: 120 } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(await within(area("Details")).findByRole("button", { name: "View in Home Assistant" }));
    // No Home Assistant states here, so no config id: the automation list, searched for it.
    expect(`${window.location.pathname}${window.location.search}`).toBe("/config/automation/dashboard?search=automation.porch_lights");
    window.history.pushState(null, "", "/");
  });

  it("keeps a reason given to a whole folded row on that row, never on one finding opened from it", async () => {
    const reason = "These 10 leftover entities are unavailable.";
    getHealthReport.mockResolvedValue(report([
      ...Array.from({ length: 9 }, (_, i) => finding(`lo${i}`, { section: "devices", problem: "entity_left_over", severity: "low",
        name: `Old ${i}`, verdict: "real", verdict_by: "model", triage: { verdict: "real", reason, group: true } })),
      // An older scan, from before the review marked group reasons: the same words still tell.
      finding("lo9", { section: "devices", problem: "entity_left_over", severity: "low", name: "Old 9", verdict: "real",
        verdict_by: "model", triage: { verdict: "real", reason } }),
      finding("own", { severity: "high", name: "Front door", verdict: "real", verdict_by: "model", triage: { verdict: "real", reason: "A lock offline." } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    const group = rows().find((r) => r.textContent?.includes("10 findings"))!;
    fireEvent.click(within(group).getAllByRole("cell")[1]);
    await waitFor(() => expect(part(details, "why")).toHaveTextContent(reason));
    expect(details.querySelector(".phx-detail-head .is-attention")).toHaveTextContent("Needs Attention");
    // Each finding of the row is listed beside it, to open here.
    expect(within(details).getByRole("link", { name: "Old 3" })).toBeInTheDocument();
    fireEvent.click(within(group).getByRole("button", { name: "Expand 10 findings" }));
    for (const name of ["Old 3", "Old 9"]) {
      fireEvent.click(within(await waitFor(() => rows().find((r) => r.textContent?.includes(name))!)).getAllByRole("cell")[1]);
      await waitFor(() => expect(within(details).getByRole("heading", { name })).toBeInTheDocument());
      expect(details).toHaveTextContent("Needs Attention");
      expect(details).not.toHaveTextContent(reason);
    }
    // A finding judged on its own keeps its reason.
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    await waitFor(() => expect(part(details, "why")).toHaveTextContent("A lock offline."));
  });

  it("describes a folded row in general when its findings differ, never by one finding's numbers", async () => {
    getHealthReport.mockResolvedValue(report(Array.from({ length: 10 }, (_, i) => finding(`ref${i}`, {
      section: "references", problem: "references_broken", severity: "low", name: `Holder ${i}`, params: { count: i + 1 } }))));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Points at entities that are missing");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details.querySelector(".phx-status-block-headline")).toHaveTextContent("Points at entities that are missing"));
    expect(details.querySelector(".phx-health-finding-text")).not.toHaveTextContent(/References \w+ missing/);
    // Each finding still says its own number once the row opens.
    fireEvent.click(within(rows()[0]).getByRole("button", { name: "Expand 10 findings" }));
    await waitFor(() => expect(rows()).toHaveLength(11));
    expect(rows().find((r) => r.textContent?.includes("Holder 2"))).toHaveTextContent("References three missing entities");
  });

  it("heads a finding with its icon, its name linked into Home Assistant, and a copy button", async () => {
    // Home Assistant's own icon element, as the page around the panel defines it.
    if (!customElements.get("ha-icon")) customElements.define("ha-icon", class extends HTMLElement { icon = ""; });
    getHealthReport.mockResolvedValue(report([finding("a1", { section: "automations", problem: "automation_idle", severity: "low",
      object_kind: "automation", object_id: "porch_lights_id", name: "Porch lights", params: { days: 120 } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const heading = await within(area("Details")).findByRole("heading", { name: "Porch lights" });
    // No state to draw it from, so Home Assistant's icon for an automation.
    const icon = heading.querySelector<HTMLElement & { icon?: string }>(".phx-item-icon ha-icon");
    expect(icon?.icon).toBe("mdi:robot");
    expect(within(heading).getByRole("link", { name: "Porch lights" })).toHaveAttribute("href", "/config/automation/dashboard?search=porch_lights_id");
    expect(within(heading).getByRole("button", { name: "Copy ID" })).toBeInTheDocument();
  });

  it("lists runs and added integrations as a grid, and labels a step to take as the recommended action", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("rs", { section: "access", problem: "restarts", severity: "medium", object_kind: "system", object_id: "restarts",
        name: "Home Assistant", params: { count: 3, days: 7 }, manual: "open_in_ha", evidence: { runs: [
          { start: "2026-11-26T10:43:46+00:00", end: null, crashed: false },
          { start: "2026-11-24T12:05:00+00:00", end: "2026-11-24T12:11:00+00:00", crashed: true },
          { start: "2026-11-23T14:38:24+00:00", end: "2026-11-24T12:04:00+00:00", crashed: false }] } }),
      finding("ia", { section: "access", problem: "integrations_added", severity: "low", object_kind: "system", object_id: "integrations_added",
        name: "Home Assistant", params: { count: 1, days: 30 }, manual: "review_integrations",
        evidence: { integrations: [{ name: "Hue bridge", domain: "hue", custom: true, added: "2026-11-23T09:00:00+00:00" }] } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("started"))!).getAllByRole("cell")[1]);
    const runs = await within(details).findByRole("table", { name: "Home Assistant runs" });
    // The panel's own table: named columns, sortable, under the header row.
    expect(within(runs).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Status", "Time"]);
    const cells = within(runs).getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell")[0].textContent);
    expect(cells).toEqual(["Still running", "Ended in a crash", "Ended normally"]);
    // The toolbar's View in Home Assistant says what "Open it in Home Assistant" would.
    expect(details).not.toHaveTextContent("Open it in Home Assistant");
    expect(part(details, "todo")).toBeNull();

    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Integrations added"))!).getAllByRole("cell")[1]);
    const added = await within(details).findByRole("table", { name: "Integrations" });
    expect(within(added).getAllByRole("cell")[0]).toHaveTextContent("Hue bridge (hue)Custom");
    expect(part(details, "todo")).toHaveTextContent(/^Check that each integration/);
  });

  it("says an update seen under a day ago is available, then how long it has waited, and shows its release notes", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("fw", { section: "updates", problem: "firmware_pending", severity: "low", object_kind: "entity",
        object_id: "update.coordinator_core_firmware", name: "Coordinator core firmware", params: { latest: "v3.4.6", days: 0, hours: 0.34 } }),
      finding("up", { section: "updates", problem: "update_pending", severity: "low", object_kind: "entity",
        object_id: "update.hacs", name: "HACS", params: { latest: "2.1", days: 0, hours: 5.5 } }),
      finding("old", { section: "updates", problem: "update_pending", severity: "low", object_kind: "entity",
        object_id: "update.esphome", name: "ESPHome", params: { latest: "2026.11", days: 3 } }),
    ]));
    getHealthNotes.mockResolvedValue({ ref: "fw", notes: "### v3.4.6\n\n- [v3.4.5.dev0](https://example.com/log)",
      messages: [{ severity: "warning", message: "Keep the coordinator powered." }] });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(3));
    const text = rows().map((r) => r.textContent).join("|");
    // Under a day it is only available: its age counts from when Phoenix first saw it. Then days; a scan
    // from before kept whole days only.
    expect(text).toContain("Firmware v3.4.6 available");
    expect(text).toContain("Update 2.1 available");
    expect(text).toContain("Update 2026.11 waiting for three days");
    expect(text).not.toMatch(/0 days/);
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Coordinator core"))!).getAllByRole("cell")[1]);
    const link = await within(details).findByRole("link", { name: "v3.4.5.dev0" });
    expect(link).toHaveAttribute("href", "https://example.com/log");
    expect(details).toHaveTextContent("Release notes");
    expect(details).toHaveTextContent("Keep the coordinator powered.");
    expect(getHealthNotes).toHaveBeenCalledWith("fw");
  });

  it("gives the background of a problem whose cause isn't in its text, and counts unused www files", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("wu", { section: "exposure", problem: "exposure_www_unused", severity: "low", object_kind: "file",
        object_id: "www:audio", name: "/local/audio/", params: { file_count: 2 }, manual: "move_unused_www_files",
        evidence: { files: ["/local/audio/chime.mp3", "/local/audio/red_alert.mp3"] } }),
      finding("ua", { section: "access", problem: "user_added", severity: "low", object_kind: "user",
        object_id: "u1", name: "Bob", manual: "open_in_ha" }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("/local/audio/"))!).getAllByRole("cell")[1]);
    await within(details).findByText("/local/audio/chime.mp3");
    expect(details).toHaveTextContent("Holds two files that nothing in Home Assistant links to and that anyone can download without signing in");
    // With nothing said of this finding alone, the background stands as Why, unfolded.
    expect(part(details, "why")).toHaveTextContent(/^Automations and integrations often save files, such as camera snapshots, in the www folder/);
    expect(part(details, "todo")).toHaveTextContent(/^Find out which automation or integration writes/);
    // A new user explains itself.
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Bob"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).not.toHaveTextContent("/local/audio/"));
    expect(part(details, "why")).toBeNull();
  });

  it("puts a battery's chart in the evidence column beside the text, its daily levels in a labelled grid", async () => {
    getHealthReport.mockResolvedValue(report([finding("bt", { section: "batteries", problem: "battery_low", severity: "medium",
      object_kind: "entity", object_id: "sensor.remote_battery", name: "Remote", params: { level: 12 } })]));
    getHealthSeries.mockResolvedValue({ ref: "bt", points: [
      { t: "2026-11-20T00:00:00+00:00", mean: 20, min: 19, max: 21 }, { t: "2026-11-21T00:00:00+00:00", mean: 15, min: 14, max: 16 }],
      projection: [] });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    fireEvent.click(await within(details).findByRole("button", { name: "Show Data as Table" }));
    const table = await within(details).findByRole("table", { name: "Show Data as Table" });
    const body = details.querySelector(".phx-health-finding")!;
    // A click on the chart spreads it across the window; another puts it back beside the text.
    // The plot is a button that says whether it is wide.
    const chart = details.querySelector<SVGSVGElement>(".phx-health-chart-plot svg")!;
    expect(chart).toHaveAttribute("role", "button");
    expect(chart).toHaveAttribute("aria-expanded", "false");
    // The first Left reads the newest day, and the status line that says it was there before.
    const spoken = chart.closest(".phx-health-chart-plot")!.querySelector('[role="status"]')!;
    expect(spoken).toHaveTextContent("");
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(spoken).toHaveTextContent("Mean 15%");
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(spoken).toHaveTextContent("Mean 20%");
    fireEvent.click(chart);
    expect(body).toHaveClass("is-chart-wide");
    expect(chart).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(chart, { key: "Enter" });
    expect(body).not.toHaveClass("is-chart-wide");
    expect(body).toHaveClass("has-evidence");
    expect(body.querySelector(".phx-health-finding-text")).toHaveTextContent("Remote");
    expect(body.querySelector(".phx-health-finding-text")).not.toContainElement(table);
    expect(body.querySelector(".phx-health-finding-evidence .phx-health-finding-chart")).toContainElement(table);
    // Newest day first, under headers that name each column.
    expect(within(table).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Day", "Mean", "Lowest", "Highest"]);
    expect(within(table).getAllByRole("row")[1]).toHaveTextContent("15%14%16%");
  });

  async function openChart(item: ReturnType<typeof finding>, data: Record<string, unknown>) {
    getHealthReport.mockResolvedValue(report([item]));
    getHealthSeries.mockResolvedValue({ ref: item.ref, projection: [], ...data });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const chart = await waitFor(() => {
      const plot = details.querySelector<SVGSVGElement>(".phx-health-chart:not(.is-loading) .phx-health-chart-plot svg");
      expect(plot).not.toBeNull();
      return plot!;
    });
    expect(details.querySelector(".phx-health-finding-evidence .phx-health-finding-chart")).toContainElement(chart as unknown as HTMLElement);
    return { details, chart };
  }

  it("counts a log's errors in the right number and links the devices its excerpt names to their pages", async () => {
    hassState.value = { states: {}, devices: { lock1: { name: "LF0018L (690D)" } },
      entities: { "lock.front_door": { platform: "yalexs_ble", device_id: "lock1" } } };
    getHealthReport.mockResolvedValue(report([finding("lg", { section: "logs", problem: "log_errors", severity: "medium",
      object_kind: "logger", object_id: "yalexs_ble", name: "yalexs_ble", params: { errors: 1, warnings: 0 },
      evidence: { samples: ["LF0018L (690D) (LF0018L): Failed to connect to the lock"] } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Logged one error");
    expect(rows()[0]).not.toHaveTextContent("Logged one errors");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const link = await within(details).findByRole("link", { name: "LF0018L (690D)" });
    expect(link).toHaveAttribute("href", "/config/devices/device/lock1");
    window.history.pushState(null, "", "/");
  });

  it("counts one failure and one failed sign-in in the singular", async () => {
    const one = (ref: string, problem: string, count: number) => finding(ref, { section: "automations", problem, severity: "medium",
      object_kind: "automation", object_id: `automation.${ref}`, name: ref, params: { count } });
    getHealthReport.mockResolvedValue(report([one("a1", "automation_failing", 1), one("a2", "automation_failing", 3),
      one("s1", "signin_failed", 1)]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(3));
    const row = (name: string) => rows().find((item) => within(item).queryByText(name));
    expect(row("a1")).toHaveTextContent("One saved run from this week failed");
    expect(row("a2")).toHaveTextContent("Three saved runs from this week failed");
    expect(row("s1")).toHaveTextContent("One failed sign-in since Home Assistant started");
  });

  it("names the script a failed automation stopped in and opens that script's own finding", async () => {
    const failing = (ref: string, object_id: string, name: string, evidence: Record<string, unknown>) => finding(ref, {
      section: "automations", problem: "automation_failing", severity: "high", object_kind: object_id.split(".")[0], object_id, name,
      params: { count: 1 }, fixable: true, fix: { kind: "edit_script", tool: "edit_script", target: object_id }, evidence });
    hassState.value = { states: { "script.play": { state: "off", attributes: { friendly_name: "Play Audio" } } } };
    getHealthReport.mockResolvedValue(report([
      failing("a1", "automation.car", "Car is charging", { failed_in: "script.play" }),
      failing("s1", "script.play", "Play Audio", {})]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    fireEvent.click(within(rows().find((row) => row.textContent?.includes("Car is charging"))!).getAllByRole("cell")[1]);
    const details = area("Details");
    expect(await within(details).findByText("Failing script")).toBeInTheDocument();
    const step = [...details.querySelectorAll("p")].find((p) => p.textContent?.includes("Fix that script"))!;
    expect(step).toHaveTextContent("It stopped because the script Play Audio failed. Fix that script instead.");
    fireEvent.click(within(step).getByRole("link", { name: "Play Audio" }));
    await waitFor(() => expect(details.querySelector(".phx-health-finding-name")).toHaveTextContent("Play Audio"));
    expect(within(details).queryByText("Failing script")).toBeNull();
  });

  it("shows a repair's text as Home Assistant writes it: paragraphs, code, bold, its entity a reference and its action code", async () => {
    hassState.value = { states: { "automation.fans": { attributes: { friendly_name: "Ceiling Fans Control" } },
      "pyscript.rf_ready": { attributes: {} } } };
    getHealthReport.mockResolvedValue(report([finding("rp", { section: "repairs", problem: "repair_open", severity: "high",
      object_kind: "repair", object_id: "automation.fans_issue", name: "Ceiling Fans Control uses an unknown action",
      repair_actions: ["pyscript.rf_transmit_code"],
      evidence: { description: "The automation \"Ceiling Fans Control\" (`automation.fans`) has an unknown action: `pyscript.rf_transmit_code`.\n\n"
        + "This error prevents the automation from running correctly.\n\nSelect **Submit** below to confirm you have fixed this automation." } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const text = await waitFor(() => details.querySelector<HTMLElement>(".phx-health-repair-text")!);
    expect(text.querySelectorAll("p")).toHaveLength(3);
    // No Markdown is left as typed.
    expect(text.textContent).not.toMatch(/[`*]/);
    // The entity is linked by the ID the sentence wrote, its name on hover.
    expect(within(text).getByRole("link", { name: "automation.fans" })).toHaveAttribute("title", "Ceiling Fans Control");
    // The action shares its domain with an entity of this home, yet it is plain code, with no link or entity copy button.
    expect([...text.querySelectorAll("code")].filter((code) => !code.closest("a")).map((code) => code.textContent)).toEqual(["pyscript.rf_transmit_code"]);
    expect(within(text).getAllByRole("button", { name: "Copy entity ID" })).toHaveLength(1);
    expect(within(text).getByText("Submit").tagName).toBe("STRONG");
    // The reference sits inside its sentence, not on a line of its own.
    expect(within(text).getByRole("link", { name: "automation.fans" }).closest("p")!.textContent)
      .toBe("The automation \"Ceiling Fans Control\" (automation.fans) has an unknown action: pyscript.rf_transmit_code.");
  });

  it("steps to the record before and after in the order Findings shows, and stops at either end", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("h1", { name: "Alpha", severity: "high" }), finding("m1", { name: "Bravo", severity: "medium" }),
      finding("l1", { name: "Charlie", severity: "low" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(3));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(within(details).getByRole("heading", { name: "Alpha" })).toBeTruthy());
    expect(within(details).getByRole("button", { name: "Previous Entry" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(within(details).getByRole("button", { name: "Next Entry" }));
    await waitFor(() => expect(within(details).getByRole("heading", { name: "Bravo" })).toBeTruthy());
    fireEvent.click(within(details).getByRole("button", { name: "Next Entry" }));
    await waitFor(() => expect(within(details).getByRole("heading", { name: "Charlie" })).toBeTruthy());
    expect(within(details).getByRole("button", { name: "Next Entry" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(within(details).getByRole("button", { name: "Previous Entry" }));
    await waitFor(() => expect(within(details).getByRole("heading", { name: "Bravo" })).toBeTruthy());
  });

  it("keeps the chosen finding when Home Assistant opens another page and the panel comes back", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("a1", { name: "First device" }), finding("b2", { name: "Second device" })]));
    const first = renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Second device"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(within(area("Details")).getByRole("heading", { name: "Second device" })).toBeTruthy());
    // A link into Home Assistant closes the panel; coming back opens it anew.
    first.unmount();
    renderHealth();
    await waitFor(() => expect(within(area("Details")).getByRole("heading", { name: "Second device" })).toBeTruthy());
    expect(rows().find((r) => r.textContent?.includes("Second device"))).toHaveAttribute("aria-selected", "true");
  });

  it("holds the chart's place with an empty frame of its shape while the readings load", async () => {
    const item = finding("ld", { section: "silent", problem: "reading_stuck", severity: "medium", object_kind: "entity",
      object_id: "sensor.office_temperature", name: "Office temperature", params: { hours: 50, value: "21" } });
    getHealthReport.mockResolvedValue(report([item]));
    getHealthSeries.mockReturnValue(new Promise(() => undefined));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const frame = await waitFor(() => {
      const found = area("Details").querySelector(".phx-health-finding-chart .phx-health-chart.is-loading");
      expect(found).not.toBeNull();
      return found!;
    });
    expect(frame).toHaveAttribute("aria-busy", "true");
    expect(frame.querySelector("svg")).toHaveAttribute("viewBox", "0 0 560 200");
  });

  it("charts a stuck reading's values with the arrow keys naming each one, and lists them newest first", async () => {
    const { details, chart } = await openChart(finding("st", { section: "silent", problem: "reading_stuck", severity: "medium",
      object_kind: "entity", object_id: "sensor.office_temperature", name: "Office temperature", params: { hours: 50, value: "21" } }), {
      kind: "reading", unit: "°C", points: [
        { t: "2026-11-20T00:00:00+00:00", value: 19.5 }, { t: "2026-11-21T00:00:00+00:00", value: null },
        { t: "2026-11-21T01:00:00+00:00", value: 21 }, { t: "2026-11-26T00:00:00+00:00", value: 21 }] });
    expect(details).toHaveTextContent("Readings, Last 6 Days");
    expect(details).toHaveTextContent("It reads 21 °C now. Over this period it ranged from 19.5 °C to 21 °C.");
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(details.querySelector(".phx-chart-tooltip")).toHaveTextContent("21 °C");
    fireEvent.click(within(details).getByRole("button", { name: "Show Data as Table" }));
    const table = await within(details).findByRole("table", { name: "Show Data as Table" });
    expect(within(table).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Time", "Reading"]);
    expect(within(table).getAllByRole("row")).toHaveLength(4);
  });

  it("draws the usual range of a reading outside it, and says how long the value has held", async () => {
    const { details, chart } = await openChart(finding("im", { section: "silent", problem: "reading_impossible", severity: "low",
      object_kind: "entity", object_id: "sensor.bath_humidity", name: "Bath humidity", params: { value: "140", unit: "%", hours: 144 } }), {
      kind: "reading", unit: "%", limits: { low: 0, high: 100 },
      points: [{ t: "2026-11-25T00:00:00+00:00", value: 60 }, { t: "2026-11-26T00:00:00+00:00", value: 140 }] });
    expect(details.querySelector(".phx-status-block-headline")).toHaveTextContent("At 140 % for six days, outside the usual range for this kind of sensor");
    expect(chart).toHaveTextContent("Top of usual range: 100%");
    expect(chart).toHaveTextContent("Bottom of usual range: 0%");
  });

  it("says a count that reaches back as far as the history could have gone on longer", async () => {
    const { details } = await openChart(finding("al", { section: "devices", problem: "device_offline", severity: "high",
      object_kind: "device", object_id: "rain1", name: "Rain sensor", params: { hours: 245, at_least: true } }), {
      kind: "availability", start: "2026-12-03T00:00:00+00:00", end: "2026-12-13T00:00:00+00:00", points: [{ t: "2026-12-03T00:00:00+00:00" }],
      spells: [{ start: "2026-12-03T00:00:00+00:00", end: null }] });
    expect(details.querySelector(".phx-status-block-headline")).toHaveTextContent("Has been offline for at least 10 days");
    expect(details).toHaveTextContent("That's as far back as Home Assistant's history goes, so it could have been going on for longer.");
    expect(details).toHaveTextContent("It has been offline for all 10 days that history covers");
  });

  it("marks each offline spell on a strip, an unfinished one still offline, and says how long in all", async () => {
    const { details, chart } = await openChart(finding("dd", { section: "silent", problem: "device_drop_outs", severity: "medium",
      object_kind: "device", object_id: "lock1", name: "Front door lock", params: { count: 2 } }), {
      kind: "availability", start: "2026-11-12T00:00:00+00:00", end: "2026-11-26T00:00:00+00:00", points: [{ t: "2026-11-12T00:00:00+00:00" }],
      spells: [{ start: "2026-11-20T07:00:00+00:00", end: "2026-11-20T07:30:00+00:00" }, { start: "2026-11-25T23:00:00+00:00", end: null }] });
    expect(details).toHaveTextContent("Online and Offline, Last 14 Days");
    expect(details).toHaveTextContent(/In the past 14 days it went offline two times, for 1\.5 hours in total\. It has been offline since /);
    // One row a day: a spell over midnight, in the reader's time zone, is marked on both days.
    expect(chart.querySelectorAll(".phx-chart-offline").length).toBeGreaterThanOrEqual(2);
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(details.querySelector(".phx-chart-tooltip")).toHaveTextContent("Still offline");
    fireEvent.click(within(details).getByRole("button", { name: "Show Data as Table" }));
    const table = await within(details).findByRole("table", { name: "Show Data as Table" });
    expect(within(table).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Went Offline", "Came Back", "Lasted"]);
    expect(within(table).getAllByRole("row")[1]).toHaveTextContent("Not yet");
  });

  it("says how many drop-outs the finding counted and highlights those, apart from the chart's other spells", async () => {
    const { details, chart } = await openChart(finding("dc", { section: "silent", problem: "device_drop_outs", severity: "medium",
      object_kind: "device", object_id: "lock1", name: "Front door lock", params: { count: 3 } }), {
      kind: "availability", start: "2026-11-12T00:00:00+00:00", end: "2026-11-26T00:00:00+00:00", points: [{ t: "2026-11-12T00:00:00+00:00" }],
      spells: [{ start: "2026-11-13T07:00:00+00:00", end: "2026-11-13T07:10:00+00:00" },
        { start: "2026-11-19T07:00:00+00:00", end: "2026-11-19T07:10:00+00:00", counted: true },
        { start: "2026-11-20T07:00:00+00:00", end: "2026-11-20T07:10:00+00:00", counted: true },
        { start: "2026-11-21T01:00:00+00:00", end: "2026-11-21T09:00:00+00:00" },
        { start: "2026-11-22T07:00:00+00:00", end: "2026-11-22T07:10:00+00:00", counted: true }] });
    // The chart's own count covers its 14 days; the finding's number is said too, the same as its problem text.
    expect(details).toHaveTextContent(/In the past 14 days it went offline five times, for 8\.7 hours in total\. .*The finding counts three of them: the drop-outs of 30 minutes or less in the 7 days before the scan, highlighted here\./);
    expect(chart.querySelectorAll(".phx-chart-offline:not(.is-other)")).toHaveLength(3);
    expect(chart.querySelectorAll(".phx-chart-offline.is-other")).toHaveLength(2);
    // Not by colour alone: a counted spell says so when picked, and the table has a column for it.
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(details.querySelector(".phx-chart-tooltip")).toHaveTextContent("Counted by the finding");
    fireEvent.click(within(details).getByRole("button", { name: "Show Data as Table" }));
    const table = await within(details).findByRole("table", { name: "Show Data as Table" });
    expect(within(table).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Went Offline", "Came Back", "Lasted", "Counted"]);
    const counts = () => within(table).getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell")[3].textContent);
    expect(counts()).toEqual(["Yes", "", "Yes", "Yes", ""]);
    // The panel's own table sorts by the time itself, not its text: oldest first after one click on its header.
    fireEvent.click(within(table).getByRole("button", { name: "Went Offline" }));
    expect(counts()).toEqual(["", "Yes", "Yes", "", "Yes"]);
  });

  it("picks the offline bar under the pointer: a spell's part after midnight, and each of two bars minutes apart", async () => {
    const { details, chart } = await openChart(finding("dp", { section: "silent", problem: "device_drop_outs", severity: "medium",
      object_kind: "device", object_id: "lock1", name: "Front door lock", params: { count: 3 } }), {
      kind: "availability", start: "2026-11-20T00:00:00", end: "2026-11-22T00:00:00", points: [{ t: "2026-11-20T00:00:00" }],
      spells: [{ start: "2026-11-20T20:00:00", end: "2026-11-21T04:00:00" },
        { start: "2026-11-21T05:00:00", end: "2026-11-21T05:10:00" }, { start: "2026-11-21T05:20:00", end: "2026-11-21T05:30:00" }] });
    // Chart units for screen pixels: two rows, 80 high from 12; the day 492 wide from 52.
    vi.spyOn(chart, "getBoundingClientRect").mockReturnValue({ left: 0, top: 0, width: 560, height: 200, right: 560, bottom: 200, x: 0, y: 0, toJSON: () => ({}) });
    const at = (hours: number) => 52 + (hours / 24) * 492;
    const tip = () => details.querySelector(".phx-chart-tooltip");
    expect(chart.querySelectorAll(".phx-chart-offline")).toHaveLength(4);
    fireEvent.mouseMove(chart, { clientX: at(1), clientY: 130 });
    expect(tip()).toHaveTextContent("Offline for 8 hours");
    fireEvent.mouseMove(chart, { clientX: at(5 + 25 / 60), clientY: 130 });
    expect(tip()).toHaveTextContent(/Back online .*05:30/);
    fireEvent.mouseMove(chart, { clientX: at(5 + 5 / 60), clientY: 130 });
    expect(tip()).toHaveTextContent(/Back online .*05:10/);
    // Far from any bar on its row, nothing is picked.
    fireEvent.mouseMove(chart, { clientX: at(14), clientY: 130 });
    expect(tip()).toBeNull();
  });

  it("charts a chatty entity's states per hour and names its busiest whole hour", async () => {
    const hours = Array.from({ length: 5 }, (_, i) => ({ t: `2026-11-26T0${i}:00:00+00:00`, count: [100, 400, 50, 0, 900][i] }));
    const { details, chart } = await openChart(finding("ch", { section: "database", problem: "entity_chatty", severity: "low",
      object_kind: "entity", object_id: "sensor.power", name: "Power", params: { per_day: 4000 } }), { kind: "rate", points: hours });
    // The last hour is still running, so the average and the busiest hour leave it out.
    expect(details).toHaveTextContent(/It records about 138 an hour\. In its busiest hour, .+, it recorded 400\./);
    expect(chart.querySelectorAll(".phx-chart-bar")).toHaveLength(4);
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(details.querySelector(".phx-chart-tooltip")).toHaveTextContent("900 states");
  });

  it("says charge or replace a battery until the scan or the review knows which, and never contradicts the review", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("q3", { section: "batteries", problem: "battery_low", severity: "low", rule_severity: "high", object_kind: "entity",
        object_id: "sensor.quest3_battery", name: "Quest3", params: { level: 8 }, manual: "charge_or_replace_battery",
        verdict: "real", verdict_by: "model", triage: { verdict: "real", reason: "The Quest3 headset is rechargeable.", step: "charge_battery" } }),
      finding("rm", { section: "batteries", problem: "battery_low", severity: "low", object_kind: "entity",
        object_id: "sensor.remote_battery", name: "Remote", params: { level: 9 }, manual: "charge_or_replace_battery" }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    const pick = async (name: string) => {
      fireEvent.click(within(rows().find((r) => r.textContent?.includes(name))!).getAllByRole("cell")[1]);
      await waitFor(() => expect(within(details).getByRole("heading", { name })).toBeInTheDocument());
      return part(details, "todo")?.textContent;
    };
    expect(await pick("Quest3")).toBe("Charge the device.");
    expect(details).not.toHaveTextContent("rules ranked");
    expect(await pick("Remote")).toBe("Charge or replace the battery.");
  });

  it("holds a probably fine finding's step for if it keeps happening, never as a step to take now", async () => {
    getHealthReport.mockResolvedValue(report([finding("zb", { section: "silent", problem: "device_drop_outs", severity: "medium",
      object_kind: "device", object_id: "screen1", name: "Window screen", params: { count: 74 }, manual: "device_visit",
      verdict: "expected", verdict_by: "model", triage: { verdict: "expected", reason: "Dropped out when the coordinator restarted." } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(within(details).getByRole("heading", { name: "Window screen" })).toBeInTheDocument());
    expect(verdictLabel(details)).toEqual(["Probably Fine"]);
    expect(details.querySelector(".phx-status-block")).toHaveClass("is-success");
    const todo = part(details, "todo")!;
    expect(todo.querySelector("strong")).toHaveTextContent("Nothing to do now.");
    // One sentence, the step lowercased after the lead-in, on one line.
    expect(todo.querySelectorAll("p")).toHaveLength(1);
    expect(todo).toHaveTextContent(/^Nothing to do now\. If it keeps happening, check the device itself: its power, battery, and connection\.$/);
    expect(todo.querySelector(".phx-health-step")).toBeNull();
    // The background says why drop-outs are usually real, which would argue with the verdict: only the review's reason stays.
    expect(part(details, "why")).toHaveTextContent(/^Dropped out when the coordinator restarted\.$/);
  });

  it("leads with the area, then the status, What to Do and Why, and leaves the drop-outs to the chart", async () => {
    getHealthReport.mockResolvedValue(report([finding("do", { section: "silent", problem: "device_drop_outs", severity: "medium",
      object_kind: "device", object_id: "lock1", name: "Front door lock", params: { count: 34 }, area: "Outside", manual: "device_visit", new: true,
      verdict: "real", verdict_by: "model", triage: { verdict: "real", reason: "This lock drops out on its own pattern." },
      evidence: { spells: [["2026-11-19T14:01:41+00:00", "2026-11-19T14:01:47+00:00"], ["2026-11-20T07:01:17+00:00", "2026-11-20T07:26:31+00:00"]] } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details.querySelector(".phx-status-block")).toBeInTheDocument());
    // The category and New lead the top row; the severity is said once, in the status block.
    expect(details.querySelector(".phx-detail-head")).toHaveTextContent("New finding");
    expect(details.querySelector(".phx-detail-head")).not.toHaveTextContent("Medium");
    // Needs attention leads the top row after the category; the verdict block keeps the severity.
    expect(details.querySelector(".phx-detail-head")).toHaveTextContent(/^Silent devicesNeeds AttentionNew finding$/);
    expect(verdictLabel(details)).toEqual(["Medium"]);
    expect(details.querySelector(".phx-status-block")).toHaveClass("is-warning");
    const order = [...details.querySelectorAll(".phx-health-finding-text > *")].map((el) => el.textContent ?? "");
    const at = (text: string) => order.findIndex((line) => line.includes(text));
    expect(at("Area: Outside")).toBeLessThan(at("Dropped out 34 times"));
    expect(at("Dropped out 34 times")).toBeLessThan(at("What to Do"));
    expect(at("What to Do")).toBeLessThan(at("This lock drops out on its own pattern."));
    // The problem is the status block's headline, and said nowhere else in the text.
    expect(details.querySelector(".phx-status-block-headline")).toHaveTextContent("Dropped out 34 times this week");
    expect(order.filter((line) => line.includes("Dropped out 34 times"))).toHaveLength(1);
    expect(order.some((line) => line.trim() === "New")).toBe(false);
    // One statement: the reason specific to this finding, then the background every drop-out finding shares.
    expect(part(details, "why")!.querySelectorAll("p")).toHaveLength(1);
    expect(part(details, "why")).toHaveTextContent(/^This lock drops out on its own pattern\. If a device drops out at the same hour every day, something on a schedule is usually the cause/);
    expect(within(part(details, "why")!).queryByRole("button")).toBeNull();
    // The scan keeps only the first ten drop-outs; the chart and its table have every one, so no short list beside them.
    expect(within(details).queryByRole("table", { name: "Drop-outs" })).toBeNull();
  });

  it("charts a battery level, never a battery-low switch", async () => {
    getHealthReport.mockResolvedValue(report([finding("sw", { section: "batteries", problem: "battery_low_reported", severity: "medium",
      object_kind: "entity", object_id: "binary_sensor.door_battery_low", name: "Door", manual: "charge_or_replace_battery" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(within(details).getByRole("heading", { name: "Door" })).toBeInTheDocument());
    expect(details.querySelector(".phx-health-finding-chart")).toBeNull();
    expect(details).not.toHaveTextContent("Not enough battery history");
    expect(getHealthSeries).not.toHaveBeenCalledWith("sw");
  });

  it("puts an integration's version under its name, says to remove it if untrusted, and scrolls a long command list", async () => {
    const commands = ["config/area_registry/list", "config/device_registry/list", "config/entity_registry/list",
      "config/entity_registry/list_for_display", "config/floor_registry/list", "config/label_registry/list", "get_config",
      "lovelace/resources", "lovelace/resources/list", "subscribe_entities", "subscribe_events"];
    getHealthReport.mockResolvedValue(report([
      finding("lo", { section: "core_changes", problem: "integration_replaces_command", severity: "medium", object_kind: "integration",
        object_id: "loona", name: "Loona", manual: "review_integration_change", evidence: { version: "1.0.2", commands } }),
      finding("up", { section: "core_changes", problem: "integration_replaces_command", severity: "medium", object_kind: "integration",
        object_id: "shadow", name: "Shadow", manual: "review_integration_update", evidence: { version: "1.0", update_available: "1.1", commands: ["get_config"] } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    const open = async (name: string) => {
      fireEvent.click(within(rows().find((r) => r.textContent?.includes(name))!).getAllByRole("cell")[1]);
      await waitFor(() => expect(within(details).getByRole("heading", { name })).toBeInTheDocument());
      return [...details.querySelectorAll(".phx-health-identity-facts > span")].map((el) => el.textContent ?? "");
    };
    let lines = await open("Loona");
    expect(lines).toEqual(["Version: 1.0.2"]);
    expect(part(details, "todo")).toHaveTextContent(
      "Check that you trust this integration. If you don't trust it, remove it.");
    expect(details).not.toHaveTextContent("update it");
    // Eleven commands: a grid that scrolls, not a long list.
    expect(within(details).getByRole("table", { name: "Commands" })).toBeInTheDocument();

    lines = await open("Shadow");
    expect(lines).toEqual(["Version: 1.0", "Update available: 1.1"]);
    expect(part(details, "todo")).toHaveTextContent("An update is ready to install");
    expect(within(details).queryByRole("table", { name: "Commands" })).toBeNull();
  });

  it("sends a YAML change to the agent, naming the toolbar's button", async () => {
    getHealthReport.mockResolvedValue(report([finding("db", { section: "database", problem: "entity_chatty", severity: "medium",
      object_kind: "entity", object_id: "sensor.inverter_power", name: "Inverter External Power", params: { per_day: 14340 }, manual: "yaml_edit" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(part(details, "todo")).toHaveTextContent(
      "This requires a manual change to Home Assistant's YAML configuration. Select Follow Up for step-by-step instructions."));
  });

  it.each([
    ["signin_bans_off", "network_settings", /login attempt threshold/],
    ["exposure_wide_proxies", "limit_proxies", /limit the trusted proxies/],
    ["exposure_plain_http", "use_https", /Set up HTTPS/],
    ["zigbee_backup_none", "zha_backup", /network backup from ZHA's settings/],
  ])("gives %s a step that fixes it", async (problem, manual, step) => {
    getHealthReport.mockResolvedValue(report([finding("s", { section: "exposure", problem, object_kind: "system", object_id: "x",
      name: "Home Assistant", manual })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    await waitFor(() => expect(part(area("Details"), "todo")!.textContent).toMatch(step));
  });

  it("says the filters hide every finding rather than that there is none", async () => {
    getHealthReport.mockResolvedValue(report([finding("m")]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    const findings = area("Findings");
    fireEvent.change(within(findings).getByRole("combobox", { name: "Severity" }), { target: { value: "high" } });
    await waitFor(() => expect(findings).toHaveTextContent("No findings match the filters."));
    expect(findings).not.toHaveTextContent("No problems found.");
    fireEvent.change(within(findings).getByRole("combobox", { name: "Severity" }), { target: { value: "" } });
    await waitFor(() => expect(rows()).toHaveLength(1));
  });

  it("shows everything the review was sent, the home's events included", async () => {
    const full = report([finding("a")]);
    full.scan!.triage = { by: "model", causes: [], sent: { now: "2026-11-22T08:00:00Z",
      home_events: { log_events: [{ message: "bridge lost power" }] }, findings: [{ name: "Device a" }] } };
    full.scan!.control_review = { model: "m", judged: 1, sent: { items: [{ id: "c1", name: "Hall light" }] } };
    getHealthReport.mockResolvedValue(full);
    renderHealth();
    fireEvent.click(await screen.findByText("Sent to the AI Model"));
    await waitFor(() => expect(area("Summary window")).toHaveTextContent("bridge lost power"));
    expect(area("Summary window")).toHaveTextContent("Device a");
    expect(area("Summary window")).toHaveTextContent("Hall light");
  });

  it("lists only findings still ignored in Ignored Findings", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("kept", { ignored: true, ignore: { mode: "always", by: null, at: null, until: null } }),
      finding("back", { ignored: false, ignore: { mode: "seven_days", by: null, at: null, until: "2026-11-01T00:00:00Z" } }),
    ]));
    render(<HealthProvider enabled active><HealthIgnoredWindow /></HealthProvider>);
    expect(await screen.findByText("Device kept")).toBeInTheDocument();
    expect(screen.queryByText("Device back")).toBeNull();
  });

  it("names the apps beside a busy processor by the processor they use", async () => {
    const apps = [{ name: "Transcoder", memory_percent: 2, cpu_percent: 95 }];
    getHealthReport.mockResolvedValue(report([finding("cpu", { section: "system", problem: "cpu_busy", object_kind: "system", object_id: "processor",
      name: "Processor", params: { hours: 30 }, evidence: { heaviest_apps: apps }, manual: "reduce_cpu" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    expect(await within(area("Details")).findByLabelText("Using the processor most now")).toHaveTextContent("Transcoder");
  });

  it("sorts findings by severity, then category, subject and finding", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("b2", { severity: "low", section: "devices", name: "Zebra plug" }),
      finding("b1", { severity: "low", section: "devices", name: "Attic plug" }),
      finding("a1", { severity: "low", section: "batteries", name: "Zebra remote", problem: "battery_low", params: { level: 10 } }),
      finding("h1", { severity: "high", section: "tidy", name: "Hall lock", problem: "device_no_area" }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(4));
    expect(rows().map((r) => r.dataset.row)).toEqual(["h1", "a1", "b1", "b2"]);
    const headers = within(area("Findings")).getAllByRole("columnheader").map((th) => th.textContent);
    expect(headers.slice(1, 5)).toEqual(["Severity", "Category", "Subject", "Finding"]);
  });

  it("puts the finding's actions on its own toolbar, showing only those that apply", async () => {
    getHealthReport.mockResolvedValue(report([finding("a1", { section: "automations", problem: "automation_idle", severity: "low",
      object_kind: "automation", object_id: "automation.porch_lights", name: "Porch lights", params: { days: 120 } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const toolbar = await within(area("Details")).findByRole("group", { name: "Finding actions" });
    expect(toolbar).toHaveClass("phx-toolbar", "phx-window-toolbar");
    // Left to right; Check Again shows without Health access too, and nothing here to forget or remove.
    const tools = within(toolbar).getAllByRole("button");
    expect(tools.map((b) => b.getAttribute("aria-label") ?? b.textContent)).toEqual(
      ["Follow Up", "Check Again", "View in Home Assistant", "Ignore", "Mark Probably Fine"]);
    // Shorter text shows where the full name would not fit; the full name stays its name and tooltip.
    expect(tools[0]).toHaveTextContent("Follow Up");
    expect(tools[2]).toHaveTextContent("View in Home Assistant");
    expect(tools[2]).toHaveAttribute("title", "View in Home Assistant");
    // The body keeps no action buttons of its own.
    expect(area("Details").querySelector(".phx-health-finding .phx-health-actions")).toBeNull();
  });

  it("puts a ready fix first, where Follow Up would be", async () => {
    getHealthReport.mockResolvedValue(report([finding("ib", { section: "integrations", problem: "integration_broken", severity: "high",
      object_kind: "entry", object_id: "entry_uix", name: "UI eXtension", params: { state: "not_set_up", domain: "uix", hours: 70 },
      fixable: true, fix: { kind: "security_reinstall_integration", tool: "fix_security_finding", target: "reinstall_integration:uix" } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const toolbar = await within(area("Details")).findByRole("group", { name: "Finding actions" });
    const names = within(toolbar).getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent);
    expect(names[0]).toBe("Reinstall");
    expect(names).not.toContain("Follow Up");
    expect(names.filter((name) => name === "Reinstall")).toHaveLength(1);
  });

  it("opens Agent Chat on a ready fix's approval once it is queued", async () => {
    getHealthReport.mockResolvedValue(report([finding("ib", { section: "integrations", problem: "integration_broken", severity: "high",
      object_kind: "entry", object_id: "entry_uix", name: "UI eXtension", params: { state: "not_set_up", domain: "uix", hours: 70 },
      fixable: true, fix: { kind: "security_reinstall_integration", tool: "fix_security_finding", target: "reinstall_integration:uix" } })]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "ib", outcome: "pending_approval", approval_id: "appr_fix" });
    const opened = vi.fn();
    window.addEventListener("phx-open-agentcli", opened);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(await within(area("Details")).findByRole("button", { name: "Reinstall" }));
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("ib"));
    await waitFor(() => expect(opened).toHaveBeenCalledTimes(1));
    window.removeEventListener("phx-open-agentcli", opened);
    const prompt = takeHealthPrompt();
    expect(prompt).toMatchObject({ grantId: "health_abc", text: "Reinstall: UI eXtension", fix: { approvals: ["appr_fix"] } });
    // The reply is the fix's own explanation, then how to decide.
    expect(prompt!.fix!.reply).toMatch(/^The Marketplace downloads the installed version again\..*Decide below/);
  });

  it("knows a fix waits from the report, and frees it once a later report no longer says so", async () => {
    const broken = { section: "integrations", problem: "integration_broken", severity: "high" as const,
      object_kind: "entry", object_id: "entry_uix", name: "UI eXtension", fixable: true,
      fix: { kind: "security_reinstall_integration", tool: "fix_security_finding", target: "reinstall_integration:uix" } };
    // Queued in another browser: this panel learns it only from the report.
    getHealthReport.mockResolvedValueOnce(report([finding("ib", { ...broken, queued_approval: "appr_elsewhere" })]))
      .mockResolvedValue(report([finding("ib", broken)]));
    getHealthGrant.mockResolvedValue(GRANT);
    checkHealthFinding.mockResolvedValue({ ref: "ib", status: "open" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const reinstall = await within(area("Details")).findByRole("button", { name: "Reinstall" });
    expect(reinstall).toBeDisabled();
    expect(area("Details")).toHaveTextContent("Waiting for your approval in Approvals.");
    // Decided elsewhere: the next report reads it as free again.
    fireEvent.click(within(area("Details")).getByRole("button", { name: "Check Again" }));
    await waitFor(() => expect(within(area("Details")).getByRole("button", { name: "Reinstall" })).not.toBeDisabled());
  });

  it("says why a ready fix was refused in Agent Chat, where it would have been decided, not in Health Summary", async () => {
    getHealthReport.mockResolvedValue(report([finding("ib", { section: "integrations", problem: "integration_broken", severity: "high",
      object_kind: "entry", object_id: "entry_uix", name: "UI eXtension", fixable: true,
      fix: { kind: "security_reinstall_integration", tool: "fix_security_finding", target: "reinstall_integration:uix" } })]));
    getHealthGrant.mockResolvedValue(GRANT);
    const { ApiError } = await import("../api");
    queueHealthFix.mockRejectedValue(new ApiError(409, "conflict", "Phoenix didn't queue this fix.", "adminError.healthFixRefused"));
    const opened = vi.fn();
    window.addEventListener("phx-open-agentcli", opened);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(await within(area("Details")).findByRole("button", { name: "Reinstall" }));
    await waitFor(() => expect(opened).toHaveBeenCalledTimes(1));
    window.removeEventListener("phx-open-agentcli", opened);
    expect(takeHealthPrompt()).toEqual({ grantId: "health_abc", text: "Reinstall: UI eXtension",
      fix: { approvals: [], reply: "", error: "Phoenix didn't queue this fix." } });
    expect(screen.queryByText("Phoenix didn't queue this fix.")).toBeNull();
  });

  it("offers no ready fix, nor Follow Up, on a finding its fix already fixed", async () => {
    getHealthReport.mockResolvedValue(report([finding("ib", { section: "integrations", problem: "integration_broken", severity: "high",
      object_kind: "entry", object_id: "entry_uix", name: "UI eXtension", fixable: true, status: "fixed",
      fix: { kind: "security_reinstall_integration", tool: "fix_security_finding", target: "reinstall_integration:uix" } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const toolbar = await within(area("Details")).findByRole("group", { name: "Finding actions" });
    const names = within(toolbar).getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent);
    expect(names).not.toContain("Reinstall");
    expect(names).not.toContain("Follow Up");
    expect(names).toContain("Check Again");
    // What to Do says it is done, not how the fix would run.
    expect(area("Details")).toHaveTextContent("The last check found this fixed, so there's nothing to do.");
    expect(area("Details")).not.toHaveTextContent("This fix runs only after you approve it");
  });

  it("leaves Agent Chat closed when a ready fix is not queued", async () => {
    getHealthReport.mockResolvedValue(report([finding("ib", { section: "integrations", problem: "integration_broken", severity: "high",
      object_kind: "entry", object_id: "entry_uix", name: "UI eXtension", fixable: true,
      fix: { kind: "security_reinstall_integration", tool: "fix_security_finding", target: "reinstall_integration:uix" } })]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "ib", outcome: "invalid_request", approval_id: null });
    const opened = vi.fn();
    window.addEventListener("phx-open-agentcli", opened);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(await within(area("Details")).findByRole("button", { name: "Reinstall" }));
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("ib"));
    window.removeEventListener("phx-open-agentcli", opened);
    expect(opened).not.toHaveBeenCalled();
    expect(takeHealthPrompt()).toBeNull();
  });

  it("clears the scan results only after you confirm", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(area("Findings")).getByRole("button", { name: "Clear Scan Results" }));
    const dialog = await screen.findByRole("dialog", { name: "Clear all scan results?" });
    expect(clearHealthResults).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Clear Scan Results" }));
    await waitFor(() => expect(clearHealthResults).toHaveBeenCalledTimes(1));
  });

  it("clears the toolbar badge while a scan runs, and shows the kept results' count when it stops early", async () => {
    getHealthReport.mockResolvedValue(report([finding("h1", { severity: "high", name: "Smoke alarm" })]));
    getHealthGrant.mockResolvedValue(GRANT);
    getHealthScan.mockResolvedValue({ running: true, progress: { sections: { devices: "running" } } });
    renderHealth();
    await waitFor(() => expect(screen.getByRole("status", { name: "badge" })).toHaveTextContent("1"));
    await screen.findByRole("button", { name: "End Health Access" });
    fireEvent.click(within(area("Summary window")).getByRole("button", { name: "Rescan the Home" }));
    await waitFor(() => expect(startHealthScan).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByRole("status", { name: "badge" })).toHaveTextContent("0"));
    // The scan stops without new results: the last ones stay, and so does their count.
    getHealthScan.mockResolvedValue({ running: false, progress: { status: "cancelled", sections: {} } });
    await waitFor(() => expect(screen.getByRole("status", { name: "badge" })).toHaveTextContent("1"), { timeout: 4000 });
  });

  it("says what to do about old backups, notes backups made another way, and flags backups kept on the server", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("bo", { section: "system", problem: "backup_old", severity: "high", object_kind: "system", object_id: "backup",
        name: "Backups", params: { days: 20, schedule: "not_set_up" }, manual: "backup_set_up" }),
      finding("bs", { section: "system", problem: "backup_on_server", severity: "low", object_kind: "system", object_id: "backup_storage",
        name: "Backup storage", manual: "backup_store_elsewhere", evidence: { backup_locations: ["hassio.local"] } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Backups"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(part(details, "todo")).toHaveTextContent(
      "Automatic backups aren't set up. Set them up in Home Assistant's backup settings. To make a backup now, open Backups in Home Assistant."));
    // The Health agent can't make a backup, so the step never points at it.
    expect(part(details, "todo")).not.toHaveTextContent("Follow Up");
    expect(details).toHaveTextContent("Phoenix only sees backups that Home Assistant makes.");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Backup storage"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("New backups are saved only on the same server as Home Assistant"));
    expect(part(details, "todo")).toHaveTextContent("Store backups somewhere other than the Home Assistant server");
    expect(details).not.toHaveTextContent("Phoenix only sees backups");
    fireEvent.click(within(details).getByRole("button", { name: "View in Home Assistant" }));
    expect(window.location.pathname).toBe("/config/backup");
    window.history.pushState(null, "", "/");
  });

  it("opens a Phoenix key's finding in Access Keys, from its name and from the toolbar", async () => {
    getHealthReport.mockResolvedValue(report([finding("pk", { section: "phoenix", problem: "phoenix_passthrough_forever", severity: "medium",
      object_kind: "access_key", object_id: "key123:expiry", name: "passthrough", manual: "phoenix_key_expiry", evidence: {} })]));
    const openDetail = vi.fn();
    render(
      <PanelDataContext.Provider value={{ openDetail } as never}>
        <HealthProvider enabled active>
          <section aria-label="Findings"><HealthFindingsWindow /></section>
          <section aria-label="Details"><HealthDetailsWindow /></section>
        </HealthProvider>
      </PanelDataContext.Provider>,
    );
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(part(details, "todo")).toHaveTextContent(
      "Expiry can't be changed after a key is created. Create a new key with an expiry date, and revoke this one."));
    expect(within(details).queryByRole("button", { name: "View in Home Assistant" })).toBeNull();
    fireEvent.click(within(details).getByRole("button", { name: "View Access Key" }));
    expect(openDetail).toHaveBeenCalledWith("key123");
    fireEvent.click(within(details).getByRole("link", { name: "passthrough" }));
    expect(openDetail).toHaveBeenCalledTimes(2);
  });

  it("links each device a radio finding names, lists a few as bullets and many in a grid, and shows its measurements", async () => {
    const shed = ["Mesh Shed Door", "Mesh Shed Motion", "Mesh Shed Plug"];
    const many = Array.from({ length: 9 }, (_, i) => `Bulb ${i + 1}`);
    getHealthReport.mockResolvedValue(report([
      finding("sp", { section: "radio", problem: "zigbee_single_point", severity: "medium", object_kind: "device", object_id: "hall",
        name: "Mesh Hall Plug", params: { count: 3 }, affects: shed, affects_ids: ["d1", "d2", "d3"],
        evidence: { cut_off: shed, map_taken: "2026-11-26T08:31:58+00:00" }, manual: "device_visit" }),
      finding("zr", { section: "radio", problem: "zwave_single_point", severity: "high", object_kind: "device", object_id: "rep",
        name: "Repeater", params: { count: 9 }, affects: many, affects_ids: many.map((_, i) => `b${i}`),
        evidence: { routed_through_it: many }, manual: "device_visit" }),
      finding("lo", { section: "radio", problem: "zigbee_lopsided_link", severity: "low", object_kind: "device", object_id: "kit",
        name: "Kitchen Sensor", params: { hears: 30, heard: 120 },
        evidence: { neighbor: "Mesh Hall Plug", neighbor_id: "hall", hears_lqi: 30, heard_lqi: 120 }, manual: "device_visit" }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(3));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Mesh Hall Plug"))!).getAllByRole("cell")[1]);
    const door = await within(details).findByRole("link", { name: "Mesh Shed Door" });
    expect(door).toHaveAttribute("href", "/config/devices/device/d1");
    expect(within(details).getAllByRole("button", { name: "Copy device ID" }).length).toBeGreaterThanOrEqual(3);
    // The measurements are shown with the rest of the evidence, behind no toggle.
    expect(details).toHaveTextContent("Mesh mapped");
    expect(within(details).queryByRole("button", { name: "Details" })).toBeNull();
    // The cut-off devices are the affected ones: listed once.
    expect(details.textContent?.match(/Mesh Shed Door/g)).toHaveLength(1);
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Repeater"))!).getAllByRole("cell")[1]);
    const grid = await within(details).findByRole("table", { name: "It affects nine more devices:" });
    expect(within(grid).getByRole("link", { name: "Bulb 9" })).toHaveAttribute("href", "/config/devices/device/b8");
    expect(details).not.toHaveTextContent("Routed through it");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Kitchen Sensor"))!).getAllByRole("cell")[1]);
    expect(await within(details).findByRole("link", { name: "Mesh Hall Plug" })).toHaveAttribute("href", "/config/devices/device/hall");
  });

  it("shows a finding's settings values beside their labels, and a long value under a bold heading of its own", async () => {
    getHealthReport.mockResolvedValue(report([finding("bn", { section: "signin", problem: "signin_no_bans", severity: "high",
      object_kind: "system", object_id: "http_bans", name: "Home Assistant", manual: "set_login_threshold",
      evidence: { login_attempts_threshold: -1, ip_ban_enabled: true } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details.querySelector(".phx-health-evidence")).toHaveTextContent("Login attempt threshold"));
    expect(within(details).queryByRole("button", { name: "Details" })).toBeNull();
  });

  it("finds a gone entity's every user by its ID, filters by kind, and says when it was removed", async () => {
    const removed = new Date(Date.now() - 3 * 3_600_000).toISOString();
    getHealthReport.mockResolvedValue(report([
      finding("fh", { section: "references", problem: "references_broken", severity: "low", name: "Fox House", object_kind: "dashboard",
        object_id: "dashboard-steve", evidence: { missing_entities: ["light.laundry_zb"], removed: { "light.laundry_zb": removed } } }),
      finding("su", { section: "references", problem: "references_broken", severity: "high", name: "Sunset", object_kind: "automation",
        object_id: "1721", evidence: { missing_entities: ["light.laundry_zb"] } }),
      finding("ot", { name: "Other", object_kind: "device" }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(3));
    const findings = area("Findings");
    fireEvent.change(within(findings).getByRole("searchbox"), { target: { value: "laundry_zb" } });
    await waitFor(() => expect(rows()).toHaveLength(2));
    const kind = within(findings).getByRole("combobox", { name: "Kind" });
    // Only the kinds the report holds, after All Kinds.
    expect([...kind.querySelectorAll("option")].map((o) => o.textContent)).toEqual(["All Kinds", "Automation", "Dashboard", "Device"]);
    fireEvent.change(kind, { target: { value: "dashboard" } });
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Fox House"));
    expect(details.textContent).toContain("Removedthree hours ago");
  });

  it("empties Finding Details when the search leaves no finding in the list", async () => {
    getHealthReport.mockResolvedValue(report([finding("a1", { name: "Alpha" }), finding("b2", { name: "Beta" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(within(details).getByRole("heading", { name: /Alpha|Beta/ })).toBeInTheDocument());
    fireEvent.change(within(area("Findings")).getByRole("searchbox"), { target: { value: "xpsjfkjdoiwer3rdfk" } });
    await waitFor(() => expect(rows()).toHaveLength(0));
    await waitFor(() => expect(within(details).queryByRole("heading", { name: /Alpha|Beta/ })).toBeNull());
  });

  it("moves the divider between text and evidence, keeps it for the next finding, and puts it back at half on reset", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("a1", { name: "Alpha", evidence: { reason: "Lost the hub" } }),
      finding("b2", { name: "Beta", evidence: { reason: "Lost the hub too" } }),
    ]));
    // The workspace's table layouts, which Reset This Workspace empties.
    const store = new TableSettingsStore();
    render(
      <TableSettingsContext.Provider value={store}>
        <HealthProvider enabled active>
          <section aria-label="Findings"><HealthFindingsWindow /></section>
          <section aria-label="Details"><HealthDetailsWindow /></section>
        </HealthProvider>
      </TableSettingsContext.Provider>,
    );
    await waitFor(() => expect(rows()).toHaveLength(2));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const divider = await within(details).findByRole("separator", { name: "Text and evidence divider" });
    expect(divider).toHaveAttribute("aria-valuenow", "50");
    fireEvent.keyDown(divider, { key: "ArrowRight" });
    fireEvent.keyDown(divider, { key: "ArrowRight" });
    expect(within(details).getByRole("separator", { name: "Text and evidence divider" })).toHaveAttribute("aria-valuenow", "60");
    expect((details.querySelector(".phx-health-finding") as HTMLElement).style.getPropertyValue("--phx-split")).toBe("0.6");
    // Another finding opens with the same split.
    fireEvent.click(within(rows()[1]).getAllByRole("cell")[1]);
    await waitFor(() => expect(within(details).getByRole("heading", { name: /Beta|Alpha/ })).toBeInTheDocument());
    expect(within(details).getByRole("separator", { name: "Text and evidence divider" })).toHaveAttribute("aria-valuenow", "60");
    // It never closes either side.
    for (let i = 0; i < 10; i++) fireEvent.keyDown(within(details).getByRole("separator", { name: "Text and evidence divider" }), { key: "ArrowRight" });
    expect(within(details).getByRole("separator", { name: "Text and evidence divider" })).toHaveAttribute("aria-valuenow", "75");
    act(() => store.restore(undefined));
    expect(within(details).getByRole("separator", { name: "Text and evidence divider" })).toHaveAttribute("aria-valuenow", "50");
  });

  it("puts a crash's frames under a heading, the full width, never beside their label", async () => {
    getHealthReport.mockResolvedValue(report([finding("cr", { section: "logs", problem: "crash_recorded", severity: "high", object_kind: "system",
      object_id: "fault_log", name: "Home Assistant", params: { error: "Segmentation fault", count: 1, written: "2026-11-13T07:12:00Z" },
      evidence: { frames: ['File "homeassistant/util/dt.py", line 234 in parse_datetime'] }, manual: "delete_crash_log" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const heading = await within(details).findByRole("heading", { name: "Where it crashed" });
    expect(heading.closest(".phx-health-evidence-block")).toHaveTextContent("parse_datetime");
    expect(heading.closest("dl")).toBeNull();
  });

  it("links every entity and suggested area a finding lists, by name, with a copy button", async () => {
    hassState.value = {
      states: { "media_player.apple_tv_4k": { attributes: { friendly_name: "Apple TV 4K" } },
        "button.apple_tv_4k_favorite_current_song": { attributes: { friendly_name: "Apple TV 4K Favorite current song" } } },
      areas: { living: { area_id: "living_room", name: "Living Room" } },
    };
    getHealthReport.mockResolvedValue(report([finding("td", { section: "tidy", problem: "device_no_area", severity: "low",
      object_kind: "device", object_id: "atv", name: "Apple TV 4K",
      evidence: { entities: ["button.apple_tv_4k_favorite_current_song", "media_player.apple_tv_4k"], area_hints: ["Living Room"] } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    // The device's own name links to its page too; the entity is the one titled with its ID.
    await within(details).findByRole("link", { name: "Apple TV 4K Favorite current song" });
    expect(within(details).getAllByRole("link", { name: "Apple TV 4K" }).some((a) => a.getAttribute("title") === "media_player.apple_tv_4k")).toBe(true);
    expect(within(details).getByRole("link", { name: "Apple TV 4K Favorite current song" })).toBeTruthy();
    expect(within(details).getAllByRole("button", { name: "Copy entity ID" })).toHaveLength(2);
    expect(within(details).getByRole("link", { name: "Living Room" })).toHaveAttribute("href", "/config/areas/area/living_room");
  });

  it("starts a scan only after consent when there is no Health access", async () => {
    getHealthReport.mockResolvedValue(report([]));
    startHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await waitFor(() => expect(getHealthReport).toHaveBeenCalled());
    fireEvent.click(within(area("Summary window")).getByRole("button", { name: "Rescan the Home" }));
    const dialog = await screen.findByRole("dialog", { name: "Scan the home?" });
    expect(dialog).toHaveTextContent("Health access allows the Health agent to check your home for one hour.");
    expect(startHealthScan).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Scan the Home" }));
    await waitFor(() => expect(startHealthScan).toHaveBeenCalledTimes(1));
    expect(startHealthGrant).toHaveBeenCalledTimes(1);
    // No Health model in Settings: the summary uses the account Agent Chat is on.
    expect(startHealthScan.mock.calls[0][0]).not.toBe("i-claude");
  });

  it("scans at once under running access, and asks only once that access has ended", async () => {
    getHealthReport.mockResolvedValue(report([]));
    getHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await screen.findByRole("button", { name: "End Health Access" });
    fireEvent.click(within(area("Summary window")).getByRole("button", { name: "Rescan the Home" }));
    await waitFor(() => expect(startHealthScan).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("dialog")).toBeNull();
    // Starting access again would end this access and cancel the fixes waiting under it.
    expect(startHealthGrant).not.toHaveBeenCalled();
  });

  it("asks to start access when it ended since the panel last read it", async () => {
    getHealthReport.mockResolvedValue(report([]));
    getHealthGrant.mockResolvedValue(GRANT);
    const { ApiError } = await import("../api");
    startHealthScan.mockRejectedValueOnce(new ApiError(409, "conflict", "Start Health access first.", "adminError.healthNoGrant"));
    renderHealth();
    await screen.findByRole("button", { name: "End Health Access" });
    fireEvent.click(within(area("Summary window")).getByRole("button", { name: "Rescan the Home" }));
    const dialog = await screen.findByRole("dialog", { name: "Scan the home?" });
    expect(dialog).not.toHaveTextContent(/is on until/);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps a finding on a device a guardrail hides from the agent", async () => {
    getHealthReport.mockResolvedValue(report([finding("p1", { severity: "high", name: "Hidden lock", agent_hidden: true })]));
    getHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(within(details).getByRole("heading", { name: "Hidden lock" })).toBeInTheDocument());
    expect(within(details).queryByRole("button", { name: /Follow Up/ })).toBeNull();
    expect(details).toHaveTextContent("hidden by a guardrail, so the Health agent doesn't see it");
  });

  it("sends a Follow Up under running access at once, opening Agent Chat on the click", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock", fixable: true, fix: { kind: "reload", tool: "reload_integration", target: "e1" } })]));
    getHealthGrant.mockResolvedValue(GRANT);
    const opened = vi.fn();
    window.addEventListener("phx-open-agentcli", opened);
    renderHealth();
    await screen.findByRole("button", { name: "End Health Access" });
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(within(area("Details")).getByRole("button", { name: "Follow Up" }));
    // Opened in the click itself, before any answer from the server.
    expect(opened).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(takeHealthPrompt()).toEqual(expect.objectContaining({ grantId: GRANT.id })));
    window.removeEventListener("phx-open-agentcli", opened);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(startHealthGrant).not.toHaveBeenCalled();
  });

  it("asks before a Follow Up under access about to end, and extends it instead of starting another", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock", fixable: true, fix: { kind: "reload", tool: "reload_integration", target: "e1" } })]));
    const ending = { ...GRANT, expires_at: new Date(Date.now() + 2 * 60_000).toISOString() };
    getHealthGrant.mockResolvedValue(ending);
    changeHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await screen.findByRole("button", { name: "End Health Access" });
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(within(area("Details")).getByRole("button", { name: "Follow Up" }));
    const dialog = await screen.findByRole("dialog", { name: "Follow up with the Health agent?" });
    expect(takeHealthPrompt()).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Follow Up" }));
    await waitFor(() => expect(changeHealthGrant).toHaveBeenCalledWith("extend"));
    await waitFor(() => expect(takeHealthPrompt()).toEqual(expect.objectContaining({ grantId: GRANT.id })));
    expect(startHealthGrant).not.toHaveBeenCalled();
  });

  it("starts access again on a Follow Up when the ending access is at its cap", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock", fixable: true, fix: { kind: "reload", tool: "reload_integration", target: "e1" } })]));
    const ending = { ...GRANT, expires_at: new Date(Date.now() + 2 * 60_000).toISOString() };
    getHealthGrant.mockResolvedValue(ending);
    changeHealthGrant.mockResolvedValue(ending);
    startHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await screen.findByRole("button", { name: "End Health Access" });
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(within(area("Details")).getByRole("button", { name: "Follow Up" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Follow up with the Health agent?" })).getByRole("button", { name: "Follow Up" }));
    await waitFor(() => expect(startHealthGrant).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(takeHealthPrompt()).toEqual(expect.objectContaining({ grantId: GRANT.id })));
  });

  it("opens Agent Chat on the consent click of a Follow Up without access, then sends the question", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock", fixable: true, fix: { kind: "reload", tool: "reload_integration", target: "e1" } })]));
    let started: (value: typeof GRANT) => void = () => {};
    startHealthGrant.mockReturnValue(new Promise((resolve) => { started = resolve; }));
    const opened = vi.fn();
    window.addEventListener("phx-open-agentcli", opened);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(within(area("Details")).getByRole("button", { name: "Follow Up" }));
    const dialog = await screen.findByRole("dialog", { name: "Follow up with the Health agent?" });
    expect(opened).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Follow Up" }));
    // The chat opens while the click is still the user's gesture; access is still starting.
    expect(opened).toHaveBeenCalledTimes(1);
    expect(takeHealthPrompt()).toBeNull();
    started(GRANT);
    await waitFor(() => expect(takeHealthPrompt()).toEqual(expect.objectContaining({ grantId: GRANT.id })));
    window.removeEventListener("phx-open-agentcli", opened);
    expect(opened).toHaveBeenCalledTimes(1);
  });

  it("queues a fix asked for without access once you agree to start it, with no second click", async () => {
    getHealthReport.mockResolvedValue(report([finding("m1", {
      section: "radio", problem: "zigbee_mesh_unmapped", severity: "low", name: "Zigbee2MQTT", object_kind: "system",
      fixable: true, fix: { kind: "zigbee_map", tool: "scan_radio_network", target: "z2m" } })]));
    startHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "m1", outcome: "pending_approval", approval_id: "appr_7" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(await within(area("Details")).findByRole("button", { name: "Map the Mesh" }));
    const dialog = await screen.findByRole("dialog", { name: "Start Health access?" });
    expect(queueHealthFix).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Start Health Access" }));
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("m1"));
    expect(startHealthGrant).toHaveBeenCalledTimes(1);
  });

  it("queues a mesh map for approval from the finding itself, with no agent, and says it waits", async () => {
    getHealthReport.mockResolvedValue(report([finding("m1", {
      section: "radio", problem: "zigbee_mesh_unmapped", severity: "low", name: "Zigbee2MQTT", object_kind: "system",
      fixable: true, fix: { kind: "zigbee_map", tool: "scan_radio_network", target: "z2m" } }),
    finding("w1", { section: "radio", problem: "zigbee_weak_link", severity: "low", name: "Shed Sensor", params: { lqi: 20 },
      evidence: { lqi: 20, map_taken: "2026-11-20T08:00:00Z" }, manual: "device_visit" })]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "m1", outcome: "pending_approval", approval_id: "appr_7" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Zigbee2MQTT"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(within(details).getByRole("button", { name: "Map the Mesh" })).toBeInTheDocument());
    expect(within(details).queryByRole("button", { name: /Follow Up/ })).toBeNull();
    expect(details).toHaveTextContent("a few minutes on a large mesh");
    fireEvent.click(within(details).getByRole("button", { name: "Map the Mesh" }));
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("m1"));
    await waitFor(() => expect(details).toHaveTextContent("Waiting for your approval in Approvals."));
    expect(within(details).getByRole("button", { name: "Map the Mesh" })).toBeDisabled();
    // The way to the approval sits beside the notice: Review opens it in Approvals.
    const pushed = vi.spyOn(window.history, "pushState");
    fireEvent.click(within(details).getByRole("button", { name: "Review" }));
    expect(pushed).toHaveBeenCalledWith(null, "", "/phoenix-mcp/approvals/appr_7");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Shed Sensor"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("link quality 20 of 255"));
    expect(details).toHaveTextContent("Best link quality");
    expect(within(details).queryByRole("button", { name: "Map the Mesh" })).toBeNull();
  });

  it("queues a replacement only with the entity the administrator selects from the fix's choices", async () => {
    getHealthReport.mockResolvedValue(report([finding("al", {
      section: "references", problem: "alert_reference_missing", severity: "medium", name: "Freezer Door", object_kind: "entity",
      object_id: "alert.freezer_door", fixable: true, evidence: { missing_parts: [{ field: "entity_id", value: "binary_sensor.old_door" }] },
      fix: { kind: "security_alert_entity_replace", tool: "fix_security_finding", target: "alert_entity_replace:freezer_door",
        choose: true, choices: ["binary_sensor.door", "binary_sensor.gate"] } })]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "al", outcome: "pending_approval", approval_id: "appr_9" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    const details = area("Details");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    await waitFor(() => expect(within(details).getByRole("button", { name: "Choose Replacement" })).toBeInTheDocument());
    expect(within(details).queryByRole("combobox")).toBeNull();
    fireEvent.click(within(details).getByRole("button", { name: "Choose Replacement" }));
    fireEvent.change(within(details).getByRole("combobox"), { target: { value: "binary_sensor.gate" } });
    fireEvent.click(within(details).getByRole("button", { name: "Replace" }));
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("al", "binary_sensor.gate"));
  });

  it("says which entity a replacement stands in for, and that a helper that cannot reload waits for a restart", async () => {
    getHealthReport.mockResolvedValue(report([finding("um", {
      section: "references", problem: "helper_source_missing", severity: "medium", name: "Daily Water", object_kind: "entity",
      object_id: "sensor.daily_water", evidence: { missing_parts: [{ field: "source", value: "sensor.water_old" }] }, fixable: true,
      fix: { kind: "security_helper_source_replace", tool: "fix_security_finding", target: "helper_source_replace:sensor.daily_water",
        choose: true, choices: ["sensor.water_total"], choices_total: 1, replaces: "sensor.water_old", restart: true } })]));
    getHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    const details = area("Details");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(await within(details).findByRole("button", { name: "Choose Replacement" }));
    expect(details).toHaveTextContent("Missing: sensor.water_old");
    expect(details).toHaveTextContent("Home Assistant applies the change after it restarts");
    expect(details).not.toHaveTextContent("reloads right away");
  });

  it("offers areas by name for a template entry's missing area and queues the pick by its ID", async () => {
    getHealthReport.mockResolvedValue(report([finding("ta", {
      section: "references", problem: "references_missing_ids", severity: "medium", name: "Morning Check", object_kind: "template",
      object_id: "sensor.morning_check", evidence: { refs: [{ path: "config.actions[0].target.area_id", kind: "area", id: "old_shed" }] },
      fixable: true, fix: { kind: "security_template_reference_replace", tool: "fix_security_finding",
        target: "template_reference_replace:sensor.morning_check:area:old_shed", choose: true, choices: ["shed", "garden_2"],
        choices_total: 2, choice_names: { shed: "Shed", garden_2: "Back Garden" }, replaces: "old_shed", restart: false } })]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "ta", outcome: "pending_approval", approval_id: "appr_10" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    const details = area("Details");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    fireEvent.click(await within(details).findByRole("button", { name: "Choose Replacement" }));
    expect(details).toHaveTextContent("that action then controls what you select");
    expect(within(details).getAllByRole("option").map((o) => o.textContent)).toEqual(["Shed", "Back Garden"]);
    fireEvent.change(within(details).getByRole("combobox"), { target: { value: "garden_2" } });
    fireEvent.click(within(details).getByRole("button", { name: "Replace" }));
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("ta", "garden_2"));
  });

  it("offers Remove for an unused custom integration and says no copy is kept", async () => {
    getHealthReport.mockResolvedValue(report([finding("iu", {
      section: "tidy", problem: "integration_unused", severity: "low", name: "Old Sprinkler", object_kind: "integration",
      object_id: "old_sprinkler", params: { unchanged_days: 40 }, fixable: true,
      fix: { kind: "security_integration_remove", tool: "fix_security_finding", target: "integration_remove:old_sprinkler" } })]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "iu", outcome: "pending_approval", approval_id: "appr_9" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    const details = area("Details");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const remove = await within(details).findByRole("button", { name: "Remove" });
    expect(details).toHaveTextContent("keeps no copy");
    fireEvent.click(remove);
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("iu"));
  });

  it("queues a Matter map from its finding and shows a Matter router's cut-off devices and signal", async () => {
    getHealthReport.mockResolvedValue(report([finding("mm", {
      section: "radio", problem: "matter_mesh_unmapped", severity: "low", name: "Matter", object_kind: "system",
      object_id: "matter_mesh", fixable: true, fix: { kind: "matter_map", tool: "scan_radio_network", target: "matter" } }),
    finding("mw", { section: "radio", problem: "matter_weak_link", severity: "low", name: "Gate Contact",
      params: { strength: "weak" }, evidence: { lqi: 15, rssi: -91 }, manual: "device_visit" })]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "mm", outcome: "pending_approval", approval_id: "appr_8" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("isn't mapped"))!).getAllByRole("cell")[1]);
    const map = await within(details).findByRole("button", { name: "Map the Matter Network" });
    expect(details).toHaveTextContent("The Thread mesh is busier while it runs");
    fireEvent.click(map);
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("mm"));
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Gate Contact"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("Every Matter link this device has is weak"));
    expect(details).toHaveTextContent("Best signal (RSSI)");
    expect(within(details).queryByRole("button", { name: "Map the Matter Network" })).toBeNull();
  });

  it("forgets a new sign-in place from its finding, so the next checkup reports it again", async () => {
    getHealthReport.mockResolvedValue(report([finding("s1", {
      section: "signin", problem: "signin_new_place", severity: "medium", name: "Ann", object_kind: "user",
      object_id: "u1:2001:db8::7", evidence: { address: "2001:db8::7" }, manual: "review_sessions" })]));
    getHealthGrant.mockResolvedValue(GRANT);
    forgetHealthPlaces.mockResolvedValue({ users: [], learned: true, forgotten: 1 });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    const details = area("Details");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const forget = await within(details).findByRole("button", { name: "Forget This Place" });
    fireEvent.click(forget);
    // Forget asks once more in place: a red Forget beside Cancel; Cancel puts the first button back.
    expect(forgetHealthPlaces).not.toHaveBeenCalled();
    fireEvent.click(within(details).getByRole("button", { name: "Cancel" }));
    fireEvent.click(within(details).getByRole("button", { name: "Forget This Place" }));
    const confirm = within(details).getByRole("button", { name: "Forget This Place" });
    expect(confirm).toHaveClass("is-danger");
    fireEvent.click(confirm);
    // An IPv6 address keeps its colons: only the user id comes before the first one.
    await waitFor(() => expect(forgetHealthPlaces).toHaveBeenCalledWith({ user_id: "u1", address: "2001:db8::7" }));
    await waitFor(() => expect(details).toHaveTextContent("the next scan reports it again"));
    expect(within(details).getByRole("button", { name: "Forget This Place" })).toBeDisabled();
  });

  it("says when an update's release notes could not be read, beside its release link", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("u1", { section: "updates", problem: "update_pending", severity: "low", name: "Home Assistant Core",
        params: { installed: "2026.11.0", latest: "2026.12.0", days: 2, review: "not_read" },
        evidence: { release_url: "https://www.home-assistant.io/latest-release-notes/" } }),
      finding("u2", { section: "updates", problem: "update_pending", severity: "low", name: "Add-on",
        params: { installed: "1.0", latest: "1.1", days: 2, review: "routine" } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Home Assistant Core"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("couldn't read this update's release notes"));
    expect(within(details).getByRole("link", { name: /latest-release-notes/ })).toBeInTheDocument();
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Add-on"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("Add-on"));
    expect(details).not.toHaveTextContent("couldn't read");
  });

  it("shows where sign-in addresses are, credits DB-IP only in the Guide, and names the country in the reader's language", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("f1", { section: "signin", problem: "signin_failed", severity: "medium", name: "Home Assistant",
        object_kind: "system", params: { count: 12 }, evidence: {
          addresses: ["81.2.69.160"], locations: [{ address: "81.2.69.160", country: "GB", network: "Andrews & Arnold Ltd" }] } }),
      finding("f2", { section: "signin", problem: "signin_admin_no_mfa", severity: "high", name: "admin", object_kind: "user" }),
      finding("f3", { section: "signin", problem: "signin_new_place", severity: "high", name: "Ann", object_kind: "user",
        object_id: "u1:81.2.69.20", evidence: { address: "81.2.69.20", location: { country: "DE", network: "Hetzner Online GmbH" },
          unusual: ["new_country", "data_centre", "something_else"] } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(3));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Ann"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("Germany, Hetzner Online GmbH"));
    expect(details).toHaveTextContent("No usual sign-in place is in this country, and it isn't your home country.");
    expect(details).toHaveTextContent("A data center, cloud, or VPN network that none of the usual sign-in places uses.");
    expect(details).not.toHaveTextContent("something_else");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Home Assistant"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("81.2.69.160: United Kingdom, Andrews & Arnold Ltd"));
    expect(within(details).queryByRole("link", { name: "DB-IP" })).toBeNull();
  });

  it("shows nothing but the off notice, and no badge, while Health Checkup is off", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high" })]));
    renderHealth(false);
    await act(async () => {});
    expect(area("Summary window")).toHaveTextContent("Health Checkup is disabled in Settings.");
    expect(area("Findings")).toHaveTextContent("Health Checkup is disabled in Settings.");
    expect(screen.getByRole("status", { name: "badge" })).toHaveTextContent("0");
    expect(getHealthGrant).not.toHaveBeenCalled();
  });

  it("shows labelled evidence an operator can use, never the battery estimate's internals", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("b1", { section: "batteries", problem: "battery_low_slow", severity: "low", name: "Outside Temperature",
        evidence: { level: 12, status: "no_estimate", reason: "not_draining", rate_per_day: 0, replacements: [], battery_type: "CR2032" } }),
      finding("l1", { section: "logs", problem: "log_errors", severity: "medium", name: "zha",
        evidence: { samples: ["Device did not respond"] } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const pick = (name: string) => fireEvent.click(within(rows().find((r) => r.textContent?.includes(name))!).getAllByRole("cell")[1]);
    pick("Outside Temperature");
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Battery type"));
    expect(details).toHaveTextContent("CR2032");
    for (const raw of ["no_estimate", "not_draining", "rate_per_day", "replacements"]) expect(details).not.toHaveTextContent(raw);
    pick("zha");
    await waitFor(() => expect(details).toHaveTextContent("Log excerpt"));
    expect(details).toHaveTextContent("Device did not respond");
  });

  it("gives the shared cause in Why only to a finding the review gave no reason of its own", async () => {
    const triaged = report([
      finding("p1", { severity: "medium", name: "Porch plug", verdict: "real", verdict_by: "model", triage: { verdict: "real", cause: 0 } }),
      finding("p2", { severity: "medium", name: "Porch light", verdict: "real", verdict_by: "model", triage: { verdict: "real", reason: "The light itself.", cause: 0 } }),
    ]);
    triaged.scan!.triage = { by: "model", model: "m", judged: 2, causes: [{ refs: ["p1", "p2"], cause: "The porch circuit tripped." }], sent: { findings: [] } };
    getHealthReport.mockResolvedValue(triaged);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Porch plug"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(part(details, "why")).toHaveTextContent(/^The porch circuit tripped\./));
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Porch light"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(part(details, "why")).toHaveTextContent(/^The light itself\./));
  });

  it("shows a lone probably fine finding as its own row, never folded into a row of one", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("xmas", { severity: "high", name: "Christmas lights", verdict: "expected", verdict_by: "model",
        triage: { verdict: "expected", reason: "Out of season." } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Christmas lights");
    expect(rows()[0]).toHaveTextContent("Probably Fine");
    expect(within(rows()[0]).queryByRole("button", { name: /^Expand / })).toBeNull();
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(part(details, "why")).toHaveTextContent("Out of season."));
    // Judged probably fine: no severity beside the verdict.
    expect(verdictLabel(details)).toEqual(["Probably Fine"]);
  });

  it("says how long a problem has lasted in words, never zero hours, and shows no Since line", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("pump", { section: "problems", problem: "problem_reported", object_kind: "entity", object_id: "binary_sensor.pump_fault",
        name: "Pump fault", params: { hours: 0 }, since: "2026-11-22T07:59:00Z" }),
      finding("matter", { section: "integrations", problem: "integration_broken", severity: "high", object_kind: "entry",
        object_id: "entry_matter", name: "Matter", params: { state: "setup_retry", domain: "matter", hours: 89 }, since: "2026-11-18T15:00:00Z" }),
      finding("hub", { params: { hours: 5 }, name: "Hub" }),
      finding("crash", { section: "logs", problem: "crash_recorded", severity: "high", object_kind: "system", object_id: "fault_log",
        name: "Home Assistant", params: { error: "Segmentation fault", count: 2, written: "2026-11-13T07:12:00Z" },
        evidence: { frames: ['File "homeassistant/util/dt.py", line 234 in parse_datetime'] }, manual: "delete_crash_log" }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(4));
    const text = rows().map((row) => row.textContent).join("\n");
    // Under an hour counts minutes, at least one.
    expect(text).toContain("Has reported a problem for one minute");
    expect(text).toContain("Hasn't started for three days, and Home Assistant keeps retrying");
    expect(text).toContain("Has been offline for five hours");
    expect(text).toMatch(/Crashed two times, last on .+: Segmentation fault/);
    expect(text).not.toMatch(/0 hours|setup_retry/);
    fireEvent.click(within(rows().find((row) => row.textContent?.includes("Pump fault"))!).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Pump fault"));
    expect(details).not.toHaveTextContent("Since");
    fireEvent.click(within(rows().find((row) => row.textContent?.includes("Crashed"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("Where it crashed"));
    expect(details).toHaveTextContent("parse_datetime");
    expect(details).toHaveTextContent("home-assistant.log.fault");
  });

  it("reads what devices report in words: alarms, jams, errors and the state a change stopped in", async () => {
    const report_ = (ref: string, problem: string, name: string, params: Record<string, unknown>, manual: string, severity: HealthSeverity = "high") =>
      finding(ref, { section: "problems", problem, severity, object_kind: "entity", object_id: `x.${ref}`, name, params, manual });
    getHealthReport.mockResolvedValue(report([
      report_("leak", "water_detected", "Laundry Leak", { hours: 3 }, "check_for_alarm"),
      report_("lock", "lock_jammed", "Front Door", { hours: 80 }, "clear_jam"),
      report_("door", "state_stuck", "Garage Door", { hours: 2, state: "opening" }, "device_visit", "medium"),
      report_("alarm", "state_stuck", "House Alarm", { hours: 4, state: "pending" }, "device_visit", "medium"),
      // A state the panel has no words for reads as stuck partway, never as a raw state.
      report_("odd", "state_stuck", "Odd Thing", { hours: 6, state: "wobbling" }, "device_visit", "medium"),
      report_("mower", "device_error", "Garden Robot", { hours: 26 }, "clear_device_error", "medium"),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(6));
    const text = rows().map((row) => row.textContent).join("\n");
    expect(text).toContain("Detecting water for three hours");
    // Hours up to 72, then whole days: never "239 hours".
    expect(text).toContain("Jammed for three days");
    expect(text).toContain("Stuck opening for two hours");
    expect(text).toContain("Stuck in its entry delay for four hours");
    expect(text).toContain("Stuck partway for six hours");
    expect(text).toContain("Reporting an error for 26 hours");
    expect(text).not.toMatch(/wobbling|state_stuck|lock_jammed/);
    fireEvent.click(within(rows().find((row) => row.textContent?.includes("Front Door"))!).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(part(details, "todo")).toHaveTextContent("Check that the door is fully closed and nothing blocks the bolt"));
    expect(part(details, "why")).toHaveTextContent("Until you clear the jam, the door might not be locked.");
  });

  it("folds findings judged probably fine into one last row, kept out of the counts and badge", async () => {
    const triaged = report([
      finding("hi1", { severity: "high", name: "Smoke alarm", verdict: "real", verdict_by: "model", rule_severity: "medium",
        triage: { verdict: "real", severity: "high", reason: "A safety device.", cause: 0 } }),
      finding("xmas", { severity: "high", name: "Christmas lights", verdict: "expected", verdict_by: "model",
        triage: { verdict: "expected", reason: "Out of season." } }),
      finding("oven", { severity: "low", name: "Oven probe", verdict: "expected", verdict_by: "admin", triage: { verdict: "real" } }),
    ]);
    triaged.scan!.triage = { by: "model", model: "claude-sonnet-5-5", judged: 3, causes: [{ refs: ["hi1", "xmas"], cause: "Kitchen power cut." }], sent: { findings: [] } };
    triaged.high = 1;
    getHealthReport.mockResolvedValue(triaged);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(rows()[0]).toHaveTextContent("Smoke alarm");
    expect(rows()[1]).toHaveTextContent("Two findings judged probably fine");
    expect(screen.getByRole("status", { name: "badge" })).toHaveTextContent("1");
    const summary = area("Summary window");
    // Who reviewed the findings is not repeated in the summary; the cause leads with icons of what it is about.
    expect(summary).not.toHaveTextContent("reviewed 3 findings");
    expect(summary).toHaveTextContent("Kitchen power cut.");
    expect(summary.querySelectorAll(".phx-health-cause-text .phx-subject-icon")).toHaveLength(1);
    // Each cause names its findings one per line, folded away until opened.
    const fold = within(summary).getByText("Two findings").closest("details")!;
    expect(fold.open).toBe(false);
    expect([...fold.querySelectorAll("li")].map((li) => li.textContent)).toEqual(["Smoke alarm", "Christmas lights"]);
    // Each name opens its page in Home Assistant.
    expect(within(fold).getByRole("link", { name: "Smoke alarm" })).toHaveAttribute("href", "/config/devices/device/dev_hi1");

    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    // Why gives the finding's own reason, which names this finding; the cause it shares heads its group in the summary.
    await waitFor(() => expect(part(details, "why")).toHaveTextContent(/^A safety device\./));
    expect(part(details, "why")).not.toHaveTextContent("Kitchen power cut.");
    expect(details.querySelector(".phx-detail-head .is-attention")).toHaveTextContent("Needs Attention");
    expect(verdictLabel(details)).toEqual(["High"]);
    expect(details.querySelector(".phx-status-block")).toHaveClass("is-error");
    // Which model judged is no help to the reader.
    expect(details).not.toHaveTextContent("claude-sonnet-5-5");
    // The severity at the top is the reviewed one; the rules' own would only contradict it.
    expect(details).not.toHaveTextContent("rules ranked");
    expect(details).not.toHaveTextContent("Shared cause");
    fireEvent.click(within(details).getByRole("button", { name: "Mark Probably Fine" }));
    await waitFor(() => expect(setHealthVerdict).toHaveBeenCalledWith("hi1", "expected"));

    fireEvent.click(within(rows()[1]).getByRole("button", { name: /^Expand / }));
    const oven = await waitFor(() => rows().find((r) => r.textContent?.includes("Oven probe"))!);
    // Each finding in the row shows its own reason once chosen.
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Christmas lights"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("Out of season."));
    fireEvent.click(within(oven).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("Set by an administrator."));
    fireEvent.click(within(details).getByRole("button", { name: "Use Review's Verdict" }));
    await waitFor(() => expect(clearHealthVerdict).toHaveBeenCalledWith("oven"));
    fireEvent.click(within(details).getByRole("button", { name: "Mark Needs Attention" }));
    await waitFor(() => expect(setHealthVerdict).toHaveBeenCalledWith("oven", "real"));
  });

  it("lists the automations behind a control path finding, and says when the section needs a model", async () => {
    const scanned = report([finding("cp1", { section: "control", problem: "control_conflict", object_kind: "entity", object_id: "light.path",
      name: "Path Lights", verdict: "real", verdict_by: "model", triage: { verdict: "real", reason: "Both run at sunset." },
      evidence: { reason: "Both run at sunset.", drivers: [
        { by: "Path at Sunset", holder: "automation:path_on", action: "light.turn_on", when: ["sun event sunset"] },
        { by: "Path at Sunset", holder: "automation:path_on", action: "light.turn_off", when: ["sun event sunset"] },
        { by: "Quiet at Sunset", holder: "automation:quiet", action: "scene sets off", via: "scene Garden Quiet", when: ["sun event sunset"] },
        // A scan from before drivers named their holder: the name alone.
        { by: "Old Rule", action: "light.turn_off", when: ["time 23:00"] }] } })]);
    scanned.scan!.coverage = { control: { status: "skipped", reason: "no_model", checked: 4 } };
    getHealthReport.mockResolvedValue(scanned);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Automations work against each other");
    expect(rows()[0]).not.toHaveTextContent("on it");
    expect(area("Summary window")).toHaveTextContent("Skipped (needs an AI model) (4 checked)");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Cause"));
    // Each automation once, linked to its editor with a copy button; what it does is left to the reason.
    const causes = [...details.querySelectorAll(".phx-health-drivers li")];
    expect(causes.map((li) => li.textContent)).toEqual(["Path at Sunset", "Quiet at Sunset", "Old Rule"]);
    expect(within(causes[0] as HTMLElement).getByRole("link", { name: "Path at Sunset" })).toHaveAttribute("href", "/config/automation/edit/path_on");
    expect(within(causes[0] as HTMLElement).getByRole("button", { name: "Copy ID" })).toBeInTheDocument();
    expect(within(causes[2] as HTMLElement).queryByRole("link")).toBeNull();
    expect(details).not.toHaveTextContent("light.turn_on");
    // The reason says once, in the callout.
    expect(details.textContent!.split("Both run at sunset.").length - 1).toBe(1);
  });

  it("says when no model reviewed the findings", async () => {
    const plain = report([finding("a")]);
    plain.scan!.triage = { by: null };
    getHealthReport.mockResolvedValue(plain);
    renderHealth();
    await waitFor(() => expect(area("Summary window")).toHaveTextContent("No model reviewed these findings"));
  });

  it("asks for an API provider before the first scan when none is set up", async () => {
    getHealthReport.mockResolvedValue({ ...report([]), scan: null, providers: 0 });
    renderHealth();
    const summary = area("Summary window");
    await waitFor(() => expect(summary).toHaveTextContent("Add a provider account in AI Providers to scan the home."));
    expect(within(summary).queryByRole("button", { name: "Scan the Home" })).toBeNull();
    expect(within(summary).getByRole("button", { name: "Add a Provider Account" })).toHaveClass("phx-health-scan-button");
  });

  it("says why a scan failed even before any scan finished", async () => {
    getHealthReport.mockResolvedValue({ ...report([]), scan: null, providers: 1, failure: { reason: "no_model", at: "2026-11-22T09:00:00Z" } });
    renderHealth();
    const summary = area("Summary window");
    await waitFor(() => expect(summary.querySelector(".phx-health-failure")).not.toBeNull());
    expect(summary).toHaveTextContent("No AI model is available.");
    expect(within(summary).getByRole("button", { name: "Scan the Home" })).toBeInTheDocument();
  });

  it("names problems gone since the last scan as the summary's last item, and links and copies an entity in a cause", async () => {
    const scanned = { ...report([finding("e1", { object_kind: "entity", object_id: "binary_sensor.kitchen_leak", name: "Kitchen leak" })]),
      resolved: [{ ref: "old1", section: "devices", name: "Old", problem: "device_offline" }, { ref: "old2", section: "devices", name: "Old 2", problem: "device_offline" }] };
    scanned.scan!.triage = { by: "model", model: "m", judged: 1, causes: [{ refs: ["e1"], cause: "Coordinator restart." }], sent: { findings: [] } };
    getHealthReport.mockResolvedValue(scanned);
    renderHealth();
    const summary = area("Summary window");
    await waitFor(() => expect(summary).toHaveTextContent("Two problems from the last scan are gone."));
    const gone = summary.querySelector(".phx-health-summary-card .phx-health-gone li")!;
    expect(gone).toHaveTextContent("Two problems from the last scan are gone.");
    expect(gone.querySelector(".phx-subject-icons")).toHaveAttribute("data-slots", "2");
    const fold = summary.querySelector(".phx-health-cause details")!;
    expect(within(fold as HTMLElement).getByRole("link", { name: "Kitchen leak" })).toHaveAttribute("href", "/config/entities?search=binary_sensor.kitchen_leak");
    expect(within(fold as HTMLElement).getByRole("button", { name: "Copy entity ID" })).toBeInTheDocument();
    // A device's name copies its device ID.
    expect(within(summary.querySelectorAll(".phx-health-cause details")[0] as HTMLElement).queryAllByRole("button", { name: /Copy/ })).toHaveLength(1);
  });

  it("shows a summary written as plain text one paragraph at a time", async () => {
    getHealthReport.mockResolvedValue({ ...report([]), summary: { text: "Two problems matter.\n\nTake a backup first.\n\n", sent: {}, model: "m" } });
    renderHealth();
    await waitFor(() => expect(area("Summary window")).toHaveTextContent("Take a backup first."));
    const paragraphs = [...area("Summary window").querySelectorAll(".phx-health-summary-text")].map((p) => p.textContent);
    expect(paragraphs).toEqual(["Two problems matter.", "Take a backup first."]);
    // The summary comes first, under its title and count; coverage and what was sent stay folded below it.
    const summary = area("Summary window");
    expect(summary.querySelector(".phx-health-summary-total")).toHaveTextContent("Zero findings");
    const order = [...summary.querySelectorAll("h3, h4, details > summary")].map((el) => el.textContent);
    expect(order).toEqual(["Summary", "Notable Findings", "What the Scan Covered", "Sent to the AI Model"]);
    expect([...summary.querySelectorAll("details.phx-disclosure")].every((d) => !(d as HTMLDetailsElement).open)).toBe(true);
    // Each request sent has its own copy button in its corner; no review ran, so only the summary's.
    const sent = summary.querySelectorAll(".phx-health-sent-box");
    expect(sent).toHaveLength(1);
    expect(within(sent[0] as HTMLElement).getByRole("button", { name: "Copy what was sent for the summary" })).toHaveAttribute("data-help", "help.copyText");
  });

  it("shows the notable findings under High, Medium and Noteworthy, each led by icons of what it is about", async () => {
    const findings = [
      finding("b1", { severity: "high", name: "Backups", object_kind: "system", object_id: "backup" }),
      finding("z1", { severity: "medium", name: "Plug", object_kind: "device", object_id: "dev1" }),
      finding("a1", { severity: "low", name: "Old routine", object_kind: "automation", object_id: "automation.old" }),
    ];
    getHealthReport.mockResolvedValue({ ...report(findings), summary: { text: "x", sent: {}, model: "m", items: {
      high: [{ text: "Backups have failed since 22 Nov.", refs: ["b1"] }],
      medium: [],
      noteworthy: [{ text: "Repoint the old routine.", refs: ["a1", "gone"] }, { text: "Look at the network as a whole.", refs: [] }],
    } } });
    renderHealth();
    const summary = area("Summary window");
    await waitFor(() => expect(summary).toHaveTextContent("Backups have failed since 22 Nov."));
    expect(summary.querySelector(".phx-health-summary-total")).toHaveTextContent("Three findings");
    const groups = [...summary.querySelectorAll(".phx-health-notable-group")].map((g) => g.querySelector(".phx-health-notable-label")!.textContent);
    expect(groups).toEqual(["High", "Noteworthy"]);
    const icons = (text: string) => [...within(summary).getByText(text).closest("li")!.querySelectorAll(".phx-subject-icon svg")]
      .map((svg) => [...svg.classList].find((c) => c.startsWith("phx-icon-")));
    expect(icons("Backups have failed since 22 Nov.")).toEqual(["phx-icon-backup"]);
    expect(icons("Repoint the old routine.")).toEqual(["phx-icon-automation"]);
    expect(icons("Look at the network as a whole.")).toEqual([]);
    expect(summary).not.toHaveTextContent("x");
  });

  it("leads with the review's replacement, lists the others, and links entities with a copy button in lists and prose", async () => {
    (globalThis as { __hass?: unknown }).__hass = undefined;
    getHealthReport.mockResolvedValue(report([finding("r2", {
      section: "references", problem: "references_broken", severity: "medium", object_kind: "automation", object_id: "a1",
      name: "AC turns on", params: { count: 1 }, verdict: "real", verdict_by: "model",
      triage: { verdict: "real", reason: "This automation references switch.garden_pump, which no longer exists.",
        replacements: { "switch.garden_pump": "switch.garden_pump_zb" } },
      evidence: { missing_entities: ["switch.garden_pump"], replacements: [{ missing: "switch.garden_pump",
        likely: ["switch.garden_pump_zb"], less_likely: ["switch.garden_pump_zb_child_lock"] }] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("References one missing entity");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Likely replacement"));
    const evidence = details.querySelector(".phx-health-evidence")!;
    // With one missing entity it is the first row, not a heading, and the separate list is gone.
    expect([...evidence.querySelectorAll("dt")].map((dt) => dt.textContent)).toEqual(["Missing entity", "Likely replacement"]);
    expect(evidence.querySelectorAll("dd")[1]).toHaveTextContent("switch.garden_pump_zb");
    // Once the review has picked, the less likely ones are left out.
    expect(evidence).not.toHaveTextContent("switch.garden_pump_zb_child_lock");
    expect(details).not.toHaveTextContent("For switch.garden_pump:");
    expect(details).not.toHaveTextContent("Missing entities");
    // The entity in the review's sentence, and each one listed, can be copied.
    const reason = part(details, "why")!;
    expect(within(reason as HTMLElement).getByRole("button", { name: "Copy entity ID" })).toBeTruthy();
    expect(within(details).getAllByRole("button", { name: "Copy entity ID" }).length).toBeGreaterThanOrEqual(3);
  });

  it("says only that a replacement can't be determined when the review finds none fits, never the looser candidates", async () => {
    getHealthReport.mockResolvedValue(report([finding("r5", {
      section: "references", problem: "references_broken", severity: "low", object_kind: "automation", object_id: "a9",
      name: "Hallway Button", params: { count: 1 }, verdict: "real", verdict_by: "model",
      triage: { verdict: "real", reason: "Gone.", replacements: { "sensor.hallway_button_zb_action": null } },
      evidence: { missing_entities: ["sensor.hallway_button_zb_action"], replacements: [{ missing: "sensor.hallway_button_zb_action",
        likely: [], less_likely: ["sensor.hallway_button_zb_battery"] }] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Likely replacementCouldn't find a replacement."));
    expect(details).not.toHaveTextContent("sensor.hallway_button_zb_battery");
    expect(details).not.toHaveTextContent("Less likely");
  });

  it("groups several missing entities, names live ones by their name, and says when none has a candidate", async () => {
    hassState.value = { states: { "switch.garden_pump_zb": { attributes: { friendly_name: "Garden Pump ZB" } } } };
    getHealthReport.mockResolvedValue(report([finding("r4", {
      section: "references", problem: "references_broken", severity: "medium", object_kind: "dashboard", object_id: "fox",
      name: "Fox House", params: { count: 2 },
      evidence: { missing_entities: ["script.patio_lights_off", "switch.garden_pump"], replacements: [
        { missing: "switch.garden_pump", likely: ["switch.garden_pump_zb"], less_likely: [] }] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const groups = await waitFor(() => { const found = details.querySelectorAll(".phx-health-replacement-group"); expect(found).toHaveLength(2); return found; });
    expect(groups[0]).toHaveTextContent("For script.patio_lights_off:");
    expect(groups[0]).toHaveTextContent("Couldn't find a replacement.");
    const live = within(groups[1] as HTMLElement).getByRole("link", { name: "Garden Pump ZB" });
    expect(live).toHaveAttribute("title", "switch.garden_pump_zb");
    expect(details).not.toHaveTextContent("Missing entities");
  });

  it("names a dashboard reference by its view, section, card and entry, the view linked", async () => {
    getHealthReport.mockResolvedValue(report([finding("r3", {
      section: "references", problem: "references_broken", severity: "low", object_kind: "dashboard", object_id: "home",
      name: "Things for use later", params: { count: 1 },
      evidence: { missing_entities: ["sensor.garden_pump_trigger_source"],
        card_paths: ["views[0].sections[0].cards[2].entities[1].entity"],
        card_locations: [{ view: "Garden", view_index: 0, view_url: "/home/garden", section: "Watering", section_index: 0,
          card_index: 2, card_type: "entities", card: "Pump", row: 2 },
          { view_index: 1, view_url: "/home/1", card_index: 0, card_type: "custom:mushroom-entity-card" }] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const grid = await within(details).findByRole("table", { name: "Where on the dashboard" });
    expect(within(grid).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["View", "Section", "Card", "Entry"]);
    expect(within(grid).getAllByRole("row")[1]).toHaveTextContent("GardenWateringPump (entities)2");
    expect(within(grid).getAllByRole("row")[2]).toHaveTextContent("View 2mushroom-entity-card");
    expect(details).not.toHaveTextContent("views[0]");
    fireEvent.click(within(grid).getByRole("link", { name: "Garden" }));
    expect(window.location.pathname).toBe("/home/garden");
    window.history.pushState(null, "", "/");
  });

  it("says which line of which file blocks a fix Phoenix could make", async () => {
    getHealthReport.mockResolvedValue(report([finding("cb", {
      section: "database", problem: "entity_chatty", severity: "medium", object_kind: "entity", object_id: "sensor.ct3",
      name: "CT3 Power", params: { per_day: 14840 }, manual: "yaml_edit",
      evidence: { repair_blocked: { file: "configuration.yaml", line: 19 } },
    }), finding("sc", {
      section: "secrets", problem: "secret_in_comment", severity: "medium", object_kind: "file",
      object_id: "configuration.yaml:comment", name: "configuration.yaml", params: { count: 2 }, manual: "remove_secret_comment",
      evidence: { lines: ["19", "54"] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    fireEvent.click(within(rows().find((row) => row.textContent?.includes("CT3 Power"))!).getAllByRole("cell")[1]);
    expect(area("Details")).toHaveTextContent(
      "Phoenix could make this change, but line 19 of configuration.yaml holds a password or key, even if it's commented out. Remove it or move it to secrets.yaml, then select Check Again.");
    expect(rows().find((row) => row.textContent?.includes("configuration.yaml"))).toHaveTextContent("Passwords or keys left in comments in this file: 2");
  });

  it("lists each broken reference with where it is, what it names and what is wrong", async () => {
    getHealthReport.mockResolvedValue(report([finding("x1", {
      section: "references", problem: "references_missing_ids", severity: "high", object_kind: "automation", object_id: "a1",
      name: "Morning", params: { count: 2 },
      evidence: { refs: [{ path: "config.actions[2].target.area_id[1]", kind: "area", id: "old_porch" },
        { path: "config.actions[0].action", action: "select.select_option", entity: "input_select.house_mode" },
        { path: "config.actions[1].action", action: "media_player.turn_on", entity: "media_player.tv", unsupported: true }] },
    }), finding("x2", {
      section: "references", problem: "assist_pipeline_broken", severity: "medium", object_kind: "pipeline", object_id: "p1",
      name: "Kitchen", params: { count: 1 }, manual: "open_in_ha",
      evidence: { missing_parts: [{ field: "tts_engine", value: "tts.old_voice" }] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const morning = rows().find((row) => row.textContent?.includes("Morning"))!;
    expect(morning).toHaveTextContent("Points at devices, areas, floors, or labels that are gone");
    fireEvent.click(within(morning).getAllByRole("cell")[1]);
    const details = area("Details");
    const grid = await within(details).findByRole("table", { name: "References" });
    expect(within(grid).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Where", "Reference", "Mistake"]);
    expect(within(grid).getAllByRole("row")[1]).toHaveTextContent("config.actions[2].target.area_id[1]old_porchNo such area");
    expect(within(grid).getAllByRole("row")[2]).toHaveTextContent("input_select.house_modeselect.select_option doesn't apply to it");
    // The right kind of entity, whose device lacks the feature: not a wrong domain.
    expect(within(grid).getAllByRole("row")[3]).toHaveTextContent("media_player.tvDoesn't support media_player.turn_on");
    const kitchen = rows().find((row) => row.textContent?.includes("Kitchen"))!;
    fireEvent.click(within(kitchen).getAllByRole("cell")[1]);
    const parts = await within(area("Details")).findByRole("table", { name: "What is missing" });
    expect(within(parts).getAllByRole("row")[1]).toHaveTextContent("tts_enginetts.old_voice");
    fireEvent.click(within(area("Details")).getByRole("button", { name: "View in Home Assistant" }));
    expect(window.location.pathname).toBe("/config/voice-assistants/assistants");
    window.history.pushState(null, "", "/");
  });

  it("names what a dashboard or an automation points at that no entity, account or view has", async () => {
    getHealthReport.mockResolvedValue(report([finding("x1", {
      section: "references", problem: "references_wrong_case", severity: "low", object_kind: "dashboard", object_id: "lovelace",
      name: "Home", params: { count: 3 }, manual: "open_in_ha",
      evidence: { refs: [{ path: "views[0].cards[2].entity", kind: "case", id: "light.Porch", entity: "light.porch" },
        { path: "views[0].visible[1].user", kind: "user", id: "0f0f" },
        { path: "views[0].cards[0].navigation_path", kind: "view", id: "/lovelace/garden" }] },
    }), finding("x2", {
      section: "references", problem: "state_value_impossible", severity: "medium", object_kind: "automation", object_id: "a1",
      name: "Evening", params: { count: 2 },
      evidence: { refs: [{ path: "config.triggers[0].to", kind: "state", entity: "light.porch", id: "On" },
        { path: "config.triggers[1].attribute", kind: "attribute", entity: "light.porch", id: "brightnes" }] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const home = rows().find((row) => row.textContent?.includes("Home"))!;
    expect(home).toHaveTextContent("Names entities with capital letters");
    fireEvent.click(within(home).getAllByRole("cell")[1]);
    const grid = await within(area("Details")).findByRole("table", { name: "References" });
    expect(within(grid).getAllByRole("row")[1]).toHaveTextContent("light.PorchWritten with capital letters");
    expect(within(grid).getAllByRole("row")[2]).toHaveTextContent("0f0fNo such user");
    expect(within(grid).getAllByRole("row")[3]).toHaveTextContent("/lovelace/gardenNo such view");
    const evening = rows().find((row) => row.textContent?.includes("Evening"))!;
    expect(evening).toHaveTextContent("Waits for a state the entity never has");
    fireEvent.click(within(evening).getAllByRole("cell")[1]);
    const values = await within(area("Details")).findByRole("table", { name: "References" });
    expect(within(values).getAllByRole("row")[1]).toHaveTextContent("light.porchNever in the state On");
    expect(within(values).getAllByRole("row")[2]).toHaveTextContent("light.porchHas no attribute brightnes");
  });

  it("lists devices missing from the Energy dashboard and always-on devices with their amounts", async () => {
    getHealthReport.mockResolvedValue(report([finding("x1", {
      section: "statistics", problem: "energy_devices_untracked", severity: "low", object_kind: "system", object_id: "energy_devices",
      name: "Energy dashboard", params: { count: 1, days: 7 }, manual: "open_in_ha",
      evidence: { devices: [{ device: "Pool Heater", device_id: "d1", entity: "sensor.pool_heater_energy", kwh: 49 }] },
    }), finding("x2", {
      section: "statistics", problem: "always_on_power", severity: "low", object_kind: "system", object_id: "always_on_power",
      name: "Always-on power", params: { count: 1, days: 7 }, manual: "open_in_ha",
      evidence: { always_on: [{ device: "Network Rack", device_id: "d2", entity: "sensor.network_rack_power", watts: 80 }] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const energy = rows().find((row) => row.textContent?.includes("Energy dashboard"))!;
    expect(energy).toHaveTextContent("Doesn't count devices that measure energy");
    fireEvent.click(within(energy).getAllByRole("cell")[1]);
    const devices = await within(area("Details")).findByRole("table", { name: "Devices not on the Energy dashboard" });
    expect(within(devices).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Device", "Entity", "Measured in the past week (kWh)"]);
    expect(within(devices).getAllByRole("row")[1]).toHaveTextContent("Pool Heater");
    expect(within(devices).getAllByRole("row")[1]).toHaveTextContent("49");
    const always = rows().find((row) => row.textContent?.includes("Always-on power"))!;
    fireEvent.click(within(always).getAllByRole("cell")[1]);
    const draws = await within(area("Details")).findByRole("table", { name: "Always-on draw" });
    expect(within(draws).getAllByRole("row")[1]).toHaveTextContent("Network Rack");
    expect(within(draws).getAllByRole("row")[1]).toHaveTextContent("80");
  });

  it("lists each template mistake with where it is, what it reads and the template, and opens the automation", async () => {
    getHealthReport.mockResolvedValue(report([finding("t1", {
      section: "templates", problem: "template_state_number", severity: "medium", object_kind: "automation", object_id: "a1",
      name: "Heating", params: { count: 2, how: ["compare", "math"] },
      evidence: { spots: [{ path: "config.conditions[0].value_template", how: "compare", entity: "sensor.temp" },
        { path: "config.actions[1].data.brightness", how: "math" }],
      templates: ["{{ states('sensor.temp') == 20 }}", "{{ states('sensor.vault') * 2 }}"] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Template mistakes");
    expect(rows()[0]).toHaveTextContent("Treats a state as a number");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const grid = await within(details).findByRole("table", { name: "Templates" });
    expect(within(grid).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Where", "Entity", "Mistake", "Template"]);
    expect(within(grid).getAllByRole("row")[1]).toHaveTextContent(
      "config.conditions[0].value_templatesensor.tempCompared with a number, so it never matches{{ states('sensor.temp') == 20 }}");
    expect(within(grid).getAllByRole("row")[2]).toHaveTextContent("config.actions[1].data.brightnessUsed in a calculation");
    expect(details).toHaveTextContent("A state is always text");
    fireEvent.click(within(details).getByRole("button", { name: "View in Home Assistant" }));
    expect(window.location.pathname).toBe("/config/automation/edit/a1");
    window.history.pushState(null, "", "/");
  });

  it("shows a broken reference's missing and similar entities, and opens the automation it lives in", async () => {
    getHealthReport.mockResolvedValue(report([finding("r1", {
      section: "references", problem: "references_broken", severity: "high", object_kind: "automation", object_id: "a1",
      name: "Morning", params: { count: 1 }, fixable: true, fix: { kind: "edit_automation", tool: "edit_automation", target: "a1" },
      evidence: { missing_entities: ["light.porch_old"], similar_entities: ["light.porch_old: light.porch"] },
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Broken references");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Likely matches"));
    // The missing entities below say what the count would, and asking the agent needs no sentence of its own.
    expect(details).not.toHaveTextContent(/References \d+ missing/);
    expect(details).not.toHaveTextContent("can propose a fix");
    expect(details).toHaveTextContent("light.porch_old: light.porch");
    fireEvent.click(within(details).getByRole("button", { name: "View in Home Assistant" }));
    expect(window.location.pathname).toBe("/config/automation/edit/a1");
    window.history.pushState(null, "", "/");
  });

  it.each([
    ["thread", "/config/thread"], ["thread_networks", "/config/thread"], ["zigbee2mqtt", "/config/integrations/integration/mqtt"],
    ["z2m_mesh", "/config/integrations/integration/mqtt"], ["zha_backup", "/config/zha/dashboard"],
  ])("opens a radio network's own page, never the log, for %s", async (objectId, path) => {
    getHealthReport.mockResolvedValue(report([finding("n1", {
      section: "radio", problem: "thread_no_preferred", severity: "medium", object_kind: "system", object_id: objectId,
      name: "Network", params: {},
    })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    fireEvent.click(await within(details).findByRole("button", { name: "View in Home Assistant" }));
    expect(window.location.pathname).toBe(path);
    window.history.pushState(null, "", "/");
  });

  it("turns an app's protection back on from its finding, names its powers, and opens its own page", async () => {
    getHealthReport.mockResolvedValue(report([finding("ap", {
      section: "apps", problem: "app_unprotected_powers", severity: "high", name: "Tunnel", object_kind: "app",
      object_id: "abc_tunnel", fixable: true, fix: { kind: "security_app_protect", tool: "fix_security_finding", target: "app_protect:abc_tunnel" },
      evidence: { powers: ["full_access", "docker_api"], rating: 1, app_state: "started", repository: "Community apps", page: "/config/app/abc_tunnel" },
    })]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "ap", outcome: "pending_approval", approval_id: "appr_9" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    const protect = await within(details).findByRole("button", { name: "Enable Protection" });
    expect(details).toHaveTextContent("Full hardware access");
    expect(details).toHaveTextContent("Docker API");
    expect(details).toHaveTextContent("1 of 8");
    expect(details).toHaveTextContent("Running");
    expect(details).toHaveTextContent("The app restarts if it is running");
    fireEvent.click(protect);
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("ap"));
    fireEvent.click(within(details).getByRole("button", { name: "View in Home Assistant" }));
    expect(window.location.pathname).toBe("/config/app/abc_tunnel");
    window.history.pushState(null, "", "/");
  });

  it("offers no page for an app Home Assistant has no device for, and opens a changed integration's page", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("a2", { section: "apps", problem: "app_open_port", severity: "low", name: "Tokens", object_kind: "app",
        object_id: "abc_tokens", manual: "app_port", evidence: { ports: ["4416/tcp"] } }),
      finding("c1", { section: "core_changes", problem: "integration_overrides_core", severity: "low", name: "Solarman",
        object_kind: "integration", object_id: "solarman", manual: "review_integration_change",
        evidence: { version: "25.08.16", codeowners: ["@someone"], built_in_quality: "silver", config_entries: 1 } }),
    ]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Tokens"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("4416/tcp"));
    expect(within(details).queryByRole("button", { name: "View in Home Assistant" })).toBeNull();
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Solarman"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("replaces the built-in integration"));
    expect(details).toHaveTextContent("25.08.16");
    fireEvent.click(within(details).getByRole("button", { name: "View in Home Assistant" }));
    expect(window.location.pathname).toBe("/config/integrations/integration/solarman");
    window.history.pushState(null, "", "/");
  });

  it.each([
    ["a store removal opens its page in the store", finding("s1", { section: "notices", problem: "store_removed", severity: "medium",
      name: "Solarman", object_kind: "integration", object_id: "solarman", manual: "uninstall_from_marketplace",
      evidence: { version: "1.0", repository: "someone/ha-solarman", reason: "Repository is archived", page: "/marketplace/repository/123" } }),
    "Removed from the store", "Uninstall it from its page in the Marketplace", "/marketplace/repository/123"],
    ["an alert opens Repairs", finding("s2", { section: "notices", problem: "integration_alert", severity: "medium",
      name: "Philips Hue", object_kind: "integration", object_id: "hue", manual: "read_alert",
      evidence: { alert: "Cloud login is broken", description: "Sign in again." } }),
    "Cloud login is broken", "Read the alert in Repairs", "/config/repairs"],
    ["a hand-installed integration on the removed list opens its integration page", finding("s3", { section: "outside",
      problem: "integration_on_removed_list", severity: "high", name: "Stealer", object_kind: "integration", object_id: "stealer",
      manual: "remove_custom_integration", evidence: { repository: "bad/stealer", removal_record: "https://github.com/hacs/default/pull/2" } }),
    "on the HACS list of removed repositories", "Remove it from the custom_components folder", "/config/integrations/integration/stealer"],
  ])("shows %s", async (_label, item, problem, step, path) => {
    getHealthReport.mockResolvedValue(report([item]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent(problem));
    expect(details).toHaveTextContent(step);
    const record = within(details).queryByRole("link", { name: "https://github.com/hacs/default/pull/2" });
    expect(!!record).toBe(item.problem === "integration_on_removed_list");
    fireEvent.click(within(details).getByRole("button", { name: "View in Home Assistant" }));
    expect(window.location.pathname).toBe(path);
    window.history.pushState(null, "", "/");
  });

  it("offers to remove a Z-Wave device dead for weeks, and shows a failing link's lost share", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("zd", { section: "radio", problem: "zwave_dead_long", severity: "medium", name: "Pond Pump",
        params: { days: 30 }, fixable: true, fix: { kind: "zwave_remove_failed", tool: "remove_zwave_failed_node", target: "dev_pump" },
        evidence: { last_seen: "2026-10-25T06:00:00Z" } }),
      finding("zw", { section: "radio", problem: "zwave_weak_link", severity: "medium", name: "Pergola Light",
        fixable: true, fix: { kind: "zwave_routes", tool: "rebuild_zwave_routes", target: "dev_light" },
        evidence: { rssi: -94, lost_share: 0.29, route_failed: true } }),
    ]));
    getHealthGrant.mockResolvedValue(GRANT);
    queueHealthFix.mockResolvedValue({ ref: "zd", outcome: "pending_approval", approval_id: "appr_z" });
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const details = area("Details");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Pond Pump"))!).getAllByRole("cell")[1]);
    const remove = await within(details).findByRole("button", { name: "Remove from Network" });
    expect(details).toHaveTextContent("dead for 30 days");
    expect(details).toHaveTextContent("It must be paired again to come back");
    fireEvent.click(remove);
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("zd"));
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Pergola Light"))!).getAllByRole("cell")[1]);
    await waitFor(() => expect(details).toHaveTextContent("29%"));
    expect(within(details).getByRole("button", { name: "Rebuild Routes" })).toBeTruthy();
  });

  it("names a repair finding by Home Assistant's title and shows what Home Assistant says", async () => {
    getHealthReport.mockResolvedValue(report([finding("rp", {
      section: "repairs", problem: "repair_open", severity: "medium", object_kind: "repair", object_id: "homeassistant.yaml",
      name: "The Garden Hub YAML configuration is being removed", manual: "open_in_ha",
      evidence: { description: "Configuring Garden Hub using YAML is being removed." } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("The Garden Hub YAML configuration is being removed");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[1]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("What Home Assistant says"));
    expect(details).toHaveTextContent("Configuring Garden Hub using YAML is being removed.");
  });

  it("offers the Health workspace only while Health Checkup is on", () => {
    expect(WORKSPACE_IDS.indexOf("health")).toBe(WORKSPACE_IDS.indexOf("settings") - 1);
    expect(workspaceEnabled("health", { health_enabled: false })).toBe(false);
    expect(workspaceEnabled("health", { health_enabled: true })).toBe(true);
    expect(workspaceEnabled("health", null)).toBe(true);
    expect(WORKSPACE_IDS.filter((id) => id !== "health").every((id) => workspaceEnabled(id, { health_enabled: false }))).toBe(true);
  });
});
