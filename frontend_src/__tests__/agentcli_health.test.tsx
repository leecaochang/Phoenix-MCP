/**
 * Agent Chat's Health mode, entered only from the Health workspace's Ask the Agent: requests
 * carry the grant's id and, when Settings names one, the Health account and model, which the
 * connection line names in place of the chat's own; changing them there saves them to Health
 * Settings. Its access key shows as Health Checkup and cannot change; Leave or the grant ending
 * return the chat to its own key,
 * account and model. /health is no longer a command, so it goes to the model as plain text.
 * Each Ask the Agent starts a new conversation, and a Health plan's fix decided after its turn ended
 * is told to the agent, which then answers.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, fireEvent, screen, waitFor } from "@testing-library/react";

const agentCliChat = vi.fn();
const getAgentCliModels = vi.fn();
const getHealthGrant = vi.fn();
const putHealthSettings = vi.fn();

vi.mock("../api", () => ({
  agentCliChat: (...args: unknown[]) => agentCliChat(...args),
  api: {
    getAgentCliModels: (...args: unknown[]) => getAgentCliModels(...args),
    probeAgentCliCapabilities: vi.fn().mockResolvedValue({}),
    getHealthGrant: (...args: unknown[]) => getHealthGrant(...args),
    putHealthSettings: (...args: unknown[]) => putHealthSettings(...args),
  },
}));

// The approval bus, so a test can resolve an approval as the Approvals window or a notification would.
const approvalHandlers: { onResolved?: (id: string, status: string) => void }[] = [];
vi.mock("../utils/approval_events", () => ({
  subscribeApprovalEvents: (_filter: unknown, handlers: { onResolved?: (id: string, status: string) => void }) => {
    approvalHandlers.push(handlers);
    return () => { approvalHandlers.splice(approvalHandlers.indexOf(handlers), 1); };
  },
}));

import { AgentCliWindow } from "../components/AgentCliWindow";
import { __reloadFromStorage, __resetAgentCliState } from "../utils/agentcli_state";
import { HEALTH_GRANT_EVENT, HEALTH_SETTINGS_EVENT, offerHealthPrompt, takeHealthPrompt } from "../utils/health_bridge";
import type { AccessKeyRecord, AgentCliInstance } from "../types";

const ACCESS_KEYS = [{ id: "t1", name: "alpha" } as AccessKeyRecord, { id: "t2", name: "beta" } as AccessKeyRecord];
const INSTANCES: AgentCliInstance[] = [
  { id: "i-azure", kind: "azure", name: "Microsoft Azure", model: "slow-model" },
  { id: "i-claude", kind: "claude", name: "Anthropic", model: "claude-sonnet-5-5" },
];
const EXPIRES = "2026-11-22T12:00:00Z";

function renderChat() {
  return render(
    <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
      initialAccessKeyId="t1" onClose={() => {}} />,
  );
}

function type(text: string) {
  const box = screen.getByPlaceholderText(/Message Agent Chat/i);
  fireEvent.change(box, { target: { value: text } });
  fireEvent.keyDown(box, { key: "Enter" });
}

/** The body of the n-th request sent to the model. */
function body(call: number): { access_key_id: string; instance_id: string; model?: string; user?: string } {
  return agentCliChat.mock.calls[call][0];
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  __resetAgentCliState();
  takeHealthPrompt();
  agentCliChat.mockReset();
  agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
    onEvent("assistant_delta", { text: "ok" });
    onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "ok" }] });
    onEvent("done", { stop_reason: "end_turn" });
  });
  getAgentCliModels.mockReset();
  getAgentCliModels.mockResolvedValue({ models: ["slow-model"] });
  putHealthSettings.mockReset();
  getHealthGrant.mockReset();
  getHealthGrant.mockResolvedValue({ active: false, id: null, expires_at: null });
});

afterEach(() => { vi.restoreAllMocks(); });

