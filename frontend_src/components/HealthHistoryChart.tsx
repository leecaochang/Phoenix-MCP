/**
 * The history behind a finding that is not a battery's: a sensor's readings, a device's offline spells,
 * or an entity's state rows per hour, drawn in SVG with Phoenix's own colour tokens like the battery
 * chart. Each has one series, so the heading names it and no legend is needed. Hover or the arrow keys
 * move a crosshair with that point's values; Enter, Space or a click widens the chart; and a table
 * view carries the same data as text.
 */

import { useId, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from "react";
import { displayedLanguage, localeNumber, t, tn } from "../i18n";
import { formatSignature, localeClock, localeCount, localeDayStarts, localeDuration, localeMonthDay, localePercent } from "../i18n/format";
import type { HealthSeries } from "../types";
import { formatDate, formatDateTime } from "../utils";
import { Icon } from "../ui/Icon";
import { EvidenceGrid, sortedBy, type GridCell } from "./EvidenceGrid";

const WIDTH = 560;
const HEIGHT = 200;
const PAD = { top: 12, right: 16, bottom: 28, left: 52 };
const PLOT_W = WIDTH - PAD.left - PAD.right;
/** An offline spell narrower than this still shows: a drop-out of a minute in two weeks is a sliver. */
const MIN_SPELL_PX = 2;
/** How far beside a bar the pointer still picks it, in chart units; farther, nothing is picked. */
const HIT_SLACK_PX = 6;
const HOUR_MS = 3_600_000;

interface Focus { x: number; y: number | null; title: string; lines: string[] }

/** A reading rounded for reading, with its unit; a percent is written as the reader's locale writes one. */
function valueText(value: number, unit?: string | null): string {
  const shown = localeNumber(Math.round(value * 100) / 100);
  // The locale's whole percentage, with this number in the place of its digit, keeps any decimals.
  if (unit === "%") return localePercent(0).replace(/\p{Nd}+/u, shown);
  return unit ? `${shown} ${unit}` : shown;
}

/** How long, in the reader's own words for minutes, hours or days. */
export function durationText(ms: number): string {
  if (ms < HOUR_MS) return localeDuration(Math.max(1, Math.round(ms / 60_000)), "minute");
  if (ms < 48 * HOUR_MS) return localeDuration(Math.round(ms / HOUR_MS * 10) / 10, "hour");
  return localeDuration(Math.round(ms / (24 * HOUR_MS) * 10) / 10, "day");
}

/** Round steps from at or below low to at or above high, for the value axis. */
export function ticks(low: number, high: number): number[] {
  const span = high - low || Math.abs(high) || 1;
  const raw = span / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
  const first = Math.floor(low / step) * step;
  // The step's own decimals: multiplying by a step such as 0.2 leaves 0.6000000000000001.
  const digits = Math.min(Math.max(1 - Math.floor(Math.log10(raw)), 0), 100);
  const out: number[] = [];
  // Up to the first step at or above the highest value, so every value sits inside the axis.
  for (let v = first; out.length < 12; v += step) {
    out.push(Number((Math.round(v / step) * step).toFixed(digits)));
    if (v >= high - step * 0.001) break;
  }
  return out;
}

export interface ChartTable { headers: string[]; rows: GridCell[][] }

/** A chart's table view, written only while it is open and once per series, so moving the crosshair leaves it alone. */
export function useChartTable(open: boolean, series: HealthSeries, build: () => ChartTable): ChartTable | null {
  const locale = `${displayedLanguage()}|${formatSignature()}`;
  return useMemo(() => (open ? build() : null), [open, series, locale]); // eslint-disable-line react-hooks/exhaustive-deps -- build reads nothing else that changes
}

/** The frame every history chart shares: title, summary, the plot with its tooltip, and the table view. */
function ChartFrame({ title, summary, height, focus, wide, onToggleWide, onMove, onLeave, onStep, children, series, tableId, buildTable }: {
  title: string; summary: string; height: number; focus: Focus | null; wide: boolean; onToggleWide?: () => void;
  onMove: (svgX: number, svgY: number) => void; onLeave: () => void; onStep: (step: number) => void; children: ReactNode;
  series: HealthSeries; tableId: string; buildTable: () => ChartTable;
}) {
  const id = useId();
  const svgRef = useRef<SVGSVGElement>(null);
  const [tableOpen, setTableOpen] = useState(false);
  const table = useChartTable(tableOpen, series, buildTable);
  const move = (e: MouseEvent<SVGSVGElement>) => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (rect && rect.width && rect.height) onMove((e.clientX - rect.left) / rect.width * WIDTH, (e.clientY - rect.top) / rect.height * height);
  };
  const key = (e: KeyboardEvent<SVGSVGElement>) => {
    if ((e.key === "Enter" || e.key === " ") && onToggleWide) {
      e.preventDefault();
      onToggleWide();
    } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      onStep(e.key === "ArrowLeft" ? -1 : 1);
    }
  };
  return (
    <figure className="phx-health-chart">
      <figcaption className="phx-health-chart-title" id={`${id}-title`}>{title}</figcaption>
      <p className="phx-health-chart-summary" id={`${id}-summary`}>{summary}</p>
      <div className="phx-health-chart-plot">
        {/* A plot that widens is a button that says whether it is wide; the arrow keys read its points. */}
        <svg ref={svgRef} viewBox={`0 0 ${WIDTH} ${height}`} role={onToggleWide ? "button" : "img"} tabIndex={0}
          aria-labelledby={`${id}-title`} aria-describedby={`${id}-summary`} aria-keyshortcuts="ArrowLeft ArrowRight"
          aria-expanded={onToggleWide ? wide : undefined}
          className={onToggleWide ? (wide ? "is-wide" : "is-narrow") : undefined}
          data-help={onToggleWide ? (wide ? "help.healthChartNarrow" : "help.healthChartWide") : undefined}
          onClick={onToggleWide} onMouseMove={move} onMouseLeave={onLeave} onKeyDown={key} onBlur={onLeave}>
          {children}
          {focus && (
            <g>
              <line className="phx-chart-crosshair" x1={focus.x} x2={focus.x} y1={PAD.top} y2={height - PAD.bottom} />
              {focus.y !== null && <circle className="phx-chart-dot" cx={focus.x} cy={focus.y} r={4} />}
            </g>
          )}
        </svg>
        {focus && (
          // In the right half the tip opens to the left of the point, in the left half to its right, so it stays in view.
          <div className="phx-chart-tooltip" aria-hidden="true"
            style={{ left: `${(focus.x / WIDTH) * 100}%`, transform: focus.x > WIDTH / 2 ? "translateX(calc(-100% - 8px))" : "translateX(8px)" }}>
            <strong>{focus.title}</strong>
            {focus.lines.map((line) => <span key={line}>{line}</span>)}
          </div>
        )}
        {/* Mounted all along, so the first point reached is heard too. */}
        <span className="sr-only" role="status">{focus ? [focus.title, ...focus.lines].join(t("common.listSeparator")) : ""}</span>
      </div>
      <div className={`phx-health-chart-table${tableOpen ? " is-open" : ""}`}>
        <button type="button" className="phx-health-chart-toggle" aria-expanded={tableOpen} data-help="help.healthChartTable"
          onClick={() => setTableOpen((open) => !open)}>
          <Icon name={tableOpen ? "expand" : "folded"} size={14} />
          {t("health.chartTable")}
        </button>
        {table && (table.rows.length
          ? <EvidenceGrid id={tableId} label={t("health.chartTable")} className="is-numeric" headers={table.headers} rows={table.rows} />
          : <p className="audit-empty">{t("health.chartNoRows")}</p>)}
      </div>
    </figure>
  );
}

