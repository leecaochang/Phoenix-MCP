/**
 * The real panel resized across the phone width, which swaps the docked
 * windows for the phone stack and each layout's saved record: the workspace on
 * screen stays, though the phone record last showed another; and with no key
 * chosen the phone stack shows only the key list, as the desktop does, not the
 * key's windows hidden in place. My Workspace keeps its saved arrangement when
 * its record arrives late, and a change not saved yet stays with the layout it
 * was made in. Leaving the panel stops Log Details following its content.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, waitFor } from "@testing-library/react";
import { setAgentCliOwner } from "../utils/agentcli_state";

vi.mock("../phoenix-mcp-panel.css?inline", () => ({ default: "" }));
vi.mock("../shell/dock/dock.css?inline", () => ({ default: "" }));
vi.mock("dockview-react/dist/styles/dockview.css?inline", () => ({ default: "" }));

const { apiMock } = vi.hoisted(() => {
  const CAPS = [
    "cap_config_read", "cap_camera_read", "cap_template_render", "cap_log_read", "cap_log_control", "cap_search",
    "cap_registry_read", "cap_traces", "cap_diagnostics", "cap_broadcast",
    "cap_service_response", "cap_automation_write", "cap_script_write",
    "cap_scene_write", "cap_helper_write", "cap_physical_control", "cap_restart",
    "cap_integration_write", "cap_integration_reconfigure", "cap_lovelace_write", "cap_registry_write", "cap_radio_write",
    "cap_backup", "cap_filesystem", "cap_yaml_edit",
  ];
  const accessKey = {
    id: "tok-1", name: "shell-access-key", created_at: new Date().toISOString(),
    created_by: "admin", expires_at: null, revoked: false, last_used_at: null,
    updated_at: null, pass_through: false, announce_all_tools: false,
    confirm_inline_wait_seconds: 0,
    persona: "custom", rate_limit_requests: 60, rate_limit_burst: 10,
    permissions: { domains: {}, devices: {}, entities: {} },
    ...Object.fromEntries(CAPS.map((c) => [c, "deny"])),
  };
  const approval = {
    id: "ap-9", access_key_id: accessKey.id, access_key_name: accessKey.name,
    cap_name: "cap_restart", tool_name: "restart_ha", args: {},
    status: "pending", created_at: new Date().toISOString(),
    expires_at: new Date(Date.now() + 60_000).toISOString(),
    request_id: "req-9", client_ip: "browser",
  };
  const settings = {
    kill_switch: false, disable_all_logging: false, log_allowed: true,
    log_denied: true, log_rate_limited: true, log_entity_names: true,
    log_client_ip: true, notify_on_rate_limit: false, notify_on_approval: true,
    audit_flush_interval: 15, audit_log_maxlen: 10000,
    agentcli_global: true,
  };
  const apiMock = {
    listAccessKeys: async () => [accessKey],
    getSettings: async () => settings,
    listApprovals: async () => ({ approvals: [], total: 3 }),
    getApproval: async () => approval,
    getEntityHints: async () => ({ entity_hints: {} }),
    // Agent Chat is on the toolbar only with a provider to talk to.
    getAgentCliProviders: async () => ({ instances: [{ id: "p1", kind: "anthropic", name: "Claude", model: "model-1" }], default_instance_id: "p1" }),
    listArchivedAccessKeys: async () => [],
    getAudit: async () => ({ total: 2, entries: ["r1", "r2"].map((id) => ({
      request_id: id, timestamp: "2026-01-01T00:00:00Z", access_key_id: accessKey.id, access_key_name: accessKey.name,
      method: "tools/call", resource: `resource-${id}`, outcome: "allowed", client_ip: "127.0.0.1", pass_through: false,
    })) }),
  };
  return { apiMock };
});

vi.mock("../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api")>();
  return { ...actual, api: { ...actual.api, ...apiMock } };
});

// The panel's width, read by the shell when it mounts and reported by its ResizeObserver after.
let panelWidth = 1400;
const shellObservers: Array<(entries: unknown[]) => void> = [];
/** Observers of Log Details' content that nobody has stopped. */
const detailsObservers = new Set<object>();
class WidthObserver {
  constructor(private readonly callback: (entries: unknown[]) => void) {}
  observe(target: Element) {
    if (target.classList.contains("phx-shell")) shellObservers.push(this.callback);
    if (target.classList.contains("phx-log-details")) detailsObservers.add(this);
  }
  unobserve() {}
  disconnect() { detailsObservers.delete(this); }
}
globalThis.ResizeObserver = WidthObserver as unknown as typeof ResizeObserver;
const rect = HTMLElement.prototype.getBoundingClientRect;
HTMLElement.prototype.getBoundingClientRect = function (this: HTMLElement) {
  return this.classList.contains("phx-shell") ? { ...rect.call(this).toJSON?.(), width: panelWidth, height: 800 } as DOMRect : rect.call(this);
};

