/**
 * The history charts' value axis and durations: every value sits inside the axis, however far it
 * lies from the physical limits drawn beside it, and a duration reads in minutes, hours or days.
 */
import { describe, expect, it } from "vitest";
import { durationText, ticks } from "../components/HealthHistoryChart";
import { localeCount } from "../i18n/format";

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
});

describe("durations", () => {
  it.each([
    [30_000, "1 minute"], [25 * 60_000, "25 minutes"], [90 * 60_000, "1.5 hours"], [3 * 86_400_000, "3 days"],
  ])("%d ms reads as %s", (ms, text) => {
    expect(durationText(ms)).toBe(text);
  });
});

describe("counts in running text", () => {
  it.each([[0, "zero"], [1, "one"], [9, "nine"], [10, "10"], [34, "34"], [2.5, "2.5"]])("%d reads as %s in English", (value, text) => {
    expect(localeCount(value)).toBe(text);
  });
});
