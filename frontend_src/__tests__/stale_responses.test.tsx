/** A response a newer request superseded must never reach the screen.
 *
 *  Both list views load from several places with no ordering between them
 *  (mount, poll tick, HA event, manual refresh, tab or filter change, Load
 *  more), all writing the same state. Resolving mocks in call order cannot show
 *  the failure, so these resolve the promises out of order: a slow OLD request
 *  landing after a fast NEW one would put the previous filter's rows back.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";

const listApprovals = vi.fn();
const getApproval = vi.fn();
const approveApproval = vi.fn();
const batchApproveApprovals = vi.fn();
const listVersions = vi.fn();
const listAccessKeys = vi.fn();
const listArchivedAccessKeys = vi.fn();

vi.mock("../api", () => ({
  api: {
    listApprovals: (...a: unknown[]) => listApprovals(...a),
    getApproval: (...a: unknown[]) => getApproval(...a),
    approveApproval: (...a: unknown[]) => approveApproval(...a),
    rejectApproval: vi.fn(),
    batchApproveApprovals: (...a: unknown[]) => batchApproveApprovals(...a),
    listVersions: (...a: unknown[]) => listVersions(...a),
    listAccessKeys: (...a: unknown[]) => listAccessKeys(...a),
    listArchivedAccessKeys: (...a: unknown[]) => listArchivedAccessKeys(...a),
  },
}));

import { listRows, pickBoxes, renderApprovals, reviewWindow } from "./approvals_harness";
import { renderChanges } from "./changes_harness";

/** A promise whose resolution this test controls. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => { resolve = r; });
  return { promise, resolve };
}

function approval(id: string, status: string) {
  return {
    id,
    access_key_id: "t1",
    access_key_name: "tok",
    tool_name: "call_service",
    cap_name: "cap_physical_control",
    args: {},
    diff: {
      kind: "yaml_diff",
      summary: `Edit ${id}`,
      target: { type: "entity", label: id },
    },
    status,
    created_at: "2026-01-01T00:00:00Z",
    expires_at: "2099-01-01T01:00:00Z",
    resolved_at: null,
    approved_by_user_id: null,
    closure_reason: null,
    result: null,
    request_id: "r",
    client_ip: null,
  };
}

function version(alias: string) {
  return {
    id: alias,
    resource_type: "automation",
    resource_id: "aid1",
    alias,
    action: "create",
    access_key_id: "t1",
    access_key_name: "my_access_key",
    approved_by_user_id: null,
    timestamp: "2026-01-01T00:00:00Z",
    has_before: false,
    has_after: true,
  };
}

describe("the Approvals list discards a superseded response", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getApproval.mockResolvedValue(approval("a1", "pending"));
  });

  it("a slow refresh cannot overwrite the newer one that overtook it", async () => {
    const slowOld = deferred<{ approvals: unknown[]; total: number; limit: number; offset: number }>();
    const fastNew = deferred<{ approvals: unknown[]; total: number; limit: number; offset: number }>();
    // Call 1 is the mount. Calls 2 and 3 are two HA approval events arriving
    // close together, which is the ordinary way two loads overlap here: the
    // parent bumps refreshSignal on each one and neither waits for the other.
    listApprovals
      .mockResolvedValueOnce({ approvals: [], total: 0, limit: 50, offset: 0 })
      .mockReturnValueOnce(slowOld.promise)
      .mockReturnValueOnce(fastNew.promise);

    const { update } = renderApprovals({ scope: "history", refreshSignal: 0 });
    await waitFor(() => expect(listApprovals).toHaveBeenCalledTimes(1));

    update({ refreshSignal: 1 });
    await waitFor(() => expect(listApprovals).toHaveBeenCalledTimes(2));
    update({ refreshSignal: 2 });
    await waitFor(() => expect(listApprovals).toHaveBeenCalledTimes(3));

    // The NEWER request answers first, then the older one lands.
    fastNew.resolve({ approvals: [approval("new-row", "approved")], total: 1, limit: 50, offset: 0 });
    await screen.findByText(/Update new-row/);
    slowOld.resolve({ approvals: [approval("stale-row", "rejected")], total: 1, limit: 50, offset: 0 });

    await waitFor(() => expect(screen.queryByText(/Update new-row/)).not.toBeNull());
    expect(screen.queryByText(/Update stale-row/)).toBeNull();
  });

  /** Two pending requests, and one approved one in the list Show: Approved loads. */
  const byStatus = () => listApprovals.mockImplementation(async (params: { status?: string }) => {
    const rows = params.status === "pending" ? [approval("p1", "pending"), approval("p2", "pending")] : [approval("done", "approved")];
    return { approvals: rows, total: rows.length, limit: 50, offset: 0 };
  });
  const showApproved = async () => {
    fireEvent.change(screen.getByRole("combobox", { name: "Show" }), { target: { value: "approved" } });
    await waitFor(() => expect(listRows().map((row) => row.dataset.row)).toEqual(["done"]));
  };

  it("a decision that ends after Show changed leaves the list Show names", async () => {
    byStatus();
    const slow = deferred<unknown>();
    approveApproval.mockReturnValueOnce(slow.promise);
    renderApprovals();
    fireEvent.click((await screen.findByText(/Update p1/)).closest("tr")!);
    fireEvent.click(within(reviewWindow()).getByRole("button", { name: "Approve" }));
    await showApproved();
    await act(async () => slow.resolve({ ...approval("p1", "approved"), resolved_at: "2026-01-01T00:01:00Z" }));
    expect(listRows().map((row) => row.dataset.row)).toEqual(["done"]);
  });

  it("a batch that ends after Show changed leaves the list Show names", async () => {
    byStatus();
    const slow = deferred<unknown>();
    batchApproveApprovals.mockReturnValueOnce(slow.promise);
    renderApprovals();
    await screen.findByText(/Update p1/);
    fireEvent.click(screen.getByRole("button", { name: "Select Multiple" }));
    pickBoxes().forEach((box) => fireEvent.click(box));
    fireEvent.click(screen.getByRole("button", { name: /Approve Selected/ }));
    await showApproved();
    await act(async () => slow.resolve({ applied: [{ approval_id: "p1" }, { approval_id: "p2" }], failed: null, remaining: [] }));
    expect(listRows().map((row) => row.dataset.row)).toEqual(["done"]);
  });

  it("a decision on one request leaves the rejection being written for another open", async () => {
    byStatus();
    const slow = deferred<unknown>();
    approveApproval.mockReturnValueOnce(slow.promise);
    renderApprovals();
    fireEvent.click((await screen.findByText(/Update p1/)).closest("tr")!);
    fireEvent.click(within(reviewWindow()).getByRole("button", { name: "Approve" }));
    fireEvent.click(listRows().find((row) => row.dataset.row === "p2")!);
    fireEvent.click(within(reviewWindow()).getByRole("button", { name: "Reject" }));
    expect(within(reviewWindow()).getByRole("button", { name: "Confirm Rejection" })).toBeTruthy();
    await act(async () => slow.resolve({ ...approval("p1", "approved"), resolved_at: "2026-01-01T00:01:00Z" }));
    expect(within(reviewWindow()).getByRole("button", { name: "Confirm Rejection" })).toBeTruthy();
  });
});