/** The focused index: the one nearest the pointer, or the next one along for the arrow keys. The first
 * Left lands on the newest point and the first Right on the oldest. */
function useCursor(length: number) {
  const [index, setIndex] = useState<number | null>(null);
  const step = (by: number) => setIndex((current) => current === null ? (by < 0 ? length - 1 : 0)
    : Math.min(Math.max(current + by, 0), length - 1));
  return { index: index !== null && index < length ? index : null, setIndex, step };
}

interface ReadingPoint { at: number; value: number | null; min: number | null; max: number | null }

/** A sensor's readings: as recorded, holding each value until the next, or hourly with a min-max band. */
function ReadingChart({ series, wide, onToggleWide }: { series: HealthSeries; wide: boolean; onToggleWide?: () => void }) {
  const points: ReadingPoint[] = useMemo(() => series.points
    .map((p) => ({ at: Date.parse(p.t), value: p.value ?? null, min: p.min ?? null, max: p.max ?? null }))
    .filter((p) => Number.isFinite(p.at)), [series.points]);
  const known = points.filter((p): p is ReadingPoint & { value: number } => p.value !== null);
  const cursor = useCursor(known.length);
  if (known.length < 1 || points.length < 2) return <p className="audit-empty">{t("health.chartNoReadings")}</p>;
  const unit = series.unit ?? null;
  const hourly = points.some((p) => p.min !== null);
  const limits = series.limits ?? {};
  const values = [...known.map((p) => p.value), ...known.map((p) => p.min ?? p.value), ...known.map((p) => p.max ?? p.value)];
  const limitValues = [limits.low, limits.high].filter((v): v is number => typeof v === "number");
  const axis = ticks(Math.min(...values, ...limitValues), Math.max(...values, ...limitValues));
  const low = axis[0];
  const high = axis[axis.length - 1] > low ? axis[axis.length - 1] : low + 1;
  const start = points[0].at;
  const end = points[points.length - 1].at;
  const x = (at: number) => PAD.left + ((at - start) / Math.max(end - start, 1)) * PLOT_W;
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const y = (value: number) => PAD.top + (1 - (value - low) / (high - low)) * plotH;
  // Recorded values hold until the next one, so the line steps; an hourly mean is joined point to point.
  let path = "";
  points.forEach((p, i) => {
    if (p.value === null) return;
    const previous = points[i - 1];
    path += !previous || previous.value === null ? `M${x(p.at).toFixed(1)},${y(p.value).toFixed(1)}`
      : hourly ? `L${x(p.at).toFixed(1)},${y(p.value).toFixed(1)}` : `H${x(p.at).toFixed(1)}V${y(p.value).toFixed(1)}`;
  });
  const banded = known.filter((p) => p.min !== null && p.max !== null);
  const band = banded.length > 1 ? [...banded.map((p) => `${x(p.at).toFixed(1)},${y(p.max as number).toFixed(1)}`),
    ...[...banded].reverse().map((p) => `${x(p.at).toFixed(1)},${y(p.min as number).toFixed(1)}`)].join(" ") : null;
  const last = known[known.length - 1];
  const shown = cursor.index === null ? null : known[cursor.index];
  const days = Math.max(1, Math.round((end - start) / (24 * HOUR_MS)));
  const range = (p: ReadingPoint & { value: number }) => p.min !== null && p.max !== null && p.min !== p.max
    ? [t("health.chartReadingRange", { min: valueText(p.min, unit), max: valueText(p.max, unit) })] : [];
  return (
    <ChartFrame title={t("health.chartReadingTitle", { days: localeNumber(days) })}
      summary={Math.min(...values) === Math.max(...values) ? t("health.chartReadingFlat", { value: valueText(last.value, unit) })
        : t("health.chartReadingSummary", { value: valueText(last.value, unit), low: valueText(Math.min(...values), unit), high: valueText(Math.max(...values), unit) })}
      height={HEIGHT} wide={wide} onToggleWide={onToggleWide}
      focus={shown ? { x: x(shown.at), y: y(shown.value), title: formatDateTime(new Date(shown.at).toISOString()), lines: [valueText(shown.value, unit), ...range(shown)] } : null}
      onMove={(svgX) => {
        let best = 0;
        known.forEach((p, i) => { if (Math.abs(x(p.at) - svgX) < Math.abs(x(known[best].at) - svgX)) best = i; });
        cursor.setIndex(best);
      }}
      onLeave={() => cursor.setIndex(null)} onStep={cursor.step}
      series={series} tableId={hourly ? "readingsHourly" : "readings"}
      buildTable={() => ({
        headers: hourly ? [t("health.chartTime"), t("health.chartMean"), t("health.chartMin"), t("health.chartMax")] : [t("health.chartTime"), t("health.chartReading")],
        rows: [...known].reverse().map((p) => {
          const when = sortedBy(formatDateTime(new Date(p.at).toISOString()), p.at);
          const value = (v: number) => sortedBy(valueText(v, unit), v);
          return hourly ? [when, value(p.value), value(p.min ?? p.value), value(p.max ?? p.value)] : [when, value(p.value)];
        }),
      })}>
      {axis.map((value) => (
        <g key={value}>
          <line className="phx-chart-grid" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(value)} y2={y(value)} />
          <text className="phx-chart-axis" x={PAD.left - 6} y={y(value) + 4} textAnchor="end">{localeNumber(value)}</text>
        </g>
      ))}
      <text className="phx-chart-axis" x={PAD.left} y={HEIGHT - 8}>{formatDate(new Date(start).toISOString())}</text>
      <text className="phx-chart-axis" x={WIDTH - PAD.right} y={HEIGHT - 8} textAnchor="end">{formatDate(new Date(end).toISOString())}</text>
      {limitValues.map((value) => (
        <g key={`limit-${value}`}>
          <line className="phx-chart-threshold" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(value)} y2={y(value)} />
          <text className="phx-chart-axis" x={WIDTH - PAD.right} y={y(value) - 4} textAnchor="end">
            {t(value === limits.high ? "health.chartHighestPossible" : "health.chartLowestPossible", { value: valueText(value, unit) })}
          </text>
        </g>
      ))}
      {band && <polygon className="phx-chart-band" points={band} />}
      <path className="phx-chart-line" d={path} />
    </ChartFrame>
  );
}

