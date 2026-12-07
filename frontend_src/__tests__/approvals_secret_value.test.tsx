/**
 * A request that asks for a typed value: Review shows a password field, Approve sends the value
 * with that one request, and the request never joins a batch.
 *
 * The value is the approver's: it must reach only the approve call, never stay in the field
 * after another request is shown, and never be offered to a batch that cannot carry it.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, waitFor } from "@testing-library/react";
import { api } from "../api";
import { asksForValue, needsSecretValue } from "../shell/approvals";
import { t } from "../i18n";
import { renderApprovals } from "./approvals_harness";
import type { ApprovalRecord } from "../types";

vi.mock("../api", () => ({
  api: { listApprovals: vi.fn(), getApproval: vi.fn(), approveApproval: vi.fn(), rejectApproval: vi.fn(), batchApproveApprovals: vi.fn() },
  currentHass: () => ({}),
}));

function record(over: Partial<ApprovalRecord> = {}): ApprovalRecord {
  return {
    id: "appr_1", access_key_id: "t1", access_key_name: "my_access_key", tool_name: "set_esphome_secret",
    cap_name: "cap_esphome_write", args: { name: "api_key", overwrite: false },
    diff: { kind: "system_action", summary: "Add ESPHome secret 'api_key'", approver_input: { name: "api_key" } },
    status: "pending", created_at: "2026-01-01T00:00:00Z", expires_at: "2099-01-01T01:00:00Z",
    resolved_at: null, approved_by_user_id: null, closure_reason: null, result: null, request_id: "r1",
    client_ip: null, ...over,
  };
}

describe("a request that asks for a typed value", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  it("is recognised from its diff alone", () => {
    expect(needsSecretValue(record())).toBe(true);
    expect(needsSecretValue(record({ diff: { kind: "system_action", summary: "Restart" } }))).toBe(false);
  });

  it("asks only when approver_input is an object with a string name, as the server decides", () => {
    expect(asksForValue({ approver_input: { name: "api_key" } })).toBe(true);
    expect(asksForValue({ approver_input: { name: "" } })).toBe(true);
    for (const input of [{}, { name: 7 }, { name: null }, ["api_key"], [{ name: "api_key" }], "api_key", null, undefined]) {
      expect(asksForValue({ approver_input: input })).toBe(false);
    }
    for (const diff of [null, undefined, "approver_input", [{ approver_input: { name: "api_key" } }]]) {
      expect(asksForValue(diff)).toBe(false);
    }
  });

  it("labels the field where it stays visible and keeps password managers away from it", async () => {
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [record()], total: 1, limit: 50, offset: 0 });
    const { findByText, findByRole, findByLabelText } = renderApprovals();
    fireEvent.click(await findByText("Add ESPHome secret 'api_key'"));

    const field = await findByLabelText("Value for api_key") as HTMLInputElement;
    const label = field.ownerDocument.querySelector(`label[for="${field.id}"]`);
    expect(label?.textContent).toBe("Value for api_key");
    expect(field.placeholder).toBe("");
    expect(field.autocomplete).toBe("new-password");
    expect(field.dataset["1pIgnore"]).toBe("true");
    expect(field.dataset.lpignore).toBe("true");
    // While the field is empty, the field and the unavailable Approve both say why.
    const why = t("adminError.approvalSecretValueMissing");
    const approve = await findByRole("button", { name: "Approve" });
    expect(field.ownerDocument.getElementById(field.getAttribute("aria-describedby") ?? "")?.textContent).toBe(why);
    expect(approve.getAttribute("aria-describedby")).toBe(field.getAttribute("aria-describedby"));
    fireEvent.change(field, { target: { value: "typed value" } });
    expect(field.hasAttribute("aria-describedby")).toBe(false);
    expect(approve.hasAttribute("aria-describedby")).toBe(false);
  });

  it("approves only with a value, and sends it with that request", async () => {
    vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [record()], total: 1, limit: 50, offset: 0 });
    vi.mocked(api.approveApproval).mockResolvedValue(record({ status: "approved" }));
    const { findByText, findByRole, findByLabelText } = renderApprovals();
    fireEvent.click(await findByText("Add ESPHome secret 'api_key'"));

    const field = await findByLabelText("Value for api_key") as HTMLInputElement;
    expect(field.type).toBe("password");
    fireEvent.click(await findByRole("button", { name: "Approve" }));
    expect(api.approveApproval).not.toHaveBeenCalled();

    fireEvent.change(field, { target: { value: "typed value" } });
    fireEvent.click(await findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.approveApproval).toHaveBeenCalledWith("appr_1", "typed value"));
    // Nothing the panel keeps between visits holds it.
    expect(JSON.stringify({ ...localStorage })).not.toContain("typed value");
    expect(JSON.stringify({ ...sessionStorage })).not.toContain("typed value");
  });

  it("is never offered for a batch", async () => {
    vi.mocked(api.listApprovals).mockResolvedValue({
      approvals: [record(), record({ id: "appr_2", tool_name: "restart_ha", diff: { kind: "system_action", summary: "Restart" } }),
        record({ id: "appr_3", tool_name: "restart_ha", diff: { kind: "system_action", summary: "Restart again" } })],
      total: 3, limit: 50, offset: 0,
    });
    vi.mocked(api.batchApproveApprovals).mockResolvedValue({ applied: [], failed: null, remaining: [] });
    const { findByText, getByRole, findByRole } = renderApprovals();
    await findByText("Restart again");
    fireEvent.click(await findByRole("button", { name: "Select Multiple" }));
    fireEvent.click(getByRole("checkbox", { name: "Select all" }));
    // Select all ticks the two plain requests and leaves the one that asks for a value.
    fireEvent.click(await findByRole("button", { name: "Approve Selected (2)" }));
    await waitFor(() => expect(api.batchApproveApprovals).toHaveBeenCalled());
    expect(vi.mocked(api.batchApproveApprovals).mock.calls[0][0]).toEqual(expect.not.arrayContaining(["appr_1"]));
  });
});
