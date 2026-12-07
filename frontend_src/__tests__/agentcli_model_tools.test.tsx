/**
 * Every model list for a Phoenix conversation shows a model that cannot call tools but never offers
 * or picks it, as Settings' AI Providers list does: Agent Chat calls tools on every turn.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

const getAgentCliModels = vi.fn();

vi.mock("../api", () => ({
  agentCliChat: vi.fn(),
  api: {
    getAgentCliModels: (...args: unknown[]) => getAgentCliModels(...args),
    probeAgentCliCapabilities: vi.fn(),
    getApproval: vi.fn(),
  },
}));

import { AgentCliWindow } from "../components/AgentCliWindow";
import { __resetAgentCliState } from "../utils/agentcli_state";
import { cannotCallTools, chatModelLabel } from "../utils";
import type { AgentCliInstance, AccessKeyRecord } from "../types";

const KEY = { id: "t1", name: "alpha", persona: "custom" } as AccessKeyRecord;
const OLLAMA: AgentCliInstance = {
  id: "i-ol", kind: "ollama", name: "Ollama (local)", model: "",
  capabilities: { "embed:latest": { tools: false }, "chat:latest": { tools: true } },
};

beforeEach(() => {
  vi.clearAllMocks();
  __resetAgentCliState();
  getAgentCliModels.mockResolvedValue({ models: ["embed:latest", "chat:latest", "plain:latest"] });
});

describe("Models that cannot call tools", () => {
  it("are listed in Agent Chat but cannot be chosen, and are never picked for you", async () => {
    render(<AgentCliWindow accessKeys={[KEY]} instances={[OLLAMA]} memoryChars={960000}
                           initialAccessKeyId="t1" onClose={() => {}} />);
    const select = await screen.findByLabelText("Model") as HTMLSelectElement;
    await waitFor(() => expect(select.options).toHaveLength(3));
    const options = Object.fromEntries([...select.options].map((o) => [o.value, o]));
    expect(options["embed:latest"].disabled).toBe(true);
    expect(options["embed:latest"].textContent).toBe("embed:latest (no tool calling)");
    // A model whose provider says nothing about tools stays a choice.
    expect(options["plain:latest"].disabled).toBe(false);
    // The first model listed cannot call tools, so the first one that can is chosen.
    expect(select.value).toBe("chat:latest");
  });

  it("are recognized from what the account declares or learned, and only from that", () => {
    expect(cannotCallTools(OLLAMA, "embed:latest")).toBe(true);
    expect(cannotCallTools(OLLAMA, "plain:latest")).toBe(false);
    expect(cannotCallTools(undefined, "embed:latest")).toBe(false);
    expect(chatModelLabel(OLLAMA, "chat:latest")).toBe("chat:latest");
  });
});
