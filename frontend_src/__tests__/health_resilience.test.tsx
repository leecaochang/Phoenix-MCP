/**
 * The Health workspace when things go wrong or change under it: reads that fail or answer late, the
 * kill switch, a language switch, and what a screen reader and a keyboard get. Also the links a
 * finding may carry, and how its numbers are written.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const calls = vi.hoisted(() => ({
  getHealthReport: vi.fn(), getHealthGrant: vi.fn(), changeHealthGrant: vi.fn(), getHealthScan: vi.fn(),
  startHealthScan: vi.fn(), getHealthSeries: vi.fn(), getHealthNotes: vi.fn(), getHealthSettings: vi.fn(),
  getHealthPlaces: vi.fn(), forgetHealthPlaces: vi.fn(), getEntityTree: vi.fn(), getHealthExclusions: vi.fn(),
  getAgentCliProviders: vi.fn(),
}));
const language = vi.hoisted(() => ({ shown: "en" }));

vi.mock("../api", () => ({ currentHass: () => null, api: calls }));
vi.mock("../i18n", async (original) => ({
  ...(await original<typeof import("../i18n")>()), displayedLanguage: () => language.shown,
}));

import { HealthProvider, useHealth, type HealthState } from "../shell/health";
import { PanelDataContext, type PanelData } from "../shell/PanelData";
import { HealthDetailsWindow, HealthFindingsWindow, HealthScopeWindow, HealthSettingsBody, HealthSummaryWindow } from "../views/HealthView";
import { HEALTH_GRANT_EVENT } from "../utils/health_bridge";
import type { HealthFinding, HealthReport } from "../types";
import { TableSettingsContext, TableSettingsStore } from "../ui/table/settings";

const GRANT = { active: true, id: "health_abc", expires_at: "2026-11-22T12:00:00Z", scan: null };
const NONE = { active: false, id: null, expires_at: null, scan: null };
const SETTINGS = { battery_high_days: 14, battery_medium_days: 60, battery_empty_level: 10, offline_grace_minutes: 60,
  automation_idle_days: 90, database_window_days: 1, sections: {}, security_enabled: true, instance_id: "", model: "" };
const PROGRESS = { status: "running", sections: { devices: "running" } };

function finding(ref: string, over: Partial<HealthFinding> = {}): HealthFinding {
  return {
    ref, section: "devices", problem: "device_offline", severity: "medium", object_kind: "device", object_id: `dev_${ref}`,
    name: `Device ${ref}`, params: {}, area: null, since: null, evidence: {}, fix: null, manual: null,
    agent_hidden: false, affects: [], ignored: false, new: false, fixable: false, ...over,
  };
}

function report(findings: HealthFinding[] = [finding("a")], over: Partial<HealthReport> = {}): HealthReport {
  return {
    scan: { id: "s1", started_at: "2026-11-22T08:00:00Z", finished_at: "2026-11-22T08:00:03Z", started_by: "u1", cancelled: false, coverage: {}, excluded: 0 },
    findings, resolved: [], high: 0, settings: SETTINGS, ...over,
  };
}

const state: { current: HealthState | null } = { current: null };
function Probe() { state.current = useHealth(); return null; }
const health = () => state.current!;

const panel = (killSwitch: boolean) => ({ settings: { kill_switch: killSwitch }, openDetail: () => {} } as unknown as PanelData);

function tree(killSwitch: boolean, children: React.ReactNode) {
  return (
    <PanelDataContext.Provider value={panel(killSwitch)}>
      <HealthProvider enabled active>
        <Probe />
        {children}
      </HealthProvider>
    </PanelDataContext.Provider>
  );
}

const refused = (status: number) => Object.assign(new Error("refused"), { status });
const settle = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const grantEvents: unknown[] = [];
const heard = (event: Event) => grantEvents.push((event as CustomEvent).detail);

beforeEach(() => {
  for (const fn of Object.values(calls)) fn.mockReset();
  calls.getHealthReport.mockResolvedValue(report());
  calls.getHealthGrant.mockResolvedValue(GRANT);
  calls.getHealthScan.mockResolvedValue({ running: true, progress: PROGRESS });
  calls.getHealthSeries.mockResolvedValue({ ref: "x", points: [], projection: [] });
  calls.getHealthNotes.mockResolvedValue({ ref: "x" });
  calls.getHealthSettings.mockResolvedValue(SETTINGS);
  calls.getAgentCliProviders.mockResolvedValue({ instances: [] });
  calls.getHealthPlaces.mockResolvedValue({ learned: true, users: [] });
  language.shown = "en";
  grantEvents.length = 0;
  window.addEventListener(HEALTH_GRANT_EVENT, heard);
  window.sessionStorage.clear();
});

afterEach(() => {
  window.removeEventListener(HEALTH_GRANT_EVENT, heard);
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("reading Health access", () => {
  it("changes nothing when a read fails, and ends access on a refusal", async () => {
    vi.useFakeTimers();
    render(tree(false, null));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(health().grant).toMatchObject({ active: true });
    grantEvents.length = 0;
    calls.getHealthGrant.mockRejectedValue(refused(502));
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect(health().grant).toMatchObject({ active: true });
    expect(grantEvents).toEqual([]);
    calls.getHealthGrant.mockRejectedValue(refused(403));
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect(health().grant).toBeNull();
    expect(grantEvents).toEqual([null]);
  });

  it("drops a read sent before access was ended", async () => {
    vi.useFakeTimers();
    render(tree(false, null));
    await act(() => vi.advanceTimersByTimeAsync(0));
    let answer: (grant: unknown) => void = () => {};
    calls.getHealthGrant.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    calls.changeHealthGrant.mockResolvedValue(NONE);
    await act(() => health().end());
    await act(async () => { answer(GRANT); });
    expect(health().grant).toMatchObject({ active: false });
    expect(grantEvents[grantEvents.length - 1]).toMatchObject({ active: false });
  });
});

describe("following a scan", () => {
  it("keeps following through failed reads, and stops when the scan ends", async () => {
    vi.useFakeTimers();
    calls.getHealthGrant.mockResolvedValue({ ...GRANT, scan: PROGRESS });
    render(tree(false, <HealthSummaryWindow />));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(health().scanning).toBe(true);
    const said = () => document.querySelector(".phx-health-announcement")!.textContent;
    expect(said()).toContain("Scanning now");
    calls.getHealthScan.mockRejectedValue(new Error("offline"));
    await act(() => vi.advanceTimersByTimeAsync(6_000));
    expect(health().scanning).toBe(true);
    calls.getHealthGrant.mockResolvedValue(GRANT);
    calls.getHealthScan.mockResolvedValue({ running: false, progress: null });
    await act(() => vi.advanceTimersByTimeAsync(2_000));
    expect(health().scanning).toBe(false);
    expect(said()).toBe("One finding");
  });

  it("says why a scan stopped", async () => {
    vi.useFakeTimers();
    calls.getHealthGrant.mockResolvedValue({ ...GRANT, scan: PROGRESS });
    render(tree(false, <HealthSummaryWindow />));
    await act(() => vi.advanceTimersByTimeAsync(0));
    calls.getHealthReport.mockResolvedValue(report([], { failure: { at: "2026-11-22T09:00:00Z", reason: "cancelled" } }));
    calls.getHealthGrant.mockResolvedValue(NONE);
    calls.getHealthScan.mockResolvedValue({ running: false, progress: null });
    await act(() => vi.advanceTimersByTimeAsync(2_000));
    expect(document.querySelector(".phx-health-announcement")).toHaveTextContent(/Scan failed.*cancelled/i);
  });

  it("reads nothing more once it is closed", async () => {
    vi.useFakeTimers();
    let answer: (scan: unknown) => void = () => {};
    calls.getHealthGrant.mockResolvedValue({ ...GRANT, scan: PROGRESS });
    calls.getHealthScan.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    const view = render(tree(false, null));
    await act(() => vi.advanceTimersByTimeAsync(2_000));
    view.unmount();
    const reads = calls.getHealthReport.mock.calls.length;
    await act(async () => { answer({ running: false, progress: null }); });
    await settle();
    expect(calls.getHealthReport).toHaveBeenCalledTimes(reads);
  });
});

describe("under the kill switch", () => {
  const windows = <><HealthSummaryWindow /><HealthFindingsWindow /><HealthDetailsWindow /></>;

  it("says so, ends access and the scan, and disables what the server refuses", async () => {
    window.sessionStorage.clear();
    calls.getHealthReport.mockResolvedValue(report([finding("a", { fixable: true })]));
    const view = render(tree(false, windows));
    await waitFor(() => expect(health().grant).toMatchObject({ active: true }));
    await waitFor(() => expect(health().report).not.toBeNull());
    act(() => health().select("a"));
    await screen.findByRole("button", { name: "Check Again" });
    view.rerender(tree(true, windows));
    await waitFor(() => expect(health().grant).toBeNull());
    expect(grantEvents[grantEvents.length - 1]).toBeNull();
    expect(screen.getByText(/not serving any agent requests/)).toBeInTheDocument();
    const blocked = [...document.querySelectorAll<HTMLButtonElement>('[data-help="adminError.serviceDisabled"]')];
    expect(blocked.filter((button) => !button.disabled)).toEqual([]);
    const names = blocked.map((button) => button.getAttribute("aria-label") ?? button.textContent).join("|");
    for (const name of [/Rescan/, /Re-open Access/, /Follow Up/, /Check Again/]) expect(names).toMatch(name);
    expect(screen.getByRole("button", { name: "Ignore" })).toBeEnabled();
  });

  it("still lists sign-in places, so they can be forgotten", async () => {
    render(tree(true, <HealthSettingsBody />));
    await waitFor(() => expect(calls.getHealthPlaces).toHaveBeenCalled());
  });

  it("asks for no update notes and says why", async () => {
    calls.getHealthReport.mockResolvedValue(report([finding("a", { section: "updates", problem: "update_pending" })]));
    render(tree(true, <HealthDetailsWindow />));
    await waitFor(() => expect(health().report).not.toBeNull());
    act(() => health().select("a"));
    expect(await screen.findByText(/not serving any agent requests/)).toBeInTheDocument();
    expect(calls.getHealthNotes).not.toHaveBeenCalled();
  });
});

describe("a language switch", () => {
  it("reads the report again", async () => {
    const view = render(tree(false, null));
    await waitFor(() => expect(calls.getHealthReport).toHaveBeenCalledTimes(1));
    language.shown = "ja";
    view.rerender(tree(false, null));
    await waitFor(() => expect(calls.getHealthReport).toHaveBeenCalledTimes(2));
  });
});

describe("a finding's details", () => {
  async function details(over: Partial<HealthFinding>) {
    calls.getHealthReport.mockResolvedValue(report([finding("a", over)]));
    render(tree(false, <HealthDetailsWindow />));
    await waitFor(() => expect(health().report).not.toBeNull());
    act(() => health().select("a"));
    return waitFor(() => {
      const found = document.querySelector<HTMLElement>(".phx-health-details");
      expect(found).not.toBeNull();
      return found!;
    });
  }

  it("links only addresses and pages that name the host they show", async () => {
    const view = await details({ section: "core_changes", object_kind: "integration", object_id: "garden", evidence: {
      documentation: "https://www.home-assistant.io@evil.example/docs",
      release_url: "https://github.com@evil.example/notes",
      removal_record: "https://github.com\\@evil.example/",
    } });
    expect([...view.querySelectorAll("a")].map((a) => a.getAttribute("href")).filter((href) => href?.includes("evil"))).toEqual([]);
    expect(view).toHaveTextContent("https://github.com@evil.example/notes");
  });

  it("links an ordinary release address", async () => {
    const view = await details({ section: "updates", object_kind: "entity", object_id: "update.hub",
      evidence: { release_url: "http://hub.local/notes" } });
    expect(within(view).getByRole("link", { name: "http://hub.local/notes" })).toBeInTheDocument();
  });

  it.each(["//evil.example", "/\\evil.example", "/\t/evil.example"])("opens no page at %j", async (page) => {
    const view = await details({ section: "apps", object_kind: "app", object_id: "app_x", evidence: { page } });
    expect(within(view).queryByRole("button", { name: "View in Home Assistant" })).toBeNull();
    expect([...view.querySelectorAll("a")].filter((a) => a.getAttribute("href")?.includes("evil"))).toEqual([]);
  });

  it("writes evidence numbers as the locale does", async () => {
    const view = await details({ section: "radio", evidence: { queued: 12345, lost_share: 0.29 } });
    expect(view).toHaveTextContent((12345).toLocaleString("en"));
    expect(view).toHaveTextContent("29%");
  });

  it.each([["en", "sign in"], ["ja", "Sign in"]])("in %s says a waiting step as '%s'", async (shown, start) => {
    language.shown = shown;
    const view = await details({ manual: "sign_in", verdict: "expected", verdict_by: "admin" });
    expect(view.querySelector(".phx-health-section.is-todo")!.textContent).toContain(`happening, ${start}`);
  });
});

describe("usual sign-in places", () => {
  const PLACES = { learned: true, users: [{ user_id: "u1", name: "Ada", places: [
    { address: "192.0.2.1", seen: "2026-11-22T08:00:00Z" }, { address: "192.0.2.2", seen: "2026-11-21T08:00:00Z" }] }] };

  it("keeps focus through asking, cancelling and forgetting", async () => {
    calls.getHealthPlaces.mockResolvedValue(PLACES);
    render(
      <TableSettingsContext.Provider value={new TableSettingsStore()}>
        {tree(false, <HealthSettingsBody />)}
      </TableSettingsContext.Provider>,
    );
    fireEvent.click(await screen.findByText(/^usual sign-in places$/i, { selector: "summary" }));
    const first = () => screen.getAllByRole("button", { name: "Forget" })[0];
    await screen.findAllByRole("button", { name: "Forget" });
    first().focus();
    fireEvent.click(first());
    const cancel = screen.getByRole("button", { name: "Cancel" });
    await waitFor(() => expect(document.activeElement).toHaveTextContent("Forget"));
    fireEvent.keyDown(cancel, { key: "Escape", isComposing: true });
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
    fireEvent.keyDown(cancel, { key: "Escape" });
    await waitFor(() => expect(document.activeElement).toBe(first()));
    fireEvent.click(first());
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(document.activeElement).toBe(first()));
    calls.forgetHealthPlaces.mockResolvedValue({ ...PLACES, users: [{ ...PLACES.users[0], places: [PLACES.users[0].places[1]] }] });
    fireEvent.click(first());
    fireEvent.click(document.activeElement as HTMLElement);
    await waitFor(() => expect(document.activeElement).toHaveClass("phx-health-places"));
  });
});

describe("windows shown twice", () => {
  it("name their sections with ids of their own", async () => {
    calls.getHealthReport.mockResolvedValue(report([finding("a")], { summary: { text: "Fine.", sent: null } as never }));
    render(tree(false, <><HealthSummaryWindow /><HealthSummaryWindow /><HealthSettingsBody /><HealthSettingsBody /></>));
    await waitFor(() => expect(document.querySelectorAll(".phx-health-summary-card")).toHaveLength(2));
    await waitFor(() => expect(document.querySelectorAll(".phx-health-settings-body")).toHaveLength(2));
    const ids = [...document.querySelectorAll("[id]")].map((el) => el.id);
    expect(ids.length).toBe(new Set(ids).size);
  });
});

describe("Checkup Scope", () => {
  it("says how many items a search leaves", async () => {
    calls.getHealthExclusions.mockResolvedValue({ areas: [], labels: [], integrations: [], devices: [], entities: [] });
    calls.getEntityTree.mockResolvedValue({ light: { devices: {}, entity_details: {
      "light.a": { entity_id: "light.a", labels: [] }, "light.b": { entity_id: "light.b", labels: [] } } } });
    render(<HealthScopeWindow />);
    fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "light.a" } });
    await waitFor(() => expect([...document.querySelectorAll('.sr-only[role="status"]')].map((el) => el.textContent).join(""))
      .toMatch(/1 result/i), { timeout: 3000 });
  });
});