describe("the Changes list discards a superseded response", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listAccessKeys.mockResolvedValue([]);
    listArchivedAccessKeys.mockResolvedValue([]);
  });

  it("a slow first page cannot land after a newer refresh", async () => {
    type Page = { resource_type: null; resource_id: null; versions: unknown[]; total: number };
    const slowFirst = deferred<Page>();
    const fastSecond = deferred<Page>();
    listVersions
      .mockReturnValueOnce(slowFirst.promise)
      .mockReturnValueOnce(fastSecond.promise);

    const onChange = vi.fn<() => void>();
    const subscribeEvents = vi.fn(async (callback: () => void) => {
      onChange.mockImplementation(callback);
      return () => {};
    });
    renderChanges({ hass: { connection: { subscribeEvents } } });
    await waitFor(() => expect(listVersions).toHaveBeenCalledTimes(1));

    await waitFor(() => expect(subscribeEvents).toHaveBeenCalled());
    onChange();
    await waitFor(() => expect(listVersions).toHaveBeenCalledTimes(2));

    fastSecond.resolve({ resource_type: null, resource_id: null, versions: [version("fresh")], total: 1 });
    await screen.findByText("fresh");
    slowFirst.resolve({ resource_type: null, resource_id: null, versions: [version("stale")], total: 1 });

    await waitFor(() => expect(screen.queryByText("fresh")).not.toBeNull());
    expect(screen.queryByText(/stale/)).toBeNull();
  });
});
