/**
 * Reads and decisions that overlap: an update that must not revive Load More,
 * two decisions running at once, a plan whose rejections carry on past a failure,
 * a request that arrives while the panel is open, and log headings after a
 * change of language.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, renderHook } from "@testing-library/react";
import { api } from "../api";
import { loadTranslations, primeTranslations } from "../i18n";
import { ApprovalsProvider, useApprovals } from "../shell/approvals";
import { PanelDataProvider, usePanelData } from "../shell/PanelData";
import type { ApprovalRecord } from "../types";
import { useNewestAnswer } from "../utils/latest_request";
import { AuditView } from "../views/AuditView";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import de from "../../custom_components/phoenix_mcp/catalogs/de.json";

vi.mock("../api", () => ({
  currentHass: () => null,
  api: Object.fromEntries([
    "listApprovals", "getApproval", "approveApproval", "rejectApproval", "batchApproveApprovals", "getAudit",
    "getEntityTree",
    "listAccessKeys", "getSettings", "getAgentCliProviders", "listAttention", "postCardCatalog",
  ].map((name) => [name, vi.fn()])),
}));
vi.mock("../utils/card_harvest", () => ({ syncCardCatalog: vi.fn() }));

const approval = (id: string, over: Partial<ApprovalRecord> = {}) => ({
  id, access_key_id: "k", access_key_name: "my_access_key", tool_name: "restart_ha", cap_name: "cap_restart", args: {},
  diff: { summary: id }, status: "pending", created_at: "2026-01-01T00:00:00Z", expires_at: "2099-01-01T00:00:00Z",
  resolved_at: null, approved_by_user_id: null, closure_reason: null, result: null, request_id: id, client_ip: null, ...over,
}) as ApprovalRecord;

const flush = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

function held<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.useFakeTimers();
  localStorage.clear();
  sessionStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  primeTranslations(en.panel);
});

function approvals(scope: "all" | "pending") {
  return renderHook(() => useApprovals()!, {
    wrapper: ({ children }) => <ApprovalsProvider scope={scope} onScopeChange={() => {}}>{children}</ApprovalsProvider>,
  });
}

describe("Approvals", () => {
  it("keeps Load More gone after the last page, however often the first page updates", async () => {
    const all = Array.from({ length: 60 }, (_, i) => approval(`a${i}`, { status: "approved" }));
    vi.mocked(api.listApprovals).mockImplementation(async (params) => {
      const { limit = 50, offset = 0 } = params ?? {};
      return { approvals: all.slice(offset, offset + limit), total: all.length, limit, offset };
    });
    const view = approvals("all");
    await flush();
    act(() => view.result.current.loadMore());
    await flush();
    expect(view.result.current.hasMore).toBe(false);
    vi.mocked(api.listApprovals).mockClear();
    await wait(30_000);
    expect(view.result.current.hasMore).toBe(false);
    expect(vi.mocked(api.listApprovals).mock.calls.every(([params]) => params?.offset === 0)).toBe(true);
  });

  it("keeps a request locked while its decision runs, though another is decided meanwhile", async () => {
    const records = [approval("one"), approval("two")];
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: records, total: 2, limit: 50, offset: 0 });
    const first = held<ApprovalRecord>();
    vi.mocked(api.approveApproval).mockReturnValueOnce(first.promise).mockResolvedValueOnce(approval("two", { status: "approved" }));
    const view = approvals("pending");
    await flush();
    act(() => view.result.current.select(records[0]));
    act(() => { void view.result.current.approve(); });
    act(() => view.result.current.select(records[1]));
    await act(async () => { await view.result.current.approve(); });
    expect(view.result.current.locked(records[0])).toBe(true);
    await act(async () => first.resolve(approval("one", { status: "approved" })));
    expect(view.result.current.locked(records[0])).toBe(false);
  });

  it("closes the rest of a plan's left out fixes after one fails, reads the list again and reports it", async () => {
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [], total: 0, limit: 50, offset: 0 });
    vi.mocked(api.rejectApproval).mockRejectedValueOnce(new Error("already decided")).mockResolvedValue(approval("b"));
    const view = approvals("pending");
    await flush();
    vi.mocked(api.listApprovals).mockClear();
    await act(async () => { await view.result.current.decidePlan([], ["a", "b"]); });
    expect(vi.mocked(api.rejectApproval).mock.calls.map(([id]) => id)).toEqual(["a", "b"]);
    expect(api.listApprovals).toHaveBeenCalled();
    expect(view.result.current.error).toBe("already decided");
  });
});

describe("Audit Log updates after the last page", () => {
  it("does not offer Load More again", async () => {
    const entry = (n: number) => ({
      request_id: `r${n}`, timestamp: new Date(Date.UTC(2026, 0, 1, 0, 0, 0, n)).toISOString(), access_key_id: "t1", access_key_name: "key",
      method: "tools/call", resource: `res-${n}`, outcome: "allowed" as const, client_ip: "127.0.0.1", pass_through: false,
    });
    const all = Array.from({ length: 130 }, (_, i) => entry(i));
    vi.mocked(api.getAudit).mockImplementation(async (params) => {
      const { limit = 100, offset = 0 } = params ?? {};
      return { entries: all.slice(offset, offset + limit), total: all.length };
    });
    const view = render(<AuditView accessKeys={[]} />);
    await flush();
    await act(async () => { view.getByText("Load More").click(); await vi.advanceTimersByTimeAsync(0); });
    // Every entry is read; only the table's own row limit may still offer more.
    const reads = vi.mocked(api.getAudit).mock.calls;
    expect(reads[reads.length - 1][0]?.offset).toBe(100);
    await wait(5_000);
    expect(view.queryByText("Load More")).toBeNull();
  });

  it("names its columns in the new language", async () => {
    vi.mocked(api.getAudit).mockResolvedValue({ entries: [], total: 0 });
    const view = render(<AuditView accessKeys={[]} />);
    await flush();
    expect(view.container.querySelector('th[data-column="outcome"]')?.textContent).toContain(en.panel.audit.rowOutcome);
    const hass = { language: "de", fetchWithAuth: async () => ({ ok: true, json: async () => ({ resources: flat(de.panel) }) }) };
    await act(async () => { await loadTranslations(hass, "de"); });
    view.rerender(<AuditView accessKeys={[]} />);
    expect(view.container.querySelector('th[data-column="outcome"]')?.textContent).toContain(de.panel.audit.rowOutcome);
  });
});

/** The catalog endpoint's flat keys. */
function flat(node: Record<string, unknown>, prefix = ""): Record<string, string> {
  return Object.entries(node).reduce<Record<string, string>>((out, [key, value]) => (typeof value === "string"
    ? { ...out, [prefix + key]: value }
    : { ...out, ...flat(value as Record<string, unknown>, `${prefix}${key}.`) }), {});
}