/** An offline spell; counted when it is one of the drop-outs its finding states, as its scan counted them. */
interface Spell { start: number; end: number; ongoing: boolean; counted: boolean }

const DAY_MS = 24 * HOUR_MS;
const PLAIN_NOON = Date.UTC(2000, 0, 15, 12);

/** One offline spell's part on one day's row: a spell over midnight is two bars, each its own to point at. */
interface Bar { spell: Spell; row: number; from: number; to: number }

/**
 * A device's days, one row each with the time of day across, every offline spell marked where it fell:
 * a drop-out at the same hour each night lines up down the rows. The pointer and the arrow keys pick one
 * bar at a time, the one under the pointer or else the nearest on its row, and its spell is described.
 */
function AvailabilityChart({ series, wide, onToggleWide }: { series: HealthSeries; wide: boolean; onToggleWide?: () => void }) {
  const start = Date.parse(series.start ?? "");
  const end = Date.parse(series.end ?? "");
  const valid = Number.isFinite(start) && Number.isFinite(end) && end > start;
  const spells: Spell[] = useMemo(() => (series.spells ?? [])
    .map((s) => ({ start: Date.parse(s.start), end: s.end ? Date.parse(s.end) : end, ongoing: !s.end, counted: !!s.counted }))
    .filter((s) => Number.isFinite(s.start) && Number.isFinite(s.end)), [series.spells, end]);
  // One row a day, in the time zone the row's label and the times beside it use.
  const zone = formatSignature();
  const rows = useMemo(() => (valid ? localeDayStarts(start, end, 40) : []), [valid, start, end, zone]); // eslint-disable-line react-hooks/exhaustive-deps
  const rowEnd = (i: number) => (i + 1 < rows.length ? rows[i + 1] : rows[i] + DAY_MS);
  // Midnight of a day with no clock change, from which the axis counts its hours in that same zone.
  const plainDay = localeDayStarts(PLAIN_NOON, PLAIN_NOON + 1, 1)[0];
  // Each spell's part on each row, top row first and left to right, the order the arrow keys step in.
  const bars: Bar[] = useMemo(() => spells.flatMap((spell) => rows.flatMap((midnight, row) => {
    const next = row + 1 < rows.length ? rows[row + 1] : midnight + DAY_MS;
    const from = Math.max(spell.start, midnight);
    const to = Math.min(spell.end, next);
    return to > from || (from === to && spell.start === spell.end && spell.start >= midnight && spell.start < next)
      ? [{ spell, row, from, to }] : [];
  })).sort((p, q) => p.row - q.row || p.from - q.from), [spells, rows]);
  const cursor = useCursor(bars.length);
  if (!valid) return <p className="audit-empty">{t("health.chartNoReadings")}</p>;
  const top = PAD.top;
  const rowH = (HEIGHT - PAD.bottom - top) / rows.length;
  // A day of 23 or 25 hours (a clock change) still spans the row.
  const x = (at: number, i: number) => PAD.left + Math.min(Math.max((at - rows[i]) / (rowEnd(i) - rows[i]), 0), 1) * PLOT_W;
  const y = (i: number) => top + i * rowH;
  const left = (bar: Bar) => x(bar.from, bar.row);
  const width = (bar: Bar) => Math.max(MIN_SPELL_PX, x(bar.to, bar.row) - left(bar));
  const days = Math.round((end - start) / DAY_MS);
  const total = spells.reduce((sum, s) => sum + (s.end - s.start), 0);
  // A drop-out finding states how many short spells its scan counted, in the week before the scan; the chart
  // reaches further back and up to now, so it says that same number and draws those spells darker.
  const counted = spells.filter((s) => s.counted).length;
  const shown = cursor.index === null ? null : bars[cursor.index];
  // A spell already under way where the chart starts began earlier: its length is only the least it can be.
  // An entity made where the chart starts began there: nothing came before it.
  const before = (s: Spell) => s.start <= start && series.new !== true;
  const lasted = (s: Spell) => (before(s) ? t("health.durationAtLeast", { duration: durationText(s.end - s.start) }) : durationText(s.end - s.start));
  const wentOffline = (s: Spell) => (before(s) ? t("health.chartBefore", { time: formatDateTime(new Date(s.start).toISOString()) })
    : formatDateTime(new Date(s.start).toISOString()));
  const spellLine = (s: Spell) => s.ongoing ? t("health.chartStillOffline") : t("health.chartBackOnline", { time: formatDateTime(new Date(s.end).toISOString()) });
  const labelEvery = rowH >= 10 ? 1 : 2;
  const only = spells.length === 1 ? spells[0] : null;
  const last = spells.length ? spells[spells.length - 1] : null;
  return (
    <ChartFrame title={t("health.chartAvailabilityTitle", { days: localeNumber(days) })}
      summary={spells.length ? [only?.ongoing
        // One spell still going: say since when, or that it reaches back as far as the history does.
        ? (before(only) ? t("health.chartOfflineThroughout", { days: localeNumber(days) })
          : t("health.chartOfflineSince", { time: formatDateTime(new Date(only.start).toISOString()) }))
        : tn("health.chartAvailabilitySummary", spells.length, { count: localeCount(spells.length), days: localeNumber(days), duration: durationText(total) }),
        // Several spells, the last still going: say it is offline now, and since when.
        ...(!only && last?.ongoing ? [t("health.chartOfflineSince", { time: formatDateTime(new Date(last.start).toISOString()) })] : []),
        ...(counted ? [tn("health.chartDropOutsCounted", counted, { count: localeCount(counted) })] : [])].join(t("common.sentenceSeparator"))
        : t("health.chartAlwaysOnline", { days: localeNumber(days) })}
      height={HEIGHT} wide={wide} onToggleWide={onToggleWide}
      focus={shown ? { x: left(shown) + width(shown) / 2, y: y(shown.row) + rowH / 2, title: wentOffline(shown.spell),
        lines: [t("health.chartOfflineFor", { duration: lasted(shown.spell) }), spellLine(shown.spell),
          ...(shown.spell.counted ? [t("health.chartCountedSpell")] : [])] } : null}
      onMove={(svgX, svgY) => {
        const row = Math.floor((svgY - top) / rowH);
        const onRow = bars.map((bar, index) => ({ bar, index })).filter(({ bar }) => bar.row === row);
        // The bar under the pointer; else the nearest on its row, if it is close enough to mean.
        const gap = ({ bar }: { bar: Bar }) => (svgX < left(bar) ? left(bar) - svgX : svgX > left(bar) + width(bar) ? svgX - left(bar) - width(bar) : 0);
        const nearest = onRow.reduce<{ bar: Bar; index: number } | null>((best, item) => (!best || gap(item) < gap(best) ? item : best), null);
        cursor.setIndex(nearest && gap(nearest) <= HIT_SLACK_PX ? nearest.index : null);
      }}
      onLeave={() => cursor.setIndex(null)} onStep={cursor.step}
      series={series} tableId="availability"
      buildTable={() => ({
        headers: [t("health.chartWentOffline"), t("health.chartCameBack"), t("health.chartLasted"), ...(counted ? [t("health.chartCountedHeader")] : [])],
        rows: [...spells].reverse().map((s) => [sortedBy(wentOffline(s), s.start),
          sortedBy(s.ongoing ? t("health.chartNotYet") : formatDateTime(new Date(s.end).toISOString()), s.ongoing ? Infinity : s.end),
          sortedBy(lasted(s), s.end - s.start),
          ...(counted ? [s.counted ? t("health.chartCountedCell") : ""] : [])]),
      })}>
      {rows.map((midnight, i) => {
        const from = Math.max(start, midnight);
        const to = Math.min(end, rowEnd(i));
        return to > from ? <rect key={`on-${midnight}`} className="phx-chart-online" x={x(from, i)} y={y(i) + 1}
          width={x(to, i) - x(from, i)} height={Math.max(rowH - 2, 1)} /> : null;
      })}
      {bars.map((bar, index) => (
        <rect key={`off-${bar.spell.start}-${bar.row}`} className={`phx-chart-offline${counted && !bar.spell.counted ? " is-other" : ""}${shown === bar ? " is-focus" : ""}`}
          x={left(bar)} y={y(bar.row) + 1} width={width(bar)} height={Math.max(rowH - 2, 1)} data-bar={index} />
      ))}
      {rows.map((midnight, i) => (rows.length - 1 - i) % labelEvery === 0 && (
        <text key={`day-${midnight}`} className="phx-chart-axis phx-chart-axis-small" x={PAD.left - 6} y={y(i) + rowH / 2 + 3} textAnchor="end">{localeMonthDay(midnight)}</text>
      ))}
      {[0, 6, 12, 18, 24].map((hour) => (
        <g key={`hour-${hour}`}>
          <line className="phx-chart-grid" x1={PAD.left + (hour / 24) * PLOT_W} x2={PAD.left + (hour / 24) * PLOT_W} y1={top} y2={HEIGHT - PAD.bottom} />
          <text className="phx-chart-axis" x={PAD.left + (hour / 24) * PLOT_W} y={HEIGHT - 8}
            textAnchor={hour === 0 ? "start" : hour === 24 ? "end" : "middle"}>{localeClock(plainDay + hour * HOUR_MS)}</text>
        </g>
      ))}
    </ChartFrame>
  );
}

