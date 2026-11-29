/**
 * How long a Health finding has lasted, in words: minutes under an hour, hours under 72, then whole
 * days, the same rule the models reading a finding get.
 */

import { describe, it, expect } from "vitest";
import { healthDuration } from "../utils/health_duration";

describe("Health durations", () => {
  it("say minutes, then hours up to 72, then whole days", () => {
    expect(healthDuration(0.01)).toBe("one minute");
    expect(healthDuration(0.75)).toBe("45 minutes");
    expect(healthDuration(1)).toBe("one hour");
    expect(healthDuration(50)).toBe("50 hours");
    expect(healthDuration(71.9)).toBe("71 hours");
    expect(healthDuration(72)).toBe("three days");
    expect(healthDuration(239.4)).toBe("nine days");
  });
});
