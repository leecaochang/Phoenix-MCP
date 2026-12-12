import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, waitFor } from "@testing-library/react";
import { renderApprovals } from "./approvals_harness";
import { api } from "../api";
import { getReasonDraft, setReasonDraft } from "../utils/approval_reason_draft";
import type { ApprovalRecord } from "../types";

// The rejection reason typed in Review is shared with the Agent Chat
// window's approval bubble, whose Reject button has no reason field of its own.
// The two live in different bundles when the global chat window is enabled, so
// the hand-off goes through localStorage rather than module state.

vi.mock("../api", () => ({
  api: { listApprovals: vi.fn(), getApproval: vi.fn(), rejectApproval: vi.fn(), approveApproval: vi.fn() },
  currentHass: () => ({}),
}));

function record(over: Partial<ApprovalRecord> = {}): ApprovalRecord {
  return {
    id: "appr_1",
    access_key_id: "t1",
    access_key_name: "my_access_key",
    tool_name: "create_automation",
    cap_name: "cap_automation_write",
    args: {},
    diff: { kind: "config_diff", summary: "Create automation 'x'", after: "{}" },
    status: "pending",
    created_at: "2026-01-01T00:00:00Z",
    expires_at: "2099-01-01T01:00:00Z",
    resolved_at: null,
    approved_by_user_id: null,
    closure_reason: null,
    result: null,
    request_id: "r1",
    client_ip: null,
    ...over,
  };
}

/** Choose the request for Review and open its rejection reason. */
async function openDetail() {
  const view = renderApprovals();
  fireEvent.click(await view.findByText("Create automation 'x'"));
  fireEvent.click(await view.findByRole("button", { name: "Modify / Reject" }));
  return view;
}

describe("rejection reason draft sharing", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    vi.mocked(api.listApprovals).mockResolvedValue({
      approvals: [record()], total: 1, limit: 50, offset: 0,
    });
  });

  it("stashes what is typed so another surface can send it", async () => {
    const { findByLabelText } = await openDetail();
    const input = await findByLabelText("What to modify");
    fireEvent.change(input, { target: { value: "use the outdoor sensor" } });
    expect(getReasonDraft("appr_1")).toBe("use the outdoor sensor");

    // Clearing the box clears the draft: no stale reason gets attached later.
    fireEvent.change(input, { target: { value: "" } });
    expect(getReasonDraft("appr_1")).toBe("");
  });

  it("restores the draft when the request is reviewed again", async () => {
    setReasonDraft("appr_1", "put it on the Kitchen view");
    const { findByLabelText } = await openDetail();
    const input = await findByLabelText("What to modify") as HTMLInputElement;
    expect(input.value).toBe("put it on the Kitchen view");
  });

  it("clears the draft once the approval is rejected here", async () => {
    setReasonDraft("appr_1", "wrong entity");
    vi.mocked(api.rejectApproval).mockResolvedValue(
      record({ status: "rejected", closure_reason: "wrong entity" }));

    const { findByRole } = await openDetail();
    fireEvent.click(await findByRole("button", { name: "Modify" }));

    await waitFor(() => expect(api.rejectApproval).toHaveBeenCalledWith(
      "appr_1", { reason: "wrong entity" }));
    await waitFor(() => expect(getReasonDraft("appr_1")).toBe(""));
  });

  it("a click elsewhere cancels the rejection and keeps the reason; the row stands in place of Approve and Reject", async () => {
    const view = await openDetail();
    const input = await view.findByLabelText("What to modify");
    expect(view.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(view.queryByRole("button", { name: "Modify / Reject" })).toBeNull();
    fireEvent.change(input, { target: { value: "wrong entity" } });
    fireEvent.pointerDown(input);
    expect(view.getByLabelText("What to modify")).toBeInTheDocument();
    fireEvent.pointerDown(document.body);
    expect(view.queryByLabelText("What to modify")).toBeNull();
    expect(api.rejectApproval).not.toHaveBeenCalled();
    expect(api.approveApproval).not.toHaveBeenCalled();
    expect(getReasonDraft("appr_1")).toBe("wrong entity");
    // Reject opens it again with the draft kept.
    fireEvent.click(view.getByRole("button", { name: "Modify / Reject" }));
    expect(view.getByLabelText("What to modify")).toHaveValue("wrong entity");
  });

  it.each(["Escape", "Cancel"])("returns focus to Reject when %s closes the reason", async (how) => {
    const { findByLabelText, getByRole, queryByLabelText } = await openDetail();
    const input = await findByLabelText("What to modify");
    if (how === "Escape") fireEvent.keyDown(input, { key: "Escape" });
    else fireEvent.click(getByRole("button", { name: how }));
    expect(queryByLabelText("What to modify")).toBeNull();
    expect(document.activeElement).toBe(getByRole("button", { name: "Modify / Reject" }));
  });
});
