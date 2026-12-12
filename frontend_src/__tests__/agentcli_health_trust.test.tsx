/**
 * What Agent Chat takes on trust about Health mode: nothing. A prompt left on the page, a
 * conversation restored from storage and one adopted from another tab are each checked with the
 * server before they run; the account and model are Health Settings'; and a failed read neither
 * ends the conversation nor lets it send. Also the Health chat's approval cards, which live in
 * finished turns, and what a screen reader is told.
 */

import { AGENTCHAT_FOLLOW_UP_EVENT } from "../utils/agentchat_review";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, fireEvent, screen, waitFor } from "@testing-library/react";

const agentCliChat = vi.fn();
const getHealthGrant = vi.fn();
const getHealthSettings = vi.fn();
const approveApproval = vi.fn();
const getApproval = vi.fn();
const rejectApproval = vi.fn();

vi.mock("../api", () => ({
  agentCliChat: (...args: unknown[]) => agentCliChat(...args),
  api: {
    getAgentCliModels: vi.fn().mockResolvedValue({ models: ["slow-model", "seeing-model"] }),
    probeAgentCliCapabilities: vi.fn().mockResolvedValue({}),
    getHealthGrant: (...args: unknown[]) => getHealthGrant(...args),
    getHealthSettings: (...args: unknown[]) => getHealthSettings(...args),
    putHealthSettings: vi.fn().mockResolvedValue({}),
    approveApproval: (...args: unknown[]) => approveApproval(...args),
    getApproval: (...args: unknown[]) => getApproval(...args),
    rejectApproval: (...args: unknown[]) => rejectApproval(...args),
  },
}));

const approvalHandlers: { onResolved?: (id: string, status: string) => void }[] = [];
vi.mock("../utils/approval_events", () => ({
  subscribeApprovalEvents: (_filter: unknown, handlers: { onResolved?: (id: string, status: string) => void }) => {
    approvalHandlers.push(handlers);
    return () => { approvalHandlers.splice(approvalHandlers.indexOf(handlers), 1); };
  },
}));

import { AgentCliWindow } from "../components/AgentCliWindow";
import {
  __reloadFromStorage, __resetAgentCliState, getSessionHealth, getSessionTurns, setAgentCliOwner,
} from "../utils/agentcli_state";
import { HEALTH_GRANT_EVENT, offerHealthPrompt, takeHealthPrompt } from "../utils/health_bridge";
import type { AccessKeyRecord, AgentCliInstance } from "../types";

const OWNER = "admin-1";
const CONVERSATION = `phx-agentcli-conversation:${OWNER}`;
const ACCESS_KEYS = [{ id: "t1", name: "alpha" } as AccessKeyRecord];
const INSTANCES: AgentCliInstance[] = [
  { id: "i-chat", kind: "azure", name: "Chat Account", model: "slow-model",
    capabilities: { "slow-model": { vision: false } } } as unknown as AgentCliInstance,
  { id: "i-health", kind: "claude", name: "Health Account", model: "seeing-model",
    capabilities: { "seeing-model": { vision: true } } } as unknown as AgentCliInstance,
];
const EXPIRES = "2026-11-22T12:00:00Z";
const ACTIVE = { active: true, id: "health_abc", expires_at: EXPIRES };

const refused = (status: number) => Object.assign(new Error("refused"), { status });

function renderChat() {
  return render(
    <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
      initialAccessKeyId="t1" onClose={() => {}} />,
  );
}

function box() { return screen.getByPlaceholderText(/Message Agent Chat/i) as HTMLTextAreaElement; }

function type(text: string) {
  fireEvent.change(box(), { target: { value: text } });
  fireEvent.keyDown(box(), { key: "Enter" });
}

