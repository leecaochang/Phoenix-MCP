/**
 * Agent Chat's Health mode: /health with and without Health access, the prompt
 * the Health workspace hands over, and the three ways out (Leave, another
 * access key, the grant ending). Every request in Health mode must carry the
 * grant's id, and every request after leaving must carry the chosen key again.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, fireEvent, screen, waitFor } from "@testing-library/react";

const agentCliChat = vi.fn();
const getAgentCliModels = vi.fn();
const getHealthGrant = vi.fn();
const startHealthScan = vi.fn();

vi.mock("../api", () => ({
  agentCliChat: (...args: unknown[]) => agentCliChat(...args),
  api: {
    getAgentCliModels: (...args: unknown[]) => getAgentCliModels(...args),
    getHealthGrant: (...args: unknown[]) => getHealthGrant(...args),
    startHealthScan: (...args: unknown[]) => startHealthScan(...args),
  },
}));

import { AgentCliWindow } from "../components/AgentCliWindow";
import { __resetAgentCliState } from "../utils/agentcli_state";
import { HEALTH_GRANT_EVENT, HEALTH_ACCESS_EVENT, offerHealthPrompt, takeHealthAccessRequest } from "../utils/health_bridge";
import type { AccessKeyRecord, AgentCliInstance } from "../types";

const ACCESS_KEYS = [{ id: "t1", name: "alpha" } as AccessKeyRecord, { id: "t2", name: "beta" } as AccessKeyRecord];
const INSTANCES: AgentCliInstance[] = [{ id: "i-claude", kind: "claude", name: "Claude", model: "claude-opus-4-8" }];
const GRANT = { active: true, id: "health_abc", expires_at: "2026-11-22T12:00:00Z" };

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

/** The access key id of the n-th request sent to the model. */
function keyOf(call: number): string {
  return (agentCliChat.mock.calls[call][0] as { access_key_id: string }).access_key_id;
}

function grantChanged(detail: unknown) {
  act(() => { window.dispatchEvent(new CustomEvent(HEALTH_GRANT_EVENT, { detail })); });
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  __resetAgentCliState();
  takeHealthAccessRequest();
  agentCliChat.mockReset();
  agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
    onEvent("assistant_delta", { text: "ok" });
    onEvent("done", { stop_reason: "end_turn" });
  });
  getAgentCliModels.mockReset();
  getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  getHealthGrant.mockReset();
  startHealthScan.mockReset();
  startHealthScan.mockResolvedValue({ running: true, progress: null });
});

afterEach(() => {
  vi.restoreAllMocks();
  window.history.pushState(null, "", "/");
});

describe("Agent Chat Health mode", () => {
  it("/health with Health access switches the chat to the grant, starts a scan and shows Health", async () => {
    getHealthGrant.mockResolvedValue(GRANT);
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());

    type("/health");
    await waitFor(() => expect(startHealthScan).toHaveBeenCalledTimes(1));
    expect(agentCliChat).not.toHaveBeenCalled();
    expect(screen.getByText(/this chat uses your Health access until/)).toBeInTheDocument();
    expect(window.location.pathname).toBe("/phoenix-mcp/health");

    type("what did you find?");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(keyOf(0)).toBe("health_abc");

    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    expect(screen.queryByText(/this chat uses your Health access/)).toBeNull();
    expect(screen.getByText(/left the Health checkup/)).toBeInTheDocument();
    type("back to normal");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(keyOf(1)).toBe("t1");
  });

  it("/health without Health access asks the Health workspace for consent and switches once it starts", async () => {
    getHealthGrant.mockResolvedValue({ active: false, id: null, expires_at: null });
    const asked = vi.fn();
    window.addEventListener(HEALTH_ACCESS_EVENT, asked);
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());

    type("/health");
    await waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    window.removeEventListener(HEALTH_ACCESS_EVENT, asked);
    expect(takeHealthAccessRequest()).toBe("scan");
    expect(startHealthScan).not.toHaveBeenCalled();
    expect(screen.queryByText(/this chat uses your Health access/)).toBeNull();

    grantChanged(GRANT);
    expect(screen.getByText(/this chat uses your Health access until/)).toBeInTheDocument();
    type("hello");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(keyOf(0)).toBe("health_abc");
  });

  it("an unrelated grant start does not pull a normal chat into Health mode", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    grantChanged(GRANT);
    expect(screen.queryByText(/this chat uses your Health access/)).toBeNull();
    type("hello");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(keyOf(0)).toBe("t1");
  });

  it("a prompt from the Health workspace is sent under the grant, and the grant ending leaves Health mode", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());

    act(() => offerHealthPrompt({ grantId: "health_abc", expiresAt: GRANT.expires_at, text: "Look at finding f1." }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(keyOf(0)).toBe("health_abc");
    expect(screen.getAllByText("Look at finding f1.").length).toBeGreaterThan(0);

    grantChanged({ active: false, id: null, expires_at: null });
    expect(screen.queryByText(/this chat uses your Health access/)).toBeNull();
    expect(screen.getByText(/Health access ended/)).toBeInTheDocument();
    type("after");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(keyOf(1)).toBe("t1");
  });

  it("choosing another access key leaves Health mode for that key", async () => {
    getHealthGrant.mockResolvedValue(GRANT);
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    type("/health");
    await waitFor(() => expect(startHealthScan).toHaveBeenCalled());

    fireEvent.click(screen.getByTitle("Change Connection"));
    fireEvent.change(screen.getByLabelText("Access Key"), { target: { value: "t2" } });
    expect(screen.queryByText(/this chat uses your Health access/)).toBeNull();
    type("hi");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(keyOf(0)).toBe("t2");
  });

  it("/health reports the server's refusal, such as Health turned off, without leaving the chat", async () => {
    getHealthGrant.mockRejectedValue(new Error("Health Checkup is turned off in Settings."));
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    type("/health");
    expect(await screen.findByText("Health Checkup is turned off in Settings.")).toBeInTheDocument();
    expect(startHealthScan).not.toHaveBeenCalled();
    expect(agentCliChat).not.toHaveBeenCalled();
  });
});
