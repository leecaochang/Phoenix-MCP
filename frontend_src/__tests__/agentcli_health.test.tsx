/**
 * Agent Chat's Health mode, entered only from the Health workspace's Ask the Agent: requests
 * carry the grant's id and, when Settings names one, the Health account and model, which the
 * banner names; Leave, another access key or the grant ending return the chat to its own key,
 * account and model. /health is no longer a command, so it goes to the model as plain text.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, fireEvent, screen, waitFor } from "@testing-library/react";

const agentCliChat = vi.fn();
const getAgentCliModels = vi.fn();
const getHealthGrant = vi.fn();

vi.mock("../api", () => ({
  agentCliChat: (...args: unknown[]) => agentCliChat(...args),
  api: {
    getAgentCliModels: (...args: unknown[]) => getAgentCliModels(...args),
    probeAgentCliCapabilities: vi.fn().mockResolvedValue({}),
    getHealthGrant: (...args: unknown[]) => getHealthGrant(...args),
  },
}));

import { AgentCliWindow } from "../components/AgentCliWindow";
import { __reloadFromStorage, __resetAgentCliState } from "../utils/agentcli_state";
import { HEALTH_GRANT_EVENT, offerHealthPrompt, takeHealthPrompt } from "../utils/health_bridge";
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
    expect(document.querySelector(".agentcli-health-banner")).toHaveTextContent("Model: claude-sonnet-5-5.");

    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    type("back to normal");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "t1", instance_id: "i-azure" });
  });

  it("keeps the chat's own account and model when Settings names no Health model", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "Look at finding f1." }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", instance_id: "i-azure" });
  });

  it("leaves Health mode when the grant ends or another access key is chosen", async () => {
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
    expect(document.querySelector(".agentcli-health-banner")).toBeInTheDocument();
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
    expect(document.querySelector(".agentcli-health-banner")).toBeNull();
    expect(screen.queryByText("Look at finding f1.")).toBeNull();
    type("ordinary");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "t1" });
  });

  it("starts afresh when the Health account changes under the same access", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "first", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "same account", instanceId: "i-claude" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect((agentCliChat.mock.calls[1][0] as { messages: unknown[] }).messages.length).toBeGreaterThan(0);
    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: EXPIRES, text: "other account", instanceId: "i-azure" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(3));
    expect(body(2)).toMatchObject({ instance_id: "i-azure", messages: [] });
  });

  it("sends /health to the model as ordinary text: Health starts in its workspace", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    type("/health");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "t1", user: "/health" });
  });
});
