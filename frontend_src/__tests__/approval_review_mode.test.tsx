import { describe, it, expect, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ApprovalChange } from "../components/ApprovalChange";
import { rememberPreviewMode } from "../components/DashboardPreview";
import type { ApprovalRecord } from "../types";

/**
 * An approval review opens on the Preview, so the reviewer sees the card first,
 * until the Diff is chosen; that choice is remembered for later requests. The
 * Energy preview stands in for the Lovelace one here: it needs no hui-card, and
 * it shares the same Diff and Preview switch.
 */

const ROWS = { sources: [{ type: "grid", stat_energy_from: "sensor.grid_in" }] };

function record(id: string): ApprovalRecord {
  return {
    id, access_key_id: "k", access_key_name: "key", tool_name: "edit_energy_config", cap_name: "cap_energy_write",
    args: {}, status: "pending", created_at: "", expires_at: "", resolved_at: null, approved_by_user_id: null,
    closure_reason: null, result: null, request_id: "r", client_ip: null,
    diff: { kind: "config_diff", before: "a: 1", after: "a: 2", preview: { energy: { before: ROWS, after: ROWS } } },
  } as unknown as ApprovalRecord;
}

const previewShown = () => document.querySelector(".approval-preview-pane") !== null;

describe("approval review mode", () => {
  beforeEach(() => localStorage.clear());

  it("opens on the Preview when no choice was made", () => {
    render(<ApprovalChange record={record("a")} />);
    expect(previewShown()).toBe(true);
  });

  it("opens on the Preview when Preview was chosen before", () => {
    rememberPreviewMode("preview");
    render(<ApprovalChange record={record("a")} />);
    expect(previewShown()).toBe(true);
  });

  it("remembers a Diff choice for the next request and the next visit", () => {
    const { rerender, unmount } = render(<ApprovalChange record={record("a")} />);
    fireEvent.click(screen.getByRole("button", { name: "Diff" }));
    expect(previewShown()).toBe(false);
    rerender(<ApprovalChange record={record("b")} />);
    expect(previewShown()).toBe(false);
    unmount();
    render(<ApprovalChange record={record("c")} />);
    expect(previewShown()).toBe(false);
  });

  it("returns to the Preview once it is chosen again", () => {
    rememberPreviewMode("diff");
    const { rerender } = render(<ApprovalChange record={record("a")} />);
    expect(previewShown()).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(previewShown()).toBe(true);
    rerender(<ApprovalChange record={record("b")} />);
    expect(previewShown()).toBe(true);
  });
});
