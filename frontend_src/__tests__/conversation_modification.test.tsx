/**
 * A request answered with the operator's own words reads as "Modification requested" in a recorded
 * conversation, on its decision and on the call that waited for it.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, waitFor } from "@testing-library/react";
import { EntryDetail } from "../components/ConversationRecord";
import { api } from "../api";
import { primeTranslations } from "../i18n";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import type { ConversationEntry, ConversationEvent } from "../types";

vi.mock("../api", () => ({ api: { getConversation: vi.fn() } }));

function event(kind: string, extra: Partial<ConversationEvent> = {}): ConversationEvent {
  return { kind, timestamp: "2026-12-12T10:00:00+00:00", tool_id: null, payload: { tool_name: "set_state", name: "set_state", arguments: {} }, ...extra };
}

function entry(modification: boolean): ConversationEntry {
  return {
    id: "c1", source: "agentcli", started_at: "2026-12-12T10:00:00+00:00", updated_at: "2026-12-12T10:00:00+00:00",
    finished_at: "2026-12-12T10:00:00+00:00", coverage: "full_turn", status: "completed", execution_status: "partial",
    response_status: "produced", tool_count: 1, change_count: 0, omissions: [], omitted_events: 0, first_tool: "set_state",
    prompt: "do it", response: "done", metadata: {},
    events: [
      event("tool_call", { tool_id: "t1" }),
      event("approval_requested", { tool_id: "t1", approval_id: "a1", outcome: "pending_approval" }),
      event("tool_result", { tool_id: "t1", outcome: "rejected" }),
      event("approval_resolved", { approval_id: "a1", outcome: "rejected", ...(modification ? { modification } : {}) }),
    ],
  } as ConversationEntry;
}

async function outcomes(modification: boolean): Promise<(string | null)[]> {
  vi.mocked(api.getConversation).mockResolvedValue(entry(modification));
  const { container } = render(<EntryDetail id="c1" revision="1" accessKeyNames={{}} />);
  await waitFor(() => expect(container.querySelector(".conversation-outcome")).not.toBeNull());
  return Array.from(container.querySelectorAll(".conversation-outcome"), (node) => node.textContent);
}

describe("a recorded decision", () => {
  beforeEach(() => primeTranslations(en.panel));

  it("reads as a modification where the operator sent text", async () => {
    const shown = await outcomes(true);
    expect(shown.filter((text) => text === "Modification requested")).toHaveLength(3);
    expect(shown).not.toContain("Rejected");
  });

  it("stays a rejection where no text was sent", async () => {
    const shown = await outcomes(false);
    expect(shown).toContain("Rejected");
    expect(shown).not.toContain("Modification requested");
  });
});

describe("a call's request for approval", () => {
  beforeEach(() => primeTranslations(en.panel));

  it("is folded to its label, with the record directly inside", async () => {
    vi.mocked(api.getConversation).mockResolvedValue(entry(false));
    const { container } = render(<EntryDetail id="c1" revision="1" accessKeyNames={{}} />);
    await waitFor(() => expect(container.querySelector("details summary")).not.toBeNull());
    const fold = Array.from(container.querySelectorAll("details")).find((node) => node.querySelector("summary")?.textContent === "Requested approval");
    expect(fold).toBeDefined();
    expect(fold!.open).toBe(false);
    // One level: the record is in the fold itself, with no row or second fold between.
    expect(fold!.querySelector("pre")).not.toBeNull();
    expect(fold!.querySelector("li, details")).toBeNull();
  });
});

describe("a call's result", () => {
  beforeEach(() => primeTranslations(en.panel));

  async function resultFold(extra: Partial<ConversationEvent>): Promise<HTMLDetailsElement> {
    const shown = entry(false);
    shown.events[2] = event("tool_result", { tool_id: "t1", outcome: "allowed", payload: "seen by the agent", ...extra });
    vi.mocked(api.getConversation).mockResolvedValue(shown);
    const { container } = render(<EntryDetail id="c1" revision="1" accessKeyNames={{}} />);
    await waitFor(() => expect(container.querySelector("details summary")).not.toBeNull());
    return Array.from(container.querySelectorAll("details")).find((node) => node.querySelector("summary")?.textContent === "Tool Result")!;
  }

  it("opens straight onto its status, time and record", async () => {
    const fold = await resultFold({});
    expect(fold.open).toBe(false);
    expect(fold.querySelector(".conversation-outcome")?.textContent).toBe("Allowed");
    expect(fold.querySelector("time")).not.toBeNull();
    expect(fold.querySelector("pre")?.textContent).toContain("seen by the agent");
    expect(fold.querySelector("li, details")).toBeNull();
  });

  it("shows the whole record directly and keeps what the agent got folded under it", async () => {
    const fold = await resultFold({ operator_payload: "read by the tool" });
    expect(fold.textContent).toContain("Some values here were hidden from the agent.");
    expect(fold.querySelector("pre")?.textContent).toContain("read by the tool");
    const copies = fold.querySelectorAll("details");
    expect(copies).toHaveLength(1);
    expect(copies[0].querySelector("summary")?.textContent).toBe("What the Agent Got");
    expect(copies[0].querySelector("pre")?.textContent).toContain("seen by the agent");
  });
});
