/**
 * The configurable table: columns hidden by default and shown again in their
 * place, moved by menu, keyboard and drag, sorted, resized by keyboard, rows
 * chosen by keyboard, and settings kept in the workspace's store.
 */

import { describe, it, expect, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { ConfigTable, columnOrder, type Column } from "../ui/table/ConfigTable";
import { TableSettingsContext, TableSettingsStore, readTableSettings } from "../ui/table/settings";
import { WorkspaceVisibleContext } from "../shell/visibility";

interface Row { id: string; name: string; size: number }
const ROWS: Row[] = [
  { id: "a", name: "Bravo", size: 2 },
  { id: "b", name: "alpha", size: 10 },
  { id: "c", name: "Charlie", size: 1 },
];
const COLUMNS: Column<Row>[] = [
  { id: "name", label: "Name", cell: (r) => r.name, sortValue: (r) => r.name, width: 120 },
  { id: "size", label: "Size", cell: (r) => String(r.size), sortValue: (r) => r.size, width: 80 },
  { id: "id", label: "Id", cell: (r) => r.id, hidden: true },
];

function mount(store = new TableSettingsStore(), onSelect = vi.fn(), selectedKey: string | null = null) {
  const view = render(
    <TableSettingsContext.Provider value={store}>
      <ConfigTable id="things" label="Things" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id} onSelect={onSelect} selectedKey={selectedKey} />
    </TableSettingsContext.Provider>,
  );
  const headers = () => screen.getAllByRole("columnheader").map((th) => th.querySelector(".phx-th-text")!.textContent);
  const cells = (col: number) => screen.getAllByRole("row").slice(1).map((tr) => tr.children[col].textContent);
  const menu = (column: string) => fireEvent.click(screen.getByRole("button", { name: `${column} Column Options` }));
  return { ...view, store, headers, cells, menu, onSelect };
}