await import("../index");

type Panel = HTMLElement & { hass: unknown };
const sr = (el: Panel) => el.shadowRoot!;
const desktopFrame = (el: Panel) => sr(el).querySelector<HTMLElement>(".phx-workspace-frame:not([hidden])");
const phoneStack = (el: Panel) => sr(el).querySelector<HTMLElement>(".phx-phone-stack");
const stackedWindows = (el: Panel) => [...phoneStack(el)!.querySelectorAll<HTMLElement>(".phx-phone-body")].map((b) => b.dataset.phxWindow);

function resize(width: number) {
  panelWidth = width;
  act(() => { for (const report of shellObservers) report([{ contentRect: { width, height: 800 } }]); });
}

beforeEach(() => {
  setAgentCliOwner("u1");
  localStorage.clear();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/phoenix-mcp");
  shellObservers.length = 0;
  panelWidth = 1400;
  // Each layout keeps its own record: the desktop last showed Access Keys, the phone Approvals.
  localStorage.setItem("phx-ui:u1:desktop", JSON.stringify({ schema: 1, savedAt: 1, workspaces: {}, lastWorkspace: "accessKeys" }));
  localStorage.setItem("phx-ui:u1:mobile", JSON.stringify({ schema: 1, savedAt: 1, workspaces: {}, lastWorkspace: "approvals" }));
});
afterEach(() => {
  document.querySelectorAll("phoenix-mcp-panel").forEach((el) => el.remove());
});

describe("resizing the panel across the phone width", () => {
  it("keeps the workspace and stacks only the key list while no key is chosen", async () => {
    const el = document.createElement("phoenix-mcp-panel") as Panel;
    document.body.appendChild(el);
    el.hass = { user: { id: "u1" } };
    await waitFor(() => expect(desktopFrame(el)).toHaveAttribute("data-workspace", "accessKeys"));
    await waitFor(() => expect(desktopFrame(el)!.querySelector('[data-phx-window="accessKeys"]')?.textContent).toContain("shell-access-key"));

    resize(600);
    await waitFor(() => expect(phoneStack(el)).not.toBeNull());
    expect(phoneStack(el)).toHaveAttribute("data-workspace", "accessKeys");
    expect(stackedWindows(el)).toEqual(["accessKeys"]);

    resize(1400);
    await waitFor(() => expect(desktopFrame(el)).toHaveAttribute("data-workspace", "accessKeys"));
  });

  it("sends each layout's own record when the width changes before a save is out", async () => {
    const toolbar = (dock: string) => ({ dock, x: 16, y: 12, collapsed: false, toolsShown: true, mode: "icons" });
    for (const [env, dock] of [["desktop", "left"], ["mobile", "right"]]) {
      localStorage.setItem(`phx-ui:u1:${env}`, JSON.stringify({ schema: 1, savedAt: 1, workspaces: {}, toolbar: toolbar(dock), lastWorkspace: "accessKeys" }));
    }
    const sets: Array<{ key: string; value: { toolbar?: { dock: string } } }> = [];
    const connection = {
      sendMessagePromise: vi.fn(async (message: { type: string; key: string; value?: { toolbar?: { dock: string } } }) => {
        if (message.type === "frontend/set_user_data") sets.push({ key: message.key, value: message.value! });
        return undefined;
      }),
      // Nothing is stored yet, so each layout's record waits to be sent.
      subscribeMessage: vi.fn(async (cb: (event: { value: unknown }) => void) => { cb({ value: null }); return () => undefined; }),
    };
    const el = document.createElement("phoenix-mcp-panel") as Panel;
    document.body.appendChild(el);
    el.hass = { user: { id: "u1" }, connection };
    await waitFor(() => expect(desktopFrame(el)).not.toBeNull());
    await waitFor(() => expect(connection.subscribeMessage).toHaveBeenCalled());

    resize(600);
    await waitFor(() => expect(sets.some((s) => s.key === "phoenix_mcp_ui:desktop")).toBe(true));
    for (const write of sets.filter((s) => s.key === "phoenix_mcp_ui:desktop")) expect(write.value.toolbar?.dock).toBe("left");
    expect(JSON.parse(localStorage.getItem("phx-ui:u1:desktop")!).toolbar.dock).toBe("left");
    expect(JSON.parse(localStorage.getItem("phx-ui:u1:mobile")!).toolbar.dock).toBe("right");
  });
});

