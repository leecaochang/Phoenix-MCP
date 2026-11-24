/**
 * The Health workspace's windows around their shared state: ranked and folded
 * findings, the consent dialog in front of every start of Health access, the
 * prompt Ask the Agent hands to Agent Chat, MESA Prohibited findings kept from
 * the agent, the off switch, and the reviewing model's verdicts: findings judged
 * probably fine fold into one row at the end, never hidden, and an administrator
 * can overrule any verdict.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const getHealthReport = vi.fn();
const getHealthGrant = vi.fn();
const startHealthGrant = vi.fn();
const startHealthScan = vi.fn();
const getHealthScan = vi.fn();
const getHealthSeries = vi.fn();
const getHealthSettings = vi.fn();
const clearHealthResults = vi.fn();
const cancelHealthScan = vi.fn();
const setHealthVerdict = vi.fn();
const clearHealthVerdict = vi.fn();
const queueHealthFix = vi.fn();
const forgetHealthPlaces = vi.fn();
const queueHealthGroupFix = vi.fn();

vi.mock("../api", () => ({
  api: {
    getHealthReport: (...a: unknown[]) => getHealthReport(...a),
    getHealthGrant: (...a: unknown[]) => getHealthGrant(...a),
    startHealthGrant: (...a: unknown[]) => startHealthGrant(...a),
    startHealthScan: (...a: unknown[]) => startHealthScan(...a),
    getHealthScan: (...a: unknown[]) => getHealthScan(...a),
    getHealthSeries: (...a: unknown[]) => getHealthSeries(...a),
    getHealthSettings: (...a: unknown[]) => getHealthSettings(...a),
    clearHealthResults: (...a: unknown[]) => clearHealthResults(...a),
    cancelHealthScan: (...a: unknown[]) => cancelHealthScan(...a),
    setHealthVerdict: (...a: unknown[]) => setHealthVerdict(...a),
    clearHealthVerdict: (...a: unknown[]) => clearHealthVerdict(...a),
    queueHealthFix: (...a: unknown[]) => queueHealthFix(...a),
    forgetHealthPlaces: (...a: unknown[]) => forgetHealthPlaces(...a),
    queueHealthGroupFix: (...a: unknown[]) => queueHealthGroupFix(...a),
  },
}));

import { HealthProvider, useHealth } from "../shell/health";
import { workspaceEnabled, WORKSPACE_IDS } from "../shell/storage";
import { HealthDetailsWindow, HealthFindingsWindow, HealthSummaryWindow } from "../views/HealthView";
import { takeHealthPrompt } from "../utils/health_bridge";
import type { HealthFinding, HealthReport } from "../types";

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
const GRANT = { active: true, id: "health_abc", expires_at: "2026-11-22T12:00:00Z", scan: null };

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
  for (const fn of [getHealthReport, getHealthGrant, startHealthGrant, startHealthScan, getHealthScan, getHealthSeries, getHealthSettings, setHealthVerdict, clearHealthVerdict, clearHealthResults, cancelHealthScan, queueHealthFix, queueHealthGroupFix, forgetHealthPlaces]) fn.mockReset();
  clearHealthResults.mockResolvedValue({ cleared: true });
  cancelHealthScan.mockResolvedValue({ cancelled: true });
  setHealthVerdict.mockResolvedValue({});
  clearHealthVerdict.mockResolvedValue({});
  getHealthSettings.mockResolvedValue({ ...SETTINGS });
  getHealthGrant.mockResolvedValue(NO_GRANT);
  getHealthSeries.mockResolvedValue({ ref: "x", points: [], projection: [] });
  startHealthScan.mockResolvedValue({ running: true, progress: null });
  getHealthScan.mockResolvedValue({ running: false, progress: null });
  takeHealthPrompt();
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
    expect(area("Findings")).toHaveTextContent("9 findings");
    expect(screen.getByRole("status", { name: "badge" })).toHaveTextContent("1");

    fireEvent.click(within(rows().find((r) => r.textContent?.includes("9 findings"))!).getAllByRole("cell")[0]);
    const details = area("Details");
    await waitFor(() => expect(within(details).getByRole("button", { name: "Ask the agent about all 9" })).toBeInTheDocument());
    fireEvent.click(within(details).getByRole("button", { name: "sensor 3" }));
    expect(within(details).getByRole("heading", { name: "sensor 3" })).toBeInTheDocument();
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
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    const remove = await waitFor(() => within(details).getByRole("button", { name: "Remove all 10" }));
    fireEvent.click(remove);
    await waitFor(() => expect(queueHealthGroupFix).toHaveBeenCalledWith(leftOvers.map((f) => f.ref)));
    await waitFor(() => expect(details).toHaveTextContent("Waiting for your approval in Approvals."));
    expect(within(details).getByRole("button", { name: "Remove all 10" })).toBeDisabled();
    const pushed = vi.spyOn(window.history, "pushState");
    fireEvent.click(within(details).getByRole("button", { name: "Review" }));
    expect(pushed).toHaveBeenCalledWith(null, "", "/phoenix-mcp/approvals/appr_9");
    // One of them on its own offers the single removal, not the agent.
    fireEvent.click(within(details).getByRole("button", { name: "old sensor 2" }));
    await waitFor(() => expect(within(details).getByRole("button", { name: "Remove" })).toBeInTheDocument());
    expect(within(details).queryByRole("button", { name: /Ask the agent/ })).toBeNull();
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
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    fireEvent.click(await waitFor(() => within(details).getByRole("button", { name: "Set suggested areas (6)" })));
    await waitFor(() => expect(queueHealthGroupFix).toHaveBeenCalledWith(devices.slice(0, 6).map((f) => f.ref)));
    await waitFor(() => expect(details).toHaveTextContent("Waiting for your approval in Approvals."));
  });

  it("asks for consent before Ask the Agent, then hands Agent Chat a prompt under the new grant", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock", fixable: true, fix: { kind: "reload", tool: "reload_integration", target: "e1" } })]));
    startHealthGrant.mockResolvedValue(GRANT);
    const opened = vi.fn();
    window.addEventListener("phx-open-agentcli", opened);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    fireEvent.click(within(area("Details")).getByRole("button", { name: "Ask the agent" }));

    const dialog = await screen.findByRole("dialog", { name: "Start Health access?" });
    expect(startHealthGrant).not.toHaveBeenCalled();
    expect(takeHealthPrompt()).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Start Health access" }));
    await waitFor(() => expect(startHealthGrant).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    getHealthSettings.mockResolvedValue({ ...SETTINGS, instance_id: "i-claude", model: "claude-sonnet-5-5" });
    fireEvent.click(within(area("Details")).getByRole("button", { name: "Ask the agent" }));
    await waitFor(() => expect(opened).toHaveBeenCalledTimes(1));
    window.removeEventListener("phx-open-agentcli", opened);
    const prompt = takeHealthPrompt();
    // The Health model from Settings travels with the prompt, so the chat runs on it.
    expect(prompt).toMatchObject({ grantId: "health_abc", instanceId: "i-claude", model: "claude-sonnet-5-5" });
    expect(prompt!.text).toContain("Front door lock (hi1)");
  });

  it("keeps one row of actions, shows each section's state while scanning, then Analyzing, then the results", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high", name: "Front door lock" })]));
    getHealthGrant.mockResolvedValue({ ...GRANT, scan: { id: "s2", grant_id: "health_abc", started_by: "u1", started_at: "2026-11-22T08:00:00Z",
      status: "running", sections: { integrations: "done", devices: "running", logs: "waiting" } } });
    getHealthScan.mockResolvedValue({ running: true, progress: { id: "s2", grant_id: "health_abc", started_by: "u1", started_at: "2026-11-22T08:00:00Z",
      status: "running", sections: { integrations: "done", devices: "running", logs: "waiting" } } });
    renderHealth();
    const summary = area("Summary window");
    await waitFor(() => expect(summary).toHaveTextContent("Scanning the home..."));
    expect(summary.querySelector(".phx-health-busy .spinner")).not.toBeNull();
    expect(summary.querySelector(".phx-health-progress-running svg")).not.toBeNull();
    expect(summary.querySelector(".phx-health-progress-done svg")).not.toBeNull();
    expect(summary).not.toHaveTextContent("This home hasn't been scanned yet.");
    expect(summary).not.toHaveTextContent("Front door lock");
    const row = summary.querySelector(".phx-health-actions-row")!;
    for (const name of ["Extend", "End now", "Cancel scan", "Clear scan results"]) {
      expect(within(row as HTMLElement).getByRole("button", { name })).toBeInTheDocument();
    }
    expect(within(row as HTMLElement).queryByRole("button", { name: "Start Health access" })).toBeNull();
    expect(within(row as HTMLElement).getByRole("button", { name: "Clear scan results" })).toBeDisabled();
  });

  it("clears the scan results only after you confirm", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high" })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(area("Summary window")).getByRole("button", { name: "Clear scan results" }));
    const dialog = await screen.findByRole("dialog", { name: "Clear all scan results?" });
    expect(clearHealthResults).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Clear scan results" }));
    await waitFor(() => expect(clearHealthResults).toHaveBeenCalledTimes(1));
  });

  it("starts a scan only after consent when there is no Health access", async () => {
    getHealthReport.mockResolvedValue(report([]));
    startHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await waitFor(() => expect(getHealthReport).toHaveBeenCalled());
    fireEvent.click(within(area("Summary window")).getByRole("button", { name: "Scan the home" }));
    const dialog = await screen.findByRole("dialog", { name: "Start Health access?" });
    expect(startHealthScan).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Start Health access" }));
    await waitFor(() => expect(startHealthScan).toHaveBeenCalledTimes(1));
    // No Health model in Settings: the summary uses the account Agent Chat is on.
    expect(startHealthScan.mock.calls[0][0]).not.toBe("i-claude");
  });

  it("keeps a MESA Prohibited finding from the agent", async () => {
    getHealthReport.mockResolvedValue(report([finding("p1", { severity: "high", name: "Prohibited lock", agent_hidden: true })]));
    getHealthGrant.mockResolvedValue(GRANT);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    await waitFor(() => expect(within(details).getByRole("heading", { name: "Prohibited lock" })).toBeInTheDocument());
    expect(within(details).queryByRole("button", { name: /Ask the agent/ })).toBeNull();
    expect(details).toHaveTextContent("MESA Prohibited");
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
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Zigbee2MQTT"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(within(details).getByRole("button", { name: "Map the mesh" })).toBeInTheDocument());
    expect(within(details).queryByRole("button", { name: /Ask the agent/ })).toBeNull();
    expect(details).toHaveTextContent("a few minutes on a large mesh");
    fireEvent.click(within(details).getByRole("button", { name: "Map the mesh" }));
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("m1"));
    await waitFor(() => expect(details).toHaveTextContent("Waiting for your approval in Approvals."));
    expect(within(details).getByRole("button", { name: "Map the mesh" })).toBeDisabled();
    // The way to the approval sits beside the notice: Review opens it in Approvals.
    const pushed = vi.spyOn(window.history, "pushState");
    fireEvent.click(within(details).getByRole("button", { name: "Review" }));
    expect(pushed).toHaveBeenCalledWith(null, "", "/phoenix-mcp/approvals/appr_7");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Shed Sensor"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("link quality 20 of 255"));
    expect(details).toHaveTextContent("Best link quality");
    expect(within(details).queryByRole("button", { name: "Map the mesh" })).toBeNull();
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
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("isn't mapped"))!).getAllByRole("cell")[0]);
    const map = await within(details).findByRole("button", { name: "Map the Matter network" });
    expect(details).toHaveTextContent("The Thread mesh is busier while it runs");
    fireEvent.click(map);
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("mm"));
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Gate Contact"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("Every Matter link this device has is weak"));
    expect(details).toHaveTextContent("Best signal (RSSI)");
    expect(within(details).queryByRole("button", { name: "Map the Matter network" })).toBeNull();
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
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const forget = await within(details).findByRole("button", { name: "Forget this place" });
    fireEvent.click(forget);
    // An IPv6 address keeps its colons: only the user id comes before the first one.
    await waitFor(() => expect(forgetHealthPlaces).toHaveBeenCalledWith({ user_id: "u1", address: "2001:db8::7" }));
    await waitFor(() => expect(details).toHaveTextContent("the next scan reports it again"));
    expect(within(details).getByRole("button", { name: "Forget this place" })).toBeDisabled();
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
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Home Assistant Core"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("couldn't read this update's release notes"));
    expect(within(details).getByRole("link", { name: /latest-release-notes/ })).toBeInTheDocument();
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Add-on"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("Add-on"));
    expect(details).not.toHaveTextContent("couldn't read");
  });

  it("shows where sign-in addresses are, credits DB-IP, and names the country in the reader's language", async () => {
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
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Ann"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("Germany, Hetzner Online GmbH"));
    expect(details).toHaveTextContent("No usual sign-in place, and not your home, is in this country.");
    expect(details).toHaveTextContent("A data center, cloud, or VPN network that none of the usual sign-in places uses.");
    expect(details).not.toHaveTextContent("something_else");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Home Assistant"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("81.2.69.160: United Kingdom, Andrews & Arnold Ltd"));
    expect(within(details).getByRole("link", { name: "DB-IP" })).toHaveAttribute("href", "https://db-ip.com");
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("admin"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("admin"));
    expect(within(details).queryByRole("link", { name: "DB-IP" })).toBeNull();
  });

  it("shows nothing but the off notice, and no badge, while Health Checkup is off", async () => {
    getHealthReport.mockResolvedValue(report([finding("hi1", { severity: "high" })]));
    renderHealth(false);
    await act(async () => {});
    expect(area("Summary window")).toHaveTextContent("Health Checkup is turned off in Settings.");
    expect(area("Findings")).toHaveTextContent("Health Checkup is turned off in Settings.");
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
    const pick = (name: string) => fireEvent.click(within(rows().find((r) => r.textContent?.includes(name))!).getAllByRole("cell")[0]);
    pick("Outside Temperature");
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Battery type"));
    expect(details).toHaveTextContent("CR2032");
    for (const raw of ["no_estimate", "not_draining", "rate_per_day", "replacements"]) expect(details).not.toHaveTextContent(raw);
    pick("zha");
    await waitFor(() => expect(details).toHaveTextContent("Log excerpt"));
    expect(details).toHaveTextContent("Device did not respond");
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
    expect(rows()[1]).toHaveTextContent("2 findings judged probably fine");
    expect(screen.getByRole("status", { name: "badge" })).toHaveTextContent("1");
    const summary = area("Summary window");
    expect(summary).toHaveTextContent("claude-sonnet-5-5 reviewed 3 findings.");
    expect(summary).toHaveTextContent("Kitchen power cut.");
    // Each cause names its findings one per line, folded away until opened.
    const fold = within(summary).getByText("2 findings").closest("details")!;
    expect(fold.open).toBe(false);
    expect([...fold.querySelectorAll("li")].map((li) => li.textContent)).toEqual(["Smoke alarm", "Christmas lights"]);

    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Needs attention A safety device."));
    expect(details).toHaveTextContent("Judged by claude-sonnet-5-5.");
    expect(details).toHaveTextContent("The scan's rules ranked it Medium.");
    expect(details).toHaveTextContent("Shared cause: Kitchen power cut.");
    fireEvent.click(within(details).getByRole("button", { name: "Mark Probably Fine" }));
    await waitFor(() => expect(setHealthVerdict).toHaveBeenCalledWith("hi1", "expected"));

    fireEvent.click(within(rows()[1]).getAllByRole("cell")[0]);
    await waitFor(() => expect(within(details).getByRole("button", { name: "Oven probe" })).toBeInTheDocument());
    expect(details).toHaveTextContent("Out of season.");
    fireEvent.click(within(details).getByRole("button", { name: "Oven probe" }));
    await waitFor(() => expect(details).toHaveTextContent("Set by an administrator."));
    fireEvent.click(within(details).getByRole("button", { name: "Use Reviewer's Verdict" }));
    await waitFor(() => expect(clearHealthVerdict).toHaveBeenCalledWith("oven"));
    fireEvent.click(within(details).getByRole("button", { name: "Flag for Attention" }));
    await waitFor(() => expect(setHealthVerdict).toHaveBeenCalledWith("oven", "real"));
  });

  it("lists the automations behind a control path finding, and says when the section needs a model", async () => {
    const scanned = report([finding("cp1", { section: "control", problem: "control_conflict", object_kind: "entity", object_id: "light.path",
      name: "Path Lights", evidence: { reason: "Both run at sunset.", drivers: [
        { by: "Path at Sunset", action: "light.turn_on", when: ["sun event sunset"] },
        { by: "Quiet at Sunset", action: "scene sets off", via: "scene Garden Quiet", when: ["sun event sunset"] }] } })]);
    scanned.scan!.coverage = { control: { status: "skipped", reason: "no_model", checked: 4 } };
    getHealthReport.mockResolvedValue(scanned);
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Automations work against each other on it");
    expect(area("Summary window")).toHaveTextContent("Skipped (needs an AI model) (4 checked)");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Driven by"));
    expect(details).toHaveTextContent("Path at Sunset: light.turn_on, sun event sunset");
    expect(details).toHaveTextContent("Quiet at Sunset: scene sets off (scene Garden Quiet), sun event sunset");
  });

  it("says when no model reviewed the findings", async () => {
    const plain = report([finding("a")]);
    plain.scan!.triage = { by: null };
    getHealthReport.mockResolvedValue(plain);
    renderHealth();
    await waitFor(() => expect(area("Summary window")).toHaveTextContent("No model reviewed these findings"));
  });

  it("shows the model summary one paragraph at a time", async () => {
    getHealthReport.mockResolvedValue({ ...report([]), summary: { text: "Two problems matter.\n\nTake a backup first.\n\n", sent: {}, model: "m" } });
    renderHealth();
    await waitFor(() => expect(area("Summary window")).toHaveTextContent("Take a backup first."));
    const paragraphs = [...area("Summary window").querySelectorAll(".phx-health-model-summary > p")].map((p) => p.textContent);
    expect(paragraphs).toEqual(["Two problems matter.", "Take a backup first."]);
    // The summary comes first, under its heading; coverage and what was sent stay folded below it.
    const summary = area("Summary window");
    const order = [...summary.querySelectorAll("h4, details > summary")].map((el) => el.textContent);
    expect(order).toEqual(["Summary", "What the scan covered", "Sent to the AI model"]);
    expect([...summary.querySelectorAll("details.phx-disclosure")].every((d) => !(d as HTMLDetailsElement).open)).toBe(true);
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
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("Missing entities it points at: 1"));
    expect(details).toHaveTextContent("Similar entities");
    expect(details).toHaveTextContent("light.porch_old: light.porch");
    fireEvent.click(within(details).getByRole("button", { name: "Open in Home Assistant" }));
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
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    fireEvent.click(await within(details).findByRole("button", { name: "Open in Home Assistant" }));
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
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    const protect = await within(details).findByRole("button", { name: "Turn protection on" });
    expect(details).toHaveTextContent("Full hardware access");
    expect(details).toHaveTextContent("Docker API");
    expect(details).toHaveTextContent("1 of 8");
    expect(details).toHaveTextContent("Running");
    expect(details).toHaveTextContent("The app restarts if it is running");
    fireEvent.click(protect);
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("ap"));
    fireEvent.click(within(details).getByRole("button", { name: "Open in Home Assistant" }));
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
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Tokens"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("4416/tcp"));
    expect(within(details).queryByRole("button", { name: "Open in Home Assistant" })).toBeNull();
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Solarman"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("replaces the built-in integration"));
    expect(details).toHaveTextContent("25.08.16");
    fireEvent.click(within(details).getByRole("button", { name: "Open in Home Assistant" }));
    expect(window.location.pathname).toBe("/config/integrations/integration/solarman");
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
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Pond Pump"))!).getAllByRole("cell")[0]);
    const remove = await within(details).findByRole("button", { name: "Remove from network" });
    expect(details).toHaveTextContent("dead for 30 days");
    expect(details).toHaveTextContent("It must be paired again to come back");
    fireEvent.click(remove);
    await waitFor(() => expect(queueHealthFix).toHaveBeenCalledWith("zd"));
    fireEvent.click(within(rows().find((r) => r.textContent?.includes("Pergola Light"))!).getAllByRole("cell")[0]);
    await waitFor(() => expect(details).toHaveTextContent("29%"));
    expect(within(details).getByRole("button", { name: "Rebuild routes" })).toBeTruthy();
  });

  it("names a repair finding by Home Assistant's title and shows what Home Assistant says", async () => {
    getHealthReport.mockResolvedValue(report([finding("rp", {
      section: "repairs", problem: "repair_open", severity: "medium", object_kind: "repair", object_id: "homeassistant.yaml",
      name: "The Garden Hub YAML configuration is being removed", manual: "open_in_ha",
      evidence: { description: "Configuring Garden Hub using YAML is being removed." } })]));
    renderHealth();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("The Garden Hub YAML configuration is being removed");
    fireEvent.click(within(rows()[0]).getAllByRole("cell")[0]);
    const details = area("Details");
    await waitFor(() => expect(details).toHaveTextContent("What Home Assistant says"));
    expect(details).toHaveTextContent("Configuring Garden Hub using YAML is being removed.");
  });

  it("offers the Health workspace only while Health Checkup is on", () => {
    expect(WORKSPACE_IDS.indexOf("health")).toBe(WORKSPACE_IDS.indexOf("my") - 1);
    expect(workspaceEnabled("health", { health_enabled: false })).toBe(false);
    expect(workspaceEnabled("health", { health_enabled: true })).toBe(true);
    expect(workspaceEnabled("health", null)).toBe(true);
    expect(WORKSPACE_IDS.filter((id) => id !== "health").every((id) => workspaceEnabled(id, { health_enabled: false }))).toBe(true);
  });
});
