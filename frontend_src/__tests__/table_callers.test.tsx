/**
 * The lists built on the configurable table hand it the same columns, rows
 * and row keys from one render to the next. New ones make the table sort and
 * measure every cell again, on each key typed and each poll of a long list.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { api } from "../api";
import { ArchivedAccessKeyTable } from "../components/ArchivedAccessKeyTable";
import { EvidenceGrid } from "../components/EvidenceGrid";
import { PermissionSummary } from "../components/PermissionSummary";
import { useApprovals, type ApprovalsState } from "../shell/approvals";
import { ApprovalsProvider } from "../shell/approvals";
import { ChangesProvider, useChanges, type ChangesState } from "../shell/changes";
import type { AccessKeyRecord, ApprovalRecord, ArchivedAccessKeyRecord, PermissionTree, VersionSummary } from "../types";
import { AccessKeyListView } from "../views/AccessKeyList";
import { ApprovalsListWindow } from "../views/ApprovalsView";
import { ChangesListWindow } from "../views/ChangesView";

vi.mock("../api", () => ({ api: { listApprovals: vi.fn(), listVersions: vi.fn(), getVersion: vi.fn(), listAccessKeys: vi.fn(async () => []), listArchivedAccessKeys: vi.fn(async () => []) } }));

/** How many times any table measured its cells. */
let measured: ReturnType<typeof vi.spyOn>;
beforeEach(() => { sessionStorage.clear(); measured = vi.spyOn(document, "createRange"); return () => measured.mockRestore(); });

const permissions = { domains: { light: { state: "GREEN", hint: null } }, devices: {}, entities: {} } as unknown as PermissionTree;
const evidence = [["A", 1], ["B", 2]];
const archived = [{ id: "old", name: "old_key", revoked: true, created_at: null, revoked_at: null, last_used_at: null }] as unknown as ArchivedAccessKeyRecord[];
const keys = [{ id: "k1", name: "kitchen", pass_through: false, oauth_enabled: false, created_at: null, updated_at: null, expires_at: null, last_used_at: null }] as unknown as AccessKeyRecord[];

describe("lists on the configurable table", () => {
  it.each<[string, () => React.ReactElement]>([
    ["Permission Summary", () => <PermissionSummary permissions={permissions} entityTree={null} onEntityClick={() => {}} />],
    ["Archived Access Keys", () => <ArchivedAccessKeyTable accessKeys={archived} onDeleted={() => {}} />],
    ["a list in Finding Details", () => <EvidenceGrid id="x" label="Evidence" rows={evidence} />],
    ["Access Keys", () => (
      <AccessKeyListView accessKeys={keys} loading={false} error={null} onRefresh={() => {}} onOpenDetail={() => {}} onLaunchWizard={() => {}} showCreate={false}
        onOpenCreate={() => {}} onCloseCreate={() => {}} onOpenSettings={() => {}} onRenamed={() => {}} onRenameEnd={() => {}} onStartRename={() => {}} />
    )],
  ])("%s measures nothing again when only its handlers are new", (_name, list) => {
    const { rerender } = render(list());
    const before = measured.mock.calls.length;
    expect(before).toBeGreaterThan(0);
    rerender(list());
    expect(measured.mock.calls.length).toBe(before);
  });

  it("Approvals measures nothing again when a request is chosen", async () => {
    const request = { id: "a1", status: "pending", tool_name: "call_service", access_key_name: "k", diff: {}, created_at: "2026-01-01T00:00:00Z", expires_at: "2099-01-01T00:00:00Z", resolved_at: null } as unknown as ApprovalRecord;
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [request], total: 1, limit: 50, offset: 0 });
    let state!: ApprovalsState;
    const Probe = () => { state = useApprovals()!; return null; };
    render(<ApprovalsProvider scope="pending" onScopeChange={() => {}} active={false}><ApprovalsListWindow /><Probe /></ApprovalsProvider>);
    await screen.findAllByRole("row");
    await act(async () => {});
    const before = measured.mock.calls.length;
    expect(before).toBeGreaterThan(0);
    act(() => state.select(request, ["a1"]));
    expect(state.current?.id).toBe("a1");
    expect(measured.mock.calls.length).toBe(before);
  });

  it("Changes measures nothing again when a change is chosen, filtered or not", async () => {
    const change = { id: "v1", resource_type: "script", resource_id: "s", alias: "Evening", action: "edit", timestamp: "2026-01-01T00:00:00Z", access_key_id: null, access_key_name: "k", approved_by_user_id: null } as unknown as VersionSummary;
    sessionStorage.setItem("phx-state:changes:type", JSON.stringify("script"));
    vi.mocked(api.listVersions).mockResolvedValue({ resource_type: null, resource_id: null, versions: [change], total: 1 });
    vi.mocked(api.getVersion).mockReturnValue(new Promise(() => {}));
    let state!: ChangesState;
    const Probe = () => { state = useChanges()!; return null; };
    render(<ChangesProvider hass={null} active={false}><ChangesListWindow /><Probe /></ChangesProvider>);
    await screen.findByText("Evening");
    const before = measured.mock.calls.length;
    expect(before).toBeGreaterThan(0);
    act(() => state.select("v1", ["v1"]));
    expect(state.selectedId).toBe("v1");
    expect(measured.mock.calls.length).toBe(before);
  });
});