/** How many states an entity recorded in each hour, as bars. */
function RateChart({ series, wide, onToggleWide }: { series: HealthSeries; wide: boolean; onToggleWide?: () => void }) {
  const points = useMemo(() => series.points
    .map((p) => ({ at: Date.parse(p.t), count: typeof p.count === "number" ? p.count : 0 }))
    .filter((p) => Number.isFinite(p.at)), [series.points]);
  const cursor = useCursor(points.length);
  if (points.length < 2) return <p className="audit-empty">{t("health.chartNoReadings")}</p>;
  const axis = ticks(0, Math.max(1, ...points.map((p) => p.count)));
  const high = axis[axis.length - 1] || 1;
  const start = points[0].at;
  const end = points[points.length - 1].at + HOUR_MS;
  const slot = PLOT_W / points.length;
  const x = (index: number) => PAD.left + index * slot;
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const y = (count: number) => PAD.top + (1 - count / high) * plotH;
  // The hour still running is not a whole hour, so it is left out of the average and the busiest hour.
  const whole = points.slice(0, -1);
  const average = whole.reduce((sum, p) => sum + p.count, 0) / Math.max(whole.length, 1);
  const busiest = whole.reduce((best, p) => (p.count > best.count ? p : best), whole[0]);
  const shown = cursor.index === null ? null : points[cursor.index];
  return (
    <ChartFrame title={t("health.chartRateTitle", { days: localeNumber(Math.round((end - start) / (24 * HOUR_MS))) })}
      summary={t("health.chartRateSummary", { average: localeNumber(Math.round(average)), most: localeNumber(busiest.count),
        time: formatDateTime(new Date(busiest.at).toISOString()) })}
      height={HEIGHT} wide={wide} onToggleWide={onToggleWide}
      focus={shown ? { x: x(points.indexOf(shown)) + slot / 2, y: y(shown.count), title: formatDateTime(new Date(shown.at).toISOString()),
        lines: [tn("health.chartStates", shown.count, { count: localeNumber(shown.count) })] } : null}
      onMove={(svgX) => cursor.setIndex(Math.min(Math.max(Math.floor((svgX - PAD.left) / slot), 0), points.length - 1))}
      onLeave={() => cursor.setIndex(null)} onStep={cursor.step}
      series={series} tableId="rate"
      buildTable={() => ({
        headers: [t("health.chartHour"), t("health.chartStatesHeader")],
        rows: [...points].reverse().map((p) => [sortedBy(formatDateTime(new Date(p.at).toISOString()), p.at), sortedBy(localeNumber(p.count), p.count)]),
      })}>
      {axis.map((value) => (
        <g key={value}>
          <line className="phx-chart-grid" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(value)} y2={y(value)} />
          <text className="phx-chart-axis" x={PAD.left - 6} y={y(value) + 4} textAnchor="end">{localeNumber(value)}</text>
        </g>
      ))}
      {points.map((p, i) => p.count > 0 && (
        <rect key={p.at} className="phx-chart-bar" x={x(i) + slot * 0.1} width={Math.max(slot * 0.8, 1)} y={y(p.count)} height={y(0) - y(p.count)} />
      ))}
      <text className="phx-chart-axis" x={PAD.left} y={HEIGHT - 8}>{formatDate(new Date(start).toISOString())}</text>
      <text className="phx-chart-axis" x={WIDTH - PAD.right} y={HEIGHT - 8} textAnchor="end">{formatDate(new Date(end).toISOString())}</text>
    </ChartFrame>
  );
}

/** The chart for a reading, availability or rate history. */
export function HealthHistoryChart({ series, wide = false, onToggleWide }: {
  series: HealthSeries; wide?: boolean; onToggleWide?: () => void;
}) {
  switch (series.kind) {
    case "reading": return <ReadingChart series={series} wide={wide} onToggleWide={onToggleWide} />;
    case "availability": return <AvailabilityChart series={series} wide={wide} onToggleWide={onToggleWide} />;
    case "rate": return <RateChart series={series} wide={wide} onToggleWide={onToggleWide} />;
    default: return null;
  }
}
