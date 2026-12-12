import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent, waitFor, within } from "@testing-library/react";
import { api } from "../api";
import { renderApprovals, reviewWindow } from "./approvals_harness";
import type { ApprovalRecord } from "../types";

vi.mock("../api", () => ({
  api: { listApprovals: vi.fn(), getApproval: vi.fn() },
}));

function record(over: Partial<ApprovalRecord> = {}): ApprovalRecord {
  return {
    id: "appr_1",
    access_key_id: "t1",
    access_key_name: "my_access_key",
    tool_name: "create_automation",
    cap_name: "cap_automation_write",
    args: {},
    diff: { summary: "Create automation 'Front door notify'" },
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

describe("Approvals pending pagination", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  it("loads the first pending page with limit/offset and shows Load more when more remain", async () => {
    vi.mocked(api.listApprovals).mockResolvedValue({
      approvals: [record({ id: "appr_1", diff: { summary: "First pending" } })],
      total: 2, limit: 50, offset: 0,
    });

    const { findByText, queryByText } = renderApprovals();
    await findByText("First pending");

    expect(api.listApprovals).toHaveBeenCalledWith({ status: "pending", limit: 50, offset: 0 });
    expect(queryByText("Load More")).toBeTruthy();
  });

  it("searches every page, and shows the results a page at a time", async () => {
    const all = Array.from({ length: 130 }, (_, i) => record({ id: `appr_${i}`, status: "approved", diff: { summary: `${i % 2 ? "Odd" : "Even"} request ${i}` } }));
    vi.mocked(api.listApprovals).mockImplementation(async ({ limit = 50, offset = 0 } = {}) => ({ approvals: all.slice(offset, offset + limit), total: all.length, limit, offset }));
    const { findByText, getByRole, getByText, queryByText, container } = renderApprovals({ scope: "all" });
    await findByText("Even request 0");
    expect(queryByText("Odd request 129")).toBeNull();

    fireEvent.change(getByRole("searchbox"), { target: { value: "Odd" } });
    await waitFor(() => expect(api.listApprovals).toHaveBeenCalledWith(expect.objectContaining({ offset: 100 })));
    await waitFor(() => expect(container.querySelectorAll("tbody tr[data-row]")).toHaveLength(50));
    fireEvent.click(getByText("Load More"));
    await waitFor(() => expect(container.querySelectorAll("tbody tr[data-row]")).toHaveLength(65));
    expect(queryByText("Load More")).toBeNull();
  });

  it("shows every loaded request while Select Multiple can pick them", async () => {
    const all = Array.from({ length: 60 }, (_, i) => record({ id: `appr_${i}`, diff: { summary: `Pending ${i}` } }));
    vi.mocked(api.listApprovals).mockImplementation(async ({ limit = 50, offset = 0 } = {}) => ({ approvals: all.slice(offset, offset + limit), total: all.length, limit, offset }));
    const { findByText, findAllByRole, getByRole, getByText, container } = renderApprovals();
    await findByText("Pending 0");
    fireEvent.click(getByText("Load More"));
    await waitFor(() => expect(container.querySelectorAll("tbody tr[data-row]")).toHaveLength(60));
    fireEvent.change(getByRole("searchbox"), { target: { value: "Pending" } });
    await waitFor(() => expect(container.querySelectorAll("tbody tr[data-row]")).toHaveLength(50));
    fireEvent.click(getByRole("button", { name: "Select Multiple" }));
    await findAllByRole("checkbox");
    expect(container.querySelectorAll("tbody tr[data-row]")).toHaveLength(60);
  });

  it("Load more appends the next page at the accumulated offset", async () => {
    vi.mocked(api.listApprovals).mockImplementation(async ({ offset = 0 } = {}) => ({
      approvals: [record({ id: offset ? "appr_2" : "appr_1", diff: { summary: offset ? "Second pending" : "First pending" } })],
      total: 2, limit: 50, offset,
    }));

    const { findByText, getByText, queryByText } = renderApprovals();
    await findByText("First pending");

    fireEvent.click(getByText("Load More"));
    await findByText("Second pending");

    expect(api.listApprovals).toHaveBeenLastCalledWith({ status: "pending", limit: 50, offset: 1 });
    expect(queryByText("Load More")).toBeNull();
  });

  it("shows a request in Review as decided once it is approved elsewhere", async () => {
    vi.mocked(api.listApprovals).mockResolvedValue({
      approvals: [record({ id: "appr_1", diff: { summary: "Front door notify" } })],
      total: 1, limit: 50, offset: 0,
    });
    const onCountChange = vi.fn();
    const { update, findByText, findByRole, queryByRole } = renderApprovals({ onCountChange, refreshSignal: 0 });

    // Choose it for review (a deep link lands here too).
    fireEvent.click(await findByText("Front door notify"));
    expect(await findByRole("button", { name: "Approve" })).toBeTruthy();

    // It is approved elsewhere (inline Approve in Agent Chat): the list now
    // returns nothing and getApproval reports it resolved. The event bumps
    // refreshSignal, which must stop Review offering a decision on it.
    vi.mocked(api.getApproval).mockResolvedValue(
      record({ id: "appr_1", status: "approved", resolved_at: "2026-01-01T00:30:00Z", diff: { summary: "Front door notify" } }),
    );
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [], total: 0, limit: 50, offset: 0 });
    update({ onCountChange, refreshSignal: 1 });

    await waitFor(() => expect(queryByRole("button", { name: "Approve" })).toBeNull());
    expect(api.getApproval).toHaveBeenCalledWith("appr_1");
    expect(onCountChange).toHaveBeenCalled();
    // Review keeps the request, now with its outcome.
    expect(within(reviewWindow()).getByRole("heading", { name: "Front door notify" })).toBeTruthy();
    expect(within(reviewWindow()).getByText("Approved")).toBeTruthy();
  });

  it("shows a request in Review as decided once it is rejected elsewhere", async () => {
    vi.mocked(api.listApprovals).mockResolvedValue({
      approvals: [record({ id: "appr_1", diff: { summary: "Front door notify" } })],
      total: 1, limit: 50, offset: 0,
    });
    const { update, findByText, findByRole, queryByRole } = renderApprovals({ refreshSignal: 0 });
    fireEvent.click(await findByText("Front door notify"));
    expect(await findByRole("button", { name: "Modify / Reject" })).toBeTruthy();

    // Rejected elsewhere (e.g. inline Reject in Agent Chat) fires the same
    // resolved event; the non-pending status must retire the decision buttons too.
    vi.mocked(api.getApproval).mockResolvedValue(
      record({ id: "appr_1", status: "rejected", resolved_at: "2026-01-01T00:30:00Z",
               closure_reason: "not now", diff: { summary: "Front door notify" } }),
    );
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [], total: 0, limit: 50, offset: 0 });
    update({ refreshSignal: 1 });

    await waitFor(() => expect(queryByRole("button", { name: "Modify / Reject" })).toBeNull());
    expect(api.getApproval).toHaveBeenCalledWith("appr_1");
    expect(within(reviewWindow()).getByText(/not now/)).toBeTruthy();
  });

  it("clears Review when its request is gone", async () => {
    vi.mocked(api.listApprovals).mockResolvedValue({
      approvals: [record({ id: "appr_1", diff: { summary: "Front door notify" } })],
      total: 1, limit: 50, offset: 0,
    });
    const { update, findByText, findByRole } = renderApprovals({ refreshSignal: 0 });
    fireEvent.click(await findByText("Front door notify"));
    await findByRole("button", { name: "Modify / Reject" });
    vi.mocked(api.getApproval).mockRejectedValue(Object.assign(new Error("Not found"), { status: 404 }));
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [], total: 0, limit: 50, offset: 0 });
    update({ refreshSignal: 1 });
    expect(await findByText("Select a request to review.")).toBeTruthy();
  });

  it("keeps the request in Review while Home Assistant cannot answer, and asks again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [record({ id: "appr_1", diff: { summary: "Front door notify" } })], total: 1, limit: 50, offset: 0 });
      const { update, findByText, findByRole } = renderApprovals({ refreshSignal: 0 });
      fireEvent.click(await findByText("Front door notify"));
      await findByRole("button", { name: "Modify / Reject" });
      vi.mocked(api.getApproval).mockRejectedValueOnce(Object.assign(new Error("Unavailable"), { status: 503 }))
        .mockResolvedValue(record({ id: "appr_1", status: "rejected", closure_reason: "not now", resolved_at: "2026-01-01T00:05:00Z" }));
      update({ refreshSignal: 1 });
      await waitFor(() => expect(api.getApproval).toHaveBeenCalledTimes(1));
      await act(async () => {});
      expect(within(reviewWindow()).getByRole("button", { name: "Modify / Reject" })).toBeTruthy();
      await act(async () => { await vi.advanceTimersByTimeAsync(3_100); });
      expect(within(reviewWindow()).getByText(/not now/)).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps the load error until a background update succeeds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.mocked(api.listApprovals).mockRejectedValue(new Error("Server error"));
      const { findByText, queryByText } = renderApprovals();
      await findByText("Server error");
      await act(async () => { await vi.advanceTimersByTimeAsync(10_100); });
      expect(api.listApprovals).toHaveBeenCalledTimes(2);
      expect(queryByText("Server error")).toBeTruthy();
      vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [], total: 0, limit: 50, offset: 0 });
      await act(async () => { await vi.advanceTimersByTimeAsync(10_100); });
      expect(queryByText("Server error")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});

