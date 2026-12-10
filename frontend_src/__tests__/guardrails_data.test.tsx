/**
 * The Guardrails workspace's shared rules: a save that fails after a newer one succeeded leaves the newer
 * value, and coming back to the workspace reads what changed while another one showed.
 */
import { act, render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import { GuardrailsDataProvider, useGuardrailsData, type GuardrailsData } from "../shell/guardrails";
import { announceRulesChanged } from "../utils/guardrails";

const response = (entities: Record<string, string> = {}) => ({
  rules: { entities, devices: {}, areas: {}, integrations: {}, domains: {} }, unreadable: null, integration_names: {}, area_names: {},
}) as never;

let latest: GuardrailsData;
function Probe() {
  latest = useGuardrailsData()!;
  return null;
}
const provider = (active: boolean) => <GuardrailsDataProvider active={active}><Probe /></GuardrailsDataProvider>;

describe("GuardrailsDataProvider", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api, "getEntityTree").mockResolvedValue({} as never);
  });

  it("keeps a newer save when an older one of the same rule fails after it", async () => {
    vi.spyOn(api, "getRules").mockResolvedValue(response());
    let fail!: (error: Error) => void;
    vi.spyOn(api, "setRule")
      .mockImplementationOnce(() => new Promise((_, reject) => { fail = reject; }))
      .mockResolvedValueOnce(undefined as never);
    render(provider(true));
    await act(async () => {});
    let older!: Promise<void>;
    await act(async () => { older = latest.change("entities", "light.kitchen", "confirm"); });
    await act(async () => { await latest.change("entities", "light.kitchen", "allow"); });
    await act(async () => { fail(new Error("timeout")); await older; });
    expect(latest.table.entities["light.kitchen"]).toBe("allow");
  });

  it("reads the rules again when the workspace shows again", async () => {
    const read = vi.spyOn(api, "getRules").mockResolvedValueOnce(response()).mockResolvedValue(response({ "light.kitchen": "hide" }));
    const { rerender } = render(provider(true));
    await act(async () => {});
    rerender(provider(false));
    await act(async () => { announceRulesChanged("popover"); });
    rerender(provider(true));
    await act(async () => {});
    expect(read).toHaveBeenCalledTimes(2);
    expect(latest.table.entities["light.kitchen"]).toBe("hide");
  });
});