describe("configurable table", () => {
  it("starts with default columns, shows a hidden one in its place, and hides one again", () => {
    const t = mount();
    expect(t.headers()).toEqual(["Name", "Size"]);
    t.menu("Size");
    fireEvent.click(screen.getByRole("menuitem", { name: "Show Id" }));
    expect(t.headers()).toEqual(["Name", "Size", "Id"]);
    t.menu("Name");
    fireEvent.click(screen.getByRole("menuitem", { name: "Hide Column" }));
    expect(t.headers()).toEqual(["Size", "Id"]);
    // Shown again, Name returns to the front, where it was.
    t.menu("Size");
    fireEvent.click(screen.getByRole("menuitem", { name: "Show Name" }));
    expect(t.headers()).toEqual(["Name", "Size", "Id"]);
    expect(t.store.get("things").hidden).toEqual([]);
  });

  it("moves columns from the menu and with Alt+Shift+arrows, and Reset Column Order puts them back", () => {
    const t = mount();
    t.menu("Name");
    expect(screen.getByRole("menuitem", { name: "Move Left" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(screen.getByRole("menuitem", { name: "Move Right" }));
    expect(t.headers()).toEqual(["Size", "Name"]);
    const name = within(screen.getAllByRole("columnheader")[1]).getByText("Name").closest("button")!;
    fireEvent.keyDown(name, { key: "ArrowLeft", altKey: true, shiftKey: true });
    expect(t.headers()).toEqual(["Name", "Size"]);
    fireEvent.keyDown(name, { key: "ArrowRight", altKey: true, shiftKey: true });
    t.menu("Size");
    fireEvent.click(screen.getByRole("menuitem", { name: "Reset Column Order" }));
    expect(t.headers()).toEqual(["Name", "Size"]);
  });

  it("drags a header to a new place, showing where it will land", () => {
    const t = mount();
    const ths = screen.getAllByRole("columnheader");
    ths.forEach((th, i) => {
      th.getBoundingClientRect = () => ({ left: i * 100, right: i * 100 + 100, width: 100, top: 0, bottom: 30, height: 30, x: i * 100, y: 0, toJSON: () => ({}) });
    });
    const label = within(ths[0]).getByText("Name").closest("button")!;
    fireEvent.pointerDown(label, { button: 0, clientX: 20 });
    fireEvent.pointerMove(window, { clientX: 190 });
    expect(document.querySelector(".phx-table-drop")).not.toBeNull();
    fireEvent.pointerUp(window);
    expect(document.querySelector(".phx-table-drop")).toBeNull();
    expect(t.headers()).toEqual(["Size", "Name"]);
    // The click that ends a drag does not also sort.
    fireEvent.click(label);
    expect(t.store.get("things").sort).toBeUndefined();
  });

  it("keeps the order and the next click when the browser cancels a drag", () => {
    const t = mount();
    const label = within(screen.getAllByRole("columnheader")[0]).getByText("Name").closest("button")!;
    fireEvent.pointerDown(label, { button: 0, clientX: 20 });
    fireEvent.pointerMove(window, { clientX: 190 });
    fireEvent.pointerCancel(window);
    expect(document.querySelector(".phx-table-drop")).toBeNull();
    expect(t.headers()).toEqual(["Name", "Size"]);
    fireEvent.click(label);
    expect(t.store.get("things").sort).toEqual({ column: "name", dir: "asc" });
  });

  it("sorts on the click after a drag that ended away from the header", () => {
    const t = mount();
    const label = within(screen.getAllByRole("columnheader")[0]).getByText("Name").closest("button")!;
    fireEvent.pointerDown(label, { button: 0, clientX: 20 });
    fireEvent.pointerMove(window, { clientX: 190 });
    // Released elsewhere, so the browser sends the header no click to end the drag with.
    fireEvent.pointerUp(window);
    fireEvent.pointerDown(label, { button: 0, clientX: 20 });
    fireEvent.pointerUp(window);
    fireEvent.click(label);
    expect(t.store.get("things").sort).toEqual({ column: "name", dir: "asc" });
  });

  it("keeps a column's width when the browser cancels a resize", () => {
    const t = mount();
    const handle = screen.getByRole("separator", { name: "Resize Name Column" });
    fireEvent.pointerDown(handle, { button: 0, clientX: 100 });
    fireEvent.pointerMove(window, { clientX: 160 });
    expect(handle).toHaveAttribute("aria-valuenow", "180");
    fireEvent.pointerCancel(window);
    expect(handle).toHaveAttribute("aria-valuenow", "120");
    expect(t.store.get("things").widths).toBeUndefined();
  });

  it.each(["Name", "Resize Name Column"])("lets go of the window when the table goes away mid-drag of %s", (name) => {
    const t = mount();
    const added = vi.spyOn(window, "addEventListener");
    const removed = vi.spyOn(window, "removeEventListener");
    const target = name === "Name" ? within(screen.getAllByRole("columnheader")[0]).getByText(name).closest("button")! : screen.getByRole("separator", { name });
    fireEvent.pointerDown(target, { button: 0, clientX: 20 });
    fireEvent.pointerMove(window, { clientX: 60 });
    t.unmount();
    const of = (spy: typeof added | typeof removed) => spy.mock.calls.map(([type]) => String(type)).filter((type) => type.startsWith("pointer")).sort();
    expect(of(added)).toEqual(["pointercancel", "pointermove", "pointerup"]);
    expect(of(removed)).toEqual(of(added));
    fireEvent.pointerUp(window);
    expect(t.store.get("things")).toEqual({});
    added.mockRestore();
    removed.mockRestore();
  });

  it("sorts by clicking a header, numbers as numbers and text by the locale, and says so", () => {
    const t = mount();
    const size = within(screen.getAllByRole("columnheader")[1]).getByText("Size").closest("button")!;
    fireEvent.click(size);
    expect(t.cells(1)).toEqual(["1", "2", "10"]);
    expect(screen.getAllByRole("columnheader")[1]).toHaveAttribute("aria-sort", "ascending");
    fireEvent.click(size);
    expect(t.cells(1)).toEqual(["10", "2", "1"]);
    t.menu("Name");
    fireEvent.click(screen.getByRole("menuitemradio", { name: "Sort Ascending" }));
    expect(t.cells(0)).toEqual(["alpha", "Bravo", "Charlie"]);
  });

  it("resizes a column from the keyboard and keeps the width", () => {
    const t = mount();
    const handle = screen.getByRole("separator", { name: "Resize Name Column" });
    expect(handle).toHaveAttribute("aria-valuenow", "120");
    fireEvent.keyDown(handle, { key: "ArrowRight" });
    expect(t.store.get("things").widths).toEqual({ name: 136 });
    expect(screen.getByRole("separator", { name: "Resize Name Column" })).toHaveAttribute("aria-valuenow", "136");
    t.menu("Size");
    fireEvent.click(screen.getByRole("menuitem", { name: "Reset Columns" }));
    expect(t.store.get("things")).toEqual({});
  });

  it("chooses rows with the pointer and the keyboard, with one tab stop", () => {
    const onSelect = vi.fn();
    const t = mount(new TableSettingsStore(), onSelect, "b");
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => r.getAttribute("tabindex"))).toEqual(["-1", "0", "-1"]);
    expect(rows[1]).toHaveAttribute("aria-selected", "true");
    rows[1].focus();
    fireEvent.keyDown(rows[1], { key: "ArrowDown" });
    expect(onSelect).toHaveBeenLastCalledWith(ROWS[2], ROWS);
    expect(document.activeElement).toBe(rows[2]);
    fireEvent.keyDown(rows[2], { key: "Home" });
    expect(onSelect).toHaveBeenLastCalledWith(ROWS[0], ROWS);
    fireEvent.click(rows[1]);
    expect(onSelect).toHaveBeenLastCalledWith(ROWS[1], ROWS);
    void t;
  });

  it("shows what the chosen row offers in a row of its own right under it, across every column", () => {
    render(
      <TableSettingsContext.Provider value={new TableSettingsStore()}>
        <ConfigTable id="things" label="Things" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id} onSelect={() => {}} selectedKey="b"
          detail={(r) => <button type="button">Act on {r.name}</button>} />
      </TableSettingsContext.Provider>,
    );
    const chosen = screen.getByRole("row", { selected: true });
    const detail = chosen.nextElementSibling as HTMLElement;
    expect(detail).toHaveClass("phx-table-detail");
    expect(within(detail).getByRole("button", { name: "Act on alpha" })).toBeTruthy();
    // Two shown columns and the spare one at the end.
    expect(detail.querySelector("td")).toHaveAttribute("colspan", "3");
    expect(document.querySelectorAll(".phx-table-detail")).toHaveLength(1);
    // It is not a row of its own to step through or fit columns to.
    expect(detail).not.toHaveAttribute("data-row");
  });

  it("keeps settings in the workspace's store, so a new table with the same id picks them up", () => {
    const store = new TableSettingsStore();
    const first = mount(store);
    first.menu("Name");
    fireEvent.click(screen.getByRole("menuitem", { name: "Move Right" }));
    first.unmount();
    const second = mount(store);
    expect(second.headers()).toEqual(["Size", "Name"]);
    act(() => store.restore(undefined));
    expect(second.headers()).toEqual(["Name", "Size"]);
  });
});

