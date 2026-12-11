/**
 * The configurable table shared by the panel's lists: a native table whose
 * columns the user can reorder (drag a header, its menu, or Alt+Shift+Left or
 * Right on the header), resize (drag the edge, or arrow keys on it), hide,
 * show again and sort. Changes are kept per table id (`settings.ts`); hidden
 * columns keep their place for when they are shown again. Rows are chosen by
 * pointer or keyboard, and the chosen row stays marked across refreshes. An
 * optional fixed first column of tick boxes picks several rows at once; Space
 * on a row ticks it, and ticking never changes the chosen row. Rows that hold
 * other rows (a group of findings) can show them right under themselves: a
 * fixed column of disclosure buttons, or Right and Left on the row, opens and
 * closes them, and each shown row can be chosen on its own.
 */

import { Fragment, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { compareStrings, t } from "../../i18n";
import { Icon } from "../Icon";
import { MenuButton, useContextMenu, type MenuEntry } from "../Menu";
import { MIN_COLUMN_WIDTH, useTableSettings, type SortState, type TableSettings } from "./settings";
import { RowLimitContext } from "./rowLimit";
import { useWorkspaceVisible } from "../../shell/visibility";

export interface Column<Row> {
  id: string;
  label: string;
  cell: (row: Row) => ReactNode;
  /** The value rows sort by; a column without one cannot be sorted. */
  sortValue?: (row: Row) => string | number;
  /** Starting width in pixels. */
  width?: number;
  /** Hidden until the user shows it. */
  hidden?: boolean;
  /** In a table that fits its columns, the widest this column grows to fit its contents; longer text is cut off. */
  maxWidth?: number;
  /** In a table that fits its columns, the most characters of a cell's text the column grows to show; the rest is cut off. */
  maxChars?: number;
  /** Full text for a cell that may be cut short. */
  title?: (row: Row) => string | undefined;
  className?: string;
  /** Extra entries for this column's menu, such as a filter. */
  menu?: () => MenuEntry[];
}

/** Ticking rows, separate from choosing one: the fixed first column. */
export interface TableSelection<Row> {
  picked: ReadonlySet<string>;
  /** Rows that can be ticked; the others show a disabled box. */
  selectable: (row: Row) => boolean;
  onToggle: (key: string) => void;
  onToggleAll: () => void;
  /** Every selectable row is ticked. */
  all: boolean;
  /** Accessible name of a row's box, and of the header's box. */
  label: (row: Row) => string;
  allLabel: string;
  /** Catalog keys of what ticking a row's box, and the header's box, does; shown in the Help window. */
  help?: string;
  allHelp?: string;
}

/** Rows that hold other rows, shown under them while open; the fixed first column holds their disclosure buttons. */
export interface TableExpand<Row> {
  /** The rows this one holds; null or empty for a row that holds none. */
  children: (row: Row) => Row[] | null;
  open: ReadonlySet<string>;
  onToggle: (key: string) => void;
  /** Accessible name of a row's disclosure button. */
  label: (row: Row, open: boolean) => string;
  /** Catalog key of what the disclosure button does; shown in the Help window. */
  help?: string;
}

const DEFAULT_WIDTH = 140;
/** A fitted column grows to its contents up to this width unless it says otherwise. */
const FIT_MAX = 240;
/** Room beside a header's text: its padding, the sort arrow and the column menu button. */
const HEADER_EXTRA = 62;
/** A cell's padding on both sides. */
const CELL_EXTRA = 22;
/** Rows measured when fitting; enough to see the longest values without slowing large logs. */
const FIT_ROWS = 200;
const PICK_WIDTH = 36;
const EXPAND_WIDTH = 32;
const RESIZE_STEP = 16;
const MAX_WIDTH = 2000;
const DRAG_THRESHOLD = 5;

/** Saved order with columns added since then placed after the column they follow by default. */
export function columnOrder(known: readonly string[], saved: readonly string[] | undefined): string[] {
  if (!saved) return [...known];
  const order = saved.filter((id) => known.includes(id));
  known.forEach((id, i) => {
    if (order.includes(id)) return;
    const previous = known.slice(0, i).reverse().find((p) => order.includes(p));
    order.splice(previous ? order.indexOf(previous) + 1 : 0, 0, id);
  });
  return order;
}

/** Settings without empty entries, so a reset leaves nothing behind. */
function clean(settings: TableSettings): TableSettings {
  const out: TableSettings = {};
  if (settings.order) out.order = settings.order;
  if (settings.widths && Object.keys(settings.widths).length) out.widths = settings.widths;
  if (settings.hidden) out.hidden = settings.hidden;
  if (settings.sort) out.sort = settings.sort;
  return out;
}

export function ConfigTable<Row>({ id, label, columns, rows, rowKey, defaultSort, thenBy, selectedKey, onSelect, onOrder, rowLabel, rowClass, rowHelp, empty, selection, expand, detail, fitColumns = true, maxRows = null }: {
  /** Settings are kept under this id. */
  id: string;
  /** Accessible name of the table. */
  label: string;
  columns: Column<Row>[];
  rows: Row[];
  rowKey: (row: Row) => string;
  /** The order rows arrive in, shown as the sort until the user picks another. */
  defaultSort?: SortState;
  /** Columns that order rows the sorted column leaves level, first to last, each ascending. */
  thenBy?: readonly string[];
  selectedKey?: string | null;
  /** Choosing a row; receives the rows in their shown order, for stepping through them. */
  onSelect?: (row: Row, ordered: Row[]) => void;
  /**
   * The rows in their shown order, each time it changes (new rows, a new sort) and each time the table's
   * workspace comes on screen with rows to show. Never called while that workspace is hidden: My Workspace
   * can hold the same list with other filters, and only the list on screen decides what is chosen from it.
   */
  onOrder?: (ordered: Row[]) => void;
  rowLabel?: (row: Row) => string;
  rowClass?: (row: Row) => string;
  /** Catalog key of what choosing a row does, shown in the Help window; a general text when not given. */
  rowHelp?: string;
  /** Shown under the headers when there are no rows. */
  empty?: ReactNode;
  /** Tick boxes in a fixed first column, while picking several rows. */
  selection?: TableSelection<Row>;
  /** Rows that hold other rows, opened and closed in a fixed first column. */
  expand?: TableExpand<Row>;
  /** What the chosen row offers, shown in a row of its own right under it; nothing when it returns null. */
  detail?: (row: Row) => ReactNode;
  /**
   * Size each column to its header and contents (up to its maxWidth), unless the user set its width;
   * spare width goes to an empty column at the end instead of stretching the others. On by default.
   */
  fitColumns?: boolean;
  /** Show at most this many rows, after sorting (a phone list, see rowLimit.ts); null shows all. */
  maxRows?: number | null;
}) {
  const [settings, saveSettings] = useTableSettings(id);
  const showMenu = useContextMenu();
  const wrap = useRef<HTMLDivElement | null>(null);
  const head = useRef<HTMLTableRowElement | null>(null);
  const body = useRef<HTMLTableSectionElement | null>(null);
  const [liveWidth, setLiveWidth] = useState<{ id: string; width: number } | null>(null);
  const [drag, setDrag] = useState<{ id: string; marker: number } | null>(null);
  const justDragged = useRef(false);

  const byId = useMemo(() => new Map(columns.map((c) => [c.id, c])), [columns]);
  const order = columnOrder(columns.map((c) => c.id), settings.order);
  const hidden = settings.hidden ?? columns.filter((c) => c.hidden).map((c) => c.id);
  let visible = order.filter((cid) => !hidden.includes(cid)).map((cid) => byId.get(cid)!);
  if (!visible.length) visible = [byId.get(order[0])!];
  const sort = settings.sort && byId.get(settings.sort.column)?.sortValue ? settings.sort : defaultSort;
  // Fitted widths only grow while the table is shown, so rows arriving never make a column jump narrower.
  const [fitted, setFitted] = useState<Record<string, number>>({});
  // Whether the table has a size: one in a folded window or a hidden workspace has none to measure until it is shown.
  const [drawn, setDrawn] = useState(false);
  // A fitted width also stays within the column's current maxWidth, so a column that may grow only to a share of
  // a narrowing window narrows with it; a width the user set is kept as set.
  const fittedWidth = (c: Column<Row>) => (fitted[c.id] === undefined ? undefined : Math.min(fitted[c.id], c.maxWidth ?? FIT_MAX));
  const widthOf = (c: Column<Row>) => (liveWidth?.id === c.id ? liveWidth.width : settings.widths?.[c.id] ?? (fitColumns ? fittedWidth(c) : undefined) ?? c.width ?? DEFAULT_WIDTH);
  const total = visible.reduce((sum, c) => sum + widthOf(c), 0) + (selection ? PICK_WIDTH : 0) + (expand ? EXPAND_WIDTH : 0);

  const sortRows = useMemo(() => {
    const col = sort ? byId.get(sort.column) : undefined;
    const keys = [
      ...(sort && col?.sortValue ? [{ value: col.sortValue, dir: sort.dir === "asc" ? 1 : -1 }] : []),
      ...(thenBy ?? []).filter((cid) => cid !== sort?.column).map((cid) => byId.get(cid)?.sortValue)
        .filter((value): value is NonNullable<typeof value> => !!value).map((value) => ({ value, dir: 1 })),
    ];
    return (list: Row[]): Row[] => (!keys.length ? list : list
      .map((row, index) => ({ row, index, values: keys.map((key) => key.value(row)) }))
      .sort((a, b) => {
        for (let i = 0; i < keys.length; i++) {
          const x = a.values[i];
          const y = b.values[i];
          const c = typeof x === "number" && typeof y === "number" ? x - y : compareStrings(String(x), String(y));
          if (c) return c * keys[i].dir;
        }
        return a.index - b.index;
      })
      .map((x) => x.row));
  }, [sort, byId, thenBy]);
  const ordered = useMemo(() => sortRows(rows), [rows, sortRows]);
  // The rows on screen, each open row followed by the rows it holds: choosing, stepping and the keys move only among these.
  const { sorted, parentOf } = useMemo(() => {
    const top = maxRows === null ? ordered : ordered.slice(0, maxRows);
    const parents = new Map<string, Row>();
    if (!expand) return { sorted: top, parentOf: parents };
    const shown = top.flatMap((row) => {
      const kids = expand.open.has(rowKey(row)) ? expand.children(row) : null;
      if (!kids?.length) return [row];
      for (const kid of kids) parents.set(rowKey(kid), row);
      return [row, ...sortRows(kids)];
    });
    return { sorted: shown, parentOf: parents };
  }, [ordered, maxRows, expand, sortRows, rowKey]);
  const onOrderRef = useRef(onOrder);
  onOrderRef.current = onOrder;
  const onScreen = useWorkspaceVisible();
  // Back on screen with nothing to show: a choice made in another workspace stays until this list has rows to lose.
  const cameBack = useRef(false);
  useEffect(() => {
    if (!onScreen) { cameBack.current = true; return; }
    if (cameBack.current && !sorted.length) return;
    cameBack.current = false;
    onOrderRef.current?.(sorted);
  }, [onScreen, sorted]);

  const update = (patch: Partial<TableSettings>) => saveSettings(clean({ ...settings, ...patch }));
  const focusHeader = (cid: string) => requestAnimationFrame(() => head.current?.querySelector<HTMLElement>(`th[data-column="${cid}"] .phx-th-label`)?.focus());

  /** Put a column at a position among the shown columns; hidden ones keep their places. */
  const placeAt = (cid: string, index: number) => {
    const shown = visible.map((c) => c.id).filter((x) => x !== cid);
    const rest = order.filter((x) => x !== cid);
    const before = shown[index];
    const at = before ? rest.indexOf(before) : rest.indexOf(shown[shown.length - 1]) + 1;
    rest.splice(at, 0, cid);
    update({ order: rest });
  };
  const move = (cid: string, offset: -1 | 1) => {
    const i = visible.findIndex((c) => c.id === cid);
    if (i + offset < 0 || i + offset >= visible.length) return;
    placeAt(cid, i + offset);
    focusHeader(cid);
  };
  const toggleSort = (col: Column<Row>) => {
    if (!col.sortValue) return;
    const dir = sort?.column === col.id && sort.dir === "asc" ? "desc" : "asc";
    update({ sort: { column: col.id, dir } });
  };

  const menuEntries = (col: Column<Row>): MenuEntry[] => {
    const i = visible.indexOf(col);
    const items: MenuEntry[] = [];
    if (col.sortValue) {
      items.push(
        { id: "asc", label: t("table.sortAscending"), help: t("help.menuSortAscending"), checked: sort?.column === col.id && sort.dir === "asc", onSelect: () => update({ sort: { column: col.id, dir: "asc" } }) },
        { id: "desc", label: t("table.sortDescending"), help: t("help.menuSortDescending"), checked: sort?.column === col.id && sort.dir === "desc", onSelect: () => update({ sort: { column: col.id, dir: "desc" } }) },
        "separator",
      );
    }
    items.push(
      { id: "left", label: t("workspace.moveLeft"), help: t("help.menuColumnLeft"), disabled: i <= 0, onSelect: () => move(col.id, -1) },
      { id: "right", label: t("workspace.moveRight"), help: t("help.menuColumnRight"), disabled: i >= visible.length - 1, onSelect: () => move(col.id, 1) },
      { id: "hide", label: t("table.hideColumn"), help: t("help.menuHideColumn"), disabled: visible.length <= 1, onSelect: () => update({ hidden: [...hidden, col.id] }) },
    );
    const extra = col.menu?.() ?? [];
    if (extra.length) items.push("separator", ...extra);
    const hiddenColumns = order.filter((x) => hidden.includes(x)).map((x) => byId.get(x)!);
    if (hiddenColumns.length) {
      items.push("separator", ...hiddenColumns.map((h): MenuEntry => ({
        id: `show-${h.id}`, label: t("table.showColumn", { column: h.label }), help: t("help.menuShowColumn", { column: h.label }), onSelect: () => update({ hidden: hidden.filter((x) => x !== h.id) }),
      })));
    }
    items.push(
      "separator",
      { id: "reset-order", label: t("table.resetOrder"), help: t("help.menuResetOrder"), disabled: !settings.order, onSelect: () => update({ order: undefined }) },
      { id: "reset", label: t("table.resetColumns"), help: t("help.menuResetColumns"), disabled: !Object.keys(settings).length, onSelect: () => saveSettings({}) },
    );
    return items;
  };

  const endPress = useRef<(() => void) | null>(null);
  useEffect(() => () => endPress.current?.(), []);
  /**
   * Follow the pointer that pressed until it lifts. A press the browser cancels (a scroll, a system gesture) or the
   * table going away ends it with `lifted` false, so nothing is kept of it.
   */
  const follow = (pointerId: number, onMove: (ev: PointerEvent) => void, onEnd: (lifted: boolean) => void) => {
    endPress.current?.();
    const move = (ev: PointerEvent) => { if (ev.pointerId === pointerId) onMove(ev); };
    const end = (lifted: boolean) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      endPress.current = null;
      onEnd(lifted);
    };
    const up = (ev: PointerEvent) => { if (ev.pointerId === pointerId) end(true); };
    const cancel = (ev: PointerEvent) => { if (ev.pointerId === pointerId) end(false); };
    endPress.current = () => end(false);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
  };

  // Drag a header to move its column; a line shows where it will go. A press without movement sorts.
  const startDrag = (col: Column<Row>) => (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return;
    // A drag released away from its header leaves no click to clear this.
    justDragged.current = false;
    const x0 = e.clientX;
    let dragging = false;
    let target = -1;
    const onMove = (ev: PointerEvent) => {
      if (!dragging && Math.abs(ev.clientX - x0) < DRAG_THRESHOLD) return;
      dragging = true;
      const headers = [...(head.current?.querySelectorAll<HTMLElement>("th[data-column]") ?? [])];
      const box = wrap.current?.getBoundingClientRect();
      if (!headers.length || !box || !wrap.current) return;
      target = headers.findIndex((th) => { const r = th.getBoundingClientRect(); return ev.clientX < r.left + r.width / 2; });
      if (target < 0) target = headers.length;
      const edge = target < headers.length ? headers[target].getBoundingClientRect().left : headers[headers.length - 1].getBoundingClientRect().right;
      setDrag({ id: col.id, marker: edge - box.left + wrap.current.scrollLeft });
    };
    follow(e.pointerId, onMove, (lifted) => {
      setDrag(null);
      if (!dragging || !lifted) return;
      justDragged.current = true;
      const from = visible.findIndex((c) => c.id === col.id);
      // Dropping just before or after itself leaves the order alone.
      if (target >= 0 && target !== from && target !== from + 1) placeAt(col.id, target > from ? target - 1 : target);
    });
  };

  const startResize = (col: Column<Row>) => (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const x0 = e.clientX;
    const w0 = widthOf(col);
    let width = w0;
    const onMove = (ev: PointerEvent) => {
      width = Math.round(Math.min(MAX_WIDTH, Math.max(MIN_COLUMN_WIDTH, w0 + ev.clientX - x0)));
      setLiveWidth({ id: col.id, width });
    };
    follow(e.pointerId, onMove, (lifted) => {
      setLiveWidth(null);
      if (lifted && width !== w0) update({ widths: { ...settings.widths, [col.id]: width } });
    });
  };
  const resizeKeys = (col: Column<Row>) => (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowRight" ? RESIZE_STEP : e.key === "ArrowLeft" ? -RESIZE_STEP : 0;
    if (!step) return;
    e.preventDefault();
    update({ widths: { ...settings.widths, [col.id]: Math.min(MAX_WIDTH, Math.max(MIN_COLUMN_WIDTH, widthOf(col) + step)) } });
  };

  const headerKeys = (col: Column<Row>) => (e: KeyboardEvent<HTMLButtonElement>) => {
    justDragged.current = false;
    if (!e.altKey || !e.shiftKey || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    e.preventDefault();
    move(col.id, e.key === "ArrowLeft" ? -1 : 1);
  };

  // A row chosen with the keyboard, or from outside (Previous or Next in Log Details), stays in the
  // middle of a table that scrolls, until the list reaches its top or bottom.
  // A row chosen with the pointer is already where the user is looking, so it only comes into view.
  const pointerChoice = useRef(false);
  // On a phone the stack is the page: following the chosen row would pull the reader away from
  // the window they are stepping from (Log Details), so the table stays where it is.
  const phoneRows = useContext(RowLimitContext);
  const onPhone = phoneRows !== null;
  /** The row kept in the middle of the table, if any. */
  const centred = useRef<string | null>(null);
  // Where the mouse last was: the browser reports a "move" when rows scroll under a still pointer.
  const lastPointer = useRef<{ x: number; y: number } | null>(null);
  /**
   * What scrolls the rows: the table's own box, or else the window around it
   * (a floating window, or one held to a share of the screen), so the rule
   * holds wherever the table sits. Never the workspace.
   */
  const rowScroller = (): HTMLElement | null => {
    const own = wrap.current;
    if (!own || own.scrollHeight > own.clientHeight + 1) return own;
    const body = own.closest<HTMLElement>(".phx-window-body");
    for (let el = own.parentElement; el && body?.contains(el); el = el.parentElement) {
      const y = getComputedStyle(el).overflowY;
      if ((y === "auto" || y === "scroll") && el.scrollHeight > el.clientHeight + 1) return el;
    }
    return own;
  };
  const centre = (tr: HTMLElement) => {
    const scroller = rowScroller();
    if (!scroller) return;
    // Only the table's own box keeps its header in view while it scrolls.
    const head = scroller === wrap.current ? scroller.querySelector("thead")?.getBoundingClientRect().height ?? 0 : 0;
    const r = tr.getBoundingClientRect();
    const box = scroller.getBoundingClientRect();
    const middle = box.top + head + (scroller.clientHeight - head) / 2;
    scroller.scrollTop += r.top + r.height / 2 - middle;
  };
  // A selection whose row is not drawn yet (one remembered from before Home Assistant opened another page,
  // with the rows still loading) is brought into view once its row arrives.
  const unshown = useRef<string | null>(null);
  // On a phone a list scrolls inside its own box (see the height cap below): the chosen row comes into
  // view there, and the page itself stays where it is.
  const intoOwnBox = (tr: HTMLElement) => {
    const box = wrap.current;
    if (!box || box.scrollHeight <= box.clientHeight + 1) return;
    const head = box.querySelector("thead")?.getBoundingClientRect().height ?? 0;
    const r = tr.getBoundingClientRect();
    const b = box.getBoundingClientRect();
    if (r.top < b.top + head) box.scrollTop -= b.top + head - r.top;
    else if (r.bottom > b.top + box.clientHeight) box.scrollTop += r.bottom - (b.top + box.clientHeight);
  };
  useEffect(() => {
    if (!selectedKey) return;
    const tr = [...(body.current?.querySelectorAll<HTMLElement>("tr[data-row]") ?? [])].find((r) => r.dataset.row === selectedKey);
    if (onPhone) { if (tr) intoOwnBox(tr); return; }
    const scroller = rowScroller();
    const byPointer = pointerChoice.current;
    pointerChoice.current = false;
    unshown.current = tr ? null : selectedKey;
    if (!tr) return;
    centred.current = !byPointer && !!scroller && scroller.scrollHeight > scroller.clientHeight ? selectedKey : null;
    if (centred.current) centre(tr);
    else tr.scrollIntoView?.({ block: "nearest" });
  }, [selectedKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!unshown.current || unshown.current !== selectedKey || onPhone) return;
    const tr = [...(body.current?.querySelectorAll<HTMLElement>("tr[data-row]") ?? [])].find((r) => r.dataset.row === selectedKey);
    if (!tr) return;
    unshown.current = null;
    const scroller = rowScroller();
    centred.current = scroller && scroller.scrollHeight > scroller.clientHeight ? selectedKey : null;
    if (centred.current) centre(tr);
    else tr.scrollIntoView?.({ block: "nearest" });
  }, [rows]); // eslint-disable-line react-hooks/exhaustive-deps
  // The table can change height right after a choice (Log Details sizes itself to the record):
  // a centred row is centred again, until the user scrolls the list themselves.
  useEffect(() => {
    const scroller = wrap.current;
    if (!scroller) return;
    // A chosen row's detail stays within the visible width while a wide table scrolls sideways.
    const visibleWidth = () => {
      scroller.style.setProperty("--phx-table-visible", `${scroller.clientWidth}px`);
      setDrawn(scroller.clientWidth > 0);
    };
    visibleWidth();
    if (typeof ResizeObserver === "undefined") return;
    const again = () => {
      visibleWidth();
      const tr = centred.current ? [...(body.current?.querySelectorAll<HTMLElement>("tr[data-row]") ?? [])].find((r) => r.dataset.row === centred.current) : null;
      if (tr) centre(tr);
    };
    const observer = new ResizeObserver(again);
    observer.observe(scroller);
    const stop = () => { centred.current = null; };
    scroller.addEventListener("wheel", stop, { passive: true });
    scroller.addEventListener("touchstart", stop, { passive: true });
    return () => {
      observer.disconnect();
      scroller.removeEventListener("wheel", stop);
      scroller.removeEventListener("touchstart", stop);
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Rows: one tab stop (the chosen row, or the first); arrow keys move the choice.
  const focusKey = selectedKey && sorted.some((r) => rowKey(r) === selectedKey) ? selectedKey : sorted[0] ? rowKey(sorted[0]) : null;
  const choose = (row: Row, focus: boolean) => {
    onSelect?.(row, sorted);
    if (focus) [...(body.current?.querySelectorAll<HTMLElement>("tr[data-row]") ?? [])].find((tr) => tr.dataset.row === rowKey(row))?.focus({ preventScroll: true });
  };
  const rowKeys = (index: number) => (e: KeyboardEvent<HTMLTableRowElement>) => {
    if (e.target !== e.currentTarget) return;
    pointerChoice.current = false;
    // Moving with the keys: a row under a pointer that has not moved is not the user's choice.
    wrap.current?.setAttribute("data-keyboard", "");
    const next = e.key === "ArrowDown" ? index + 1 : e.key === "ArrowUp" ? index - 1 : e.key === "Home" ? 0 : e.key === "End" ? sorted.length - 1 : -2;
    const row = sorted[index];
    const key = rowKey(row);
    const holds = !!expand?.children(row)?.length;
    if (expand && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
      // Right opens a row that holds others; Left closes it, or from a row it holds goes back to it.
      e.preventDefault();
      const parent = parentOf.get(key);
      if (e.key === "ArrowRight" && holds && !expand.open.has(key)) expand.onToggle(key);
      else if (e.key === "ArrowLeft" && holds && expand.open.has(key)) expand.onToggle(key);
      else if (e.key === "ArrowLeft" && parent) choose(parent, true);
      return;
    }
    if (next >= 0 && next < sorted.length) {
      e.preventDefault();
      choose(sorted[next], true);
    } else if (e.key === " " && selection) {
      e.preventDefault();
      if (selection.selectable(sorted[index])) selection.onToggle(rowKey(sorted[index]));
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      choose(sorted[index], false);
    }
  };

  const visibleIds = visible.map((c) => c.id).join(" ");
  useLayoutEffect(() => {
    if (!fitColumns || !head.current || !body.current) return;
    const next: Record<string, number> = {};
    const offset = (selection ? 1 : 0) + (expand ? 1 : 0);
    const rowEls = [...body.current.querySelectorAll<HTMLTableRowElement>("tr[data-row]")].slice(0, FIT_ROWS);
    const range = document.createRange();
    visible.forEach((col, i) => {
      if (settings.widths?.[col.id] !== undefined) return;
      const text = head.current!.querySelector<HTMLElement>(`th[data-column="${col.id}"] .phx-th-text`);
      // No layout (hidden window, or a test without one): leave the column at its starting width.
      if (!text || text.scrollWidth <= 0) return;
      let need = text.scrollWidth + HEADER_EXTRA;
      for (const tr of rowEls) {
        const td = tr.children[i + offset];
        if (!td) continue;
        range.selectNodeContents(td);
        // Only the first characters of a long text count; the rest is cut off.
        const first = col.maxChars ? document.createTreeWalker(td, NodeFilter.SHOW_TEXT).nextNode() as Text | null : null;
        if (first && col.maxChars && first.length > col.maxChars) {
          range.setStart(first, 0);
          range.setEnd(first, col.maxChars);
        }
        need = Math.max(need, Math.ceil(range.getBoundingClientRect().width) + CELL_EXTRA);
      }
      const width = Math.max(MIN_COLUMN_WIDTH, Math.min(col.maxWidth ?? FIT_MAX, need));
      if (width > (fitted[col.id] ?? 0)) next[col.id] = width;
    });
    if (Object.keys(next).length) setFitted((prev) => ({ ...prev, ...next }));
  }, [fitColumns, drawn, rows, visibleIds, settings.widths, columns]); // eslint-disable-line react-hooks/exhaustive-deps

  // On a phone a list is at most one step of rows tall (ten) and scrolls inside itself, so rows added by
  // Load More never make its window taller. Measured, since rows holding chips or two lines are taller.
  useLayoutEffect(() => {
    const box = wrap.current;
    if (!box) return;
    if (!phoneRows) { box.style.removeProperty("--phx-rows-cap"); return; }
    const head = box.querySelector("thead")?.getBoundingClientRect().height ?? 0;
    const rowsHeight = [...(body.current?.children ?? [])].slice(0, phoneRows).reduce((sum, tr) => sum + tr.getBoundingClientRect().height, 0);
    // The box's own border and any sideways scroll bar sit inside its height too, and the last row's collapsed
    // border adds a pixel that the rows' own heights leave out, so ten rows never scroll by one pixel.
    const frame = box.offsetHeight - box.clientHeight;
    box.style.setProperty("--phx-rows-cap", `${Math.ceil(head + rowsHeight + frame) + 1}px`);
  });

  return (
    <div ref={wrap} className={`phx-table-wrap${drag ? " is-dragging" : ""}`}
      onPointerMove={(e) => {
        if (e.pointerType !== "mouse") return;
        const last = lastPointer.current;
        lastPointer.current = { x: e.clientX, y: e.clientY };
        if (last && last.x === e.clientX && last.y === e.clientY) return;
        e.currentTarget.removeAttribute("data-keyboard");
      }}>
      {/* A grid only where rows are chosen with the arrow keys; otherwise a plain table reads better. */}
      <table className="phx-table" role={onSelect ? (expand ? "treegrid" : "grid") : undefined} aria-label={label} style={{ minWidth: total }}>
        <colgroup>
          {expand && <col style={{ width: EXPAND_WIDTH }} />}
          {selection && <col style={{ width: PICK_WIDTH }} />}
          {visible.map((c, i) => <col key={c.id} style={fitColumns || i < visible.length - 1 ? { width: widthOf(c) } : undefined} />)}
          {fitColumns && <col />}
        </colgroup>
        <thead>
          <tr ref={head}>
            {expand && <th className="phx-table-expand" scope="col"><span className="sr-only">{t("table.expandColumn")}</span></th>}
            {selection && (
              <th className="phx-table-pick" scope="col">
                <input type="checkbox" checked={selection.all} aria-label={selection.allLabel} data-help={selection.allHelp}
                  ref={(el) => { if (el) el.indeterminate = !selection.all && sorted.some((r) => selection.picked.has(rowKey(r))); }}
                  onChange={selection.onToggleAll} />
              </th>
            )}
            {visible.map((col) => {
              const sorting = sort?.column === col.id ? sort.dir : null;
              return (
                <th key={col.id} data-column={col.id} className={drag?.id === col.id ? "is-dragged" : undefined}
                  aria-sort={col.sortValue ? (sorting === "asc" ? "ascending" : sorting === "desc" ? "descending" : "none") : undefined}
                  onContextMenu={(e) => { if (showMenu) showMenu(e, t("table.columnMenu", { column: col.label }), menuEntries(col)); }}>
                  <div className="phx-th">
                    <button type="button" className="phx-th-label" title={col.label} data-help={col.sortValue ? "help.columnSort" : "help.columnMove"}
                      onPointerDown={startDrag(col)} onKeyDown={headerKeys(col)}
                      onClick={() => { if (justDragged.current) { justDragged.current = false; return; } toggleSort(col); }}>
                      <span className="phx-th-text">{col.label}</span>
                      {sorting && <Icon name={sorting === "asc" ? "sortUp" : "sortDown"} size={13} />}
                    </button>
                    <MenuButton label={t("table.columnMenu", { column: col.label })} help="help.columnMenu" icon={<Icon name="more" size={14} />}
                      items={() => menuEntries(col)} className="phx-th-menu" />
                  </div>
                  <div className="phx-th-resize" role="separator" aria-orientation="vertical" tabIndex={0} data-help="help.columnResize"
                    aria-label={t("table.resizeColumn", { column: col.label })}
                    aria-valuenow={widthOf(col)} aria-valuemin={MIN_COLUMN_WIDTH} aria-valuemax={MAX_WIDTH}
                    onPointerDown={startResize(col)} onKeyDown={resizeKeys(col)} />
                </th>
              );
            })}
            {fitColumns && <th className="phx-th-fill" aria-hidden="true" />}
          </tr>
        </thead>
        <tbody ref={body}>
          {sorted.map((row, index) => {
            const key = rowKey(row);
            const selected = selectedKey === key;
            const shown = selected && detail ? detail(row) : null;
            const holds = !!expand?.children(row)?.length;
            const isOpen = holds && !!expand?.open.has(key);
            const child = parentOf.has(key);
            return (
              <Fragment key={key}>
                <tr data-row={key}
                  className={`${rowClass?.(row) ?? ""}${selected ? " is-selected" : ""}${child ? " is-child" : ""}`.trim() || undefined}
                  aria-selected={onSelect ? selected : undefined}
                  aria-level={expand && onSelect ? (child ? 2 : 1) : undefined}
                  aria-expanded={expand && onSelect && holds ? isOpen : undefined}
                  aria-label={rowLabel?.(row)}
                  data-help={onSelect ? rowHelp ?? "help.tableRow" : undefined}
                  tabIndex={onSelect ? (key === focusKey ? 0 : -1) : undefined}
                  onClick={onSelect ? () => { pointerChoice.current = true; choose(row, false); } : undefined}
                  onKeyDown={onSelect ? rowKeys(index) : undefined}>
                  {expand && (
                    // Opening stays apart from choosing: a click on the button never picks the row for review.
                    <td className="phx-table-expand" onClick={(e) => e.stopPropagation()}>
                      {holds && (
                        <button type="button" className="phx-table-expander" tabIndex={-1} aria-expanded={isOpen}
                          aria-label={expand.label(row, isOpen)} title={expand.label(row, isOpen)} data-help={expand.help}
                          onClick={() => expand.onToggle(key)}>
                          <Icon name={isOpen ? "expand" : "folded"} size={16} />
                        </button>
                      )}
                    </td>
                  )}
                  {selection && (
                    // Ticking stays apart from choosing: a click on the box never picks the row for review.
                    <td className="phx-table-pick" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" tabIndex={-1} checked={selection.picked.has(key)} disabled={!selection.selectable(row)} data-help={selection.help}
                        aria-label={selection.label(row)} onChange={() => selection.onToggle(key)} />
                    </td>
                  )}
                  {visible.map((col, i) => (
                    <td key={col.id} className={[col.className, child && i === 0 ? "phx-td-indent" : ""].filter(Boolean).join(" ") || undefined}
                      title={col.title?.(row)}>{col.cell(row)}</td>
                  ))}
                  {fitColumns && <td className="phx-td-fill" aria-hidden="true" />}
                </tr>
                {shown && (
                  <tr className="phx-table-detail" data-detail-for={key}>
                    <td colSpan={visible.length + (selection ? 1 : 0) + (expand ? 1 : 0) + (fitColumns ? 1 : 0)}>{shown}</td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
      {!rows.length && empty && <div className="phx-table-empty">{empty}</div>}
      {drag && <div className="phx-table-drop" style={{ left: drag.marker }} aria-hidden="true" />}
    </div>
  );
}
