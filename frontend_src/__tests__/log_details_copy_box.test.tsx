/**
 * Every text Log Details shows with a copy button sits in a grey copy box with the button inside it: prose
 * (a prompt, a reply, the text sent to a provider) as well as recorded data, and an audit log row's payload.
 * Long text folds with the whole box inside the fold, so the copy button is never on the fold's own row.
 */

import { describe, it, expect } from "vitest";
import { render } from "@testing-library/react";
import { TextEvidence } from "../components/ConversationRecord";
import { AuditEntryDetail } from "../components/AuditEntry";
import type { AuditEntry } from "../types";

/** The copy boxes in a container, each with its text and whether its copy button is inside it. */
function boxes(container: HTMLElement) {
  return [...container.querySelectorAll<HTMLElement>(".phx-copy-box")].map((box) => ({
    text: box.firstElementChild?.textContent ?? "",
    copy: !!box.querySelector(":scope > button.phx-copy"),
  }));
}

function auditEntry(payload: string): AuditEntry {
  return {
    request_id: "r1", timestamp: new Date(Date.UTC(2026, 0, 1)).toISOString(), access_key_id: "t1", access_key_name: "key",
    method: "tools/call", resource: "res-1", outcome: "allowed", client_ip: "127.0.0.1", pass_through: false, payload,
  };
}

describe("copy boxes in Log Details", () => {
  it("puts short prose in a copy box with its button inside", () => {
    const { container } = render(<TextEvidence value="Turn on the shed light." />);
    expect(boxes(container)).toEqual([{ text: "Turn on the shed light.", copy: true }]);
    expect(container.querySelectorAll("button.phx-copy")).toHaveLength(1);
  });

  it("folds long prose with the box, never the button, on the fold's row", () => {
    const long = "word ".repeat(400);
    const { container } = render(<TextEvidence value={long} />);
    const fold = container.querySelector("details.phx-fold")!;
    expect(fold.querySelector("summary button")).toBeNull();
    expect(fold.querySelector(".phx-copy-box > button.phx-copy")).not.toBeNull();
    expect(container.querySelectorAll("button.phx-copy")).toHaveLength(1);
    expect(fold.querySelector(".phx-copy-box .conversation-prose")?.textContent).toBe(long);
  });

  it("shows text inside a fold of its own in a copy box, unfolded again", () => {
    const sent = "x".repeat(2000);
    const { container } = render(<TextEvidence value={sent} inFold />);
    expect(container.querySelector("details")).toBeNull();
    expect(boxes(container)).toEqual([{ text: sent, copy: true }]);
  });

  it("shows recorded data in the same copy box", () => {
    const { container } = render(<TextEvidence value={{ outcome: "ok" }} code inFold />);
    expect(boxes(container)).toEqual([{ text: "outcome: ok", copy: true }]);
  });

  it("shows an audit log row's payload as YAML in a copy box", () => {
    const { container } = render(<AuditEntryDetail entry={auditEntry(JSON.stringify({ entity_id: "light.shed" }))} accessKeyName="key" />);
    expect(boxes(container)).toEqual([{ text: "entity_id: light.shed", copy: true }]);
  });

  it("shows a payload that is not JSON as written", () => {
    const { container } = render(<AuditEntryDetail entry={auditEntry("not json")} accessKeyName="key" />);
    expect(boxes(container)).toEqual([{ text: "not json", copy: true }]);
  });
});
