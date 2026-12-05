/**
 * An update's age counts from when Phoenix first saw it offered. Under a day that says nothing, so the
 * finding says only that the update is available; from a day on it says how long it has waited.
 */
import { describe, it, expect } from "vitest";
import { problemText } from "../views/HealthView";

describe("pending update findings", () => {
  it("say only that a version seen under a day ago is available", () => {
    expect(problemText({ problem: "update_pending", params: { latest: "v2.2.4", days: 0, hours: 0.02 } }))
      .toBe("Update v2.2.4 available");
    expect(problemText({ problem: "firmware_pending", params: { latest: "2026.12.1", days: 0, hours: 3 } }))
      .toBe("Firmware 2026.12.1 available");
  });

  it("say how long an update has waited from a day on", () => {
    const text = problemText({ problem: "firmware_pending", params: { latest: "2026.12.1", days: 12, hours: 290 } });
    expect(text).toContain("2026.12.1");
    expect(text).not.toContain("available");
  });
});