describe("table settings", () => {
  it("places a column added since the order was saved after the one it follows", () => {
    expect(columnOrder(["a", "b", "c", "d"], ["c", "a"])).toEqual(["c", "d", "a", "b"]);
    expect(columnOrder(["a", "b"], undefined)).toEqual(["a", "b"]);
    expect(columnOrder(["x", "a"], ["a"])).toEqual(["x", "a"]);
  });

  it("reads saved settings defensively", () => {
    expect(readTableSettings({ order: ["a", "a", 3, ""], hidden: ["b"], widths: { a: 5, b: 9999, c: "x" }, sort: { column: "a", dir: "up" } }))
      .toEqual({ order: ["a"], hidden: ["b"], widths: { a: 60, b: 2000 } });
    expect(readTableSettings("nonsense")).toEqual({});
    const store = new TableSettingsStore();
    store.restore({ t1: { sort: { column: "a", dir: "desc" } }, t2: { bogus: true } });
    expect(store.snapshot()).toEqual({ t1: { sort: { column: "a", dir: "desc" } } });
  });
});

describe("keeping the chosen row in view", () => {
  it("scrolls the chosen row into view when the choice changes from outside", () => {
    const scrolled: string[] = [];
    const original = HTMLElement.prototype.scrollIntoView;
    HTMLElement.prototype.scrollIntoView = function (this: HTMLElement) { scrolled.push(this.dataset.row ?? ""); };
    try {
      const store = new TableSettingsStore();
      const view = (key: string | null) => (
        <TableSettingsContext.Provider value={store}>
          <ConfigTable id="things" label="Things" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id} onSelect={() => {}} selectedKey={key} />
        </TableSettingsContext.Provider>
      );
      const { rerender } = render(view(null));
      expect(scrolled).toEqual([]);
      rerender(view("c"));
      expect(scrolled).toEqual(["c"]);
    } finally {
      HTMLElement.prototype.scrollIntoView = original;
    }
  });
});

