/**
 * The history charts' value axis and durations: every value sits inside the axis, however far it
 * lies from the physical limits drawn beside it, and a duration reads in minutes, hours or days.
 */
import { afterEach, describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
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

describe("counts in running text", () => {
  it.each([[0, "zero"], [1, "one"], [9, "nine"], [10, "10"], [34, "34"], [2.5, "2.5"]])("%d reads as %s in English", (value, text) => {
    expect(localeCount(value)).toBe(text);
  });
});