describe("opening a link while another browser saved a newer layout", () => {
  const stored = { schema: 1, rev: 7, savedAt: 2, workspaces: {}, lastWorkspace: "settings" };
  const open = (path: string) => {
    window.history.replaceState(null, "", path);
    localStorage.setItem("phx-ui:u1:desktop", JSON.stringify({ schema: 1, savedAt: 1, workspaces: {}, lastWorkspace: "approvals" }));
    const el = document.createElement("phoenix-mcp-panel") as Panel;
    document.body.appendChild(el);
    el.hass = { user: { id: "u1" }, connection: {
      sendMessagePromise: vi.fn(async () => undefined),
      subscribeMessage: vi.fn(async (cb: (event: { value: unknown }) => void) => { cb({ value: stored }); return () => undefined; }),
    } };
    return el;
  };
  const adopted = () => waitFor(() => expect(JSON.parse(localStorage.getItem("phx-ui:u1:desktop")!).rev).toBeGreaterThanOrEqual(7));

  it("keeps the linked request's workspace", async () => {
    const el = open("/phoenix-mcp/approvals/ap-9");
    await adopted();
    await act(async () => { await new Promise((done) => setTimeout(done, 50)); });
    expect(desktopFrame(el)).toHaveAttribute("data-workspace", "approvals");
  });

  it("shows the saved workspace without a link", async () => {
    const el = open("/phoenix-mcp");
    await adopted();
    await waitFor(() => expect(desktopFrame(el)).toHaveAttribute("data-workspace", "settings"));
  });
});

