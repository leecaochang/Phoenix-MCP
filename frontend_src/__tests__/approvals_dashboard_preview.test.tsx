import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, waitFor } from "@testing-library/react";
import { api } from "../api";
import { renderApprovals } from "./approvals_harness";
import type { ApprovalRecord } from "../types";

// Every dashboard-write tool must offer the Diff|Preview toggle once <hui-card>
// is registered, not only set_dashboard_config: the card tools and
// patch_dashboard record the cards they change in diff.preview.cards, whole,
// and the panel draws those. The records here have the shape the server stores
// (tests/test_dashboard_card_previews.py holds it to that shape).
//
// The "not registered" case is asserted FIRST, before this file ever calls
// customElements.define: jsdom's custom element registry is shared for the whole
// file and cannot be un-registered, so test order carries the coverage.

vi.mock("../api", () => ({
  api: { listApprovals: vi.fn(), getApproval: vi.fn() },
  currentHass: () => ({}),
}));

function record(over: Partial<ApprovalRecord> = {}): ApprovalRecord {
  return {
    id: "appr_1",
    access_key_id: "t1",
    access_key_name: "my_access_key",
    tool_name: "set_dashboard_config",
    cap_name: "cap_lovelace_write",
    args: {},
    diff: { kind: "yaml_diff", summary: "Set dashboard layout" },
    status: "pending",
    created_at: "2026-01-01T00:00:00Z",
    expires_at: "2026-01-01T01:00:00Z",
    resolved_at: null,
    approved_by_user_id: null,
    closure_reason: null,
    result: null,
    request_id: "r1",
    client_ip: null,
    ...over,
  };
}

type Card = Record<string, unknown>;
const change = (path: string, before: Card | null, after: Card | null) => ({ path, before, after });

// The card of a real repair: a wrapper's styles around a stack around an entities card that
// names an entity that is gone and one hidden from the key.
const wrapped = (first: string): Card => ({
  type: "custom:mod-card", style: "ha-card { border: 2px solid teal; }",
  card: { type: "custom:vertical-stack-in-card", title: "Utility", cards: [
    { type: "entities", entities: [first, "sensor.hidden_meter", "light.utility"] }] },
});
const ROW = ["views", 0, "cards", 1, "card", "cards", 0, "entities", 0];

/** A queued patch_dashboard, with the arguments and preview the server stores for it. */
function patchRecord(changes: { path: (string | number)[]; op: string; value?: unknown }[], preview: Record<string, unknown>,
  diff: Partial<ApprovalRecord["diff"]> = {}): ApprovalRecord {
  return record({
    tool_name: "patch_dashboard", args: { changes, expected_hash: "0a1b2c3d4e5f6071" },
    diff: {
      kind: "yaml_diff", summary: "Change dashboard", before: '"old"', after: '"new"',
      preview: { url_path: null, changes: changes.map(({ path, op }) => ({ path: path.join("."), op })), ...preview }, ...diff,
    },
  });
}

/** The configurations of the cards drawn now. */
const drawn = (container: HTMLElement) =>
  [...container.querySelectorAll(".dash-preview-card-slot hui-card")].map((el) => (el as unknown as { config: unknown }).config);

async function openDetail(rec: ApprovalRecord) {
  vi.mocked(api.listApprovals).mockResolvedValue({ approvals: [rec], total: 1, limit: 50, offset: 0 });
  const utils = renderApprovals();
  fireEvent.click(await utils.findByText(rec.diff.summary!));
  await waitFor(() => expect(utils.container.querySelector(".phx-review-change")).toBeTruthy());
  return utils;
}

