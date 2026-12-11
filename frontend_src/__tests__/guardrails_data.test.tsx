/**
 * The Guardrails workspace's shared rules: whatever order saves and reads answer in, the panel ends on what
 * the server holds. A read asked for during a save waits for it, a failed save goes back to the last rule the
 * server took, and coming back to the workspace reads what changed while another one showed.
 */
import { act, render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import { GuardrailsDataProvider, useGuardrailsData, type GuardrailsData } from "../shell/guardrails";
import { noteConnection } from "../utils/connection";
import { announceRulesChanged } from "../utils/guardrails";

const response = (entities: Record<string, string> = {}) => ({
  rules: { entities, devices: {}, areas: {}, integrations: {}, domains: {} }, unreadable: null, integration_names: {}, area_names: {},
}) as never;

/** A server whose saves wait to be answered: `take` stores one and answers, `refuse` fails it, `lose` stores it without answering. */
function server(entities: Record<string, string> = {}) {
  const stored = { ...entities };
  const waiting: { take: () => void; refuse: () => void; lose: () => void }[] = [];
  const save = (key: string, mode: string | null) => new Promise<never>((resolve, reject) => {
    const store = () => { if (mode) stored[key] = mode; else delete stored[key]; };
    waiting.push({
      take: () => { store(); resolve(undefined as never); },
      refuse: () => reject(new Error("refused")),
      lose: () => { store(); reject(new Error("no answer")); },
    });
  });
  vi.spyOn(api, "setRule").mockImplementation((_level, key, mode) => save(key, mode));
  vi.spyOn(api, "removeRule").mockImplementation((_level, key) => save(key, null));
  const read = vi.spyOn(api, "getRules").mockImplementation(async () => response({ ...stored }));
  return { stored, waiting, read };
}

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
    const { waiting } = server();
    render(provider(true));
    await act(async () => {});
    await act(async () => { void latest.change("entities", "light.kitchen", "confirm"); });
    await act(async () => { void latest.change("entities", "light.kitchen", "allow"); });
    await act(async () => waiting[1].take());
    await act(async () => waiting[0].refuse());
    expect(latest.table.entities["light.kitchen"]).toBe("allow");
    // The newer choice is saved, so the older one's failure is nothing to act on.
    expect(latest.saveError).toBeNull();
  });

  it("waits for a save before reading what changed elsewhere, so the old rule never comes back", async () => {
    const { waiting, read } = server();
    render(provider(true));
    await act(async () => {});
    await act(async () => { void latest.change("entities", "light.kitchen", "hide"); });
    await act(async () => { announceRulesChanged("popover"); });
    expect(latest.table.entities["light.kitchen"]).toBe("hide");
    expect(read).toHaveBeenCalledTimes(1);
    await act(async () => waiting[0].take());
    expect(read).toHaveBeenCalledTimes(2);
    expect(latest.table.entities["light.kitchen"]).toBe("hide");
  });

  it("goes back to the rule the server holds when two saves in a row fail", async () => {
    const { waiting } = server({ "light.kitchen": "confirm" });
    render(provider(true));
    await act(async () => {});
    await act(async () => { void latest.change("entities", "light.kitchen", "allow"); });
    await act(async () => { void latest.change("entities", "light.kitchen", "hide"); });
    vi.mocked(api.getRules).mockRejectedValue(new Error("no answer"));
    await act(async () => { waiting[0].refuse(); waiting[1].refuse(); });
    expect(latest.table.entities["light.kitchen"]).toBe("confirm");
    expect(latest.saveError).toBe("refused");
  });

  it("shows the rule the server took when only its answer was lost, once Home Assistant answers", async () => {
    const { waiting, read } = server();
    render(provider(true));
    await act(async () => {});
    await act(async () => { void latest.change("entities", "light.kitchen", "hide"); });
    read.mockRejectedValueOnce(new Error("no answer"));
    await act(async () => waiting[0].lose());
    expect(latest.table.entities["light.kitchen"]).toBeUndefined();
    vi.useFakeTimers();
    try {
      noteConnection(false);
      vi.advanceTimersByTime(5000);
      await act(async () => { noteConnection(true); });
    } finally { vi.useRealTimers(); }
    expect(latest.table.entities["light.kitchen"]).toBe("hide");
  });

  it("changes nothing while the rules file cannot be read", async () => {
    server();
    vi.mocked(api.getRules).mockResolvedValue({ ...(response() as object), unreadable: "corrupt" } as never);
    render(provider(true));
    await act(async () => {});
    await act(async () => { await latest.change("entities", "light.kitchen", "allow"); });
    expect(api.setRule).not.toHaveBeenCalled();
    expect(latest.table.entities["light.kitchen"]).toBeUndefined();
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