describe("an approval that arrives while the panel is open", () => {
  it("is announced, but the count read first is not", async () => {
    let total = 1;
    vi.mocked(api.listApprovals).mockImplementation(async () => ({ approvals: [], total, limit: 1, offset: 0 }));
    vi.mocked(api.listAccessKeys).mockResolvedValue([]);
    vi.mocked(api.getSettings).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.getAgentCliProviders).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.listAttention).mockResolvedValue({ items: [] });
    const Count = () => <p data-testid="count">{usePanelData().pendingCount}</p>;
    const view = render(
      <PanelDataProvider hass={{}} narrow={false} theme="light" onThemeChange={() => {}} language="auto" onLanguageChange={() => {}} initialWorkspace="logs">
        <Count />
      </PanelDataProvider>,
    );
    await flush();
    const region = view.container.querySelector("[data-approval-arrival]")!;
    expect(view.getByTestId("count").textContent).toBe("1");
    expect(region.getAttribute("aria-live")).toBe("polite");
    expect(region.textContent).toBe("");
    total = 2;
    await wait(5_000);
    expect(region.textContent).toBe("Approvals (2 pending)");
    total = 1;
    await wait(5_000);
    expect(region.textContent).toBe("");
  });
});

describe("a read repeated on a timer", () => {
  it("keeps answers from a link slower than the timer, and drops one older than an applied answer", () => {
    const start = renderHook(() => useNewestAnswer()).result.current;
    const first = start();
    const second = start();
    expect(first()).toBe(true);
    const third = start();
    expect(third()).toBe(true);
    expect(second()).toBe(false);
  });
});
