/**
 * A Health plan in Review: the fixes one Health checkup request proposed, each with a tick
 * box. Approve Ticked runs the ticked ones as a batch that carries on past a failure, and
 * rejects the unticked ones as left out of the plan. A request outside a plan, or alone in
 * one, shows no plan.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, waitFor, within } from "@testing-library/react";
import { api } from "../api";
import type { ApprovalRecord } from "../types";
import { listRows, renderApprovals, reviewWindow } from "./approvals_harness";

vi.mock("../api", () => ({
  api: { listApprovals: vi.fn(), getApproval: vi.fn(), batchApproveApprovals: vi.fn(), rejectApproval: vi.fn() },
  currentHass: () => ({}),
}));

function record(id: string, over: Partial<ApprovalRecord> = {}): ApprovalRecord {
  return {
    id, access_key_id: "health_x", access_key_name: "Health checkup", tool_name: "edit_automation",
    cap_name: "cap_automation_write", args: {}, diff: { kind: "yaml_diff", summary: `Edit ${id}` },
    status: "pending", created_at: `2026-01-01T00:00:0${id.length}Z`, expires_at: "2099-01-01T01:00:00Z",
    resolved_at: null, approved_by_user_id: null, closure_reason: null, result: null, request_id: "r1",
    client_ip: "agentcli", ...over,
  };
}

/** Show the records and choose the first one in Review. */
async function open(records: ApprovalRecord[]) {
  vi.mocked(api.listApprovals).mockResolvedValue({ approvals: records, total: records.length, limit: 50, offset: 0 });
  const utils = renderApprovals();
  await utils.findByText(records[0].diff.summary!);
  const row = listRows().find((item) => item.textContent?.includes(records[0].diff.summary!))!;
  fireEvent.click(within(row).getAllByRole("cell")[0]);
  return utils;
}

describe("Health plan in Review", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  it("lists every fix of the plan, and approves the ticked ones while rejecting the rest", async () => {
    vi.mocked(api.batchApproveApprovals).mockResolvedValue({
      applied: [{ approval_id: "a", tool_name: "edit_automation" }], failed: null, remaining: [], failures: [],
    });
    vi.mocked(api.rejectApproval).mockResolvedValue(record("b", { status: "rejected" }));
    await open([record("a", { plan_id: "plan_1" }), record("bb", { plan_id: "plan_1" }), record("ccc")]);
    const plan = within(reviewWindow()).getByRole("region", { name: "Health plan: 2 fixes" });
    const boxes = within(plan).getAllByRole("checkbox");
    expect(boxes.map((box) => (box as HTMLInputElement).checked)).toEqual([true, true]);
    expect(plan).not.toHaveTextContent("Edit ccc");
    fireEvent.click(boxes[1]);
    // The plan's heading, then Approve Selected, then its list: each on the shared row of the request's status line,
    // its Approve and Reject, and its text. The request and the plan sit side by side with a divider between them.
    const approveSelected = within(plan).getByRole("button", { name: "Approve Selected (1)" });
    expect(within(plan).getByRole("heading").compareDocumentPosition(approveSelected) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(approveSelected.compareDocumentPosition(boxes[0]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(reviewWindow().querySelector(".phx-review-grid > .phx-review-acts")).toContainElement(
      within(reviewWindow()).getByRole("button", { name: "Approve" }));
    expect(within(reviewWindow()).getByRole("separator", { name: "Request and Health plan divider" })).toHaveAttribute("data-help", "help.planSplit");
    fireEvent.click(approveSelected);
    await waitFor(() => expect(api.rejectApproval).toHaveBeenCalledWith("bb", { reason: "Left out of the Health plan." }));
    expect(api.batchApproveApprovals).toHaveBeenCalledWith(["a"], true);
  });

  it("reports each fix that did not apply", async () => {
    vi.mocked(api.batchApproveApprovals).mockResolvedValue({
      applied: [{ approval_id: "a", tool_name: "edit_automation" }],
      failed: { approval_id: "bb", tool_name: "edit_scene", status: 200, error: "execution_failed" },
      failures: [{ approval_id: "bb", tool_name: "edit_scene", status: 200, error: "execution_failed" }],
      remaining: [],
    });
    await open([record("a", { plan_id: "plan_1" }), record("bb", { plan_id: "plan_1" })]);
    const plan = within(reviewWindow()).getByRole("region", { name: "Health plan: 2 fixes" });
    fireEvent.click(within(reviewWindow()).getByRole("button", { name: "Approve Selected (2)" }));
    await waitFor(() => expect(plan).toHaveTextContent("Didn't apply: 1."));
    expect(api.batchApproveApprovals).toHaveBeenCalledWith(["a", "bb"], true);
    expect(api.rejectApproval).not.toHaveBeenCalled();
  });

  it("shows no plan for a request outside one, or alone in one", async () => {
    await open([record("a", { plan_id: "plan_1" }), record("bb")]);
    expect(within(reviewWindow()).queryByRole("region", { name: /Health plan/ })).toBeNull();
  });
});
