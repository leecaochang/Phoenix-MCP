/** View Conversation in Log Details' top row opens the conversation an audit entry's request belongs to. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, fireEvent, waitFor, screen } from "@testing-library/react";
import { LogDetailsContent, LogSelection, LogSelectionContext } from "../shell/logDetails";
import { api } from "../api";
import type { AuditEntry, ConversationSummary } from "../types";
import { t } from "../i18n";
import { auditSourceLabel } from "../utils/audit_source";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  api: { getConversations: vi.fn(), listAccessKeys: vi.fn(), getConversation: vi.fn(() => new Promise(() => {})) },
}));

const ROW: AuditEntry = {
  request_id: "req-image", timestamp: "2026-12-03T14:52:42Z", access_key_id: "k1", access_key_name: "passthrough",
  method: "ai_task/generate_image", resource: "ai_task.phoenix_mcp_image_generation", outcome: "allowed",
  client_ip: "ai_task", pass_through: true,
};

function conversation(id: string): ConversationSummary {
  return { id, source: "ai_image", started_at: "2026-12-03T14:52:42Z", updated_at: "2026-12-03T14:53:16Z", coverage: "full_turn",
    status: "completed", execution_status: "no_tools", response_status: "produced", tool_count: 0, change_count: 0,
    omissions: [], omitted_events: 0, first_tool: "", excerpt: "draw a door", prompt_attachments: 0 } as unknown as ConversationSummary;
}

function showAuditRow(selection: LogSelection) {
  selection.set({ kind: "audit", entry: ROW, ordered: [ROW], nameOf: () => "passthrough" });
  return render(
    <LogSelectionContext.Provider value={selection}>
      <LogDetailsContent />
    </LogSelectionContext.Provider>,
  );
}

const viewButton = () => screen.queryByRole("button", { name: t("audit.viewConversation") });

describe("View Conversation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listAccessKeys).mockResolvedValue([{ id: "k1", name: "passthrough" }] as never);
  });

  it("sits beside Previous and Next and opens the conversation on its loaded Conversation Log row", async () => {
    vi.mocked(api.getConversations).mockResolvedValue({ entries: [conversation("c2")], total: 1 } as never);
    const selection = new LogSelection();
    // The Conversation Log has rows loaded, its own copy of the entry among them.
    const loaded = [conversation("c1"), conversation("c2"), conversation("c3")];
    selection.reorder("conversation", loaded);
    showAuditRow(selection);
    const button = await screen.findByRole("button", { name: t("audit.viewConversation") });
    expect(api.getConversations).toHaveBeenCalledWith({ request_id: "req-image", limit: 1 });
    expect(button.closest(".phx-log-details-nav")).toBe(screen.getByRole("button", { name: t("workspace.previousRecord") }).closest(".phx-log-details-nav"));
    await waitFor(() => expect(api.listAccessKeys).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.click(button);
    const chosen = selection.get();
    expect(chosen?.kind).toBe("conversation");
    // The log's own row is chosen, so the Conversation Log highlights it and Previous and Next follow its order.
    expect(chosen?.entry).toBe(loaded[1]);
    expect(chosen?.ordered).toBe(loaded);
    expect(selection.selectedKey("conversation")).toBe("c2");
    expect(chosen?.kind === "conversation" && chosen.accessKeyNames).toEqual({ k1: "passthrough" });
    // A conversation has no View Conversation of its own.
    expect(viewButton()).toBeNull();
  });

  it("opens a conversation the Conversation Log has not loaded on its own", async () => {
    const found = conversation("c9");
    vi.mocked(api.getConversations).mockResolvedValue({ entries: [found], total: 1 } as never);
    const selection = new LogSelection();
    showAuditRow(selection);
    fireEvent.click(await screen.findByRole("button", { name: t("audit.viewConversation") }));
    expect(selection.get()?.entry).toEqual(found);
    expect(selection.get()?.ordered).toEqual([found]);
  });

  it("is absent when no conversation holds the request", async () => {
    vi.mocked(api.getConversations).mockResolvedValue({ entries: [], total: 0 } as never);
    showAuditRow(new LogSelection());
    await waitFor(() => expect(api.getConversations).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    expect(viewButton()).toBeNull();
  });

  it("names a Health row as the panel names Health", () => {
    expect(auditSourceLabel("health")).toBe(t("conversations.source.health"));
    expect(auditSourceLabel("192.0.2.1")).toBe("192.0.2.1");
  });

  it("names Image Generation and Decisions rows by their method, keeping the stored source", () => {
    expect(auditSourceLabel("ai_task", "ai_task/generate_image")).toBe(t("settings.aiImageCard"));
    expect(auditSourceLabel("ai_task", "ai_task/evaluate")).toBe(t("settings.aiDecisionsHeading"));
    expect(auditSourceLabel("ai_task", "ai_task/generate_data")).toBe(t("settings.aiTaskCard"));
    expect(auditSourceLabel("ai_task", "tools/call")).toBe(t("settings.aiTaskCard"));
    expect(auditSourceLabel("voice", "ai_task/evaluate")).toBe(t("settings.voiceCard"));
  });
});