describe("dashboard preview toggle in Review", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // The Diff|Preview choice is persisted; clear it so each test starts from
    // the default (diff) regardless of what an earlier test clicked.
    localStorage.clear();
  });

  it("offers no Preview button before hui-card is registered, even for a previewable layout", async () => {
    const { queryByRole } = await openDetail(record({
      tool_name: "set_dashboard_config",
      args: { config: { views: [{ title: "Home", cards: [{ type: "markdown", content: "hi" }] }] } },
    }));
    expect(queryByRole("button", { name: "Preview" })).toBeNull();
  });

  it("registers hui-card (as a session that has opened any dashboard would)", () => {
    // From here on in this file, hui-card is available and whenDefined resolves
    // immediately.
    customElements.define("hui-card", class extends HTMLElement {});
    expect(customElements.get("hui-card")).toBeTruthy();
  });

  it("offers Preview for a set_dashboard_config approval, fed from args.config", async () => {
    const { container, findByRole } = await openDetail(record({
      tool_name: "set_dashboard_config",
      args: { config: { views: [{ title: "Home", cards: [{ type: "markdown", content: "hi" }] }] } },
    }));
    fireEvent.click(await findByRole("button", { name: "Preview" }));
    expect(container.querySelector(".dash-preview-card-slot")).toBeTruthy();
  });

  it("offers Preview for an add_dashboard_card approval (the reported gap)", async () => {
    const { container, findByRole, queryByRole } = await openDetail(record({
      tool_name: "add_dashboard_card",
      diff: {
        kind: "yaml_diff", summary: "Add 'history-graph' to dashboard",
        after: JSON.stringify({ type: "history-graph", entities: ["sensor.solar"] }),
        preview: { cards: [change("views[0].cards[0]", null, { type: "history-graph", entities: ["sensor.solar"] })] },
      },
      args: { view_index: 0, card: { type: "history-graph", entities: ["sensor.solar"] } },
    }));
    fireEvent.click(await findByRole("button", { name: "Preview" }));
    expect(container.querySelector(".dash-preview-card-slot")).toBeTruthy();
    // add has no Before card: no side toggle.
    expect(queryByRole("button", { name: "Before" })).toBeNull();
  });

  it("shows a pending card with Jinja as its text in Preview, never as a drawn card", async () => {
    const card = { type: "markdown", content: "{{ states('lock.front') }}" };
    const { container, findByRole } = await openDetail(record({
      tool_name: "add_dashboard_card",
      diff: { kind: "yaml_diff", summary: "Add 'markdown' to dashboard", after: JSON.stringify(card),
        preview: { cards: [change("views[0].cards[0]", null, card)] } },
      args: { view_index: 0, card },
    }));
    fireEvent.click(await findByRole("button", { name: "Preview" }));
    expect(container.querySelector(".dash-preview-template-card pre")?.textContent).toBe(JSON.stringify(card, null, 2));
    expect(container.querySelector("hui-card")).toBeNull();
    expect(container.querySelector(".dash-preview-card-slot")).toBeNull();
  });

  it("offers a Before|After side toggle for edit_dashboard_card, defaulting to After", async () => {
    const { container, findByRole, getByRole } = await openDetail(record({
      tool_name: "edit_dashboard_card",
      diff: {
        kind: "yaml_diff", summary: "Replace card 1 on dashboard",
        before: JSON.stringify({ type: "markdown", content: "old" }),
        after: JSON.stringify({ type: "markdown", content: "new" }),
        preview: { cards: [change("views[0].cards[1]", { type: "markdown", content: "old" }, { type: "markdown", content: "new" })] },
      },
      args: { view_index: 0, card_index: 1, card: { type: "markdown", content: "new" } },
    }));
    fireEvent.click(await findByRole("button", { name: "Preview" }));
    expect(getByRole("button", { name: "Before" })).toBeTruthy();
    expect(getByRole("button", { name: "After" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(getByRole("button", { name: "Before" }));
    expect(container.querySelector(".dash-preview-card-slot")).toBeTruthy();
  });

  it("defaults to the Before side for delete_dashboard_card and offers no side toggle (no After exists)", async () => {
    const { container, findByRole, queryByRole } = await openDetail(record({
      tool_name: "delete_dashboard_card",
      diff: {
        kind: "yaml_diff", summary: "Delete card 0 from dashboard",
        before: JSON.stringify({ type: "markdown", content: "gone" }),
        preview: { cards: [change("views[0].cards[0]", { type: "markdown", content: "gone" }, null)] },
      },
      args: { view_index: 0, card_index: 0 },
    }));
    fireEvent.click(await findByRole("button", { name: "Preview" }));
    expect(container.querySelector(".dash-preview-card-slot")).toBeTruthy();
    expect(queryByRole("button", { name: "Before" })).toBeNull();
  });

  it("offers no Preview button when the layout has no previewable shape (e.g. a strategy dashboard)", async () => {
    const { queryByRole } = await openDetail(record({
      tool_name: "set_dashboard_config",
      args: { config: { strategy: { type: "original-states" } } },
    }));
    expect(queryByRole("button", { name: "Preview" })).toBeNull();
  });

  it("offers Preview for a big card whose diff string was truncated", async () => {
    // A multi-series chart card can exceed the diff's truncation bound, so
    // diff.after is cut mid-JSON and unparseable; the recorded card is whole.
    const bigCard = {
      type: "custom:apexcharts-card",
      series: Array.from({ length: 30 }, (_, i) => ({ entity: `sensor.t_${i}`, name: `Room ${i}` })),
    };
    const truncated = `${JSON.stringify(bigCard, null, 2).slice(0, 4000)}\n... (1735 more characters)`;
    const { container, findByRole } = await openDetail(record({
      tool_name: "add_dashboard_card",
      diff: { kind: "yaml_diff", summary: "Add 'custom:apexcharts-card' to dashboard", after: truncated,
        preview: { cards: [change("views[0].cards[0]", null, bigCard)] } },
      args: { view_index: 0, card: bigCard },
    }));
    fireEvent.click(await findByRole("button", { name: "Preview" }));
    // A custom card first loads the dashboard resources, then draws.
    await waitFor(() => expect(container.querySelector(".dash-preview-card-slot")).toBeTruthy());
  });

  it("opens on the Preview, and remembers a Diff choice for the next approval", async () => {
    const rec = record({
      tool_name: "set_dashboard_config",
      args: { config: { views: [{ title: "Home", cards: [{ type: "markdown", content: "hi" }] }] } },
    });
    const first = await openDetail(rec);
    expect(await first.findByRole("button", { name: "Preview" })).toHaveAttribute("aria-pressed", "true");
    expect(first.container.querySelector(".dash-preview-card-slot")).toBeTruthy();
    fireEvent.click(first.getByRole("button", { name: "Diff" }));
    expect(first.container.querySelector(".dash-preview-card-slot")).toBeNull();
    first.unmount();

    const second = await openDetail(record({
      ...rec,
      id: "appr_2",
      diff: { kind: "yaml_diff", summary: "Another layout" },
    }));
    // The Diff choice holds: no card is drawn until Preview is chosen again.
    expect(await second.findByRole("button", { name: "Diff" })).toHaveAttribute("aria-pressed", "true");
    expect(second.container.querySelector(".dash-preview-card-slot")).toBeNull();
  });

  it("draws the whole card around a nested patch, wrapper and hidden entities included, After first", async () => {
    const { container, findByRole, getByRole } = await openDetail(patchRecord(
      [{ path: ROW, op: "set", value: "sensor.washer" }],
      { cards: [change("views[0].cards[1]", wrapped("sensor.washer_gone"), wrapped("sensor.washer"))], card_drawing: true }));
    // Preview is what a request opens on.
    expect(await findByRole("button", { name: "Preview" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(drawn(container)).toEqual([wrapped("sensor.washer")]));
    expect(getByRole("button", { name: "After" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(getByRole("button", { name: "Before" }));
    await waitFor(() => expect(drawn(container)).toEqual([wrapped("sensor.washer_gone")]));
  });

  it("offers NO Preview for a patch of a badge or a view option", async () => {
    // A badge is its own config shape. Feeding it to hui-card would render
    // something that is not what the approver is approving, which is worse than
    // showing no picture, so these fall back to the text diff on purpose.
    const { queryByRole, queryByText } = await openDetail(patchRecord(
      [{ path: ["views", 0, "badges", 4, "entity"], op: "set", value: "sensor.laundry_remaining" }], {}));
    expect(queryByRole("button", { name: "Preview" })).toBeNull();
    expect(queryByText(/doesn't draw/)).toBeNull();
  });

  it("shows a card a patch removes as its Before, since it has no After", async () => {
    const gone = { type: "markdown", content: "going away" };
    const { container, queryByRole } = await openDetail(patchRecord(
      [{ path: ["views", 0, "cards", 1], op: "remove" }], { cards: [change("views[0].cards[1]", gone, null)] }));
    await waitFor(() => expect(drawn(container)).toEqual([gone]));
    expect(queryByRole("button", { name: "Before" })).toBeNull();
  });

  it("steps through the cards of one patch, each on its own sides", async () => {
    const gone = { type: "markdown", content: "going away" };
    const kept = [{ type: "markdown", content: "old" }, { type: "markdown", content: "new" }];
    const { container, findByRole, getByRole, queryByRole } = await openDetail(patchRecord([
      { path: ["views", 0, "cards", 0], op: "remove" },
      { path: ["views", 0, "cards", 0, "content"], op: "set", value: "new" },
    ], { cards: [change("views[0].cards[0]", gone, null), change("views[0].cards[1]", kept[0], kept[1])] }));
    const cards = await findByRole("group", { name: "Changed cards" });
    expect([...cards.querySelectorAll("button")].map((b) => [b.textContent, b.getAttribute("aria-pressed")])).toEqual([
      ["views[0].cards[0]", "true"], ["views[0].cards[1]", "false"]]);
    await waitFor(() => expect(drawn(container)).toEqual([gone]));
    expect(queryByRole("button", { name: "After" })).toBeNull();
    fireEvent.click(getByRole("button", { name: "views[0].cards[1]" }));
    // The next card opens on its After again, though the one before it had only a Before.
    await waitFor(() => expect(drawn(container)).toEqual([kept[1]]));
    expect(getByRole("button", { name: "After" })).toHaveAttribute("aria-pressed", "true");
  });

  it("keeps why a patch needs review, and what is not drawn, in view beside the drawing", async () => {
    const { findByText, getByRole, queryByText, getByText } = await openDetail(patchRecord([
      { path: ["views", 0, "title"], op: "set", value: "Home" },
      { path: ["views", 0, "cards", 0, "content"], op: "set", value: "new" },
    ], { cards: [change("views[0].cards[0]", { type: "markdown", content: "old" }, { type: "markdown", content: "new" })], not_drawn: 1 },
    { reviewed_actions: ["custom:mod-card"] }));
    expect(await findByText("The preview doesn't draw one change. The diff shows it.")).toBeTruthy();
    expect(getByText(/Needs your review because it adds or changes: custom:mod-card/)).toBeTruthy();
    fireEvent.click(getByRole("button", { name: "Diff" }));
    expect(queryByText(/doesn't draw/)).toBeNull();
    expect(getByText(/Needs your review because it adds or changes: custom:mod-card/)).toBeTruthy();
  });

  it("says so when every changed card is too large to draw", async () => {
    const { findByText, queryByRole } = await openDetail(patchRecord(
      [{ path: ["views", 0, "cards", 0, "title"], op: "set", value: "T" }, { path: ["views", 0, "cards", 1, "title"], op: "set", value: "T" }],
      { not_drawn: 2 }));
    expect(await findByText("The preview doesn't draw two changes. The diff shows them.")).toBeTruthy();
    expect(queryByRole("button", { name: "Preview" })).toBeNull();
  });

  it("renders the Diff|Preview switch inside the diff toolbar next to the layout toggle", async () => {
    const { container, getByRole } = await openDetail(record({
      tool_name: "set_dashboard_config",
      args: { config: { views: [{ title: "Home", cards: [{ type: "markdown", content: "hi" }] }] } },
    }));
    fireEvent.click(getByRole("button", { name: "Diff" }));
    // Diff mode: one toolbar row holds the hint, the mode switch, and the
    // side-by-side/stacked layout toggle (the switch must not sit in its own row).
    const toolbar = container.querySelector(".change-diff-toolbar")!;
    expect(toolbar.querySelector('[aria-label="Diff display mode"]')).toBeTruthy();
    expect(toolbar.querySelector(".diff-layout-toggle")).toBeTruthy();
    // Preview mode keeps the switch in the toolbar (no layout toggle there).
    fireEvent.click(getByRole("button", { name: "Preview" }));
    const previewToolbar = container.querySelector(".change-diff-toolbar")!;
    expect(previewToolbar.querySelector('[aria-label="Diff display mode"]')).toBeTruthy();
    expect(previewToolbar.querySelector(".diff-layout-toggle")).toBeNull();
  });
});
