/**
 * The charts' table view and bad timestamps, and the history charts' value axis and durations: every value sits inside the axis, however far it
 * lies from the physical limits drawn beside it, and a duration reads in minutes, hours or days.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render } from "@testing-library/react";

// The rows each drawing of the table view was given, and how many cells were written for them.
const grid = vi.hoisted(() => ({ drawn: [] as unknown[], cells: 0 }));
vi.mock("../components/EvidenceGrid", () => ({
  sortedBy: (value: unknown, sort: unknown) => { grid.cells += 1; return { value, sort }; },
  EvidenceGrid: ({ rows }: { rows: unknown[] }) => { grid.drawn.push(rows); return <div>{rows.length}</div>; },
}));

import { HealthChart } from "../components/HealthChart";
import { durationText, HealthHistoryChart, ticks } from "../components/HealthHistoryChart";
import { localeCount, setFormatLocale } from "../i18n/format";
import { primeTranslations } from "../i18n";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import zh from "../../custom_components/phoenix_mcp/catalogs/zh-Hans.json";
import type { HealthSeries } from "../types";

describe("the value axis", () => {
  it.each([
    [-90, 150], [0, 100], [19.5, 21], [0, 900], [-3276.8, 25], [5, 5], [0, 0.004],
  ])("from %d to %d covers both ends in round steps", (low, high) => {
    const axis = ticks(low, high);
    expect(axis[0]).toBeLessThanOrEqual(low);
    expect(axis[axis.length - 1]).toBeGreaterThanOrEqual(high);
    expect(axis.length).toBeGreaterThanOrEqual(2);
    expect(axis.length).toBeLessThanOrEqual(12);
  });

  it.each([[0, 0.8], [0, 0.3], [-0.6, 0.6], [1.005, 1.035], [0, 80]])("from %d to %d labels no rounding residue", (low, high) => {
    for (const value of ticks(low, high)) expect(String(value).length, String(value)).toBeLessThanOrEqual(6);
  });
});

describe("durations", () => {
  it.each([
    [30_000, "1 minute"], [25 * 60_000, "25 minutes"], [90 * 60_000, "1.5 hours"], [3 * 86_400_000, "3 days"],
  ])("%d ms reads as %s", (ms, text) => {
    expect(durationText(ms)).toBe(text);
  });
});

describe("under Home Assistant's time zone and number settings", () => {
  afterEach(() => { setFormatLocale({}, "en"); });

  it("labels the hours and days in that zone and writes a percentage as the language does", () => {
    // A server zone far from any test machine's, with a language that spaces its percent sign.
    setFormatLocale({ language: "de", locale: { language: "de", time_zone: "server", time_format: "24", date_format: "DMY" },
      config: { time_zone: "Pacific/Kiritimati" } }, "de", "de");
    const view = render(<HealthHistoryChart series={{ ref: "a", kind: "availability", points: [], projection: [], spells: [],
      start: "2026-11-20T00:00:00+00:00", end: "2026-11-21T00:00:00+00:00" } as HealthSeries} />);
    const texts = [...view.container.querySelectorAll(".phx-chart-axis")].map((el) => el.textContent);
    expect(texts.slice(-5)).toEqual(["00:00", "06:00", "12:00", "18:00", "00:00"]);
    expect(texts[0]).toContain("20");
    view.unmount();

    const reading = render(<HealthHistoryChart series={{ ref: "r", kind: "reading", unit: "%", projection: [], points: [
      { t: "2026-11-20T00:00:00+00:00", value: 21.5 }, { t: "2026-11-21T00:00:00+00:00", value: 21.5 }] } as HealthSeries} />);
    expect(reading.container.querySelector(".phx-health-chart-summary")!.textContent).toMatch(/21,5\s%/);
  });
});

describe("the summary's sentences", () => {
  afterEach(() => { primeTranslations(en.panel, "en"); });

  it("join as the language joins them, with no space in Chinese", () => {
    const spells = { ref: "a", kind: "availability", points: [], projection: [],
      spells: [{ start: "2026-11-20T01:00:00+00:00", end: "2026-11-20T01:10:00+00:00", counted: true }],
      start: "2026-11-20T00:00:00+00:00", end: "2026-11-21T00:00:00+00:00" } as unknown as HealthSeries;
    const summary = () => render(<HealthHistoryChart series={spells} />).container.querySelector(".phx-health-chart-summary")!.textContent;
    expect(summary()).toMatch(/\. The finding counts one/);
    primeTranslations(zh.panel, "zh-Hans");
    expect(summary()).toMatch(/。\S/);
    expect(summary()).not.toMatch(/。 /);
  });
});

describe("one offline spell still going", () => {
  const series = (start: string): HealthSeries => ({ ref: "a", kind: "availability", points: [], projection: [],
    spells: [{ start, end: null }], start: "2026-12-03T00:00:00+00:00", end: "2026-12-13T00:00:00+00:00" }) as unknown as HealthSeries;
  const summary = (s: HealthSeries) => render(<HealthHistoryChart series={s} />).container.querySelector(".phx-health-chart-summary")!.textContent;

  it("says it reaches back as far as the history, or since when it has been offline", () => {
    primeTranslations(en.panel, "en");
    // Offline at the history's first row: how long before that, nothing says.
    expect(summary(series("2026-12-03T00:00:00+00:00"))).toBe(
      "It has been offline for all 10 days that history covers, so it might have been offline longer.");
    expect(summary(series("2026-12-08T06:00:00+00:00"))).toMatch(/^It has been offline since /);
    // An entity made where its history starts was offline from its first moment: that is exact.
    expect(summary({ ...series("2026-12-03T00:00:00+00:00"), new: true } as HealthSeries)).toMatch(/^It has been offline since /);
  });

  it("after several spells, counts them over the past days and says it is still offline", () => {
    primeTranslations(en.panel, "en");
    const several = { ...series("2026-12-10T04:00:00+00:00"),
      spells: [{ start: "2026-12-04T00:00:00+00:00", end: "2026-12-05T00:00:00+00:00" }, { start: "2026-12-10T04:00:00+00:00", end: null }] } as unknown as HealthSeries;
    expect(summary(several)).toMatch(/^In the past 10 days it went offline two times, for 3\.8 days in total\. It has been offline since /);
  });
});

describe("counts in running text", () => {
  it.each([[0, "zero"], [1, "one"], [9, "nine"], [10, "10"], [34, "34"], [2.5, "2.5"]])("%d reads as %s in English", (value, text) => {
    expect(localeCount(value)).toBe(text);
  });
});

describe("the table view", () => {
  beforeEach(() => { grid.drawn = []; grid.cells = 0; });
  const day = (n: number) => `2026-11-${20 + n}T00:00:00+00:00`;
  const CHARTS: [string, typeof HealthHistoryChart, HealthSeries][] = [
    ["battery", HealthChart, { ref: "b", kind: "battery", projection: [],
      points: [0, 1, 2].map((n) => ({ t: day(n), mean: 90 - n, min: 80, max: 95 })) }],
    ["reading", HealthHistoryChart, { ref: "r", kind: "reading", projection: [],
      points: [0, 1, 2].map((n) => ({ t: day(n), value: n })) }],
    ["availability", HealthHistoryChart, { ref: "a", kind: "availability", projection: [], points: [],
      start: day(0), end: day(2), spells: [{ start: day(0), end: "2026-11-20T01:00:00+00:00" }] }],
    ["rate", HealthHistoryChart, { ref: "q", kind: "rate", projection: [],
      points: [0, 1, 2].map((n) => ({ t: day(n), count: n })) }],
  ];

  it.each(CHARTS)("of a %s chart is written once when opened, not as the crosshair moves", (_name, Chart, series) => {
    const view = render(<Chart series={series} />);
    const plot = view.container.querySelector("svg[aria-keyshortcuts]")!;
    fireEvent.keyDown(plot, { key: "ArrowLeft" });
    expect(view.container.querySelector(".phx-chart-crosshair")).not.toBeNull();
    expect(grid.cells).toBe(0);
    fireEvent.click(view.container.querySelector(".phx-health-chart-toggle")!);
    const rows = grid.drawn[0];
    fireEvent.keyDown(plot, { key: "ArrowRight" });
    fireEvent.blur(plot);
    expect(view.container.querySelector(".phx-chart-crosshair")).toBeNull();
    expect(grid.drawn.every((drawn) => drawn === rows)).toBe(true);
    // Another series writes its own.
    view.rerender(<Chart series={{ ...series }} />);
    expect(grid.drawn[grid.drawn.length - 1]).not.toBe(rows);
  });
});

describe("a spell already under way where the availability chart starts", () => {
  beforeEach(() => { grid.drawn = []; grid.cells = 0; });

  it("went offline before the chart and lasted at least as long as it shows", () => {
    primeTranslations(en.panel, "en");
    const series: HealthSeries = { ref: "a", kind: "availability", projection: [], points: [],
      start: "2026-11-20T00:00:00+00:00", end: "2026-11-24T00:00:00+00:00",
      spells: [{ start: "2026-11-20T00:00:00+00:00", end: "2026-11-23T00:00:00+00:00" },
        { start: "2026-11-23T06:00:00+00:00", end: "2026-11-23T07:00:00+00:00" }] };
    const view = render(<HealthHistoryChart series={series} />);
    fireEvent.click(view.container.querySelector(".phx-health-chart-toggle")!);
    const rows = grid.drawn[0] as { value: string }[][];
    // Newest first: the hour-long spell is exact, the one the chart cuts off is not.
    expect(rows[0][0].value).not.toMatch(/^Before/);
    expect(rows[0][2].value).toBe("1 hour");
    expect(rows[1][0].value).toMatch(/^Before /);
    expect(rows[1][2].value).toBe("at least 3 days");
  });
});

describe("the battery chart", () => {
  const battery = (end: string): HealthSeries => ({ ref: "b", kind: "battery", empty_level: 10,
    points: [{ t: "2026-12-01T00:00:00Z", mean: 90, min: 88, max: 92 }, { t: "2026-12-10T00:00:00Z", mean: 60, min: 58, max: 62 }],
    projection: [{ t: "2026-12-10T00:00:00Z", level: 60 }, { t: end, level: 0 }] });

  it("draws the readings without the projection when its end is no date", () => {
    const { container } = render(<HealthChart series={battery("not-a-timestamp")} />);
    expect(container.querySelector(".phx-chart-line")).not.toBeNull();
    expect(container.querySelector(".phx-chart-projection")).toBeNull();
    expect(render(<HealthChart series={battery("2026-12-20T00:00:00Z")} />).container.querySelector(".phx-chart-projection")).not.toBeNull();
  });

  it("picks no point while the plot has no width, and the nearest one once it has", () => {
    const { container } = render(<HealthChart series={battery("2026-12-20T00:00:00Z")} />);
    const plot = container.querySelector<SVGSVGElement>("svg[aria-keyshortcuts]")!;
    const box = vi.spyOn(plot, "getBoundingClientRect");
    box.mockReturnValue({ left: 0, top: 0, width: 0, height: 0 } as DOMRect);
    fireEvent.mouseMove(plot, { clientX: 5 });
    expect(container.querySelector(".phx-chart-crosshair")).toBeNull();
    box.mockReturnValue({ left: 0, top: 0, width: 560, height: 200 } as DOMRect);
    fireEvent.mouseMove(plot, { clientX: 45 });
    expect(container.querySelector(".phx-chart-crosshair")).not.toBeNull();
  });
});