describe("fitting columns to their contents", () => {
  it("fits once the table has a size, and again only for new rows or columns", () => {
    // A table drawn in a folded window or a hidden workspace has no size until it is shown.
    let width = 0;
    let resized: () => void = () => {};
    vi.stubGlobal("ResizeObserver", class { constructor(callback: () => void) { resized = callback; } observe() {} disconnect() {} });
    const size = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => width);
    const text = vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(() => (width ? 120 : 0));
    const original = Range.prototype.getBoundingClientRect;
    Range.prototype.getBoundingClientRect = () => ({ width: 10 }) as DOMRect;
    const measured = vi.spyOn(document, "createRange");
    try {
      const key = (r: Row) => r.id;
      const view = (rows: Row[]) => <ConfigTable id="things" label="Things" columns={COLUMNS} rows={rows} rowKey={key} onSelect={() => {}} />;
      const { rerender } = render(view(ROWS));
      const shown = () => screen.getByRole("separator", { name: "Resize Name Column" }).getAttribute("aria-valuenow");
      expect(shown()).toBe("120");
      width = 600;
      act(() => resized());
      expect(shown()).toBe("182");
      const before = measured.mock.calls.length;
      rerender(view(ROWS));
      act(() => resized());
      expect(measured).toHaveBeenCalledTimes(before);
      rerender(view([...ROWS]));
      expect(measured).toHaveBeenCalledTimes(before + 1);
    } finally {
      Range.prototype.getBoundingClientRect = original;
      vi.unstubAllGlobals();
      size.mockRestore();
      text.mockRestore();
      measured.mockRestore();
    }
  });
});

describe("reporting the shown order", () => {
  function report() {
    const onOrder = vi.fn();
    const key = (r: Row) => r.id;
    const view = (onScreen: boolean, rows: Row[]) => (
      <WorkspaceVisibleContext.Provider value={onScreen}>
        <ConfigTable id="things" label="Things" columns={COLUMNS} rows={rows} rowKey={key} onOrder={onOrder} />
      </WorkspaceVisibleContext.Provider>
    );
    return { onOrder, view };
  }

  it("says nothing while its workspace is hidden, and reports its rows on coming back", () => {
    const { onOrder, view } = report();
    const { rerender } = render(view(true, ROWS));
    expect(onOrder).toHaveBeenCalledTimes(1);
    rerender(view(false, ROWS));
    rerender(view(false, ROWS.slice(1)));
    expect(onOrder).toHaveBeenCalledTimes(1);
    rerender(view(true, ROWS.slice(1)));
    expect(onOrder).toHaveBeenCalledTimes(2);
    expect(onOrder).toHaveBeenLastCalledWith(ROWS.slice(1));
  });

  it("reports an empty list on screen, but not one it only comes back with", () => {
    const { onOrder, view } = report();
    const { rerender } = render(view(true, ROWS));
    rerender(view(true, []));
    expect(onOrder).toHaveBeenLastCalledWith([]);
    expect(onOrder).toHaveBeenCalledTimes(2);
    rerender(view(false, []));
    rerender(view(true, []));
    // A background read that finds nothing again is still not news.
    rerender(view(true, []));
    expect(onOrder).toHaveBeenCalledTimes(2);
    rerender(view(true, ROWS));
    rerender(view(true, []));
    expect(onOrder).toHaveBeenCalledTimes(4);
  });
});