type Body = { access_key_id: string; health_mode?: boolean; instance_id: string; model?: string; user?: string; messages: unknown[] };
const body = (call: number): Body => agentCliChat.mock.calls[call][0];
const healthShown = () => document.querySelector(".agentcli-health-summary") !== null;
const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const spoken = () => [...document.querySelectorAll('.sr-only[role="status"]')].map((el) => el.textContent).join("|");

/** A saved Health conversation, as a reload or another tab finds it. */
function saved(health: object | null, turns: unknown[] = [
  { entries: [{ kind: "user", text: "Earlier question." }], messages: [{ role: "user", content: "Earlier question." }] },
]) {
  return JSON.stringify({ logConversationId: "", turns, draft: "", usage: {}, turnsRevision: 0.5, health, savedAt: Date.now() });
}

function restore(health: object | null, turns?: unknown[]) {
  localStorage.setItem(CONVERSATION, saved(health, turns));
  __reloadFromStorage();
}

beforeEach(() => {
  localStorage.clear();
  setAgentCliOwner(OWNER);
  __resetAgentCliState();
  takeHealthPrompt();
  for (const fn of [agentCliChat, getHealthGrant, getHealthSettings, approveApproval, getApproval, rejectApproval]) fn.mockReset();
  agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
    onEvent("assistant_delta", { text: "ok" });
    onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "ok" }] });
    onEvent("done", { stop_reason: "end_turn" });
  });
  getHealthGrant.mockResolvedValue(ACTIVE);
  getHealthSettings.mockResolvedValue({ instance_id: "", model: "" });
});

afterEach(() => { vi.restoreAllMocks(); setAgentCliOwner(null); });

describe("a Health prompt left on the page", () => {
  it.each([
    ["names no access", undefined],
    ["names an access key", "t1"],
    ["names another Health access", "health_other"],
  ])("runs nothing when it %s", async (_label, grantId) => {
    renderChat();
    await settle();
    act(() => offerHealthPrompt({ grantId: grantId as string, text: "Unlock the door." }));
    await settle();
    expect(agentCliChat).not.toHaveBeenCalled();
    expect(healthShown()).toBe(false);
  });

  it("runs nothing once the access has ended", async () => {
    getHealthGrant.mockResolvedValue({ active: false, id: null, expires_at: null });
    renderChat();
    await settle();
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Look at finding f1." }));
    await settle();
    expect(agentCliChat).not.toHaveBeenCalled();
    expect(healthShown()).toBe(false);
  });

  it("takes the account and model from Health Settings, not from the page", async () => {
    getHealthSettings.mockResolvedValue({ instance_id: "i-health", model: "seeing-model" });
    renderChat();
    await settle();
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Look at finding f1.",
      instanceId: "i-chat", model: "slow-model" } as never));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", health_mode: true, instance_id: "i-health", model: "seeing-model" });
  });

  it("runs nothing when the access ends while it is being checked", async () => {
    let answer: (grant: unknown) => void = () => {};
    getHealthGrant.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    renderChat();
    await settle();
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Look at finding f1." }));
    act(() => { window.dispatchEvent(new CustomEvent(HEALTH_GRANT_EVENT, { detail: null })); });
    await act(async () => { answer(ACTIVE); });
    await settle();
    expect(agentCliChat).not.toHaveBeenCalled();
    expect(healthShown()).toBe(false);
  });

  it("says nothing was sent when the access cannot be checked", async () => {
    getHealthGrant.mockRejectedValue(new Error("offline"));
    renderChat();
    await settle();
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Look at finding f1." }));
    await waitFor(() => expect(document.querySelector(".agentcli-notice")).toHaveTextContent("nothing was sent"));
    expect(agentCliChat).not.toHaveBeenCalled();
    expect(healthShown()).toBe(false);
  });
});

