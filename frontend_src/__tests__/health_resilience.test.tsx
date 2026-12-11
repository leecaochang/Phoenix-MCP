/**
 * The Health workspace when things go wrong or change under it: reads that fail or answer late, the
 * kill switch, a language switch, and what a screen reader and a keyboard get. Also the links a
 * finding may carry, and how its numbers are written.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const calls = vi.hoisted(() => ({
  getHealthReport: vi.fn(), getHealthGrant: vi.fn(), changeHealthGrant: vi.fn(), getHealthScan: vi.fn(),
  startHealthScan: vi.fn(), startHealthGrant: vi.fn(), ignoreHealthFinding: vi.fn(), putHealthSettings: vi.fn(), putHealthExclusions: vi.fn(), getAgentCliModels: vi.fn(), getHealthSeries: vi.fn(), getHealthNotes: vi.fn(), getHealthSettings: vi.fn(),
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
import { HEALTH_GRANT_EVENT, HEALTH_SETTINGS_EVENT } from "../utils/health_bridge";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import type { HealthFinding, HealthReport } from "../types";
import { TableSettingsContext, TableSettingsStore } from "../ui/table/settings";
import { WorkspaceVisibleContext } from "../shell/visibility";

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

/** A promise and the call that answers it. */
function later<T>(): { promise: Promise<T>; answer: (value: T) => void } {
  let answer: (value: T) => void = () => {};
  const promise = new Promise<T>((resolve) => { answer = resolve; });
  return { promise, answer };
}

describe("actions under way", () => {
  it("keep their own control busy while another starts and ends", async () => {
    const [a, b] = [later<unknown>(), later<unknown>()];
    calls.ignoreHealthFinding.mockImplementation((ref: string) => (ref === "a" ? a.promise : b.promise));
    render(tree(false, null));
    await settle();
    act(() => { void health().ignore("a", "always"); });
    act(() => { void health().ignore("b", "always"); });
    expect([...health().busy]).toEqual(["ignore:a", "ignore:b"]);
    await act(async () => { a.answer({}); });
    expect([...health().busy]).toEqual(["ignore:b"]);
    await act(async () => { b.answer({}); });
    expect(health().busy.size).toBe(0);
  });

  it("show access that started elsewhere as soon as a consent finds it", async () => {
    calls.getHealthGrant.mockResolvedValue(NONE);
    calls.startHealthScan.mockResolvedValue({ running: true, progress: PROGRESS });
    render(tree(false, null));
    await settle();
    expect(health().grant).toMatchObject({ active: false });
    calls.getHealthGrant.mockResolvedValue(GRANT);
    await act(() => health().startScan());
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: /^Scan/ })); });
    expect(calls.startHealthGrant).not.toHaveBeenCalled();
    expect(health().scanning).toBe(true);
    expect(health().grant).toMatchObject({ active: true });
  });
});

