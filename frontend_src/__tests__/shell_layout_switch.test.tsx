/**
 * The real panel resized across the phone width, which swaps the docked
 * windows for the phone stack and each layout's saved record: the workspace on
 * screen stays, though the phone record last showed another; and with no key
 * chosen the phone stack shows only the key list, as the desktop does, not the
 * key's windows hidden in place.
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
class WidthObserver {
  constructor(private readonly callback: (entries: unknown[]) => void) {}
  observe(target: Element) { if (target.classList.contains("phx-shell")) shellObservers.push(this.callback); }
  unobserve() {}
  disconnect() {}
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