describe("a restored Health conversation", () => {
  it("drops a conversation whose access is not a Health access", async () => {
    restore({ grantId: "t1", expiresAt: EXPIRES });
    expect(getSessionHealth()).toBeNull();
    expect(getSessionTurns()).toEqual([]);
    renderChat();
    await settle();
    expect(healthShown()).toBe(false);
    expect(screen.queryByText("Earlier question.")).toBeNull();
  });

  it("starts afresh on the Health Settings account when the saved one differs", async () => {
    getHealthSettings.mockResolvedValue({ instance_id: "i-health", model: "seeing-model" });
    restore({ grantId: "health_abc", expiresAt: EXPIRES, instanceId: "i-chat", model: "slow-model" });
    renderChat();
    await waitFor(() => expect(screen.queryByText("Earlier question.")).toBeNull());
    type("next");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ instance_id: "i-health", model: "seeing-model", messages: [] });
  });

  it("keeps the conversation but sends nothing while the access cannot be read, then sends once it can", async () => {
    getHealthGrant.mockRejectedValue(refused(502));
    restore({ grantId: "health_abc", expiresAt: EXPIRES });
    renderChat();
    await settle();
    expect(healthShown()).toBe(true);
    expect(screen.getByText("Earlier question.")).toBeInTheDocument();
    type("next");
    await waitFor(() => expect(document.querySelector(".agentcli-notice")).toHaveTextContent("nothing was sent"));
    expect(agentCliChat).not.toHaveBeenCalled();
    expect(box().value).toBe("next");
    expect(healthShown()).toBe(true);
    expect(screen.getByText("Earlier question.")).toBeInTheDocument();
    await waitFor(() => expect(spoken()).toContain("nothing was sent"));

    getHealthGrant.mockResolvedValue(ACTIVE);
    fireEvent.keyDown(box(), { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", health_mode: true, user: "next" });
    expect(body(0).messages).toHaveLength(1);
  });

  it.each([401, 403, 404, 409])("leaves Health mode on a %i answer", async (status) => {
    getHealthGrant.mockRejectedValue(refused(status));
    restore({ grantId: "health_abc", expiresAt: EXPIRES });
    renderChat();
    await waitFor(() => expect(healthShown()).toBe(false));
    expect(screen.queryByText("Earlier question.")).toBeNull();
    await waitFor(() => expect(spoken()).toContain("Health access ended"));
  });

  it("stays left when a check answers after the access ended", async () => {
    let answer: (grant: unknown) => void = () => {};
    getHealthGrant.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    restore({ grantId: "health_abc", expiresAt: EXPIRES });
    renderChat();
    act(() => { window.dispatchEvent(new CustomEvent(HEALTH_GRANT_EVENT, { detail: null })); });
    expect(healthShown()).toBe(false);
    await act(async () => { answer(ACTIVE); });
    await settle();
    expect(healthShown()).toBe(false);
    expect(getSessionHealth()).toBeNull();
  });

  it("leaves Health mode when another access replaces it", async () => {
    restore({ grantId: "health_abc", expiresAt: EXPIRES });
    renderChat();
    await settle();
    act(() => { window.dispatchEvent(new CustomEvent(HEALTH_GRANT_EVENT, { detail: { ...ACTIVE, id: "health_new" } })); });
    expect(healthShown()).toBe(false);
  });

  it("holds back a plan fix's outcome until the conversation is confirmed", async () => {
    getHealthGrant.mockRejectedValue(new Error("offline"));
    getApproval.mockResolvedValue({ status: "pending" });
    restore({ grantId: "health_abc", expiresAt: EXPIRES }, [{ messages: [{ role: "user", content: "q" }], entries: [
      { kind: "approval", approvalId: "appr_1", toolName: "set_entity", status: "pending", plan: true },
    ] }]);
    renderChat();
    await settle();
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_1", "rejected"); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 1700)); });
    expect(agentCliChat).not.toHaveBeenCalled();
    getHealthGrant.mockResolvedValue(ACTIVE);
    act(() => { window.dispatchEvent(new CustomEvent(HEALTH_GRANT_EVENT, { detail: ACTIVE })); });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1), { timeout: 4000 });
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", health_mode: true });
  }, 15_000);
});