it("refreshes every loaded pending page on the polling callback", async () => {
  const timer = vi.spyOn(globalThis, "setInterval");
  vi.mocked(api.listApprovals).mockImplementation(async ({ offset = 0 } = {}) => ({
    approvals: Array.from({ length: 50 }, (_, i) => record({ id: `page-${offset + i}`, diff: { summary: `Pending ${offset + i}` } })),
    total: 100, limit: 50, offset,
  }));
  const view = renderApprovals();
  await view.findByText("Pending 0");
  fireEvent.click(view.getByText("Load More"));
  await view.findByText("Pending 99");
  const poll = timer.mock.calls.find(([, delay]) => delay === 10_000)![0] as () => Promise<void>;
  await act(async () => { await poll(); });
  expect(view.getByText("Pending 99")).toBeInTheDocument();
  expect(view.queryByText("Load More")).toBeNull();
  view.unmount();
  timer.mockRestore();
});

it("keeps the Show menu but withholds the empty message while the queue is loading", async () => {
  let finish!: (value: { approvals: ApprovalRecord[]; total: number; limit: number; offset: number }) => void;
  vi.mocked(api.listApprovals).mockReturnValue(new Promise(resolve => { finish = resolve; }));
  const view = renderApprovals();
  expect(view.getByRole("combobox", { name: "Show" })).toBeInTheDocument();
  expect(view.container.querySelector(".phx-table-empty")).toBeNull();
  await act(async () => finish({ approvals: [], total: 0, limit: 50, offset: 0 }));
  expect(view.container.querySelector(".phx-table-empty")).toHaveTextContent(/No pending approvals/);
});