describe("Agent Chat Health mode", () => {
  it("runs Ask the Agent with the grant and the Health model, names it, and Leave restores the chat's own", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "Look at finding f1.",
      instanceId: "i-claude", model: "claude-sonnet-5-5" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", instance_id: "i-claude", model: "claude-sonnet-5-5" });
    // No banner: the connection line names Health Checkup, its account and model, with Leave at its end.
    expect(document.querySelector(".agentcli-health-banner")).toBeNull();
    const line = document.querySelector(".agentcli-connection-head")!;
    expect(line.querySelector(".agentcli-health-summary")).toHaveTextContent(/^Health Checkup · Anthropic · /);
    expect(line.querySelector(".agentcli-health-icon")).not.toBeNull();
    expect(line.lastElementChild).toHaveTextContent("Leave");

    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    type("back to normal");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "t1", instance_id: "i-azure" });
  });

  it("keeps the Health conversation when the chat's own key is Home Companion, which keeps none", async () => {
    render(
      <AgentCliWindow accessKeys={[{ id: "hc", name: "home", persona: "home_companion" } as AccessKeyRecord]}
        instances={INSTANCES} memoryChars={960000} initialAccessKeyId="hc" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "Look at finding f1.", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByText("Look at finding f1.")).toBeInTheDocument());
    type("Option 1");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    // The reply goes with the conversation so far, and the first exchange stays on screen.
    expect(body(1)).toMatchObject({ access_key_id: "health_abc", user: "Option 1" });
    expect((agentCliChat.mock.calls[1][0] as { messages: unknown[] }).messages.length).toBeGreaterThan(0);
    expect(screen.getByText("Look at finding f1.")).toBeInTheDocument();
  });

  it("shows and changes the Health account and model in the connection fields, saving them to Health Settings", async () => {
    putHealthSettings.mockImplementation(async (patch: object) => ({ instance_id: "i-azure", model: "slow-model", ...patch }));
    getAgentCliModels.mockImplementation(async (id: string) => ({ models: id === "i-claude" ? ["claude-sonnet-5-5", "claude-opus-5-5"] : ["slow-model"] }));
    const saved = vi.fn();
    window.addEventListener(HEALTH_SETTINGS_EVENT, saved);
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "Look at finding f1.",
      instanceId: "i-claude", model: "claude-sonnet-5-5" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByTitle("Change Connection"));
    expect(screen.getByLabelText("Provider account")).toHaveValue("i-claude");
    await waitFor(() => expect(screen.getByLabelText("Model")).toHaveValue("claude-sonnet-5-5"));
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "claude-opus-5-5" } });
    await waitFor(() => expect(putHealthSettings).toHaveBeenCalledWith({ instance_id: "i-claude", model: "claude-opus-5-5" }));
    await waitFor(() => expect(saved).toHaveBeenCalled());
    window.removeEventListener(HEALTH_SETTINGS_EVENT, saved);
    type("and now?");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "health_abc", instance_id: "i-claude", model: "claude-opus-5-5" });
    // Leaving puts back the chat's own account and model, untouched.
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    expect(screen.getByLabelText("Provider account")).toHaveValue("i-azure");
  });

  it("holds every connection field, thinking and temperature included, while a reply runs", async () => {
    let finish: () => void = () => {};
    agentCliChat.mockImplementation((_body, onEvent: (n: string, p: unknown) => void) => new Promise<void>((resolve) => {
      finish = () => { onEvent("done", { stop_reason: "end_turn" }); resolve(); };
    }));
    getAgentCliModels.mockImplementation(async (id: string) => ({ models: id === "i-claude" ? ["claude-sonnet-5-5"] : ["slow-model"] }));
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    fireEvent.click(screen.getByTitle("Change Connection"));
    fireEvent.change(screen.getByLabelText("Provider account"), { target: { value: "i-claude" } });
    const thinking = await screen.findByLabelText(/^Thinking/);
    expect(thinking).toBeEnabled();
    type("hello");
    await waitFor(() => expect(screen.getByLabelText("Model")).toBeDisabled());
    expect(screen.getByLabelText("Provider account")).toBeDisabled();
    expect(screen.getByLabelText(/^Thinking/)).toBeDisabled();
    await act(async () => { finish(); });
    await waitFor(() => expect(screen.getByLabelText(/^Thinking/)).toBeEnabled());
  });

  it("keeps the chat's own account and model when Settings names no Health model", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "Look at finding f1." }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", instance_id: "i-azure" });
  });

  it("leaves Health mode when the grant ends, and shows Health Checkup as the access key it cannot change", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "first", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    act(() => { window.dispatchEvent(new CustomEvent(HEALTH_GRANT_EVENT, { detail: { active: false, id: null, expires_at: null } })); });
    expect(screen.getByText(/Health access ended/)).toBeInTheDocument();
    type("after the grant");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "t1", instance_id: "i-azure" });

    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "again", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(3));
    fireEvent.click(screen.getByTitle("Change Connection"));
    const key = screen.getByLabelText("Access Key") as HTMLSelectElement;
    expect(key).toBeDisabled();
    expect([...key.options].map((option) => option.text)).toEqual(["Health Checkup"]);
    // Leave, with its own icon, puts the chat's own keys back.
    const leave = screen.getByRole("button", { name: "Leave" });
    expect(leave.querySelector(".phx-icon-leave")).not.toBeNull();
    fireEvent.click(leave);
    fireEvent.change(screen.getByLabelText("Access Key"), { target: { value: "t2" } });
    type("on beta");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(4));
    expect(body(3)).toMatchObject({ access_key_id: "t2", instance_id: "i-azure" });
  });

  it("returns to Health mode after a reload while its access lasts, with its turns", async () => {
    const first = renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "Look at finding f1.", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    first.unmount();
    __reloadFromStorage();
    getHealthGrant.mockResolvedValue({ active: true, id: "health_abc", expires_at: "2026-11-22T13:00:00Z" });

    renderChat();
    await waitFor(() => expect(getHealthGrant).toHaveBeenCalled());
    expect(document.querySelector(".agentcli-health-summary")).toBeInTheDocument();
    expect(screen.getByText("Look at finding f1.")).toBeInTheDocument();
    type("and the next one");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "health_abc", instance_id: "i-claude" });
  });

  it("leaves Health mode on a reload once its access has ended", async () => {
    const first = renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "Look at finding f1." }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    first.unmount();
    __reloadFromStorage();
    // A new access replaced the one these turns ran under.
    getHealthGrant.mockResolvedValue({ active: true, id: "health_new", expires_at: EXPIRES });

    renderChat();
    await waitFor(() => expect(screen.getByText(/Health access ended/)).toBeInTheDocument());
    expect(document.querySelector(".agentcli-health-summary")).toBeNull();
    expect(screen.queryByText("Look at finding f1.")).toBeNull();
    type("ordinary");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "t1" });
  });

  it("starts a new conversation on every Ask the Agent, clearing the last one", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "first", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByText("first")).toBeInTheDocument());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "second", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ user: "second", messages: [] });
    await waitFor(() => expect(screen.queryByText("first")).toBeNull());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "other account", instanceId: "i-azure" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(3));
    expect(body(2)).toMatchObject({ instance_id: "i-azure", messages: [] });
  });

  it("tells the agent when a fix it queued for the Health plan is rejected later, so it answers", async () => {
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Queued a fix." });
      onEvent("approval_required", { approval_id: "appr_1", tool_name: "set_entity", plan_id: "plan_1" });
      onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Queued a fix." }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "Look at finding f1.", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByText("Queued a fix.")).toBeInTheDocument());
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_1", "rejected"); });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2), { timeout: 4000 });
    expect(body(1)).toMatchObject({ access_key_id: "health_abc" });
    expect(body(1).user).toContain("set_entity rejected");
    expect((agentCliChat.mock.calls[1][0] as { messages: unknown[] }).messages.length).toBeGreaterThan(0);
    // The same decision arriving again is told once.
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_1", "rejected"); });
    await new Promise((resolve) => setTimeout(resolve, 2000));
    expect(agentCliChat).toHaveBeenCalledTimes(2);
  });

  it("sends /health to the model as ordinary text: Health starts in its workspace", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    type("/health");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "t1", user: "/health" });
  });
});