describe("a Health conversation adopted from another tab", () => {
  it("is checked before it sends, and takes Health Settings' account", async () => {
    renderChat();
    await settle();
    getHealthSettings.mockResolvedValue({ instance_id: "i-health", model: "seeing-model" });
    let answer: (grant: unknown) => void = () => {};
    getHealthGrant.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    const value = saved({ grantId: "health_abc", expiresAt: EXPIRES, instanceId: "i-chat", model: "slow-model" });
    localStorage.setItem(CONVERSATION, value);
    act(() => { window.dispatchEvent(new StorageEvent("storage", { key: CONVERSATION, newValue: value })); });
    await waitFor(() => expect(getHealthGrant).toHaveBeenCalled());
    type("now");
    await settle();
    expect(agentCliChat).not.toHaveBeenCalled();
    await act(async () => { answer(ACTIVE); });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", instance_id: "i-health", model: "seeing-model" });
  });
});

describe("a Health chat's finished turns", () => {
  async function queuedFix() {
    getHealthSettings.mockResolvedValue({ instance_id: "i-health", model: "seeing-model" });
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", { approval_id: "appr_1", tool_name: "set_entity", plan_id: "plan_1" });
      onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Queued." }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    renderChat();
    await settle();
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Look at finding f1." }));
    await waitFor(() => expect(screen.getByRole("button", { name: /^Approve/ })).toBeInTheDocument());
    await settle();
  }
  const status = () => document.querySelector(".agentcli-approval-status")?.textContent ?? "";

  it("shows an approval running, then its answer, and tells the agent", async () => {
    let answer: (record: unknown) => void = () => {};
    approveApproval.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    await queuedFix();
    fireEvent.click(screen.getByRole("button", { name: /^Approve/ }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Approve/ })).toBeNull());
    expect(status()).toContain("Approving");
    await act(async () => { answer({ status: "approved", closure_reason: null }); });
    expect(status()).toContain("Approved");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2), { timeout: 4000 });
    expect(body(1).user).toContain("- set_entity: approved");
  });

  it("asks what to modify on a queued fix, and sends the modification with the outcome", async () => {
    rejectApproval.mockResolvedValue({ status: "rejected", closure_reason: "Keep the id out." });
    getApproval.mockResolvedValue({ status: "rejected",
      agent_outcome: "This action was not applied: the operator asked for a modification. Modification: Keep the id out." });
    await queuedFix();
    // The only fix waiting takes what is typed, as a request a reply waits on does.
    expect(screen.getByPlaceholderText("Optional: tell the agent what you want to modify")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("Optional: tell the agent what you want to modify"),
      { target: { value: "Keep the id out." } });
    expect(screen.getAllByRole("button", { name: /^Modify$/ })).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /Modify \/ Reject/ })).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: /^Modify$/ })[0]);
    await waitFor(() => expect(rejectApproval).toHaveBeenCalledWith("appr_1", { reason: "Keep the id out." }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2), { timeout: 4000 });
    expect(body(1).user).toContain("Modification: Keep the id out.");
  });

  it("shows a modification as one when the event bus settles the card before the answer", async () => {
    let answer: (record: unknown) => void = () => {};
    rejectApproval.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    getApproval.mockResolvedValue({ status: "rejected", closure_reason: "Keep the id out.", agent_outcome: "modification" });
    await queuedFix();
    fireEvent.change(screen.getByPlaceholderText("Optional: tell the agent what you want to modify"), { target: { value: "Keep the id out." } });
    fireEvent.click(screen.getAllByRole("button", { name: /^Modify$/ })[0]);
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_1", "rejected"); });
    await act(async () => { answer({ status: "rejected", closure_reason: "Keep the id out." }); });
    await waitFor(() => expect(status()).toContain("Modification requested"));
    expect(status()).not.toContain("Rejected");
  });

  it("shows a modification asked for in Review on the card", async () => {
    getApproval.mockResolvedValue({ status: "rejected", closure_reason: "Keep the id out.", agent_outcome: "modification" });
    await queuedFix();
    let read: (record: unknown) => void = () => {};
    getApproval.mockReturnValueOnce(new Promise((resolve) => { read = resolve; }));
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_1", "rejected"); });
    // Until the record says what was asked for, the card shows neither buttons nor Rejected.
    expect(screen.queryByRole("button", { name: /^Approve/ })).toBeNull();
    expect(status()).not.toContain("Rejected");
    await act(async () => { read({ status: "rejected", closure_reason: "Keep the id out.", agent_outcome: "modification" }); });
    expect(status()).toContain("Modification requested");
    expect(getApproval).toHaveBeenCalledTimes(1);
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 1700)); });
    // The plan note reads the same record, not a second copy.
    expect(getApproval).toHaveBeenCalledTimes(1);
  });

  it("hands the note's next request to Review as the one following the modified fix", async () => {
    rejectApproval.mockResolvedValue({ status: "rejected", closure_reason: "Keep the id out." });
    getApproval.mockResolvedValue({ status: "rejected", closure_reason: "Keep the id out.", agent_outcome: "modification" });
    const followed = vi.fn();
    const listen = (event: Event) => followed((event as CustomEvent).detail);
    window.addEventListener(AGENTCHAT_FOLLOW_UP_EVENT, listen);
    await queuedFix();
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", { approval_id: "appr_2", tool_name: "set_entity", plan_id: "plan_2" });
      onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Again." }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    fireEvent.change(screen.getByPlaceholderText("Optional: tell the agent what you want to modify"), { target: { value: "Keep the id out." } });
    fireEvent.click(screen.getAllByRole("button", { name: /^Modify$/ })[0]);
    await waitFor(() => expect(followed).toHaveBeenCalledWith({ previousId: "appr_1", approvalId: "appr_2" }), { timeout: 4000 });
    window.removeEventListener(AGENTCHAT_FOLLOW_UP_EVENT, listen);
  });

  it("rejects a chosen queued fix without a reason on Confirm", async () => {
    rejectApproval.mockResolvedValue({ status: "rejected", closure_reason: null });
    await queuedFix();
    fireEvent.click(screen.getByRole("button", { name: /Modify \/ Reject/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Confirm/ }));
    await waitFor(() => expect(rejectApproval).toHaveBeenCalledWith("appr_1", {}));
  });

  it("brings the buttons back after a refused approval and says why", async () => {
    approveApproval.mockRejectedValue(new Error("The capability is denied."));
    await queuedFix();
    fireEvent.click(screen.getByRole("button", { name: /^Approve/ }));
    await waitFor(() => expect(spoken()).toContain("The capability is denied."));
    expect(screen.getByRole("button", { name: /^Approve/ })).toBeInTheDocument();
  });

  it("lets images go to a Health model that reads them, whatever the chat's own model does", async () => {
    getHealthSettings.mockResolvedValue({ instance_id: "i-health", model: "seeing-model" });
    renderChat();
    await settle();
    expect(screen.getByRole("button", { name: "Attach Image" })).toHaveAttribute("aria-disabled", "true");
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Look at finding f1." }));
    await waitFor(() => expect(healthShown()).toBe(true));
    expect(screen.getByRole("button", { name: "Attach Image" })).toHaveAttribute("aria-disabled", "false");
  });
});

describe("the connection fields", () => {
  it("close on Escape with focus on their toggle, and leave an input method's Escape alone", async () => {
    renderChat();
    await settle();
    const toggle = screen.getByTitle("Change Connection");
    fireEvent.click(toggle);
    const key = screen.getByLabelText("Access key");
    key.focus();
    fireEvent.keyDown(key, { key: "Escape", isComposing: true });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(key, { key: "Escape" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).toBe(toggle);
  });
});
