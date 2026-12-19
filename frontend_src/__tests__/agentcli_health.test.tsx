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
const getHealthSettings = vi.fn();
const putHealthSettings = vi.fn();
// A decided request, read back for its title: the friendly title Review shows for a set_entity call.
const getApproval = vi.fn();
const approveApproval = vi.fn();
const queueHealthRestart = vi.fn();
const cancelApproval = vi.fn();

vi.mock("../api", () => ({
  agentCliChat: (...args: unknown[]) => agentCliChat(...args),
  api: {
    getAgentCliModels: (...args: unknown[]) => getAgentCliModels(...args),
    probeAgentCliCapabilities: vi.fn().mockResolvedValue({}),
    getHealthGrant: (...args: unknown[]) => getHealthGrant(...args),
    getHealthSettings: (...args: unknown[]) => getHealthSettings(...args),
    putHealthSettings: (...args: unknown[]) => putHealthSettings(...args),
    getApproval: (...args: unknown[]) => getApproval(...args),
    approveApproval: (...args: unknown[]) => approveApproval(...args),
    queueHealthRestart: (...args: unknown[]) => queueHealthRestart(...args),
    cancelApproval: (...args: unknown[]) => cancelApproval(...args),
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
import { __reloadFromStorage, __resetAgentCliState, getDurable, patchDurable } from "../utils/agentcli_state";
import { HEALTH_GRANT_EVENT, HEALTH_SETTINGS_EVENT, offerHealthPrompt, takeHealthPrompt } from "../utils/health_bridge";
import type { AccessKeyRecord, AgentCliInstance } from "../types";

const ACCESS_KEYS = [{ id: "t1", name: "alpha" } as AccessKeyRecord, { id: "t2", name: "beta" } as AccessKeyRecord];
const INSTANCES: AgentCliInstance[] = [
  { id: "i-azure", kind: "azure", name: "Microsoft Azure", model: "slow-model" },
  { id: "i-claude", kind: "claude", name: "Anthropic", model: "claude-sonnet-5-5" },
];
const EXPIRES = "2026-11-22T12:00:00Z";

function renderChat(instances = INSTANCES) {
  return render(
    <AgentCliWindow accessKeys={ACCESS_KEYS} instances={instances} memoryChars={960000}
      initialAccessKeyId="t1" onClose={() => {}} />,
  );
}

function type(text: string) {
  const box = screen.getByPlaceholderText(/Message Agent Chat/i);
  fireEvent.change(box, { target: { value: text } });
  fireEvent.keyDown(box, { key: "Enter" });
}

/** Follow Up from the Health workspace, with Health Settings naming this account and model. */
function followUp(text: string, instanceId = "", model = "") {
  getHealthSettings.mockResolvedValue({ instance_id: instanceId, model });
  offerHealthPrompt({ grantId: "health_abc", text });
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
  cancelApproval.mockReset();
  queueHealthRestart.mockReset();
  queueHealthRestart.mockRejectedValue(Object.assign(new Error("No fix is waiting for a restart."), { status: 409 }));
  getAgentCliModels.mockResolvedValue({ models: ["slow-model"] });
  putHealthSettings.mockReset();
  getHealthGrant.mockReset();
  getHealthGrant.mockResolvedValue({ active: true, id: "health_abc", expires_at: EXPIRES });
  getHealthSettings.mockReset();
  getHealthSettings.mockResolvedValue({ instance_id: "", model: "" });
});

afterEach(() => { vi.restoreAllMocks(); });

describe("Agent Chat Health mode", () => {
  it("runs Ask the Agent with the grant and the Health model, names it, and Leave restores the chat's own", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-claude", "claude-sonnet-5-5"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", health_mode: true, instance_id: "i-claude", model: "claude-sonnet-5-5" });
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
    expect(body(1)).not.toHaveProperty("health_mode");
  });

  it("shows a ready fix from Health as a Follow Up's would be, without asking a model", async () => {
    getApproval.mockImplementation(async (id: string) => ({
      appr_fix: { id, access_key_id: "health_abc", tool_name: "fix_security_finding", status: "pending", diff: { kind: "config_diff" } },
      appr_other: { id, access_key_id: "t1", tool_name: "restart_ha", status: "pending", diff: { kind: "system_action" } },
      appr_done: { id, access_key_id: "health_abc", tool_name: "fix_security_finding", status: "approved", diff: { kind: "config_diff" } },
    } as Record<string, unknown>)[id]);
    approveApproval.mockResolvedValue({ id: "appr_fix", status: "approved" });
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Reinstall: UI eXtension",
      fix: { approvals: ["appr_fix", "appr_other", "appr_done"], reply: "The Marketplace downloads it again." } }));
    await waitFor(() => expect(screen.getByText("The Marketplace downloads it again.")).toBeInTheDocument());
    expect(screen.getByText("Reinstall: UI eXtension")).toBeInTheDocument();
    // Only the pending approval this Health access queued gets a card; nothing went to a model.
    expect(document.querySelectorAll(".agentcli-approval")).toHaveLength(1);
    expect(document.querySelector(".agentcli-approval")).toHaveTextContent("fix_security_finding");
    expect(agentCliChat).not.toHaveBeenCalled();
    expect(document.querySelector(".agentcli-health-summary")).toHaveTextContent(/^Health Checkup/);
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveApproval).toHaveBeenCalledWith("appr_fix"));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Approve" })).toBeNull());
  });

  it("carries a ready fix to the model by the name the agent may read, not the one the chat shows", async () => {
    getApproval.mockResolvedValue({ id: "appr_fix", access_key_id: "health_abc", tool_name: "fix_security_finding", status: "pending",
      diff: { kind: "system_action" } });
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Delete Token: Anna's laptop",
      fix: { approvals: ["appr_fix"], reply: "Decide below.", agentRequest: "Delete Token: hf_token" } }));
    await waitFor(() => expect(screen.getByText("Delete Token: Anna's laptop")).toBeInTheDocument());
    type("What next?");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    const sent = JSON.stringify(agentCliChat.mock.calls[0][0]);
    expect(sent).toContain("hf_token");
    expect(sent).not.toContain("Anna");
  });

  it("offers the restart a ready fix left pending, as one more card, once the fix is approved", async () => {
    const records: Record<string, unknown> = {
      appr_fix: { id: "appr_fix", access_key_id: "health_abc", tool_name: "fix_security_finding", status: "pending", diff: { kind: "config_diff" } },
      appr_restart: { id: "appr_restart", access_key_id: "health_abc", tool_name: "restart_ha", status: "pending", diff: { kind: "system_action" } },
    };
    getApproval.mockImplementation(async (id: string) => records[id]);
    approveApproval.mockResolvedValue({ id: "appr_fix", status: "approved" });
    queueHealthRestart.mockReset();
    queueHealthRestart.mockResolvedValue({ outcome: "pending_approval", approval_id: "appr_restart" });
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Reinstall: UI eXtension", fix: { approvals: ["appr_fix"], reply: "Decide below." } }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument());
    expect(queueHealthRestart).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.getByText(/The fix takes effect after Home Assistant restarts/)).toBeInTheDocument());
    expect(queueHealthRestart).toHaveBeenCalledTimes(1);
    const cards = document.querySelectorAll(".agentcli-approval");
    expect(cards).toHaveLength(2);
    expect(cards[1]).toHaveTextContent("restart_ha");
    expect(agentCliChat).not.toHaveBeenCalled();
  });

  it("says nothing more when an approved ready fix needs no restart", async () => {
    getApproval.mockResolvedValue({ id: "appr_fix", access_key_id: "health_abc", tool_name: "rebuild_zwave_routes", status: "pending",
      diff: { kind: "config_diff" } });
    approveApproval.mockResolvedValue({ id: "appr_fix", status: "approved" });
    queueHealthRestart.mockReset();
    queueHealthRestart.mockRejectedValue(Object.assign(new Error("No fix is waiting for a restart."), { status: 409 }));
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Rebuild Routes: Pump", fix: { approvals: ["appr_fix"], reply: "Decide below." } }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(queueHealthRestart).toHaveBeenCalledTimes(1));
    await act(async () => { await Promise.resolve(); });
    expect(document.querySelectorAll(".agentcli-approval")).toHaveLength(1);
    expect(screen.queryByText(/The fix takes effect after Home Assistant restarts/)).toBeNull();
  });

  it("shows a ready fix Health could not queue as the request and an error, with no card and no model", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Reinstall: UI eXtension",
      fix: { approvals: [], reply: "", error: "Phoenix didn't queue this fix." } }));
    // The error line itself: the screen-reader announcer says the same words, sooner or later.
    await waitFor(() => expect(document.querySelector(".agentcli-error")).toHaveTextContent("Phoenix didn't queue this fix."));
    expect(screen.getByText("Reinstall: UI eXtension")).toBeInTheDocument();
    expect(document.querySelectorAll(".agentcli-approval")).toHaveLength(0);
    expect(agentCliChat).not.toHaveBeenCalled();
  });

  it("reads a restart that drops the connection as restarting, not as an error, then shows its outcome", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let restarted = false;
    getApproval.mockImplementation(async (id: string) => ({ id, access_key_id: "health_abc", tool_name: "restart_ha",
      status: restarted ? "approved" : "pending", diff: { kind: "system_action" } }));
    approveApproval.mockRejectedValue(Object.assign(new Error("Home Assistant could not be reached."), { code: "unreachable", status: 0 }));
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Restart", fix: { approvals: ["appr_restart"], reply: "Decide below." } }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(document.querySelector(".agentcli-approval")).toHaveTextContent("Restarting Home Assistant"));
    expect(document.querySelector(".agentcli-error")).toBeNull();
    restarted = true;
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    await waitFor(() => expect(document.querySelector(".agentcli-approval")).not.toHaveTextContent("Restarting Home Assistant"));
    vi.useRealTimers();
  });

  it("keeps reading a restart's outcome while Home Assistant still answers it as pending", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answers = 0;
    getApproval.mockImplementation(async (id: string) => ({ id, access_key_id: "health_abc", tool_name: "restart_ha",
      status: ++answers < 3 ? "pending" : "approved", diff: { kind: "system_action" } }));
    approveApproval.mockRejectedValue(Object.assign(new Error("Home Assistant could not be reached."), { code: "unreachable", status: 0 }));
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Restart", fix: { approvals: ["appr_restart"], reply: "Decide below." } }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(document.querySelector(".agentcli-approval")).toHaveTextContent("Restarting Home Assistant"));
    answers = 0;
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(document.querySelector(".agentcli-approval")).toHaveTextContent("Restarting Home Assistant");
    await act(async () => { await vi.advanceTimersByTimeAsync(12000); });
    await waitFor(() => expect(document.querySelector(".agentcli-approval")).not.toHaveTextContent("Restarting Home Assistant"));
    vi.useRealTimers();
  });

  it("leaves a waiting ready fix alone when the Health conversation ends", async () => {
    getApproval.mockResolvedValue({ id: "appr_fix", access_key_id: "health_abc", tool_name: "fix_security_finding", status: "pending",
      diff: { kind: "config_diff" } });
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Reinstall: UI eXtension", fix: { approvals: ["appr_fix"], reply: "Decide below." } }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    await act(async () => { await Promise.resolve(); });
    expect(cancelApproval).not.toHaveBeenCalled();
  });

  it("keeps the Health conversation when the chat's own key is Home Companion, which keeps none", async () => {
    render(
      <AgentCliWindow accessKeys={[{ id: "hc", name: "home", persona: "home_companion" } as AccessKeyRecord]}
        instances={INSTANCES} memoryChars={960000} initialAccessKeyId="hc" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-claude"));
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
    act(() => followUp("Look at finding f1.", "i-claude", "claude-sonnet-5-5"));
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
    act(() => followUp("Look at finding f1."));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "health_abc", instance_id: "i-azure" });
  });

  it("leaves Health mode when the grant ends, and shows Health Checkup as the access key it cannot change", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("first", "i-claude"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    act(() => { window.dispatchEvent(new CustomEvent(HEALTH_GRANT_EVENT, { detail: { active: false, id: null, expires_at: null } })); });
    expect(screen.getByText(/Health access ended/)).toBeInTheDocument();
    type("after the grant");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "t1", instance_id: "i-azure" });

    act(() => followUp("again", "i-claude"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(3));
    fireEvent.click(screen.getByTitle("Change Connection"));
    const key = screen.getByLabelText("Access key") as HTMLSelectElement;
    expect(key).toBeDisabled();
    expect([...key.options].map((option) => option.text)).toEqual(["Health Checkup"]);
    // Leave, with its own icon, puts the chat's own keys back.
    const leave = screen.getByRole("button", { name: "Leave" });
    expect(leave.querySelector(".phx-icon-leave")).not.toBeNull();
    fireEvent.click(leave);
    fireEvent.change(screen.getByLabelText("Access key"), { target: { value: "t2" } });
    type("on beta");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(4));
    expect(body(3)).toMatchObject({ access_key_id: "t2", instance_id: "i-azure" });
  });

  describe("when a key or account is removed while it runs", () => {
    const chat = (accessKeys: AccessKeyRecord[], instances: AgentCliInstance[]) => (
      <AgentCliWindow accessKeys={accessKeys} instances={instances} memoryChars={960000} initialAccessKeyId="t1" onClose={() => {}} />);

    it.each([
      ["the chat's own key", "i-claude", ACCESS_KEYS.slice(1), INSTANCES, true],
      ["the chat's own account, which Health does not use", "i-claude", ACCESS_KEYS, INSTANCES.slice(1), true],
      ["the chat's own account, which Health uses too", "", ACCESS_KEYS, INSTANCES.slice(1), false],
      // The next message goes to another account, which reads the history in its own format.
      ["the Health account", "i-claude", ACCESS_KEYS, INSTANCES.slice(0, 1), false],
    ])("%s", async (_name, account, keys, accounts, kept) => {
      const view = render(chat(ACCESS_KEYS, INSTANCES));
      await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
      act(() => followUp("Look at finding f1.", account));
      await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("ok"));
      view.rerender(chat(keys, accounts));
      await act(async () => {});
      expect(screen.queryByText("Look at finding f1.") !== null).toBe(kept);
      type("next");
      await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
      expect((agentCliChat.mock.calls[1][0] as { messages: unknown[] }).messages.length > 0).toBe(kept);
    });
  });

  it.each(["a ready fix", "its restart"])("adds no card for %s to a chat that left Health mode meanwhile", async (which) => {
    let answer: (record: unknown) => void = () => {};
    const slow = new Promise((resolve) => { answer = resolve; });
    const record = (id: string) => ({ id, access_key_id: "health_abc", tool_name: "fix_security_finding", status: "pending", diff: { kind: "config_diff" } });
    const late = which === "a ready fix" ? "appr_fix" : "appr_restart";
    getApproval.mockImplementation((id: string) => (id === late ? slow : Promise.resolve(record(id))));
    approveApproval.mockResolvedValue({ id: "appr_fix", status: "approved" });
    queueHealthRestart.mockResolvedValue({ outcome: "pending_approval", approval_id: "appr_restart" });
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => offerHealthPrompt({ grantId: "health_abc", text: "Fix it", fix: { approvals: ["appr_fix"], reply: "Decide below." } }));
    if (late === "appr_restart") fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(getApproval).toHaveBeenCalledWith(late));
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    await act(async () => { answer(record(late)); });
    expect(document.querySelector(".agentcli-approval")).toBeNull();
  });

  it("returns to Health mode after a reload while its access lasts, with its turns", async () => {
    const first = renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-claude"));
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
    act(() => followUp("Look at finding f1."));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    first.unmount();
    __reloadFromStorage();
    // A new access replaced the one these turns ran under.
    getHealthGrant.mockResolvedValue({ active: true, id: "health_new", expires_at: EXPIRES });

    renderChat();
    await waitFor(() => expect(document.querySelector(".agentcli-notice")).toHaveTextContent("Health access ended"));
    expect(document.querySelector(".agentcli-health-summary")).toBeNull();
    expect(screen.queryByText("Look at finding f1.")).toBeNull();
    type("ordinary");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ access_key_id: "t1" });
  });

  it("starts a new conversation on every Ask the Agent, clearing the last one", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("first", "i-claude"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByText("first")).toBeInTheDocument());
    act(() => followUp("second", "i-claude"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(body(1)).toMatchObject({ user: "second", messages: [] });
    await waitFor(() => expect(screen.queryByText("first")).toBeNull());
    act(() => followUp("other account", "i-azure"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(3));
    expect(body(2)).toMatchObject({ instance_id: "i-azure", messages: [] });
  });

  it("tells the agent a fix it queued for the Health plan was rejected later, without a message of yours in the chat", async () => {
    getApproval.mockRejectedValue(new Error("gone"));
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Queued a fix." });
      onEvent("approval_required", { approval_id: "appr_1", tool_name: "set_entity", plan_id: "plan_1" });
      onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Queued a fix." }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-claude"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    // In the transcript: the status line that announces the reply holds the same words.
    await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("Queued a fix."));
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_1", "rejected"); });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2), { timeout: 4000 });
    expect(body(1)).toMatchObject({ access_key_id: "health_abc" });
    // The request could not be read back, so the tool's name and the bare outcome stand in.
    expect(body(1).user).toBe("The operator decided the Health plan fixes you queued after your turn ended. Each one's outcome, as its tool result:\n- set_entity: rejected");
    // The card already says it was rejected: the note to the agent is not shown as a message of yours.
    expect(screen.getByRole("log")).not.toHaveTextContent("The operator decided");
    expect((agentCliChat.mock.calls[1][0] as { messages: unknown[] }).messages.length).toBeGreaterThan(0);
    // The same decision arriving again is told once.
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_1", "rejected"); });
    await new Promise((resolve) => setTimeout(resolve, 2000));
    expect(agentCliChat).toHaveBeenCalledTimes(2);
  });

  it("passes each fix's outcome on in the words a turn that waited would have got, with your reason", async () => {
    getApproval.mockImplementation(async (id: string) => ({ id, diff: { kind: "system_action", summary: id === "appr_1" ? "Rename the porch light" : "Delete the old sensor" },
      agent_outcome: id === "appr_1" ? "Renamed. Note: the operator reviewed this exact change and approved it."
        : "This action was not applied: the operator asked for a modification. Modification: keep it for now." }));
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Queued two fixes." });
      onEvent("approval_required", { approval_id: "appr_1", tool_name: "set_entity", plan_id: "plan_1" });
      onEvent("approval_required", { approval_id: "appr_2", tool_name: "delete_entity", plan_id: "plan_1" });
      onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Queued two fixes." }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-claude"));
    await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("Queued two fixes."));
    act(() => { for (const handlers of approvalHandlers) { handlers.onResolved?.("appr_1", "approved"); handlers.onResolved?.("appr_2", "rejected"); } });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2), { timeout: 4000 });
    expect(body(1).user).toBe("The operator decided the Health plan fixes you queued after your turn ended. Each one's outcome, as its tool result:\n"
      + "- Rename the porch light (set_entity): Renamed. Note: the operator reviewed this exact change and approved it.\n"
      + "- Delete the old sensor (delete_entity): This action was not applied: the operator asked for a modification. Modification: keep it for now.");
    expect(screen.getByRole("log")).not.toHaveTextContent("The operator decided");
  });

  it.each([
    ["the account's default model", ""],
    ["a model chosen in Health Settings", "gpt-5.5"],
  ])("sends the options %s takes", async (_name, model) => {
    patchDurable({ options: { ...getDurable().options, effort: "high", temperature: "0.7" } });
    renderChat([...INSTANCES, { id: "i-openai", kind: "chatgpt", name: "OpenAI", model: "gpt-5.5" }]);
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-openai", model));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    const { options } = agentCliChat.mock.calls[0][0] as { options: Record<string, unknown> };
    expect(options.effort).toBe("high");
    // A reasoning model refuses a temperature.
    expect(options).not.toHaveProperty("temperature");
  });

  describe("while a decided fix's outcome is being read", () => {
    /** A plan's fix is rejected after its turn ended, and its outcome stays unread until `answer` runs. */
    async function decided() {
      let answer: () => void = () => {};
      getApproval.mockReturnValue(new Promise((resolve) => {
        answer = () => resolve({ id: "appr_1", status: "rejected", agent_outcome: "Not applied.", diff: { kind: "system_action" } });
      }));
      agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
        onEvent("assistant_delta", { text: "Queued a fix." });
        onEvent("approval_required", { approval_id: "appr_1", tool_name: "set_entity", plan_id: "plan_1" });
        onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Queued a fix." }] });
        onEvent("done", { stop_reason: "end_turn" });
      });
      const view = renderChat();
      await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
      act(() => followUp("Look at finding f1.", "i-claude"));
      await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("Queued a fix."));
      vi.useFakeTimers({ shouldAdvanceTime: true });
      act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_1", "rejected"); });
      await act(async () => { await vi.advanceTimersByTimeAsync(1600); });
      expect(getApproval).toHaveBeenCalledTimes(1);
      return { view, answer: () => act(async () => { answer(); await vi.advanceTimersByTimeAsync(50); }) };
    }
    afterEach(() => { vi.useRealTimers(); });

    it("tells the agent once the outcome arrives", async () => {
      const { answer } = await decided();
      await answer();
      expect(agentCliChat).toHaveBeenCalledTimes(2);
      expect(body(1).user).toContain("(set_entity): Not applied.");
    });

    it("lets a message you send run alone, then tells the agent", async () => {
      const { answer } = await decided();
      let finish: () => void = () => {};
      let signal: AbortSignal | undefined;
      agentCliChat.mockImplementationOnce((_body, _onEvent, abort: AbortSignal) => {
        signal = abort;
        return new Promise<void>((resolve) => { finish = resolve; });
      });
      type("Why that one?");
      expect(agentCliChat).toHaveBeenCalledTimes(2);
      await answer();
      expect(agentCliChat).toHaveBeenCalledTimes(2);
      // Stop still reaches the reply on screen.
      expect(signal?.aborted).toBe(false);
      await act(async () => { finish(); });
      await act(async () => { await vi.advanceTimersByTimeAsync(1700); });
      expect(agentCliChat).toHaveBeenCalledTimes(3);
      expect(body(2).user).toContain("(set_entity): Not applied.");
    });

    it("says nothing into a conversation cleared meanwhile", async () => {
      const { answer } = await decided();
      type("/clear");
      await answer();
      await act(async () => { await vi.advanceTimersByTimeAsync(1700); });
      expect(agentCliChat).toHaveBeenCalledTimes(1);
    });

    it("starts no turn after the window closed", async () => {
      const { view, answer } = await decided();
      view.unmount();
      await answer();
      expect(agentCliChat).toHaveBeenCalledTimes(1);
    });
  });

  it("cancels the fixes the conversation still waits on when you leave, since no agent would hear them", async () => {
    cancelApproval.mockResolvedValue(undefined);
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Queued three fixes." });
      onEvent("approval_required", { approval_id: "appr_1", tool_name: "set_entity", plan_id: "plan_1" });
      onEvent("approval_required", { approval_id: "appr_2", tool_name: "delete_entity", plan_id: "plan_1" });
      onEvent("approval_required", { approval_id: "appr_3", tool_name: "delete_entity", plan_id: "plan_1" });
      onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Queued three fixes." }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    getApproval.mockRejectedValue(new Error("gone"));
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-claude"));
    await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("Queued three fixes."));
    // One was decided already; it is not cancelled again.
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_3", "approved"); });
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    await waitFor(() => expect(cancelApproval).toHaveBeenCalledTimes(2));
    expect(cancelApproval.mock.calls.map((call) => call[0]).sort()).toEqual(["appr_1", "appr_2"]);
    expect(screen.getByRole("log")).toHaveTextContent("cancelled the 2 fixes it was waiting on");
  });

  describe("when cancelling the waiting fixes fails", () => {
    const queueTwo = async () => {
      agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
        onEvent("assistant_delta", { text: "Queued two fixes." });
        onEvent("approval_required", { approval_id: "appr_1", tool_name: "set_entity", plan_id: "plan_1" });
        onEvent("approval_required", { approval_id: "appr_2", tool_name: "delete_entity", plan_id: "plan_1" });
        onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Queued two fixes." }] });
        onEvent("done", { stop_reason: "end_turn" });
      });
      getApproval.mockRejectedValue(new Error("gone"));
      renderChat();
      await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
      act(() => followUp("Look at finding f1.", "i-claude"));
      await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("Queued two fixes."));
    };

    it("says on Leave that none was cancelled when every request failed", async () => {
      cancelApproval.mockRejectedValue(new Error("offline"));
      await queueTwo();
      fireEvent.click(screen.getByRole("button", { name: "Leave" }));
      await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("couldn't cancel 2 of the fixes it was waiting on. Review them in Approvals."));
      expect(screen.getByRole("log")).not.toHaveTextContent("cancelled the 2 fixes");
    });

    it("counts on Leave only the fix that may still wait when one request failed", async () => {
      cancelApproval.mockImplementation(async (id: string) => {
        if (id === "appr_2") throw new Error("offline");
      });
      await queueTwo();
      fireEvent.click(screen.getByRole("button", { name: "Leave" }));
      await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("couldn't cancel 1 fix it was waiting on. Review it in Approvals."));
    });

    it("treats a fix the server no longer holds as cancelled", async () => {
      cancelApproval.mockRejectedValue(Object.assign(new Error("Approval not found."), { status: 404 }));
      await queueTwo();
      fireEvent.click(screen.getByRole("button", { name: "Leave" }));
      await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("cancelled the 2 fixes it was waiting on"));
    });

    it("says on a new Follow Up that the earlier fixes could not be cancelled", async () => {
      cancelApproval.mockRejectedValue(new Error("offline"));
      await queueTwo();
      act(() => followUp("Look at finding f2.", "i-claude"));
      await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("couldn't cancel 2 of the fixes the earlier conversation was waiting on. Review them in Approvals."));
      expect(screen.getByRole("log")).not.toHaveTextContent("cancelled the 2 fixes");
    });
  });

  it("cancels the fixes the earlier conversation still waits on when a new Follow Up replaces it", async () => {
    cancelApproval.mockResolvedValue(undefined);
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Queued two fixes." });
      onEvent("approval_required", { approval_id: "appr_1", tool_name: "set_entity", plan_id: "plan_1" });
      onEvent("approval_required", { approval_id: "appr_2", tool_name: "delete_entity", plan_id: "plan_1" });
      onEvent("messages", { messages: [{ role: "user", content: "q" }, { role: "assistant", content: "Queued two fixes." }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    getApproval.mockRejectedValue(new Error("gone"));
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-claude"));
    await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("Queued two fixes."));
    act(() => { for (const handlers of approvalHandlers) handlers.onResolved?.("appr_2", "approved"); });
    act(() => followUp("Look at finding f2.", "i-claude"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    // The decided fix is left alone; the one still waiting would have no agent to hear its outcome.
    await waitFor(() => expect(cancelApproval).toHaveBeenCalledTimes(1));
    expect(cancelApproval).toHaveBeenCalledWith("appr_1");
    expect(screen.getByRole("log")).toHaveTextContent("cancelled 1 fix the earlier conversation was waiting on");
    expect(screen.getByRole("log")).not.toHaveTextContent("Queued two fixes.");
  });

  it("cancels nothing when you leave with no fix waiting", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    act(() => followUp("Look at finding f1.", "i-claude"));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    await waitFor(() => expect(screen.getByRole("log")).toHaveTextContent("Your Health access keeps running."));
    expect(cancelApproval).not.toHaveBeenCalled();
  });

  it("sends /health to the model as ordinary text: Health starts in its workspace", async () => {
    renderChat();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    type("/health");
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(body(0)).toMatchObject({ access_key_id: "t1", user: "/health" });
  });
});
