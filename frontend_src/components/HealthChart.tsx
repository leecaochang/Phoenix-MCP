/**
 * A battery's daily level with its min-max band, the fitted trend projected to
 * the empty level, the empty threshold and replacement days, drawn in SVG with
 * Phoenix's own colour tokens so it follows every theme. One series, so no
 * legend box; the heading names it. Hover or arrow keys move a crosshair with
 * the day's values, and a table view carries the same data as text.
 */

import { useId, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { localeNumber, t } from "../i18n";
import { localePercent } from "../i18n/format";
import type { HealthSeries } from "../types";
import { formatDate } from "../utils";
import { healthDuration } from "../utils/health_duration";
import { Icon } from "../ui/Icon";
import { EvidenceGrid, sortedBy } from "./EvidenceGrid";
import { useChartTable } from "./HealthHistoryChart";

const WIDTH = 560;
const HEIGHT = 200;
const PAD = { top: 12, right: 16, bottom: 28, left: 40 };
const PLOT_W = WIDTH - PAD.left - PAD.right;
const PLOT_H = HEIGHT - PAD.top - PAD.bottom;

interface Point { at: number; mean: number; min: number; max: number }

export function HealthChart({ series, wide = false, onToggleWide }: {
  series: HealthSeries;
  /** Drawn across the whole window rather than beside the finding's text. */
  wide?: boolean;
  /** A click, Enter or Space on the chart widens it, or puts it back beside the text. */
  onToggleWide?: () => void;
}) {
  const id = useId();
  const svgRef = useRef<SVGSVGElement>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const [tableOpen, setTableOpen] = useState(false);
  const points: Point[] = useMemo(() => series.points
    .filter((p) => p.mean != null)
    .map((p) => ({ at: Date.parse(p.t), mean: p.mean as number, min: p.min ?? (p.mean as number), max: p.max ?? (p.mean as number) }))
    .filter((p) => Number.isFinite(p.at)), [series.points]);
  const projection = series.projection.map((p) => ({ at: Date.parse(p.t), level: p.level })).filter((p) => Number.isFinite(p.at));
  const table = useChartTable(tableOpen, series, () => ({
    headers: [t("health.chartDay"), t("health.chartMean"), t("health.chartMin"), t("health.chartMax")],
    rows: [...points].reverse().map((p) => [sortedBy(formatDate(new Date(p.at).toISOString()), p.at),
      sortedBy(localePercent(Math.round(p.mean)), p.mean), sortedBy(localePercent(Math.round(p.min)), p.min),
      sortedBy(localePercent(Math.round(p.max)), p.max)]),
  }));
  if (points.length < 2) return <p className="audit-empty">{t("health.chartNoData")}</p>;

  const start = points[0].at;
  const end = Math.max(points[points.length - 1].at, ...projection.map((p) => p.at));
  const x = (at: number) => PAD.left + ((at - start) / Math.max(end - start, 1)) * PLOT_W;
  const y = (level: number) => PAD.top + (1 - Math.min(Math.max(level, 0), 100) / 100) * PLOT_H;
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(p.at).toFixed(1)},${y(p.mean).toFixed(1)}`).join(" ");
  const band = [...points.map((p) => `${x(p.at).toFixed(1)},${y(p.max).toFixed(1)}`),
    ...[...points].reverse().map((p) => `${x(p.at).toFixed(1)},${y(p.min).toFixed(1)}`)].join(" ");
  const empty = series.empty_level ?? 10;
  const last = points[points.length - 1];
  const shown = focus === null ? null : points[focus];

  const nearest = (clientX: number) => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect?.width) return null;
    const at = start + ((clientX - rect.left) / rect.width * WIDTH - PAD.left) / PLOT_W * (end - start);
    let best = 0;
    points.forEach((p, i) => { if (Math.abs(p.at - at) < Math.abs(points[best].at - at)) best = i; });
    return best;
  };
  const onMove = (e: MouseEvent<SVGSVGElement>) => setFocus(nearest(e.clientX));
  const onKey = (e: KeyboardEvent<SVGSVGElement>) => {
    if ((e.key === "Enter" || e.key === " ") && onToggleWide) {
      e.preventDefault();
      onToggleWide();
      return;
    }
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const step = e.key === "ArrowLeft" ? -1 : 1;
    // The first Left lands on the newest point and the first Right on the oldest.
    setFocus((current) => current === null ? (step < 0 ? points.length - 1 : 0)
      : Math.min(Math.max(current + step, 0), points.length - 1));
  };
  const reading = shown && [formatDate(new Date(shown.at).toISOString()),
    t("health.chartPoint", { mean: localeNumber(Math.round(shown.mean)), min: localeNumber(Math.round(shown.min)), max: localeNumber(Math.round(shown.max)) })];
  const summary = series.days_to_empty != null
    ? t("health.chartSummaryDays", { level: localeNumber(Math.round(last.mean)), duration: healthDuration(series.days_to_empty * 24), empty: localeNumber(empty) })
    : t("health.chartSummary", { level: localeNumber(Math.round(last.mean)) });

  return (
    <figure className="phx-health-chart">
      <figcaption className="phx-health-chart-title" id={`${id}-title`}>{t("health.chartTitle")}</figcaption>
      <p className="phx-health-chart-summary" id={`${id}-summary`}>{summary}</p>
      <div className="phx-health-chart-plot">
        {/* A plot that widens is a button that says whether it is wide; the arrow keys read its points. */}
        <svg ref={svgRef} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role={onToggleWide ? "button" : "img"} tabIndex={0}
          aria-labelledby={`${id}-title`} aria-describedby={`${id}-summary`} aria-keyshortcuts="ArrowLeft ArrowRight"
          aria-expanded={onToggleWide ? wide : undefined}
          className={onToggleWide ? (wide ? "is-wide" : "is-narrow") : undefined}
          data-help={onToggleWide ? (wide ? "help.healthChartNarrow" : "help.healthChartWide") : undefined}
          onClick={onToggleWide} onMouseMove={onMove} onMouseLeave={() => setFocus(null)} onKeyDown={onKey} onBlur={() => setFocus(null)}>
          {[0, 25, 50, 75, 100].map((level) => (
            <g key={level}>
              <line className="phx-chart-grid" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(level)} y2={y(level)} />
              <text className="phx-chart-axis" x={PAD.left - 6} y={y(level) + 4} textAnchor="end">{localePercent(level)}</text>
            </g>
          ))}
          <text className="phx-chart-axis" x={PAD.left} y={HEIGHT - 8}>{formatDate(new Date(start).toISOString())}</text>
          <text className="phx-chart-axis" x={WIDTH - PAD.right} y={HEIGHT - 8} textAnchor="end">{formatDate(new Date(end).toISOString())}</text>
          <line className="phx-chart-threshold" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(empty)} y2={y(empty)} />
          <text className="phx-chart-axis" x={WIDTH - PAD.right} y={y(empty) - 4} textAnchor="end">{t("health.chartEmpty", { level: localeNumber(empty) })}</text>
          <polygon className="phx-chart-band" points={band} />
          <path className="phx-chart-line" d={line} />
          {projection.length === 2 && (
            <line className="phx-chart-projection" x1={x(projection[0].at)} y1={y(projection[0].level)}
              x2={x(projection[1].at)} y2={y(projection[1].level)} />
          )}
          {(series.replacements ?? []).map((when) => {
            const at = Date.parse(when);
            return Number.isFinite(at) ? <line key={when} className="phx-chart-marker" x1={x(at)} x2={x(at)} y1={PAD.top} y2={HEIGHT - PAD.bottom} /> : null;
          })}
          {shown && (
            <g>
              <line className="phx-chart-crosshair" x1={x(shown.at)} x2={x(shown.at)} y1={PAD.top} y2={HEIGHT - PAD.bottom} />
              <circle className="phx-chart-dot" cx={x(shown.at)} cy={y(shown.mean)} r={4} />
            </g>
          )}
        </svg>
        {shown && reading && (
          // In the right half the tip opens to the left of the point, in the left half to its right, so it stays in view.
          <div className="phx-chart-tooltip" aria-hidden="true"
            style={{ left: `${(x(shown.at) / WIDTH) * 100}%`, transform: x(shown.at) > WIDTH / 2 ? "translateX(calc(-100% - 8px))" : "translateX(8px)" }}>
            <strong>{reading[0]}</strong>
            <span>{reading[1]}</span>
          </div>
        )}
        {/* Mounted all along, so the first point reached is heard too. */}
        <span className="sr-only" role="status">{reading ? reading.join(t("common.listSeparator")) : ""}</span>
      </div>
      {/* A button and a panel rather than <details>, whose contents cannot shrink: the table takes the room
          its window has left and scrolls, never growing the window. */}
      <div className={`phx-health-chart-table${tableOpen ? " is-open" : ""}`}>
        <button type="button" className="phx-health-chart-toggle" aria-expanded={tableOpen} data-help="help.healthChartTable"
          onClick={() => setTableOpen((open) => !open)}>
          <Icon name={tableOpen ? "expand" : "folded"} size={14} />
          {t("health.chartTable")}
        </button>
        {table && <EvidenceGrid id="battery" label={t("health.chartTable")} className="is-numeric" headers={table.headers} rows={table.rows} />}
      </div>
    </figure>
  );
}
