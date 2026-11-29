import { describe, it, expect } from "vitest";
import { render } from "@testing-library/react";
import { ApprovalChange } from "../components/ApprovalChange";
import type { ApprovalRecord } from "../types";

/**
 * An update.install review shows what Home Assistant's install dialog shows: what the update's
 * integration asks a person to do first, the release notes, and a link to the release.
 */

function record(preview: Record<string, unknown>): ApprovalRecord {
  return {
    id: "a", access_key_id: "k", access_key_name: "key", tool_name: "call_service", cap_name: "cap_restart", args: {},
    diff: { kind: "service_preview", preview }, status: "pending", created_at: "", expires_at: "",
    resolved_at: null, approved_by_user_id: null, closure_reason: null, result: null, request_id: "r", client_ip: null,
  };
}

const LOCK = "update.front_lock_firmware";

describe("an update's notes in an approval", () => {
  it("lists what to do first, keeps the instructions' lines, and folds the notes", () => {
    const { container } = render(<ApprovalChange record={record({
      domain: "update", service: "install", requested_entity_ids: [LOCK],
      update_notes: [{
        entity_id: LOCK,
        messages: [{ severity: "warning", message: "Don't turn the device off." },
                   { severity: "info", message: "Wake it up.\n\nPress the button." }],
        notes: "## Fixes\n- Battery report <script>alert(1)</script>",
      }],
    })} />);
    const items = [...container.querySelectorAll(".approval-update-messages li")].map((li) => li.textContent);
    expect(items).toEqual(["Don't turn the device off.", "Wake it up.\n\nPress the button."]);
    const notes = container.querySelector(".approval-update-notes details");
    expect(notes?.querySelector("summary")?.textContent).toBe("Release notes");
    expect(notes?.querySelector("h2, h3, h4")?.textContent).toBe("Fixes");
    // The notes are outside text: markup in them shows as text, never runs.
    expect(container.querySelector("script")).toBeNull();
    expect(notes?.textContent).toContain("<script>");
    expect(container.textContent).not.toContain("update_notes");
    expect(container.textContent).not.toContain("[object Object]");
  });

  it("links to the release when the update names one", () => {
    const { container } = render(<ApprovalChange record={record({
      domain: "update", service: "install",
      update_notes: [{ entity_id: LOCK, url: "https://example.com/lock/2.0" }],
    })} />);
    const link = container.querySelector<HTMLAnchorElement>(".approval-update-notes a");
    expect(link?.href).toBe("https://example.com/lock/2.0");
    expect(link?.textContent).toBe("Open release notes");
    expect(link?.rel).toContain("noopener");
  });

  it("shows nothing extra for an update with nothing to read", () => {
    const { container } = render(<ApprovalChange record={record({ domain: "update", service: "install" })} />);
    expect(container.querySelector(".approval-update-notes")).toBeNull();
  });

  it("shows where the release link goes, and does not link an address that hides it", () => {
    const { container } = render(<ApprovalChange record={record({
      domain: "update", service: "install",
      update_notes: [{ entity_id: LOCK, url: "https://example.com/lock/2.0" }],
    })} />);
    expect(container.querySelector(".approval-update-notes code")?.textContent).toBe("example.com");
    for (const url of ["https://github.com@evil.example/notes", "javascript:alert(1)", "/local/notes", "not an address"]) {
      const { container: unsafe, unmount } = render(<ApprovalChange record={record({
        domain: "update", service: "install", update_notes: [{ entity_id: LOCK, url }],
      })} />);
      expect(unsafe.querySelector(".approval-update-notes a")).toBeNull();
      expect(unsafe.querySelector(".approval-update-notes code")?.textContent).toBe(url);
      unmount();
    }
  });

});
