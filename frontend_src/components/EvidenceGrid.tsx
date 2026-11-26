/**
 * A list in Finding Details as a grid that scrolls inside itself: rows of two or more cells, with column
 * headers when the columns need naming (a chart's daily levels) and none when the cells explain
 * themselves (a run and its time). Where the window has room left, the grid takes it and shows as many
 * rows as fit, so the window itself keeps still; it never shrinks below a few rows.
 */

import type { ReactNode } from "react";

/** The rows a grid keeps in view however little room the window has left. */
const KEPT_ROWS = 4;

export function EvidenceGrid({ rows, label, headers, labelled = false, className = "" }: {
  rows: ReactNode[][];
  /** Accessible name of the grid. */
  label: string;
  /** Column headers, held in view while the rows scroll; none when the cells name themselves. */
  headers?: string[];
  /** The first column labels the rest of its row, so it is drawn quieter. */
  labelled?: boolean;
  className?: string;
}) {
  const columns = headers?.length ?? rows[0]?.length ?? 2;
  // However little room the window has left, a few rows stay in view; past that the window scrolls instead.
  const kept = Math.min(rows.length, KEPT_ROWS) + (headers ? 1 : 0);
  return (
    <div className={["phx-health-grid", labelled ? "is-labelled" : "", className].filter(Boolean).join(" ")}
      style={{ gridTemplateColumns: columns > 1 ? `repeat(${columns - 1}, max-content) 1fr` : "1fr",
        minHeight: `calc(${kept} * 2.1em + 2px)` }}
      role="table" aria-label={label} tabIndex={0} data-help="help.healthEvidenceList">
      {headers && (
        <div className="phx-health-grid-row phx-health-grid-head" role="row">
          {headers.map((header) => <span key={header} role="columnheader">{header}</span>)}
        </div>
      )}
      {rows.map((cells, i) => (
        <div key={i} className="phx-health-grid-row" role="row">
          {cells.map((cell, j) => <span key={j} role="cell">{cell}</span>)}
        </div>
      ))}
    </div>
  );
}
