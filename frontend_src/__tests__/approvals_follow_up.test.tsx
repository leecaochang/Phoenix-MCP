/**
 * After a modification, the agent's new request comes into Review on its own, but never over another
 * request the administrator chose, another list, or a workspace that is not on screen.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent } from "@testing-library/react";
import { renderApprovals, reviewWindow, type HarnessProps } from "./approvals_harness";
import { api } from "../api";
import { notifyAgentChatFollowUp } from "../utils/agentchat_review";
import type { ApprovalRecord } from "../types";

vi.mock("../api", () => ({
  api: { listApprovals: vi.fn(), getApproval: vi.fn(), rejectApproval: vi.fn(), approveApproval: vi.fn() },
  currentHass: () => ({}),
}));

function record(id: string, title: string): ApprovalRecord {
  return {
    id, access_key_id: "t1", access_key_name: "my_access_key", tool_name: "create_automation",
    cap_name: "cap_automation_write", args: {}, diff: { kind: "config_diff", summary: title, after: "{}" },
    status: "pending", created_at: "2026-01-01T00:00:00Z", expires_at: "2099-01-01T01:00:00Z", resolved_at: null,
    approved_by_user_id: null, closure_reason: null, result: null, request_id: "r1", client_ip: null,
  };
}

const MODIFIED = record("appr_1", "First proposal");
const OTHER = record("appr_2", "Another request");
const NEXT = record("appr_3", "Second proposal");

async function open(choose: ApprovalRecord | null, props: HarnessProps = {}) {
  const view = renderApprovals(props);
  if (choose) fireEvent.click(await view.findByText(choose.diff.summary as string));
  await act(async () => {});
  return view;
}

const followUp = () => act(async () => { notifyAgentChatFollowUp("appr_1", "appr_3"); });
const inReview = () => reviewWindow().textContent;

describe("the request that answers a modification", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [MODIFIED, OTHER], total: 2, limit: 50, offset: 0 });
    vi.mocked(api.getApproval).mockResolvedValue(NEXT);
  });

  it("is chosen when the modified request is in Review", async () => {
    await open(MODIFIED);
    await followUp();
    expect(api.getApproval).toHaveBeenCalledWith("appr_3");
    expect(inReview()).toContain("Second proposal");
  });

  it("is chosen when nothing is in Review", async () => {
    await open(null);
    await followUp();
    expect(inReview()).toContain("Second proposal");
  });

  it("leaves another chosen request alone", async () => {
    await open(OTHER);
    await followUp();
    expect(inReview()).toContain("Another request");
    expect(inReview()).not.toContain("Second proposal");
  });

  it("leaves a request chosen while the new one was being read", async () => {
    let found: (value: ApprovalRecord) => void = () => {};
    vi.mocked(api.getApproval).mockReturnValue(new Promise((resolve) => { found = resolve; }));
    const view = await open(null);
    await followUp();
    fireEvent.click(view.getByText("Another request"));
    await act(async () => { found(NEXT); });
    expect(inReview()).toContain("Another request");
    expect(inReview()).not.toContain("Second proposal");
  });

  it.each([
    ["Approvals is not on screen", { active: false }],
    ["the list shows decided requests", { scope: "rejected" as const }],
  ])("is left alone while %s", async (_case, props) => {
    await open(null, props);
    await followUp();
    expect(api.getApproval).not.toHaveBeenCalled();
    expect(inReview()).not.toContain("Second proposal");
  });
});