describe("following a scan", () => {
  it("never shows older progress over newer, nor starts again on an answer from before it ended", async () => {
    vi.useFakeTimers();
    calls.getHealthGrant.mockResolvedValue({ ...GRANT, scan: PROGRESS });
    render(tree(false, null));
    await act(() => vi.advanceTimersByTimeAsync(0));
    const [slow, quick] = [later<unknown>(), later<unknown>()];
    calls.getHealthScan.mockReturnValueOnce(slow.promise).mockReturnValueOnce(quick.promise);
    await act(() => vi.advanceTimersByTimeAsync(4_000));
    const at = (devices: string) => ({ running: true, progress: { ...PROGRESS, sections: { devices } } });
    await act(async () => { quick.answer(at("done")); });
    await act(async () => { slow.answer(at("running")); });
    expect(health().scan).toMatchObject({ sections: { devices: "done" } });

    // The access read of the 30 second poll is still on its way when the scan ends.
    const access = later<unknown>();
    calls.getHealthGrant.mockReturnValueOnce(access.promise).mockReturnValue(new Promise(() => {}));
    await act(() => vi.advanceTimersByTimeAsync(26_000));
    expect(health().scanning).toBe(true);
    calls.getHealthScan.mockResolvedValue({ running: false, progress: null });
    await act(() => vi.advanceTimersByTimeAsync(2_000));
    expect(health().scanning).toBe(false);
    await act(async () => { access.answer({ ...GRANT, expires_at: "2026-11-22T13:00:00Z", scan: PROGRESS }); });
    expect(health().scanning).toBe(false);
    expect(health().grant).toMatchObject({ expires_at: "2026-11-22T13:00:00Z" });
  });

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
    expect(view.querySelector(".phx-detail-section.is-todo")!.textContent).toContain(`happening, ${start}`);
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

describe("Findings in two workspaces", () => {
  /** The Health workspace's list and My Workspace's, one of them on screen. */
  const both = (front: "health" | "my") => tree(false, (["health", "my"] as const).map((id) => (
    <WorkspaceVisibleContext.Provider key={id} value={front === id}><section aria-label={id}><HealthFindingsWindow /></section></WorkspaceVisibleContext.Provider>
  )));
  const list = (id: string) => within(screen.getByRole("region", { name: id }));

  it("keep the chosen finding and the order of the list on screen, whatever the hidden one filters", async () => {
    calls.getHealthReport.mockResolvedValue(report([finding("a"), finding("b", { problem: "device_weak" })]));
    const view = render(both("health"));
    await waitFor(() => expect(list("health").getAllByRole("row").length).toBe(3));
    // Left behind in the Health workspace: a search that matches nothing.
    fireEvent.change(list("health").getByRole("searchbox"), { target: { value: "no such finding" } });
    view.rerender(both("my"));
    fireEvent.click(list("my").getByText("Device a"));
    await settle();
    expect(health().selectedRef).toBe("a");
    act(() => health().step(1));
    expect(health().selectedRef).toBe("b");
    // On screen, a search that leaves no row clears the choice.
    fireEvent.change(list("my").getByRole("searchbox"), { target: { value: "nothing here" } });
    await waitFor(() => expect(health().selectedRef).toBeNull());
  });

  it("does not sort again while nothing it shows has changed", async () => {
    render(tree(false, <HealthFindingsWindow />));
    await waitFor(() => expect(screen.getAllByRole("row").length).toBe(2));
    const order = vi.spyOn(Array.prototype, "sort");
    act(() => health().setShowingOriginal(false));
    act(() => health().select("a"));
    const sorts = order.mock.contexts.filter((list) => Array.isArray(list) && list.some((item) => item && typeof item === "object" && "values" in item));
    order.mockRestore();
    expect(sorts).toHaveLength(0);
  });
});

describe("Health Settings", () => {
  const accounts = (...ids: string[]) => ({ provider_types: [], instances: ids.map((id) => ({ id, kind: "openai", name: `Account ${id}`, model: "" })) });

  it("shows a save, not the read sent before it", async () => {
    render(<HealthSettingsBody />);
    const days = () => screen.getByRole<HTMLInputElement>("spinbutton", { name: en.panel.health.setBatteryHigh });
    await waitFor(() => expect(days().value).toBe("14"));
    const read = later<unknown>();
    calls.getHealthSettings.mockReturnValueOnce(read.promise);
    fireEvent(window, new Event("focus"));
    calls.putHealthSettings.mockResolvedValue({ ...SETTINGS, battery_high_days: 20 });
    fireEvent.change(days(), { target: { value: "20" } });
    await act(async () => { fireEvent.keyDown(days(), { key: "Enter" }); });
    await waitFor(() => expect(days().value).toBe("20"));
    await act(async () => { read.answer(SETTINGS); });
    expect(days().value).toBe("20");
  });

  it("lists the models of the account chosen last, and accounts added elsewhere", async () => {
    const [first, second] = [later<unknown>(), later<unknown>()];
    calls.getAgentCliProviders.mockResolvedValue(accounts("one", "two"));
    calls.getAgentCliModels.mockImplementation((id: string) => (id === "one" ? first.promise : second.promise));
    calls.getHealthSettings.mockResolvedValue({ ...SETTINGS, instance_id: "one" });
    render(<HealthSettingsBody />);
    await screen.findByRole("option", { name: "Account two" });
    act(() => { window.dispatchEvent(new CustomEvent(HEALTH_SETTINGS_EVENT, { detail: { ...SETTINGS, instance_id: "two" } })); });
    await act(async () => { second.answer({ models: ["model-two"] }); });
    await act(async () => { first.answer({ models: ["model-one"] }); });
    expect(screen.getByRole("option", { name: /model-two/ })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /model-one/ })).toBeNull();
    calls.getAgentCliProviders.mockResolvedValue(accounts("one", "two", "three"));
    act(() => { window.dispatchEvent(new CustomEvent("phx-agentcli-providers-changed")); });
    expect(await screen.findByRole("option", { name: "Account three" })).toBeInTheDocument();
  });
});

describe("Checkup Scope", () => {
  it("keeps what its other copy turned off", async () => {
    const none = { areas: [], labels: [], integrations: [], devices: [], entities: [] };
    calls.getHealthExclusions.mockResolvedValue(none);
    calls.putHealthExclusions.mockImplementation((body: unknown) => Promise.resolve(body));
    calls.getEntityTree.mockResolvedValue({ light: { devices: {}, entity_details: {
      "light.a": { entity_id: "light.a", labels: [] }, "light.b": { entity_id: "light.b", labels: [] } } } });
    render(<><section aria-label="health"><HealthScopeWindow /></section><section aria-label="my"><HealthScopeWindow /></section></>);
    const item = (id: string, name: string) => within(screen.getByRole("region", { name: id })).findByRole("checkbox", { name });
    await item("my", "light.b");
    fireEvent.click(await item("health", "light.a"));
    await waitFor(async () => expect(await item("my", "light.a")).not.toBeChecked());
    fireEvent.click(await item("my", "light.b"));
    await waitFor(() => expect(calls.putHealthExclusions).toHaveBeenLastCalledWith({ ...none, entities: ["light.a", "light.b"] }));
  });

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
