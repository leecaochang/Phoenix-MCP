/** Independent injected roots retain a recoverable view after render failures. */
import { afterEach, expect, it, vi } from "vitest";
import { act, fireEvent, waitFor } from "@testing-library/react";

const state = vi.hoisted(() => ({ broken: true }));
vi.mock("../api", () => ({ api: {
  listAccessKeys: vi.fn().mockResolvedValue([]),
  getAgentCliProviders: vi.fn().mockResolvedValue({ instances: [] }),
  getSettings: vi.fn().mockResolvedValue({ kill_switch: false, agentcli_memory_chars: 960000 }),
  getEntityTree: vi.fn().mockResolvedValue({}),
  getRules: vi.fn().mockResolvedValue({ rules: { entities: {}, devices: {}, areas: {}, integrations: {}, domains: {} }, unreadable: null, integration_names: {} }),
  getEntityRule: vi.fn().mockResolvedValue({ entity_id: "light.test", mode: "allow", level: null, key: null, inherited: { mode: "allow", level: null, key: null } }),
}, setHass: vi.fn() }));
vi.mock("../components/AgentCliWindow", () => ({
  AgentCliWindow: () => { if (state.broken) throw new Error("fixture render failure"); return <p>Recovered chat</p>; },
  focusAgentCliPopup: vi.fn().mockReturnValue(false),
}));
vi.mock("../components/RuleSelector", async (importOriginal) => ({
  ...await importOriginal<typeof import("../components/RuleSelector")>(),
  RuleSelector: () => { if (state.broken) throw new Error("fixture render failure"); return <p>Recovered guardrail</p>; },
}));
import { api } from "../api";
import { hideAgentChat, showAgentChat } from "../inject/AgentChatWindow";
import { RULE_POPOVER_TAG } from "../inject/RulePopover";

afterEach(async () => {
  await act(async () => { hideAgentChat(); document.body.replaceChildren(); });
  vi.restoreAllMocks();
});

it("keeps the chat open, saying why, when its first load fails, and loads on Try Again", async () => {
  state.broken = false;
  vi.mocked(api.listAccessKeys).mockRejectedValueOnce(new Error("Home Assistant is restarting"));
  let host!: HTMLElement;
  await act(async () => { showAgentChat("token"); host = document.body.lastElementChild as HTMLElement; });
  await waitFor(() => expect(host.shadowRoot?.querySelector('[role="alert"]')?.textContent).toBe("Home Assistant is restarting"));
  expect(host.isConnected).toBe(true);
  await act(async () => fireEvent.click(host.shadowRoot!.querySelector("button")!));
  await waitFor(() => expect(host.shadowRoot?.textContent).toContain("Recovered chat"));
  // A later reload that fails keeps what the window shows.
  vi.mocked(api.listAccessKeys).mockRejectedValueOnce(new Error("offline"));
  await act(async () => { window.dispatchEvent(new Event("phx-access-keys-changed")); });
  expect(host.isConnected).toBe(true);
  expect(host.shadowRoot?.textContent).toContain("Recovered chat");
});

it.each(["chat", "guardrail"])("keeps the %s root mounted with a working retry control", async surface => {
  state.broken = true;
  vi.spyOn(console, "error").mockImplementation(() => {});
  let host!: HTMLElement;
  await act(async () => {
    if (surface === "chat") { showAgentChat("token"); host = document.body.lastElementChild as HTMLElement; }
    else { host = document.createElement(RULE_POPOVER_TAG); host.setAttribute("key", "light.test"); document.body.append(host); }
  });
  await waitFor(() => expect(host.shadowRoot?.querySelector('[role="alert"]')).not.toBeNull());
  expect(host.isConnected).toBe(true);
  expect(host.shadowRoot?.querySelector<HTMLElement>('[role="alert"]')?.parentElement?.style.pointerEvents).toBe("auto");
  expect([...host.shadowRoot!.querySelectorAll("button")].some(button => button.textContent === "Close")).toBe(true);
  state.broken = false;
  await act(async () => fireEvent.click(host.shadowRoot!.querySelector("button")!));
  await waitFor(() => expect(host.shadowRoot?.textContent).toContain(surface === "chat" ? "Recovered chat" : "Recovered guardrail"));
});
