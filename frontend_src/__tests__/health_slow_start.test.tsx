/**
 * A slow-start finding reads as the time an integration took when Home Assistant started.
 */
import { describe, it, expect } from "vitest";
import { problemText } from "../views/HealthView";

describe("slow-start findings", () => {
  it("say how long the integration took", () => {
    expect(problemText({ problem: "integration_slow_start", params: { domain: "garden_hub", seconds: 25 } }))
      .toBe("Took 25 seconds to set up when Home Assistant started");
  });
});