it("shows the server's pending total before all pages are loaded", async () => {
  vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [record()], total: 60, limit: 50, offset: 0 });
  const view = renderApprovals();
  expect(await view.findByRole("option", { name: "Pending (60)" })).toBeInTheDocument();
});


it("keeps the Show menu mounted and focusable during its initial read", async () => {
  let complete!: (value: { approvals: ApprovalRecord[]; total: number; limit: number; offset: number }) => void;
  vi.mocked(api.listApprovals).mockReturnValue(new Promise((resolve) => { complete = resolve; }));
  const { getByRole } = renderApprovals();
  const show = getByRole("combobox", { name: "Show" });
  show.focus();
  expect(show).toHaveFocus();
  expect(show).not.toBeDisabled();
  await act(async () => complete({ approvals: [], total: 0, limit: 50, offset: 0 }));
  expect(getByRole("combobox", { name: "Show" })).toBe(show);
  expect(show).toHaveFocus();
});

it("steps from the last row of a page into the rows Load More adds", async () => {
  const at = (i: number) => new Date(Date.UTC(2026, 0, 1) - i * 60_000).toISOString();
  vi.mocked(api.listApprovals).mockImplementation(async ({ offset = 0 } = {}) => ({
    approvals: Array.from({ length: 50 }, (_, i) => record({ id: `step-${offset + i}`, created_at: at(offset + i), diff: { summary: `Step ${offset + i}` } })),
    total: 100, limit: 50, offset,
  }));
  vi.mocked(api.getApproval).mockImplementation(async (id: string) => record({ id, diff: { summary: id.replace("step-", "Step ") } }));
  const view = renderApprovals();
  fireEvent.click(await view.findByText("Step 49"));
  const next = () => within(reviewWindow()).getByRole("button", { name: "Next Entry" });
  await waitFor(() => expect(next().getAttribute("aria-disabled") === "true" || (next() as HTMLButtonElement).disabled).toBe(true));
  fireEvent.click(view.getByText("Load More"));
  await view.findByText("Step 50");
  // The order chosen from follows the list, so Next reaches the newly loaded rows.
  await waitFor(() => expect(next().getAttribute("aria-disabled") === "true" || (next() as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(next());
  await waitFor(() => expect(within(reviewWindow()).getAllByText("Step 50").length).toBeGreaterThan(0));
  view.unmount();
});
