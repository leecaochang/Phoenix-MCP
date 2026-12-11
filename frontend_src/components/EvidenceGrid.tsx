/**
 * A list in Finding Details as the panel's own table (ConfigTable): its columns can be moved, resized,
 * hidden and sorted like any other list's, and each table keeps its layout under its own id. A column is
 * never narrower than its header or its contents up to FULL_WIDTH, so names and values show whole; in a
 * wide window it may grow past that to its share of the width, a share in proportion to how long its text
 * runs. A window too narrow for every column scrolls the table sideways instead of cutting text short, and
 * only a cell longer than both shows the rest on hover. A cell can carry the value it sorts by (a time, a
 * number) when its text would sort wrongly.
 */

import { isValidElement, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ConfigTable, type Column } from "../ui/table/ConfigTable";
import { MIN_COLUMN_WIDTH } from "../ui/table/settings";

/** A cell with the value it sorts by, when its shown text would not sort right (a formatted time). */
export interface SortedCell { value: ReactNode; sort: string | number }
export type GridCell = ReactNode | SortedCell;

/** A cell shown as it is but sorted by another value. */
export function sortedBy(value: ReactNode, sort: string | number): SortedCell {
  return { value, sort };
}

function isSorted(cell: GridCell): cell is SortedCell {
  return typeof cell === "object" && cell !== null && !isValidElement(cell) && !Array.isArray(cell) && "sort" in cell;
}

interface GridRow { key: string; cells: GridCell[] }
const keyOf = (row: GridRow): string => row.key;

/** Room for the table's borders and a scrollbar, taken off the width before it is shared out. */
const EDGE = 16;
/** Characters a column's share counts at most, so one very long cell doesn't take the whole width. */
const MAX_CHARS = 60;
/** Contents up to this wide always show whole, as in the panel's other tables, however narrow the window. */
const FULL_WIDTH = 240;

/** A cell's text as far as it can be told: its own text or number, or the text it sorts by. */
function cellText(cell: GridCell): string {
  if (isSorted(cell)) return typeof cell.value === "string" || typeof cell.value === "number" ? String(cell.value) : String(cell.sort);
  return typeof cell === "string" || typeof cell === "number" ? String(cell) : "";
}

export function EvidenceGrid({ id, rows, label, headers, labelled = false, className = "" }: {
  /** Where the table keeps its column layout, under the Health evidence tables. */
  id: string;
  rows: GridCell[][];
  /** Accessible name of the table. */
  label: string;
  /** Column headers; a one-column list is headed by its label when none are given. */
  headers?: string[];
  /** The first column labels the rest of its row, so it is drawn quieter. */
  labelled?: boolean;
  /** "is-numeric" sets every column after the first to the right, in tabular figures. */
  className?: string;
}) {
  const wrap = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  const count = headers?.length ?? rows[0]?.length ?? 1;
  const numeric = className.split(" ").includes("is-numeric");
  // Each column fits its header and contents up to FULL_WIDTH, or up to its share of a wide window, in proportion
  // to its longest text (header included); spare width stays at the end.
  const weights = useMemo(() => Array.from({ length: count }, (_, j) => Math.min(MAX_CHARS, Math.max(
    (headers?.[j] ?? label).length, ...rows.map((cells) => cellText(cells[j]).length), 4))), [count, headers, label, rows]);
  const total = weights.reduce((sum, w) => sum + w, 0);
  const shares = width > 0 ? weights.map((w) => Math.max(MIN_COLUMN_WIDTH, Math.floor(((width - EDGE) * w) / total))) : null;
  const columns: Column<GridRow>[] = useMemo(() => Array.from({ length: count }, (_, j): Column<GridRow> => {
    const text = (row: GridRow) => {
      const cell = row.cells[j];
      const shown = isSorted(cell) ? cell.value : cell;
      return typeof shown === "string" || typeof shown === "number" ? String(shown) : undefined;
    };
    // Sortable when every cell has a value to sort by: its own text or number, or the one it carries.
    const sortable = rows.every((cells) => isSorted(cells[j]) || typeof cells[j] === "string" || typeof cells[j] === "number");
    return {
      id: `c${j}`,
      label: headers?.[j] ?? label,
      cell: (row) => { const cell = row.cells[j]; return isSorted(cell) ? cell.value : cell; },
      sortValue: sortable ? (row) => { const cell = row.cells[j]; return isSorted(cell) ? cell.sort : (cell as string | number); } : undefined,
      title: text,
      maxWidth: Math.max(FULL_WIDTH, shares?.[j] ?? 0),
      className: [labelled && j === 0 ? "is-label" : "", numeric && j > 0 ? "is-numeric" : ""].filter(Boolean).join(" ") || undefined,
    };
  }), [count, headers, label, labelled, numeric, rows, shares?.join()]); // eslint-disable-line react-hooks/exhaustive-deps
  const gridRows = useMemo(() => rows.map((cells, i) => ({ key: String(i), cells })), [rows]);
  return (
    <div ref={wrap} className="phx-health-grid" data-help="help.healthEvidenceList">
      <ConfigTable id={`healthEvidence.${id}`} label={label} columns={columns} rows={gridRows} rowKey={keyOf} />
    </div>
  );
}
