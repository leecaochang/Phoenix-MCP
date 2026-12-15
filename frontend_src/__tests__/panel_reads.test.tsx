/**
 * The panel's one-time reads: a failure must not strand what waits on them.
 * Settings windows and the panel's Agent Chat depend on these, and nothing else
 * would ask again before a manual page reload.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";

const api = vi.hoisted(() => ({
  getSettings: vi.fn(),
  listAccessKeys: vi.fn(),
  getAgentCliProviders: vi.fn(),
  listApprovals: vi.fn(async () => ({ approvals: [], total: 0 })),
  listAttention: vi.fn(async () => ({ items: [] })),
  getInfo: vi.fn(),
  postCardCatalog: vi.fn(),
}));
vi.mock("../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api")>();
  // The Safety window reads this too; it is not what these tests are about.
  const getKeepSettings = async () => ({ active: false, providers: null, expires_at: null });
  return { ...actual, api: { ...actual.api, getKeepSettings, ...api }, currentHass: () => null };
});

import { PanelDataProvider, usePanelData, type PanelData } from "../shell/PanelData";
import { SettingsProvider, useSettings } from "../shell/settings";
import { SafetyWindow } from "../views/SettingsWindows";
import { noteConnection, __resetConnectionState } from "../utils/connection";
import { BASE_SETTINGS } from "./settings_harness";

let panel: PanelData;
function Probe() {
  panel = usePanelData();
  return null;
}
function Version() {
  return <p data-testid="version">{useSettings()?.info?.version ?? "none"}</p>;
}
function SettingsWindowHost() {
  const data = usePanelData();
  return (
    <SettingsProvider settings={data.settings} onSettingsChange={data.setSettings} theme="auto" onThemeChange={() => {}} language="auto" onLanguageChange={() => {}}>
      <SafetyWindow />
      <Version />
    </SettingsProvider>
  );
}

async function mount(children: React.ReactNode = null) {
  render(
    <PanelDataProvider hass={null} narrow={false} theme="auto" onThemeChange={() => {}} language="auto" onLanguageChange={() => {}} initialWorkspace="settings">
      <Probe />
      {children}
    </PanelDataProvider>,
  );
  await act(async () => {});
}

async function homeAssistantReturns() {
  await act(async () => { noteConnection(false); });
  await act(async () => { noteConnection(true); });
}

beforeEach(() => {
  __resetConnectionState();
  vi.clearAllMocks();
  api.getSettings.mockResolvedValue(BASE_SETTINGS);
  api.listAccessKeys.mockResolvedValue([]);
  api.getAgentCliProviders.mockResolvedValue({ instances: [] });
  api.getInfo.mockResolvedValue({ version: "9.9.9", min_ha_version: "2026.7.0", github_url: "https://example.invalid/repo" });
});

describe("the settings read", () => {
  it("runs again when Home Assistant answers after failing at mount", async () => {
    api.getSettings.mockRejectedValueOnce(new Error("offline"));
    await mount();
    expect(panel.settings).toBeNull();
    await homeAssistantReturns();
    expect(panel.settings).toEqual(BASE_SETTINGS);
    expect(panel.settingsError).toBeNull();
  });

  it("is not repeated once the settings are here, so it cannot undo a save", async () => {
    await mount();
    api.getSettings.mockClear();
    await homeAssistantReturns();
    expect(api.getSettings).not.toHaveBeenCalled();
  });

  it("does not replace settings a save answered with while it ran", async () => {
    let answer: (value: unknown) => void = () => {};
    api.getSettings.mockRejectedValueOnce(new Error("offline"));
    await mount();
    api.getSettings.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
    await homeAssistantReturns();
    const saved = { ...BASE_SETTINGS, kill_switch: true };
    await act(async () => { panel.setSettings(saved); });
    await act(async () => { answer(BASE_SETTINGS); });
    expect(panel.settings).toEqual(saved);
  });

  it("says so in a Settings window, with a way to try again", async () => {
    api.getSettings.mockRejectedValueOnce(new Error("Service unavailable"));
    await mount(<SettingsWindowHost />);
    expect(screen.getByRole("alert").textContent).toBe("Service unavailable");
    fireEvent.click(screen.getByRole("button", { name: "Try Again" }));
    await act(async () => {});
    expect(screen.queryByRole("alert")).toBeNull();
    expect(document.querySelector(".phx-kill-switch")).toBeTruthy();
  });

  it("keeps showing the wait while the read runs", async () => {
    api.getSettings.mockReturnValueOnce(new Promise(() => {}));
    await mount(<SettingsWindowHost />);
    expect(screen.getByRole("status")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("the version read", () => {
  it("runs again when Home Assistant answers", async () => {
    api.getInfo.mockRejectedValueOnce(new Error("offline"));
    await mount(<SettingsWindowHost />);
    expect(screen.getByTestId("version").textContent).toBe("none");
    await homeAssistantReturns();
    expect(screen.getByTestId("version").textContent).toBe("9.9.9");
  });
});

describe("the lists Agent Chat chooses from", () => {
  it("are loaded only when both have been read", async () => {
    let providers: (value: unknown) => void = () => {};
    api.getAgentCliProviders.mockReturnValueOnce(new Promise((resolve) => { providers = resolve; }));
    await mount();
    expect(panel.agentCliListsLoaded).toBe(false);
    await act(async () => { providers({ instances: [] }); });
    expect(panel.agentCliListsLoaded).toBe(true);
  });

  it("are read again when Home Assistant answers", async () => {
    api.listAccessKeys.mockRejectedValueOnce(new Error("offline"));
    api.getAgentCliProviders.mockRejectedValueOnce(new Error("offline"));
    await mount();
    expect(panel.agentCliListsLoaded).toBe(false);
    await homeAssistantReturns();
    expect(panel.agentCliListsLoaded).toBe(true);
  });

  it("are read again when Agent Chat is opened, for a failure that was not the connection", async () => {
    api.getAgentCliProviders.mockRejectedValueOnce(new Error("Service unavailable"));
    await mount();
    expect(panel.agentCliListsLoaded).toBe(false);
    await act(async () => { panel.openAgentCli(); });
    expect(panel.agentCliListsLoaded).toBe(true);
  });

  it("report a failed read until a new attempt starts", async () => {
    api.getAgentCliProviders.mockRejectedValueOnce(new Error("Service unavailable"));
    await mount();
    expect(panel.agentCliListFailed).toBe(true);
    await act(async () => { panel.openAgentCli(); });
    expect(panel.agentCliListFailed).toBe(false);
    expect(panel.agentCliListsLoaded).toBe(true);
  });

  it("keep the newest answer when an older read of the accounts answers last", async () => {
    await mount();
    const answers: Array<(value: unknown) => void> = [];
    api.getAgentCliProviders.mockImplementation(() => new Promise((resolve) => { answers.push(resolve); }));
    const account = (id: string) => ({ instances: [{ id, kind: "anthropic", name: id, model: "m" }] });
    await act(async () => {
      window.dispatchEvent(new Event("phx-agentcli-providers-changed"));
      window.dispatchEvent(new Event("phx-agentcli-providers-changed"));
    });
    await act(async () => { answers[1](account("after")); });
    await act(async () => { answers[0](account("before")); });
    expect(panel.agentCliInstances.map((i) => i.id)).toEqual(["after"]);
  });

  it("stay loaded when a later read fails", async () => {
    await mount();
    api.listAccessKeys.mockRejectedValueOnce(new Error("offline"));
    await act(async () => { await panel.refreshAccessKeys(); });
    expect(panel.agentCliListsLoaded).toBe(true);
  });
});

describe("the Approvals badge", () => {
  it("counts only requests waiting for a decision, and drops one the moment Approve claims it", async () => {
    const handlers = new Map<string, (ev: unknown) => void>();
    const hass = { connection: { subscribeEvents: async (cb: (ev: unknown) => void, event: string) => {
      handlers.set(event, cb);
      return () => {};
    } } };
    api.listApprovals.mockResolvedValue({ approvals: [], total: 2, in_progress: 1 } as never);
    render(
      <PanelDataProvider hass={hass} narrow={false} theme="auto" onThemeChange={() => {}} language="auto" onLanguageChange={() => {}} initialWorkspace="settings">
        <Probe />
      </PanelDataProvider>,
    );
    await act(async () => {});
    expect(panel.pendingCount).toBe(1);

    // The administrator approves the other one: it runs for minutes, and waits on no one.
    api.listApprovals.mockResolvedValue({ approvals: [], total: 2, in_progress: 2 } as never);
    await act(async () => { handlers.get("phoenix_mcp_approval_claimed")?.({ data: { approval_id: "appr_b", claimed: true } }); });
    expect(panel.pendingCount).toBe(0);
    expect(panel.claimedApprovals.has("appr_b")).toBe(true);
  });

  it("waits while the page is hidden, and is read again once it is shown", async () => {
    vi.useFakeTimers();
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    try {
      await mount();
      api.listApprovals.mockClear();
      await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
      expect(api.listApprovals).toHaveBeenCalledOnce();

      hidden.mockReturnValue(true);
      await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
      expect(api.listApprovals).toHaveBeenCalledOnce();

      hidden.mockReturnValue(false);
      await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
      expect(api.listApprovals).toHaveBeenCalledTimes(2);
    } finally {
      hidden.mockRestore();
      vi.useRealTimers();
    }
  });
});