describe("My Workspace's saved arrangement when another record takes over", () => {
  // The Approvals window above the Audit Log, the reverse of the order they were added in.
  const leaf = (id: string, group: string, size: number) => ({ type: "leaf", data: { views: [id], activeView: id, id: group }, size });
  const panelOf = (id: string) => ({ id, contentComponent: id, title: id });
  const desktop = {
    schema: 1, savedAt: 1, rev: 7, lastWorkspace: "my",
    myWindows: ["auditLog", "approvals"],
    help: { show: false, workspaces: {} },
    workspaces: { my: {
      dock: {
        grid: { root: { type: "branch", data: [leaf("approvals", "1", 440), leaf("auditLog", "2", 520)], size: 800 }, width: 800, height: 960, orientation: "VERTICAL" },
        panels: { approvals: panelOf("approvals"), auditLog: panelOf("auditLog") },
        activeGroup: "1",
      },
      heights: { approvals: 440, auditLog: 520 },
    } },
  };
  type Stored = { toolbar?: { dock: string }; workspaces: { my?: { heights: Record<string, number>; dock: { grid: { root: { data: Array<{ data: { views: string[] } }> } } } } } };
  const storedOf = (env: string) => JSON.parse(localStorage.getItem(`phx-ui:u1:${env}`)!) as Stored;
  const order = (el: Panel) => [...desktopFrame(el)!.querySelectorAll(".phx-workspace .phx-window-title-text")].map((n) => n.textContent);
  /** Past the delay after which a changed arrangement is saved. */
  const saved = () => act(async () => { await new Promise((done) => setTimeout(done, 1300)); });
  const expectKept = (el: Panel) => {
    expect(order(el)).toEqual(["Approvals", "Audit Log"]);
    const my = storedOf("desktop").workspaces.my!;
    expect(my.dock.grid.root.data.map((leafNode) => leafNode.data.views[0])).toEqual(["approvals", "auditLog"]);
    expect(my.heights).toMatchObject({ approvals: 440, auditLog: 520 });
  };
  const mount = (connection?: unknown) => {
    const el = document.createElement("phoenix-mcp-panel") as Panel;
    document.body.appendChild(el);
    el.hass = { user: { id: "u1" }, ...(connection ? { connection } : {}) };
    return el;
  };

  it("loads as saved when the panel starts on a desktop", async () => {
    localStorage.setItem("phx-ui:u1:desktop", JSON.stringify(desktop));
    const el = mount();
    await waitFor(() => expect(desktopFrame(el)).toHaveAttribute("data-workspace", "my"));
    await saved();
    expectKept(el);
  });

  it("survives the panel growing from the phone layout, whose My Workspace is empty", async () => {
    localStorage.setItem("phx-ui:u1:desktop", JSON.stringify(desktop));
    localStorage.setItem("phx-ui:u1:mobile", JSON.stringify({ schema: 1, savedAt: 1, workspaces: {}, lastWorkspace: "my" }));
    panelWidth = 600;
    const el = mount();
    await waitFor(() => expect(phoneStack(el)).toHaveAttribute("data-workspace", "my"));
    resize(1400);
    await waitFor(() => expect(desktopFrame(el)).toHaveAttribute("data-workspace", "my"));
    await saved();
    expectKept(el);
  });

  it("survives adopting a newer copy from Home Assistant", async () => {
    localStorage.setItem("phx-ui:u1:desktop", JSON.stringify({ schema: 1, savedAt: 1, workspaces: {}, lastWorkspace: "my" }));
    const el = mount({
      sendMessagePromise: vi.fn(async () => undefined),
      subscribeMessage: vi.fn(async (cb: (event: { value: unknown }) => void) => {
        await new Promise((done) => setTimeout(done, 50));
        cb({ value: desktop });
        return () => undefined;
      }),
    });
    await waitFor(() => expect(desktopFrame(el)).toHaveAttribute("data-workspace", "my"));
    await waitFor(() => expect(order(el)).toHaveLength(2));
    await saved();
    expectKept(el);
  });

  it("saves a change made just before a resize with the layout it was made in", async () => {
    const el = mount();
    await waitFor(() => expect(desktopFrame(el)).not.toBeNull());
    const toolbar = sr(el).querySelector<HTMLElement>(".phx-toolbar")!;
    act(() => { toolbar.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, composed: true, cancelable: true })); });
    const item = [...sr(el).querySelectorAll<HTMLElement>('.phx-menu [role^="menuitem"]')].find((i) => i.textContent?.includes("Left"))!;
    act(() => { item.click(); });
    expect(sr(el).querySelector(".phx-shell")).toHaveAttribute("data-toolbar", "left");
    resize(600);
    await waitFor(() => expect(phoneStack(el)).not.toBeNull());
    await saved();
    expect(storedOf("desktop").toolbar?.dock).toBe("left");
    expect(storedOf("mobile").toolbar?.dock ?? "top").toBe("top");
    resize(1400);
    await waitFor(() => expect(sr(el).querySelector(".phx-shell")).toHaveAttribute("data-toolbar", "left"));
  });
});

describe("Log Details following its content", () => {
  it("stops for the record before when another is chosen a frame later, and altogether when the panel goes", async () => {
    localStorage.setItem("phx-ui:u1:desktop", JSON.stringify({ schema: 1, savedAt: 1, workspaces: {}, lastWorkspace: "logs" }));
    const el = document.createElement("phoenix-mcp-panel") as Panel;
    document.body.appendChild(el);
    el.hass = { user: { id: "u1" } };
    const rows = () => desktopFrame(el)!.querySelectorAll<HTMLElement>('[data-phx-window="auditLog"] tbody tr[data-row]');
    await waitFor(() => expect(rows()).toHaveLength(2));
    const frames = new Map<number, FrameRequestCallback>();
    let last = 0;
    const request = vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => { frames.set(++last, callback); return last; });
    const cancel = vi.spyOn(window, "cancelAnimationFrame").mockImplementation((id) => { frames.delete(id); });
    const nextFrame = () => act(() => { const due = [...frames.values()]; frames.clear(); for (const run of due) run(0); });
    try {
      act(() => { rows()[0].click(); });
      nextFrame();
      act(() => { rows()[1].click(); });
      nextFrame();
      nextFrame();
      expect(detailsObservers.size).toBe(1);
      act(() => { el.remove(); });
      expect(detailsObservers.size).toBe(0);
    } finally {
      request.mockRestore();
      cancel.mockRestore();
    }
  });
});
