import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, render, fireEvent, waitFor, within } from "@testing-library/react";
import { AuditView } from "../views/AuditView";
import { AuditFocus, AuditFocusContext, LogDetailsContent, LogSelection, LogSelectionContext } from "../shell/logDetails";
import { WorkspaceVisibleContext } from "../shell/visibility";
import { api } from "../api";
import type { AuditEntry } from "../types";

vi.mock("../api", () => ({
  api: { getAudit: vi.fn(), getConversations: vi.fn(() => Promise.resolve({ entries: [], total: 0 })), listAccessKeys: vi.fn(() => Promise.resolve([])) },
}));

function entry(over: Partial<AuditEntry> = {}): AuditEntry {
  return {
    request_id: "r1",
    timestamp: "2026-01-01T00:00:00Z",
    access_key_id: "t1",
    access_key_name: "my_access_key",
    method: "tools/call",
    resource: "create_automation",
    outcome: "allowed",
    client_ip: "127.0.0.1",
    pass_through: false,
    ...over,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

describe("AuditView", () => {
  beforeEach(() => vi.clearAllMocks());

  it("loads the first page and shows Load more only while more rows remain", async () => {
    vi.mocked(api.getAudit).mockResolvedValue({
      entries: [entry({ request_id: "r1" })],
      total: 3,
    });

    const { findByText, queryByText } = render(<AuditView accessKeys={[]} />);
    await findByText("create_automation");

    expect(api.getAudit).toHaveBeenCalledWith({
      outcome: undefined, access_key_id: undefined, since: undefined,
      method: undefined, resource: undefined, ip: undefined,
      limit: 100, offset: 0,
    });
    expect(queryByText("Load More")).toBeTruthy();
  });

  it("Load more appends the next page at the accumulated offset", async () => {
    vi.mocked(api.getAudit)
      .mockResolvedValueOnce({ entries: [entry({ request_id: "r1", resource: "first" })], total: 2 })
      .mockResolvedValueOnce({ entries: [entry({ request_id: "r2", resource: "second" })], total: 2 });

    const { findByText, getByText, queryByText } = render(<AuditView accessKeys={[]} />);
    await findByText("first");

    fireEvent.click(getByText("Load More"));
    await findByText("second");

    expect(api.getAudit).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 1, limit: 100 }));
    // Both pages of a two-total feed are now shown, so Load more disappears.
    expect(queryByText("Load More")).toBeNull();
  });

  it("changing a dropdown filter reloads from offset 0 with the filter applied", async () => {
    vi.mocked(api.getAudit).mockResolvedValue({ entries: [entry()], total: 1 });
    const { findByText, getByLabelText } = render(<AuditView accessKeys={[]} />);
    await findByText("create_automation");

    fireEvent.change(getByLabelText("Filter by outcome"), { target: { value: "denied" } });

    await waitFor(() =>
      expect(api.getAudit).toHaveBeenLastCalledWith(expect.objectContaining({ outcome: "denied", offset: 0 })),
    );
  });

  it("discards a slow response from the previous filter", async () => {
    const stale = deferred<{ entries: AuditEntry[]; total: number }>();
    const current = deferred<{ entries: AuditEntry[]; total: number }>();
    vi.mocked(api.getAudit)
      .mockReturnValueOnce(stale.promise)
      .mockReturnValueOnce(current.promise);

    const { getByLabelText, findByText, queryByText } = render(<AuditView accessKeys={[]} />);
    await waitFor(() => expect(api.getAudit).toHaveBeenCalledTimes(1));
    fireEvent.change(getByLabelText("Filter by outcome"), { target: { value: "denied" } });
    await waitFor(() => expect(api.getAudit).toHaveBeenCalledTimes(2));

    current.resolve({ entries: [entry({ resource: "current-denied", outcome: "denied" })], total: 1 });
    await findByText("current-denied");
    stale.resolve({ entries: [entry({ resource: "stale-allowed" })], total: 1 });

    await waitFor(() => expect(queryByText("current-denied")).not.toBeNull());
    expect(queryByText("stale-allowed")).toBeNull();
  });

  it("debounces the method/resource/ip text filters instead of firing per keystroke", async () => {
    vi.useFakeTimers();
    vi.mocked(api.getAudit).mockResolvedValue({ entries: [], total: 0 });
    const { getByLabelText } = render(<AuditView accessKeys={[]} />);
    await vi.waitFor(() => expect(api.getAudit).toHaveBeenCalledTimes(1));

    fireEvent.change(getByLabelText("Filter by method"), { target: { value: "c" } });
    fireEvent.change(getByLabelText("Filter by method"), { target: { value: "cr" } });
    fireEvent.change(getByLabelText("Filter by method"), { target: { value: "cre" } });
    // Still just the initial load - no request fired per keystroke yet.
    expect(api.getAudit).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(300);
    await vi.waitFor(() =>
      expect(api.getAudit).toHaveBeenLastCalledWith(expect.objectContaining({ method: "cre" })),
    );
    vi.useRealTimers();
  });

  it("labels the column as Source and presents internal surfaces by friendly names", async () => {
    vi.mocked(api.getAudit).mockResolvedValue({
      entries: [
        entry({ request_id: "r1", client_ip: "agentcli" }),
        entry({ request_id: "r2", client_ip: "assist" }),
        entry({ request_id: "r3", client_ip: "voice" }),
        entry({ request_id: "r4", client_ip: "ai_task" }),
      ],
      total: 4,
    });

    const selection = new LogSelection();
    const { findByRole, getByRole, getByText } = render(
      <LogSelectionContext.Provider value={selection}><AuditView accessKeys={[]} /><LogDetailsContent /></LogSelectionContext.Provider>,
    );
    // Every column shows by default, Source included.
    await findByRole("button", { name: "Time Column Options" });
    expect(getByRole("columnheader", { name: /Source/ })).toBeTruthy();
    expect(getByText("Agent Chat")).toBeTruthy();
    expect(getByText("Assist Tool Provider")).toBeTruthy();
    expect(getByText("Voice Agent")).toBeTruthy();
    expect(getByText("Data Generation")).toBeTruthy();
    // Choosing the entry shows it in Log Details, with the source by its friendly name.
    fireEvent.click(getByText("Agent Chat"));
    const details = document.querySelector<HTMLElement>(".phx-log-details")!;
    expect(within(details).getByText("Source")).toBeTruthy();
    expect(within(details).getByText("Agent Chat")).toBeTruthy();
    expect(within(details).queryByText("agentcli")).toBeNull();
  });

  it("filters a friendly Agent Chat source name using the stored marker", async () => {
    vi.useFakeTimers();
    vi.mocked(api.getAudit).mockResolvedValue({ entries: [], total: 0 });
    const { getByLabelText } = render(<AuditView accessKeys={[]} />);
    await vi.waitFor(() => expect(api.getAudit).toHaveBeenCalledTimes(1));

    fireEvent.change(getByLabelText("Filter by source"), { target: { value: "Agent Chat" } });
    vi.advanceTimersByTime(300);

    await vi.waitFor(() =>
      expect(api.getAudit).toHaveBeenLastCalledWith(expect.objectContaining({ ip: "agentcli" })),
    );
    vi.useRealTimers();
  });

  it("counts a time window back from each load, not from when it was chosen", async () => {
    vi.mocked(api.getAudit).mockResolvedValue({ entries: [], total: 0 });
    const { getByLabelText } = render(<AuditView accessKeys={[]} />);
    fireEvent.change(getByLabelText("Filter by time window"), { target: { value: "24h" } });
    await waitFor(() => expect(api.getAudit).toHaveBeenLastCalledWith(expect.objectContaining({ since: expect.any(String) })));
    const first = Date.parse(vi.mocked(api.getAudit).mock.lastCall![0]!.since!);
    await new Promise((r) => setTimeout(r, 15));
    fireEvent.click(getByLabelText("Refresh audit log"));
    await waitFor(() => expect(Date.parse(vi.mocked(api.getAudit).mock.lastCall![0]!.since!)).toBeGreaterThan(first));
    expect(vi.mocked(api.getAudit).mock.lastCall![0]).not.toHaveProperty("windowMs");
  });

  it("matches the Resource filter typed as shown against the stored resource", async () => {
    vi.useFakeTimers();
    vi.mocked(api.getAudit).mockResolvedValue({ entries: [], total: 0 });
    const { getByLabelText } = render(<AuditView accessKeys={[]} />);
    await vi.waitFor(() => expect(api.getAudit).toHaveBeenCalledTimes(1));
    fireEvent.change(getByLabelText("Filter by resource"), { target: { value: "approval:Guardrail approval:" } });
    vi.advanceTimersByTime(300);
    await vi.waitFor(() =>
      expect(api.getAudit).toHaveBeenLastCalledWith(expect.objectContaining({ resource: "approval:call_service_rule_approved:" })),
    );
    vi.useRealTimers();
  });

  it("Clear Filters clears the request id filter too", async () => {
    vi.mocked(api.getAudit).mockResolvedValue({ entries: [], total: 0 });
    const { getByLabelText, getByRole } = render(<AuditView accessKeys={[]} />);
    fireEvent.change(getByLabelText("Filter by request ID"), { target: { value: "rid-1" } });
    await waitFor(() => expect(api.getAudit).toHaveBeenLastCalledWith(expect.objectContaining({ request_id: "rid-1" })));
    fireEvent.click(getByRole("button", { name: "Clear Filters" }));
    await waitFor(() => expect(api.getAudit).toHaveBeenLastCalledWith(expect.objectContaining({ request_id: undefined })));
    expect((getByLabelText("Filter by request ID") as HTMLInputElement).value).toBe("");
  });

  it("reports a failed read instead of an empty log, and recovers on refresh", async () => {
    vi.mocked(api.getAudit)
      .mockRejectedValueOnce(new Error("Server error"))
      .mockResolvedValueOnce({ entries: [entry()], total: 1 });
    const { findByRole, queryByText, getByLabelText, findByText } = render(<AuditView accessKeys={[]} />);

    expect((await findByRole("alert")).textContent).toBe("Could not load the audit log. The log tries again every 5 seconds. While updates are paused, press Refresh.");
    expect(queryByText("No audit entries found.")).toBeNull();

    fireEvent.click(getByLabelText("Refresh audit log"));
    await findByText("create_automation");
    expect(queryByText("Could not load the audit log. The log tries again every 5 seconds. While updates are paused, press Refresh.")).toBeNull();
  });

  it("drops rows a live list repeats on the next page, and reads on from where the server's list was read", async () => {
    const page = (ids: number[], total: number) => ({ entries: ids.map((n) => entry({ request_id: `r${n}`, timestamp: `2026-01-01T00:00:0${n}Z`, resource: `tool_${n}` })), total });
    vi.mocked(api.getAudit)
      .mockResolvedValueOnce(page([9, 8], 6))
      // A new row pushed everything down by two, so the whole next page was shown already.
      .mockResolvedValueOnce(page([9, 8], 8))
      .mockResolvedValueOnce(page([7, 6], 8));
    const view = render(<AuditView accessKeys={[]} />);
    await view.findByText("tool_9");
    fireEvent.click(view.getByText("Load More"));
    await waitFor(() => expect(api.getAudit).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(view.queryByText("Load More")).toBeTruthy());
    expect(view.getAllByText("tool_9")).toHaveLength(1);
    fireEvent.click(view.getByText("Load More"));
    await view.findByText("tool_7");
    expect(vi.mocked(api.getAudit).mock.calls.map(([params]) => params?.offset)).toEqual([0, 2, 4]);
    expect(view.getAllByText("tool_8")).toHaveLength(1);
  });

  it("keeps the rows already shown when a later page fails", async () => {
    vi.mocked(api.getAudit)
      .mockResolvedValueOnce({ entries: [entry()], total: 2 })
      .mockRejectedValueOnce(new Error("Server error"));
    const { findByText, findByRole, getByText } = render(<AuditView accessKeys={[]} />);
    await findByText("create_automation");
    fireEvent.click(getByText("Load More"));
    await findByRole("alert");
    expect(getByText("create_automation")).toBeTruthy();
    expect(getByText("Load More")).toBeTruthy();
  });

  it("offers no Load more while a filter change is loading its first page", async () => {
    const next = deferred<{ entries: AuditEntry[]; total: number }>();
    vi.mocked(api.getAudit)
      .mockResolvedValueOnce({ entries: [entry({ outcome: "allowed" })], total: 5 })
      .mockReturnValueOnce(next.promise);
    const { findByText, queryByText, getByLabelText } = render(<AuditView accessKeys={[]} />);
    await findByText("Load More");
    fireEvent.change(getByLabelText("Filter by outcome"), { target: { value: "denied" } });
    await waitFor(() => expect(api.getAudit).toHaveBeenCalledTimes(2));
    expect(queryByText("Load More")).toBeNull();
    next.resolve({ entries: [entry({ request_id: "r9", outcome: "denied" })], total: 1 });
    await waitFor(() => expect(queryByText("Load More")).toBeNull());
  });
});

it("gives a request Needs Attention asks for to the Audit Log on screen, not to a hidden copy", async () => {
  sessionStorage.clear();
  vi.mocked(api.getAudit).mockResolvedValue({ entries: [entry()], total: 1 });
  const focus = new AuditFocus();
  const copies = (front: "logs" | "my", mounted: ("logs" | "my")[] = ["logs", "my"]) => (
    <AuditFocusContext.Provider value={focus}>
      {mounted.map((id) => (
        <WorkspaceVisibleContext.Provider key={id} value={front === id}><section aria-label={id}><AuditView accessKeys={[]} /></section></WorkspaceVisibleContext.Provider>
      ))}
    </AuditFocusContext.Provider>
  );
  const view = render(copies("my", ["my"]));
  const asked = (id: string) => within(view.getByRole("region", { name: id })).queryByDisplayValue("r-42");
  // The shell brings the Logs workspace forward as it asks; visited for the first time, its windows come after.
  act(() => { focus.ask("r-42"); view.rerender(copies("logs", ["my"])); });
  view.rerender(copies("logs"));
  await waitFor(() => expect(asked("logs")).not.toBeNull());
  expect(asked("my")).toBeNull();
  sessionStorage.clear();
});
