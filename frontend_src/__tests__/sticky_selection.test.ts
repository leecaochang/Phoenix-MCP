/**
 * A window's choice outlives the panel: a link into Home Assistant closes it, and coming back opens it
 * anew with the same row chosen. Kept per browser tab; a log's record is chosen again once its row shows.
 */
import { describe, expect, it } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { readSticky, useStickyState, writeSticky } from "../utils/stickySelection";
import { LogSelection } from "../shell/logDetails";
import type { ConversationSummary } from "../types";

describe("remembered choices", () => {
  it("keeps a choice per workspace for the tab and forgets it on null", () => {
    writeSticky("changes", "v42");
    writeSticky("approvals", "a7");
    expect([readSticky("changes"), readSticky("approvals")]).toEqual(["v42", "a7"]);
    writeSticky("changes", null);
    expect(readSticky("changes")).toBeNull();
  });

  it("chooses a log's record again once the log shows its row, and only in that log", () => {
    const rows = [{ id: "c1" }, { id: "c2" }] as unknown as ConversationSummary[];
    const before = new LogSelection();
    before.set({ kind: "conversation", entry: rows[1], ordered: rows, accessKeyNames: {} } as never);
    // The panel closes and opens anew: a new selection, nothing chosen yet.
    const after = new LogSelection();
    after.reorder("audit", [] as never, () => { throw new Error("not this log"); });
    expect(after.get()).toBeNull();
    after.reorder("conversation", rows, (entry) => ({ kind: "conversation", entry, ordered: rows, accessKeyNames: {} }) as never);
    expect((after.get()?.entry as ConversationSummary).id).toBe("c2");
  });
});

describe("a log's filter and its chosen record", () => {
  const rows = [{ id: "c1" }, { id: "c2" }, { id: "c3" }] as unknown as ConversationSummary[];
  const chosen = (selection: LogSelection) => (selection.get()?.entry as ConversationSummary | undefined)?.id;

  it("clears the record once the log has read and shows no row, but not while it reads", () => {
    const selection = new LogSelection();
    selection.set({ kind: "conversation", entry: rows[1], ordered: rows, accessKeyNames: {} } as never);
    selection.reorder("conversation", [] as never, undefined, false);
    expect(chosen(selection)).toBe("c2");
    selection.reorder("audit", [] as never);
    expect(chosen(selection)).toBe("c2");
    selection.reorder("conversation", [] as never);
    expect(selection.get()).toBeNull();
  });

  it("does not step from a record the filter hides to the first row it shows", () => {
    const selection = new LogSelection();
    selection.set({ kind: "conversation", entry: rows[1], ordered: rows, accessKeyNames: {} } as never);
    selection.reorder("conversation", [rows[0], rows[2]] as never);
    selection.step(1);
    expect(chosen(selection)).toBe("c2");
    selection.step(-1);
    expect(chosen(selection)).toBe("c2");
    selection.reorder("conversation", rows as never);
    selection.step(1);
    expect(chosen(selection)).toBe("c3");
  });
});

describe("filters kept across a reload", () => {
  it("brings back an open Filters and its values when the window mounts again", () => {
    const first = renderHook(() => [useStickyState("audit:filtersOpen", false), useStickyState("audit:method", "")] as const);
    act(() => { first.result.current[0][1](true); first.result.current[1][1]("tools/call"); });
    first.unmount();
    // A reload mounts the window anew in the same tab.
    const again = renderHook(() => [useStickyState("audit:filtersOpen", false), useStickyState("audit:method", "")] as const);
    expect(again.result.current[0][0]).toBe(true);
    expect(again.result.current[1][0]).toBe("tools/call");
    // Back to the default, nothing is kept.
    act(() => { again.result.current[0][1](false); });
    expect(window.sessionStorage.getItem("phx-state:audit:filtersOpen")).toBeNull();
  });

  it("ignores a kept value of another type", () => {
    window.sessionStorage.setItem("phx-state:changes:filtersOpen", JSON.stringify("yes"));
    const { result } = renderHook(() => useStickyState("changes:filtersOpen", false));
    expect(result.current[0]).toBe(false);
  });
});
