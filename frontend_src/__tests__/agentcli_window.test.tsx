import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, fireEvent, screen, waitFor, within } from "@testing-library/react";

// Mock the API module: agentCliChat drives the window's event handling, and the
// admin api methods back the model list + approval buttons.
const agentCliChat = vi.fn();
const getAgentCliModels = vi.fn();
const approveApproval = vi.fn();
const rejectApproval = vi.fn();
const getApproval = vi.fn();

vi.mock("../api", () => ({
  agentCliChat: (...args: unknown[]) => agentCliChat(...args),
  api: {
    getAgentCliModels: (...args: unknown[]) => getAgentCliModels(...args),
    approveApproval: (...args: unknown[]) => approveApproval(...args),
    rejectApproval: (...args: unknown[]) => rejectApproval(...args),
    getApproval: (...args: unknown[]) => getApproval(...args),
  },
}));

import {
  AgentCliWindow,
  memoryDrop,
  memoryBudget,
  memoryMessages,
  buildOptions,
  modelCaps,
  thinkValue,
  snapResizeRect,
  clampPosToViewport,
  resolveAgentCliTopMargin,
  fmtTokens,
  focusAgentCliPopup,
  restorableTurns,
  type Turn,
} from "../components/AgentCliWindow";
import {
  getAgentCliOwner,
  AGENT_CHAT_TEXT_SIZE_MAX_PT,
  AGENT_CHAT_TEXT_SIZE_MIN_PT,
  getDurable,
  getSessionTurns,
  getSessionUsage,
  normalizeAgentCliTextSize,
  patchDurable,
  setSessionTurns,
  setSessionUsage,
  __resetAgentCliState,
  __reloadFromStorage,
} from "../utils/agentcli_state";
import { clearReasonDraft, getReasonDraft, setReasonDraft } from "../utils/approval_reason_draft";
import { noteConnection, __resetConnectionState } from "../utils/connection";
import {
  AGENTCHAT_REVIEW_OPENED_EVENT,
  notifyAgentChatReviewClosed,
  notifyAgentChatReviewDecided,
} from "../utils/agentchat_review";
import type { AgentCliInstance, AccessKeyRecord } from "../types";
import { setFormatLocale, t } from "../i18n";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const ACCESS_KEYS = [
  { id: "t1", name: "alpha" } as AccessKeyRecord,
  { id: "t2", name: "beta" } as AccessKeyRecord,
];
const INSTANCES: AgentCliInstance[] = [
  { id: "i-claude", kind: "claude", name: "Claude", model: "claude-opus-4-8" },
];


/** Open Agent Chat's header menu and switch one of its settings. */
function pickChatMenu(name: string) {
  fireEvent.click(screen.getByRole("button", { name: "Options" }));
  fireEvent.click(screen.getByRole("menuitemcheckbox", { name }));
}

describe("Agent Chat text size bounds", () => {
  it("clamps storage values and keeps the half-point scale anchored to the 13px default", () => {
    expect(normalizeAgentCliTextSize(-100)).toBe(AGENT_CHAT_TEXT_SIZE_MIN_PT);
    expect(normalizeAgentCliTextSize(100)).toBe(AGENT_CHAT_TEXT_SIZE_MAX_PT);
    expect(normalizeAgentCliTextSize(10.3)).toBe(10.25);
    expect(normalizeAgentCliTextSize("invalid")).toBe(9.75);
  });

  it("migrates the former token-usage visibility choice to footer visibility", () => {
    localStorage.setItem("phx-agentcli:test-admin", JSON.stringify({ showUsage: false }));
    expect(getDurable().showFooter).toBe(false);
    patchDurable({ open: true });
    const persisted = JSON.parse(localStorage.getItem("phx-agentcli:test-admin") || "{}") as Record<string, unknown>;
    expect(persisted.showFooter).toBe(false);
    expect(persisted).not.toHaveProperty("showUsage");
    localStorage.removeItem("phx-agentcli:test-admin");
  });
});

function createPopupWindow(): { popup: Window; iframe: HTMLIFrameElement } {
  const iframe = document.createElement("iframe");
  document.body.appendChild(iframe);
  const popup = iframe.contentWindow;
  if (!popup) throw new Error("iframe popup window unavailable");
  vi.spyOn(popup, "focus").mockImplementation(() => {});
  return { popup, iframe };
}

function mkTurn(msgs: unknown[], opened = true): Turn {
  return { entries: opened ? [{ kind: "user", text: "ask" }] : [], messages: msgs };
}

describe("restorableTurns", () => {
  it("drops malformed saved turns and entries and keeps the readable ones", () => {
    const good = { entries: [{ kind: "user", text: "hi", ts: 1 }], messages: [{ role: "user", content: "hi" }] };
    expect(restorableTurns([
      {}, null, "turn", { entries: null },
      { entries: [{ kind: "assistant", text: "ok", thinking: "" }, {}, null, { kind: 3 }] },
      good,
    ])).toEqual([
      { entries: [{ kind: "assistant", text: "ok", thinking: "" }], messages: [] },
      good,
    ]);
  });

  it("drops entries of a known kind that lack the fields it renders, and unknown kinds", () => {
    const ok = { kind: "assistant", text: "ok", thinking: "" };
    expect(restorableTurns([{ entries: [
      { kind: "assistant", thinking: "" }, { kind: "user", text: 5 }, { kind: "tool_result", id: "t", name: "n" },
      { kind: "surprise", text: "x" }, ok,
    ], messages: [] }])).toEqual([{ entries: [ok], messages: [] }]);
  });

  it("opens the window over a corrupted saved transcript", () => {
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
    setSessionTurns([{}, { entries: [{ kind: "user", text: "kept prompt", ts: 1 }], messages: [] }]);
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                           initialAccessKeyId="t1" onClose={() => {}} />);
    expect(screen.getByText("kept prompt")).toBeInTheDocument();
    setSessionTurns([]);
  });
});

describe("a turn running in another tab", () => {
  it("is shown while it runs and clears when it ends", () => {
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                           initialAccessKeyId="t1" onClose={() => {}} />);
    const key = `phx-agentcli-turn:${encodeURIComponent(getAgentCliOwner()!)}`;
    expect(screen.queryByText(/^Another tab is running/)).toBeNull();
    localStorage.setItem(key, JSON.stringify({ tab: "other", at: Date.now() }));
    act(() => { window.dispatchEvent(new StorageEvent("storage", { key })); });
    expect(screen.getByText(/^Another tab is running/)).toBeInTheDocument();
    localStorage.removeItem(key);
    act(() => { window.dispatchEvent(new StorageEvent("storage", { key })); });
    expect(screen.queryByText(/^Another tab is running/)).toBeNull();
  });
});

describe("agentCLI resize snapping (snapResizeRect)", () => {
  const VW = 1000, VH = 800, M = 8;
  // A window snapped to the top-left, small.
  const o = { x: 8, y: 8, w: 400, h: 300 };

  it("snaps the bottom edge to the viewport margin when stretched past it", () => {
    // Drag the south edge far down (dy huge) -> bottom edge clamps to VH - M.
    const r = snapResizeRect("s", o, 0, 5000, VW, VH);
    expect(r.y).toBe(8);              // top edge unchanged
    expect(r.y + r.h).toBe(VH - M);   // bottom edge pinned to the margin
  });

  it("snaps the right edge to the viewport margin when stretched past it", () => {
    const r = snapResizeRect("e", o, 5000, 0, VW, VH);
    expect(r.x).toBe(8);
    expect(r.x + r.w).toBe(VW - M);
  });

  it("snaps the left and top edges to the margin, keeping the opposite edge fixed", () => {
    const start = { x: 400, y: 400, w: 400, h: 300 };
    const rightAnchor = start.x + start.w, bottomAnchor = start.y + start.h;
    const r = snapResizeRect("nw", start, -5000, -5000, VW, VH);
    expect(r.x).toBe(M);                       // left edge snapped to margin
    expect(r.y).toBe(M);                       // top edge snapped to margin
    expect(r.x + r.w).toBe(rightAnchor);       // right edge stayed put
    expect(r.y + r.h).toBe(bottomAnchor);      // bottom edge stayed put
  });

  it("does not snap when the edge is nowhere near the boundary", () => {
    const r = snapResizeRect("se", o, 100, 50, VW, VH);
    expect(r.w).toBe(500);   // 400 + 100, no clamp
    expect(r.h).toBe(350);   // 300 + 50, no clamp
  });

  it("never shrinks below the minimum window size", () => {
    const r = snapResizeRect("se", o, -5000, -5000, VW, VH);
    expect(r.w).toBe(320);
    expect(r.h).toBe(280);
  });
});

describe("agentCLI pill remembers its own position", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  });

  function dialog(): HTMLElement {
    return screen.getByRole("dialog", { name: "Agent Chat" });
  }

  it("renders the minimized pill at its own remembered position, not the window's", async () => {
    // Window lives top-left; the pill was last left in the middle.
    patchDurable({ open: true, minimized: true, pos: { x: 8, y: 8 }, pillPos: { x: 400, y: 300 } });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    const el = dialog();
    expect(el.style.left).toBe("400px");
    expect(el.style.top).toBe("300px");
  });

  it("restoring then minimizing again returns the pill to where it was", async () => {
    patchDurable({ open: true, minimized: true, pos: { x: 8, y: 8 },
                   size: { w: 440, h: 560 }, pillPos: { x: 400, y: 300 } });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    // Restore: the window returns to its own position (8,8), not the pill's.
    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    await waitFor(() => expect(dialog().style.width).toBe("440px"));
    expect(dialog().style.left).toBe("8px");

    // Minimize again: the pill comes back to its remembered spot.
    fireEvent.click(screen.getByRole("button", { name: "Minimize" }));
    const el = dialog();
    expect(el.style.left).toBe("400px");
    expect(el.style.top).toBe("300px");
    expect(el.style.width).toBe("");  // pill: no inline width, CSS drives it
  });

  it("restores the live minimized window when the Agent Chat button summons it", async () => {
    patchDurable({
      open: true,
      minimized: true,
      pos: { x: 8, y: 8 },
      size: { w: 440, h: 560 },
      pillPos: { x: 400, y: 300 },
    });
    const view = render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} summonVersion={0} />,
    );
    expect(dialog()).toHaveClass("agentcli-minimized");

    // Button-driven opening writes its requested geometry first. The injected
    // host then bumps the signal on the already-mounted component.
    patchDurable({ minimized: false, pos: { x: 260, y: 120 } });
    view.rerender(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} summonVersion={1} />,
    );

    await waitFor(() => expect(dialog()).not.toHaveClass("agentcli-minimized"));
    expect(dialog().style.left).toBe("260px");
    expect(dialog().style.top).toBe("120px");
    expect(dialog().style.width).toBe("440px");
  });

  it("puts focus in the message box when the user opens it, not when it comes back on its own", async () => {
    const outside = document.createElement("button");
    document.body.appendChild(outside);
    outside.focus();
    const view = render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} summonVersion={0} focusRequest={0} />,
    );
    await act(async () => { await new Promise((r) => requestAnimationFrame(() => r(null))); });
    expect(document.activeElement).toBe(outside);
    view.rerender(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} summonVersion={1} focusRequest={1} />,
    );
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("textbox", { name: /message/i })));
    outside.remove();
  });
});

describe("AgentCliWindow latest-message scrolling", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  });

  it("returns to the bottom after restore, resize, pop-out, and pop-in", async () => {
    const scrollHeight = 1200;
    setSessionTurns([{
      entries: Array.from({ length: 30 }, (_, index) => ({
        kind: "assistant",
        text: `Reply ${index}`,
        thinking: "",
      })),
      messages: [],
    }]);
    patchDurable({
      open: true,
      minimized: true,
      pos: { x: 8, y: 8 },
      size: { w: 440, h: 560 },
      pillPos: { x: 400, y: 300 },
    });
    vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(function (this: HTMLElement) {
      return this.classList.contains("agentcli-body") ? scrollHeight : 0;
    });
    const { popup, iframe } = createPopupWindow();
    const PopupHTMLElement = (popup as Window & { HTMLElement: typeof HTMLElement }).HTMLElement;
    vi.spyOn(PopupHTMLElement.prototype, "scrollHeight", "get").mockImplementation(function (this: HTMLElement) {
      return this.classList.contains("agentcli-body") ? scrollHeight : 0;
    });
    vi.spyOn(window, "open").mockReturnValue(popup);

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    const dialog = screen.getByRole("dialog", { name: "Agent Chat" });
    const inAppBody = dialog.querySelector<HTMLElement>(".agentcli-body");
    if (!inAppBody) throw new Error("Agent Chat transcript not found");
    await waitFor(() => expect(inAppBody.scrollTop).toBe(scrollHeight));

    inAppBody.scrollTop = 0;
    const resizeHandle = dialog.querySelector<HTMLElement>(".agentcli-resize-se");
    if (!resizeHandle) throw new Error("Agent Chat resize handle not found");
    fireEvent.pointerDown(resizeHandle, { clientX: 400, clientY: 500 });
    fireEvent.pointerMove(window, { clientX: 420, clientY: 520 });
    fireEvent.pointerUp(window);
    await waitFor(() => expect(inAppBody.scrollTop).toBe(scrollHeight));

    inAppBody.scrollTop = 0;
    fireEvent(window, new Event("resize"));
    await waitFor(() => expect(inAppBody.scrollTop).toBe(scrollHeight));

    inAppBody.scrollTop = 0;
    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    const popupUi = within(popup.document.body);
    const popupBody = popupUi.getByRole("dialog", { name: "Agent Chat" })
      .querySelector<HTMLElement>(".agentcli-body");
    if (!popupBody) throw new Error("Popped-out Agent Chat transcript not found");
    await waitFor(() => expect(popupBody.scrollTop).toBe(scrollHeight));

    popupBody.scrollTop = 0;
    fireEvent.click(popupUi.getByRole("button", { name: "Pop Back into Home Assistant" }));
    const restoredBody = await waitFor(() => {
      const body = screen.getByRole("dialog", { name: "Agent Chat" })
        .querySelector<HTMLElement>(".agentcli-body");
      expect(body).not.toBeNull();
      return body as HTMLElement;
    });
    await waitFor(() => expect(restoredBody.scrollTop).toBe(scrollHeight));
    iframe.remove();
  });
});

describe("agentCLI restore repositioning (clampPosToViewport)", () => {
  const VW = 1000, VH = 800, M = 8;

  it("pins a full-size window to the top-left margin (maximized case)", () => {
    // A maximized window (fills the viewport) whose pill was dragged to the
    // middle must unfold back into the corner, not off-screen from the middle.
    const size = { w: VW - 2 * M, h: VH - 2 * M };
    const np = clampPosToViewport({ x: 500, y: 400 }, size, VW, VH);
    expect(np).toEqual({ x: M, y: M });
  });

  it("shifts an off-screen but fittable window just enough to fit", () => {
    const size = { w: 400, h: 300 };
    // Dragged near the bottom-right; restore shifts it left/up to sit fully in.
    const np = clampPosToViewport({ x: 900, y: 700 }, size, VW, VH);
    expect(np).toEqual({ x: VW - 400 - M, y: VH - 300 - M });
  });

  it("leaves an already-fitting window where it is", () => {
    const size = { w: 400, h: 300 };
    const np = clampPosToViewport({ x: 120, y: 90 }, size, VW, VH);
    expect(np).toEqual({ x: 120, y: 90 });
  });

  it("uses a larger safe top when mobile browser chrome occupies the viewport", () => {
    const mobileTop = 76;
    const size = { w: 400, h: 300 };
    expect(clampPosToViewport({ x: 120, y: 0 }, size, VW, VH, mobileTop))
      .toEqual({ x: 120, y: mobileTop });
  });

  it("uses Home Assistant's exact safe top without an arbitrary mobile floor", () => {
    expect(resolveAgentCliTopMargin("47px")).toBe(47);
    expect(resolveAgentCliTopMargin("20px")).toBe(20);
    expect(resolveAgentCliTopMargin("0px")).toBe(8);
    expect(resolveAgentCliTopMargin("")).toBe(8);
  });
});

describe("Chat memory budget", () => {
  const sized = (n: number) => [{ role: "user", content: "a".repeat(n) }];

  it("sends nothing earlier at 0", () => {
    const turns = [mkTurn([{ a: 1 }]), mkTurn([{ b: 2 }])];
    expect(memoryBudget(0, "hi")).toBe(0);
    expect(memoryMessages(turns, false, memoryBudget(0, "hi"))).toEqual([]);
  });

  it("counts the new message against the setting, never past the request limit", () => {
    expect(memoryBudget(1000, "abc")).toBe(1000 - JSON.stringify("abc").length);
    expect(memoryBudget(5_000_000, "")).toBe(memoryBudget(960_000, ""));
  });

  it("keeps whole newest turns within the budget", () => {
    const turns = [mkTurn(sized(400)), mkTurn(sized(400)), mkTurn(sized(400))];
    expect(memoryMessages(turns, false, 1000)).toEqual([...turns[1].messages, ...turns[2].messages]);
  });

  it("names the turns a long message pushes out, and not those already gone", () => {
    const turns = [mkTurn(sized(5000)), mkTurn(sized(400)), mkTurn(sized(400)), mkTurn(sized(400))];
    expect(memoryDrop(turns, 2000, "short")).toEqual({ count: 0, all: false });
    expect(memoryDrop(turns, 2000, "x".repeat(1400))).toEqual({ count: 2, all: false });
    expect(memoryDrop(turns, 2000, "x".repeat(3000))).toEqual({ count: 3, all: true });
  });

  it("does not count a turn resumed from the round cap as a message of yours", () => {
    const turns = [mkTurn(sized(400)), mkTurn(sized(400), false), mkTurn(sized(400))];
    expect(memoryDrop(turns, 1400, "x".repeat(600)).count).toBe(1);
  });

  it("never warns with memory off or nothing earlier", () => {
    expect(memoryDrop([mkTurn(sized(400))], 0, "x".repeat(9000)).count).toBe(0);
    expect(memoryDrop([], 1000, "x".repeat(9000)).count).toBe(0);
  });
});

const vals = (caps: ReturnType<typeof modelCaps>) => caps.thinking.map((t) => t.value);

describe("agentCLI model capabilities (real per-provider levels)", () => {
  it("claude: off + low..max effort, no temperature", () => {
    const c = modelCaps("claude", "claude-opus-4-8", true);
    expect(c.style).toBe("effort");
    expect(c.temperature).toBe(false);
    expect(vals(c)).toEqual(["off", "low", "medium", "high", "xhigh", "max"]);
    // From the Claude 5 generation, leaving thinking out still thinks: no Off.
    for (const model of ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5", "claude-fable-5-1"])
      expect(vals(modelCaps("claude", model, true))).toEqual(["low", "medium", "high", "xhigh", "max"]);
    expect(vals(modelCaps("claude", "claude-sonnet-4-5-20250929", true))[0]).toBe("off");
  });
  it("z.ai: GLM 5.2+ effort levels, 4.7 always thinks, older models on/off", () => {
    expect(vals(modelCaps("zai", "glm-5.3", true))).toEqual(["low", "high", "max"]);
    expect(vals(modelCaps("zai", "glm-5.3-flash", true))).toEqual(["low", "high", "max"]);
    expect(vals(modelCaps("zai", "glm-5.2", true))).toEqual(["none", "low", "medium", "high", "max"]);
    expect(modelCaps("zai", "glm-5.3", true).defaultLevel).toBe("max");
    expect(modelCaps("zai", "glm-4.7", true).thinking).toEqual([]);
    expect(modelCaps("zai", "glm-4.5", true).style).toBe("boolean");
  });
  it("meta: max on Muse Wonder and Spark 1.3, not on contributor models", () => {
    expect(vals(modelCaps("meta", "muse-wonder-1.0", true)).slice(-1)[0]).toBe("max");
    expect(vals(modelCaps("meta", "muse-spark-1.3", true)).slice(-1)[0]).toBe("max");
    expect(vals(modelCaps("meta", "muse-spark-1.3-contributor", true)).slice(-1)[0]).toBe("xhigh");
  });
  it("deepseek: off/low/high/max; temperature only when thinking off", () => {
    // `low` is a distinct level on the v4 models, not folded into high.
    expect(vals(modelCaps("deepseek", "deepseek-v4-flash", true))).toEqual(["off", "low", "high", "max"]);
    expect(modelCaps("deepseek", "deepseek-v4-flash", true).temperature).toBe(false);
    expect(modelCaps("deepseek", "deepseek-v4-flash", false).temperature).toBe(true);
    // No model-NAME special cases: every deepseek model gets the same set, so the
    // provider's capability refresh is what corrects it.
    expect(vals(modelCaps("deepseek", "deepseek-v4-pro", true))).toEqual(["off", "low", "high", "max"]);
  });
  it("chatgpt: each model family's documented levels and default; plain gpt-* no thinking + temperature", () => {
    expect(vals(modelCaps("chatgpt", "gpt-5", false))).toEqual(["minimal", "low", "medium", "high"]);
    expect(vals(modelCaps("chatgpt", "gpt-5-mini", false))).toEqual(["minimal", "low", "medium", "high"]);
    expect(vals(modelCaps("chatgpt", "gpt-5.1", false))).toEqual(["none", "low", "medium", "high"]);
    expect(vals(modelCaps("chatgpt", "gpt-5.4-mini", false))).toEqual(["none", "low", "medium", "high", "xhigh"]);
    expect(modelCaps("chatgpt", "gpt-5.4-mini", false).defaultLevel).toBe("none");
    expect(vals(modelCaps("chatgpt", "gpt-5.5", false))).toEqual(["none", "low", "medium", "high", "xhigh"]);
    expect(vals(modelCaps("chatgpt", "gpt-5.6-terra", false))).toEqual(["none", "low", "medium", "high", "xhigh", "max"]);
    // GPT-6: no minimal; Astra and 6.1 Sol cannot turn reasoning off.
    for (const model of ["gpt-6-luna", "gpt-6-sol", "gpt-6.1-terra"]) {
      expect(vals(modelCaps("chatgpt", model, false))).toEqual(["none", "low", "medium", "high", "xhigh", "max"]);
      expect(modelCaps("chatgpt", model, false).defaultLevel).toBe("medium");
      expect(modelCaps("chatgpt", model, false).temperature).toBe(false);
    }
    for (const model of ["gpt-6-astra", "gpt-6.1-sol", "gpt-6.2-astra", "gpt-6.2-sol"])
      expect(vals(modelCaps("chatgpt", model, false))).toEqual(["low", "medium", "high", "xhigh", "max"]);
    expect(vals(modelCaps("chatgpt", "o3-mini", false))).toEqual(["low", "medium", "high"]);
    expect(modelCaps("chatgpt", "o3-mini", false).temperature).toBe(false);
    const g = modelCaps("chatgpt", "gpt-4o", false);
    expect(g.thinking).toEqual([]);
    expect(g.temperature).toBe(true);
  });
  it("ollama: boolean on/off + temperature", () => {
    const o = modelCaps("ollama", "llama3", false);
    expect(o.style).toBe("boolean");
    expect(vals(o)).toEqual(["off", "on"]);
    expect(o.temperature).toBe(true);
  });
  it("gemini: Google's per-model thinking levels, never temperature", () => {
    const table: Record<string, string[]> = {
      // Routed by Google to 3.5 Flash-Lite, which cannot turn reasoning off.
      "gemini-2.5-flash": ["low", "medium", "high"],
      "gemini-2.5-pro": ["low", "medium", "high"],
      "gemini-2.5-flash-lite": ["none", "low", "medium", "high"],
      "gemini-3-flash-preview": ["minimal", "low", "medium", "high"],
      "gemini-3.6-flash": ["minimal", "low", "medium", "high"],
      "gemini-3.1-flash-lite": ["minimal", "low", "medium", "high"],
      "gemini-3.5-flash-lite": ["minimal", "low", "medium", "high"],
      "gemini-3-pro-preview": ["low", "high"],
      "gemini-3.1-pro-preview": ["low", "medium", "high"],
      "gemini-3.8-flash": ["low", "medium", "high"],
      "gemini-4-argon": ["low", "medium", "high"],
      "gemini-4-neon": ["low", "medium", "high", "xhigh"],
      "gemini-4-hydrogen": ["low", "medium", "high", "xhigh"],
    };
    for (const [model, levels] of Object.entries(table)) {
      const g = modelCaps("gemini", model, false);
      expect(vals(g)).toEqual(levels);
      expect(g.temperature).toBe(false);
    }
    // Each model's own default, so an untouched control changes nothing.
    const defaults: Record<string, string> = {
      "gemini-3.6-flash": "medium", "gemini-3.8-flash": "medium", "gemini-4-argon": "medium",
      "gemini-4-carbon": "medium", "gemini-3.1-flash-lite": "minimal", "gemini-3.5-flash-lite": "minimal",
      "gemini-3.1-pro-preview": "high", "gemini-3-pro-preview": "high", "gemini-2.5-flash": "medium",
      "gemini-2.5-flash-lite": "none", "gemini-4-neon": "high", "gemini-4-hydrogen": "high",
      "gemini-3-flash-preview": "high",
    };
    for (const [model, level] of Object.entries(defaults))
      expect(modelCaps("gemini", model, false).defaultLevel, model).toBe(level);
    // An id Google answers with another model takes that model's controls: 3.8 Flash has no Minimal.
    expect(vals(modelCaps("gemini", "gemini-3.7-flash", false, { routed_to: "gemini-3.8-flash", deprecated: true })))
      .toEqual(["low", "medium", "high"]);
    // A level a real turn had refused goes; the rest of the control, and its default, stay.
    const refused = modelCaps("gemini", "gemini-3.6-flash", false, { refused_levels: ["minimal"] });
    expect(vals(refused)).toEqual(["low", "medium", "high"]);
    expect(refused.defaultLevel).toBe("medium");
    expect(modelCaps("gemini", "gemini-3.1-flash-lite", false, { refused_levels: ["minimal"] }).defaultLevel).toBe("low");
    const g15 = modelCaps("gemini", "gemini-1.5-pro", false);
    expect(g15.thinking).toEqual([]);
    expect(g15.temperature).toBe(false);
  });
  it("grok: off/low/high effort; temperature only when thinking off", () => {
    const off = modelCaps("grok", "grok-4", false);
    expect(off.style).toBe("effort");
    expect(vals(off)).toEqual(["off", "low", "high"]);
    expect(off.temperature).toBe(true);
    expect(modelCaps("grok", "grok-4", true).temperature).toBe(false);
    // Grok 4.5 and later always reason: no Off; xhigh from 4.6.
    expect(vals(modelCaps("grok", "grok-4.5", false))).toEqual(["low", "medium", "high"]);
    expect(vals(modelCaps("grok", "grok-4.7", false))).toEqual(["low", "medium", "high", "xhigh"]);
    // Grok 4.20 came between 4.1 and 4.3 and documents no effort.
    expect(modelCaps("grok", "grok-4.20-0309-reasoning", false).thinking).toEqual([]);
    expect(modelCaps("grok", "grok-4.20-0309-reasoning", false).temperature).toBe(false);
    expect(modelCaps("grok", "grok-4.20-0309-non-reasoning", false).thinking).toEqual([]);
    expect(modelCaps("grok", "grok-4.20-0309-non-reasoning", false).temperature).toBe(true);
    // Grok 4.3: none is its off, default low.
    const g43 = modelCaps("grok", "grok-4.3", true);
    expect(vals(g43)).toEqual(["none", "low", "medium", "high", "xhigh"]);
    expect(g43.defaultLevel).toBe("low");
    const base = { thinking: true, temperature: "", verbose: false };
    expect(buildOptions("grok", { ...base, effort: "" }, g43).effort).toBe("low");
    expect(buildOptions("grok", { ...base, effort: "none" }, g43).effort).toBe("none");
    expect(modelCaps("grok", "grok-4.7", false).defaultLevel).toBe("high");
    expect(modelCaps("grok", "grok-4.20-multi-agent", false).thinking).toEqual([]);
  });
  it("meta: Ember joins Wonder at max; each model starts at Meta's own default", () => {
    for (const model of ["muse-wonder-1.0", "muse-ember-1.0"]) {
      const caps = modelCaps("meta", model, true);
      expect(vals(caps), model).toContain("max");
      expect(caps.defaultLevel, model).toBe("max");
    }
    const spark = modelCaps("meta", "muse-spark-1.1", true);
    expect(vals(spark)).not.toContain("max");
    expect(spark.defaultLevel).toBe("high");
    expect(vals(spark)).not.toContain("off");
  });
  it("kimi: k3 effort levels, k2 boolean toggle, moonshot-v1 temperature only", () => {
    // K3 always reasons, so there is no off; low/high/max are the levels it takes.
    const k3 = modelCaps("kimi", "kimi-k3", true);
    expect(k3.style).toBe("effort");
    expect(vals(k3)).toEqual(["low", "high", "max"]);
    expect(k3.temperature).toBe(false);
    // The 1M-context variant is the same model family.
    expect(vals(modelCaps("kimi", "kimi-k3[1m]", true))).toEqual(["low", "high", "max"]);
    // Kimi's documented default for K3 is max.
    expect(k3.defaultLevel).toBe("max");
    // K2.x has no effort levels, just a thinking toggle.
    const k2 = modelCaps("kimi", "kimi-k2.6", true);
    expect(k2.style).toBe("boolean");
    expect(vals(k2)).toEqual(["off", "on"]);
    expect(k2.temperature).toBe(false);
    // Only the legacy models take temperature, and they have no thinking control.
    const legacy = modelCaps("kimi", "moonshot-v1-128k", false);
    expect(legacy.thinking).toEqual([]);
    expect(legacy.temperature).toBe(true);
  });
  it("meta: effort levels with no off and no max, never temperature", () => {
    // Muse Spark rejects reasoning_effort "none", and "max" is not a Meta level.
    const caps = modelCaps("meta", "muse-spark-1.1", true);
    expect(caps.style).toBe("effort");
    expect(vals(caps)).toEqual(["minimal", "low", "medium", "high", "xhigh"]);
    expect(caps.temperature).toBe(false);
  });
  it("an aggregator model starts at the default its catalog declares", () => {
    // OpenRouter's default_effort, recorded as thinking_default.
    const caps = modelCaps("openrouter" as never, "openai/gpt-6.3-astra", false,
      { effort_levels: ["low", "medium", "high", "xhigh", "max"], thinking_default: "medium" });
    expect(caps.defaultLevel).toBe("medium");
  });
  it("probe-only providers start at the model's documented default, not always high", () => {
    const levels = ["low", "medium", "high", "xhigh"];
    const start = (kind: string, model: string) =>
      modelCaps(kind as never, model, false, { effort_levels: levels }).defaultLevel;
    expect(start("groq", "openai/gpt-oss-120b")).toBe("medium");
    expect(start("cerebras", "gpt-oss-120b")).toBe("medium");
    expect(start("together", "openai/gpt-oss-20b")).toBe("medium");
    // Fireworks ids write a version's dot as "p".
    expect(start("fireworks", "accounts/fireworks/models/qwen3p8")).toBe("xhigh");
    expect(start("fireworks", "qwen3.8-max")).toBe("xhigh");
    expect(modelCaps("fireworks" as never, "accounts/fireworks/models/glm-5p2", false,
      { effort_levels: [...levels, "max"] }).defaultLevel).toBe("max");
    // Groq answers Qwen 3.8 without reasoning by default.
    expect(modelCaps("groq" as never, "qwen/qwen3.8-27b", false,
      { effort_levels: ["none", ...levels] }).defaultLevel).toBe("none");
    expect(modelCaps("cerebras" as never, "zai-glm-5.3-flash", false, { effort_levels: [...levels, "max"] }).defaultLevel)
      .toBe("max");
    expect(start("groq", "unknown-model")).toBe("high");
  });
  it("minimax: M3.1 Flash effort, M3 toggle, M2 always reasons; never temperature", () => {
    const flash = modelCaps("minimax", "MiniMax-M3.1-Flash", true);
    expect(vals(flash)).toEqual(["low", "medium", "high", "xhigh", "max"]);
    expect(flash.defaultLevel).toBe("max");
    // M4 always thinks and refuses thinking off, so it gets the same effort control and no Off.
    expect(vals(modelCaps("minimax", "MiniMax-M4", true))).toEqual(["low", "medium", "high", "xhigh", "max"]);
    const m3 = modelCaps("minimax", "MiniMax-M3", true);
    expect(m3.style).toBe("boolean");
    expect(vals(m3)).toEqual(["off", "on"]);
    expect(modelCaps("minimax", "MiniMax-M2.7", true).thinking).toEqual([]);
    // DeepSeek-Flash, which MiniMax also serves: Off and an effort, starting at high.
    const deepseek = modelCaps("minimax", "DeepSeek-Flash", true);
    expect(vals(deepseek)).toEqual(["off", "low", "medium", "high", "xhigh", "max"]);
    expect(deepseek.defaultLevel).toBe("high");
    // A model the table does not know keeps its own default: no guessed control.
    expect(modelCaps("minimax", "MiniMax-Internal-Model", true).thinking).toEqual([]);
    for (const caps of [flash, m3]) expect(caps.temperature).toBe(false);
  });

  it("mistral: each reasoning family's levels plus temperature", () => {
    for (const model of ["mistral-small-latest", "mistral-small-2603", "mistral-medium-3-5", "mistral-medium-latest"]) {
      const caps = modelCaps("mistral", model, true);
      expect(vals(caps)).toEqual(["none", "high"]);
      expect(caps.temperature).toBe(true);
    }
    for (const model of ["mistral-large-latest", "mistral-large-4-0"])
      expect(vals(modelCaps("mistral", model, true))).toEqual(["low", "medium", "high"]);
    expect(vals(modelCaps("mistral", "zai-glm-5-3", true))).toEqual(["low", "high", "max"]);
    const plain = modelCaps("mistral", "ministral-3b-2512", false);
    expect(vals(plain)).toEqual([]);
    expect(plain.temperature).toBe(true);
  });
  it("ollama cloud starts with the local compatibility fallback", () => {
    const caps = modelCaps("ollama_cloud", "gpt-oss:120b", false);
    expect(caps.style).toBe("boolean");
    expect(vals(caps)).toEqual(["off", "on"]);
    expect(caps.temperature).toBe(true);
  });
  it("infron: only measured levels create the thinking control", () => {
    expect(modelCaps("infron", "a/m", false).thinking).toEqual([]);
    const levels = ["minimal", "low", "medium", "high", "xhigh"];
    expect(modelCaps("infron", "a/m", false, { effort_levels: levels }).thinking.map((o) => o.value)).toEqual(levels);
  });
  it("openrouter: no thinking control, temperature only", () => {
    const caps = modelCaps("openrouter", "meta-llama/llama-3.3-70b-instruct", false);
    expect(caps.thinking).toEqual([]);
    expect(caps.temperature).toBe(true);
  });
  it("nvidia: no thinking control, temperature only", () => {
    const caps = modelCaps("nvidia", "meta/llama-3.3-70b-instruct", false);
    expect(caps.thinking).toEqual([]);
    expect(caps.temperature).toBe(true);
  });
});

describe("agentCLI generation options mapping", () => {
  it("claude sends thinking + effort; verbose maps to show_thinking", () => {
    const caps = modelCaps("claude", "claude-opus-4-8", true);
    expect(buildOptions("claude", { thinking: true, effort: "xhigh", temperature: "", verbose: false }, caps))
      .toEqual({ thinking: true, effort: "xhigh", show_thinking: false });
  });
  it("claude sends what the dropdown shows, not the stored values", () => {
    const o = { thinking: false, effort: "xhigh", temperature: "", verbose: true };
    // Sonnet 4.6 declares no xhigh: the dropdown shows the default, and that is sent.
    const s46 = modelCaps("claude", "claude-sonnet-4-6", true,
      { thinking: true, thinking_off: "disabled", effort_levels: ["low", "medium", "high", "max"] });
    expect(buildOptions("claude", { ...o, thinking: true }, s46)).toEqual({ thinking: true, effort: "high", show_thinking: true });
    // An Off carried over from another model is not sent where the model has none.
    const o55 = modelCaps("claude", "claude-opus-5-5", true);
    expect(buildOptions("claude", o, o55)).toEqual({ thinking: true, effort: "xhigh", show_thinking: true });
    expect(o55.defaultLevel).toBe("medium");
    expect(buildOptions("claude", { ...o, thinking: true, effort: "" }, o55).effort).toBe("medium");
    // Declared off switches give Claude 5 models a real Off; none takes it away.
    for (const [model, off] of [["claude-sonnet-5-5", "between_tools"], ["claude-opus-5", "disabled"]] as const) {
      const caps = modelCaps("claude", model, true, { thinking: true, thinking_off: off });
      expect(vals(caps)[0], model).toBe("off");
      expect(buildOptions("claude", o, caps), model).toEqual({ thinking: false, effort: "xhigh", show_thinking: true });
    }
    expect(vals(modelCaps("claude", "claude-opus-4-8", true, { thinking: true, thinking_off: "" }))[0]).toBe("low");
    // A model without effort levels gets only on and off, and sends no effort.
    const h45 = modelCaps("claude", "claude-haiku-4-5", true, { thinking: true, thinking_off: "disabled", effort: false });
    expect(h45.style).toBe("boolean");
    expect(vals(h45)).toEqual(["off", "on"]);
    expect(buildOptions("claude", { ...o, thinking: true }, h45)).toEqual({ thinking: true, effort: "", show_thinking: true });
    expect(buildOptions("claude", o, h45)).toEqual({ thinking: false, effort: "", show_thinking: true });
  });
  it("ollama follows the declared off switch and default level", () => {
    const o = { thinking: true, effort: "", temperature: "", verbose: false };
    const gptOss = modelCaps("ollama", "gpt-oss:20b", true,
      { thinking: true, effort_levels: ["low", "medium", "high"], thinking_off: "", thinking_default: "medium" });
    expect(vals(gptOss)).toEqual(["low", "medium", "high"]);
    expect(buildOptions("ollama", { ...o, thinking: false }, gptOss).effort).toBe("medium");
    const dsk = modelCaps("ollama", "deepseek-v4-pro:0813", true,
      { thinking: true, effort_levels: ["low", "high", "max"], thinking_off: "none", thinking_default: "low" });
    expect(vals(dsk)).toEqual(["off", "low", "high", "max"]);
    expect(buildOptions("ollama", o, dsk)).toEqual({ thinking: true, effort: "low", show_thinking: false });
    // A boolean model that cannot stop thinking shows only On.
    const always = modelCaps("ollama", "qwq", true, { thinking: true, thinking_off: "" });
    expect(vals(always)).toEqual(["on"]);
    expect(thinkValue(always, { ...o, thinking: false })).toBe("on");
    expect(buildOptions("ollama", { ...o, thinking: false }, always).thinking).toBe(true);
  });
  it("deepseek: thinking on -> toggle + effort, no temperature; off -> temperature", () => {
    const on = modelCaps("deepseek", "deepseek-chat", true);
    expect(buildOptions("deepseek", { thinking: true, effort: "max", temperature: "0.4", verbose: true }, on))
      .toEqual({ thinking: true, effort: "max", show_thinking: true });
    const off = modelCaps("deepseek", "deepseek-chat", false);
    expect(buildOptions("deepseek", { thinking: false, effort: "high", temperature: "0.4", verbose: false }, off))
      .toEqual({ thinking: false, temperature: 0.4, show_thinking: false });
  });
  it("chatgpt reasoning model sends reasoning effort only; plain model sends temperature", () => {
    const reason = modelCaps("chatgpt", "o3-mini", false);
    expect(buildOptions("chatgpt", { thinking: true, effort: "high", temperature: "0.5", verbose: false }, reason))
      .toEqual({ effort: "high", show_thinking: false });
    const plain = modelCaps("chatgpt", "gpt-4o", false);
    expect(buildOptions("chatgpt", { thinking: true, effort: "high", temperature: "0.5", verbose: false }, plain))
      .toEqual({ temperature: 0.5, show_thinking: false });
  });
  it("ollama boolean fallback sends thinking + temperature", () => {
    const caps = modelCaps("ollama", "llama3", false);
    expect(buildOptions("ollama", { thinking: false, effort: "high", temperature: "0.2", verbose: false }, caps))
      .toEqual({ thinking: false, temperature: 0.2, show_thinking: false });
  });
  it("gemini sends reasoning effort only, never temperature", () => {
    const caps = modelCaps("gemini", "gemini-3.5-flash", false);
    expect(buildOptions("gemini", { thinking: true, effort: "high", temperature: "0.3", verbose: false }, caps))
      .toEqual({ effort: "high", show_thinking: false });
  });
  it("kimi sends effort for k3 and the thinking flag for k2, never both", () => {
    // The two families take different API fields, so exactly one must be sent:
    // a thinking flag on K3 or an effort on K2 would be rejected upstream.
    const k3 = modelCaps("kimi", "kimi-k3", true);
    expect(buildOptions("kimi", { thinking: true, effort: "max", temperature: "0.5", verbose: false }, k3))
      .toEqual({ effort: "max", show_thinking: false });
    const k2 = modelCaps("kimi", "kimi-k2.6", true);
    expect(buildOptions("kimi", { thinking: true, effort: "max", temperature: "0.5", verbose: false }, k2))
      .toEqual({ thinking: true, show_thinking: false });
    const legacy = modelCaps("kimi", "moonshot-v1-128k", false);
    expect(buildOptions("kimi", { thinking: true, effort: "max", temperature: "0.5", verbose: false }, legacy))
      .toEqual({ temperature: 0.5, show_thinking: false });
  });
  it("meta sends reasoning effort only, never temperature", () => {
    const caps = modelCaps("meta", "muse-spark-1.1", true);
    expect(buildOptions("meta", { thinking: true, effort: "xhigh", temperature: "0.5", verbose: false }, caps))
      .toEqual({ effort: "xhigh", show_thinking: false });
  });
  it("grok: thinking on -> effort, no temp; off -> temperature", () => {
    const on = modelCaps("grok", "grok-4", true);
    expect(buildOptions("grok", { thinking: true, effort: "high", temperature: "0.5", verbose: false }, on))
      .toEqual({ thinking: true, effort: "high", show_thinking: false });
    const off = modelCaps("grok", "grok-4", false);
    expect(buildOptions("grok", { thinking: false, effort: "high", temperature: "0.5", verbose: false }, off))
      .toEqual({ thinking: false, temperature: 0.5, show_thinking: false });
  });
  it("minimax sends the toggle on M3, an effort on M3.1 Flash, never temperature", () => {
    const m3 = modelCaps("minimax", "MiniMax-M3", true);
    expect(buildOptions("minimax", { thinking: true, effort: "high", temperature: "0.5", verbose: true }, m3))
      .toEqual({ thinking: true, show_thinking: true });
    const flash = modelCaps("minimax", "MiniMax-M3.1-Flash", true);
    expect(buildOptions("minimax", { thinking: true, effort: "low", temperature: "0.5", verbose: true }, flash))
      .toEqual({ effort: "low", show_thinking: true });
  });
});

describe("agentCLI token formatting (fmtTokens)", () => {
  it("formats counts compactly across magnitudes", () => {
    // CLDR's short form: the suffix is a capital K in English, and in a locale
    // that groups by another magnitude the NUMBER changes too. Locale pinned so
    // this asserts the format rather than the test runner's environment.
    setFormatLocale({}, "en-US");
    expect(fmtTokens(0)).toBe("0");
    expect(fmtTokens(812)).toBe("812");
    expect(fmtTokens(2680)).toBe("2.7K");
    expect(fmtTokens(48_200)).toBe("48.2K");
    expect(fmtTokens(482_000)).toBe("482K");
    expect(fmtTokens(1_234_000)).toBe("1.2M");
  });
});

describe("AgentCliWindow pop-out", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  });

  it("keeps narrow mobile viewports in-app with reachable maximized controls", async () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );

    await waitFor(() => expect((screen.getByLabelText("Model") as HTMLSelectElement).value)
      .toBe("claude-opus-4-8"));
    expect(screen.getByRole("dialog", { name: "Agent Chat" })).toHaveClass("agentcli-maximized");
    expect(screen.queryByRole("button", { name: "Pop Out to a Separate Window" })).toBeNull();
    expect(screen.getByRole("button", { name: "Options" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Minimize" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
  });

  it("keeps normal and minimized title bars below mobile browser chrome", async () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    const getComputedStyle = window.getComputedStyle.bind(window);
    vi.spyOn(window, "getComputedStyle").mockImplementation((element) => {
      const style = getComputedStyle(element);
      Object.defineProperty(style, "scrollMarginTop", {
        configurable: true,
        value: "47px",
      });
      return style;
    });
    patchDurable({
      maximized: false,
      minimized: false,
      pos: { x: 20, y: 120 },
      pillPos: { x: -1, y: -1 },
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    const safeTop = 47;
    const chat = screen.getByRole("dialog", { name: "Agent Chat" });
    const titlebar = chat.querySelector(".agentcli-titlebar");
    if (!titlebar) throw new Error("Agent Chat title bar not found");

    fireEvent.pointerDown(titlebar, { clientX: 100, clientY: 120 });
    fireEvent.pointerMove(window, { clientX: 100, clientY: -500 });
    fireEvent.pointerUp(window);
    expect(chat.style.top).toBe(`${safeTop}px`);

    fireEvent.click(screen.getByRole("button", { name: "Minimize" }));
    await waitFor(() => expect(chat).toHaveClass("agentcli-minimized"));
    expect(chat.style.top).toBe(`${safeTop}px`);

    fireEvent.pointerDown(titlebar, { clientX: 100, clientY: safeTop });
    fireEvent.pointerMove(window, { clientX: 100, clientY: -500 });
    fireEvent.pointerUp(window);
    expect(chat.style.top).toBe(`${safeTop}px`);
  });

  describe.each([
    ["the title bar", ".agentcli-titlebar"],
    ["a resize edge", ".agentcli-resize-se"],
  ])("a drag of %s", (_name, selector) => {
    function open() {
      patchDurable({ maximized: false, minimized: false, pos: { x: 100, y: 120 }, size: { w: 440, h: 400 } });
      const view = render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                                          initialAccessKeyId="t1" onClose={() => {}} />);
      const chat = screen.getByRole("dialog", { name: "Agent Chat" });
      const box = () => [chat.style.left, chat.style.top, chat.style.width, chat.style.height].join(" ");
      return { view, box, handle: chat.querySelector<HTMLElement>(selector)! };
    }

    it("ends when the browser takes the touch over", () => {
      const { box, handle } = open();
      const before = box();
      fireEvent.pointerDown(handle, { button: 0, clientX: 200, clientY: 200 });
      fireEvent.pointerMove(window, { clientX: 230, clientY: 230 });
      const dragged = box();
      expect(dragged).not.toBe(before);
      fireEvent.pointerCancel(window);
      fireEvent.pointerMove(window, { clientX: 300, clientY: 300 });
      expect(box()).toBe(dragged);
    });

    it("starts with the main button only", () => {
      const { box, handle } = open();
      const before = box();
      fireEvent.pointerDown(handle, { button: 2, clientX: 200, clientY: 200 });
      fireEvent.pointerMove(window, { clientX: 230, clientY: 230 });
      expect(box()).toBe(before);
      fireEvent.pointerUp(window);
    });

    it("ends with the window, leaving nothing listening", () => {
      const { view, handle } = open();
      const added = vi.spyOn(window, "addEventListener");
      const removed = vi.spyOn(window, "removeEventListener");
      fireEvent.pointerDown(handle, { button: 0, clientX: 200, clientY: 200 });
      const listening = () => {
        const pointer = (calls: unknown[][]) => calls.filter(([type]) => String(type).startsWith("pointer")).length;
        return pointer(added.mock.calls) - pointer(removed.mock.calls);
      };
      expect(listening()).toBeGreaterThan(0);
      view.unmount();
      expect(listening()).toBe(0);
    });
  });

  it("moves the live chat into a minimal popup and back into Home Assistant", async () => {
    const { popup, iframe } = createPopupWindow();
    const open = vi.spyOn(window, "open").mockReturnValue(popup);
    const close = vi.spyOn(popup, "close");
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}}
                      hass={{ enableShortcuts: true, language: "zh-Hans" }} />,
    );

    const popOutButton = screen.getByRole("button", { name: "Pop Out to a Separate Window" });
    const popOutIcon = popOutButton.querySelector("svg");
    expect(popOutIcon).toHaveClass("lucide-square-arrow-out-up-right");
    expect(popOutIcon).toHaveAttribute("aria-hidden", "true");
    const inAppGearPath = screen.getByRole("button", { name: "Options" })
      .querySelector("svg path")?.getAttribute("d");
    expect(inAppGearPath).toBeTruthy();
    fireEvent.click(popOutButton);

    expect(open).toHaveBeenCalledWith(
      "",
      "phoenix-mcp-agent-chat",
      expect.stringContaining("popup=yes"),
    );
    const popupUi = within(popup.document.body);
    expect(popup.document.documentElement.lang).toBe("zh-Hans");
    expect(popup.document.querySelector('meta[name="viewport"]')).toHaveAttribute(
      "content", "width=device-width, initial-scale=1",
    );
    expect(popupUi.getByRole("dialog", { name: "Agent Chat" })).toHaveClass("agentcli-popped-out");
    const popInButton = popupUi.getByRole("button", { name: "Pop Back into Home Assistant" });
    expect(popInButton).toBeVisible();
    expect(popInButton.querySelector("svg")).toHaveClass("lucide-square-arrow-down-left");
    expect(popInButton.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    const popOutGear = popupUi.getByRole("button", { name: "Options" });
    // The header menu opens inside the separate window, not in Home Assistant's.
    fireEvent.click(popOutGear);
    expect(popup.document.querySelector('[role="menu"]')).not.toBeNull();
    expect(document.querySelector('[role="menu"]')).toBeNull();
    fireEvent.keyDown(popup.document.querySelector('[role="menu"]')!, { key: "Escape" });
    expect(popup.document.querySelector('[role="menu"]')).toBeNull();
    expect(popOutGear.querySelector("svg")).toHaveAttribute("viewBox", "0 0 24 24");
    expect(popOutGear.querySelector("svg path")?.getAttribute("d")).toBe(inAppGearPath);
    expect(popupUi.queryByRole("button", { name: "Minimize" })).toBeNull();
    expect(screen.queryByRole("dialog", { name: "Agent Chat" })).toBeNull();

    expect(focusAgentCliPopup()).toBe(true);
    expect(popup.focus).toHaveBeenCalledTimes(2);

    fireEvent.click(popInButton);
    await waitFor(() => expect(screen.getByRole("dialog", { name: "Agent Chat" })).toBeVisible());
    expect(close).toHaveBeenCalledOnce();
    expect(focusAgentCliPopup()).toBe(false);
    iframe.remove();
  });

  it("takes an announcement's frame from the popup, which stays shown with the main page hidden", async () => {
    const { popup, iframe } = createPopupWindow();
    vi.spyOn(window, "open").mockReturnValue(popup);
    vi.spyOn(window, "requestAnimationFrame").mockImplementation(() => 0);
    const popupFrames: FrameRequestCallback[] = [];
    vi.spyOn(popup, "requestAnimationFrame").mockImplementation((callback) => popupFrames.push(callback));
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "From the popup." });
      onEvent("done", {});
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    const textarea = popup.document.querySelector("textarea")!;
    fireEvent.change(textarea, { target: { value: "hello" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(popup.document.querySelector(".agentcli-body")?.textContent).toContain("From the popup."));
    const announcer = () => popup.document.querySelector(".sr-only[role='status']");

    await waitFor(() => expect(popupFrames.length).toBeGreaterThan(0));
    act(() => { for (const callback of popupFrames.splice(0)) callback(0); });
    expect(announcer()?.textContent).toBe("From the popup.");
    iframe.remove();
  });

  it("honors the profile-gated Shift+A toggle while the popup has focus", () => {
    const { popup, iframe } = createPopupWindow();
    vi.spyOn(window, "open").mockReturnValue(popup);
    const onClose = vi.fn();
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={onClose} hass={{ enableShortcuts: true }} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));

    const PopupKeyboardEvent = (popup as Window & { KeyboardEvent: typeof KeyboardEvent }).KeyboardEvent;
    popup.dispatchEvent(new PopupKeyboardEvent("keydown", {
      key: "A", code: "KeyA", shiftKey: true, bubbles: true,
    }));
    expect(onClose).toHaveBeenCalledOnce();
    iframe.remove();
  });

  it("reads the live shortcut profile setting in the popup", () => {
    const { popup, iframe } = createPopupWindow();
    vi.spyOn(window, "open").mockReturnValue(popup);
    const onClose = vi.fn();
    let shortcutsEnabled = false;
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={onClose}
                      getHass={() => ({ enableShortcuts: shortcutsEnabled })} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));

    const PopupKeyboardEvent = (popup as Window & { KeyboardEvent: typeof KeyboardEvent }).KeyboardEvent;
    const pressShortcut = () => popup.dispatchEvent(new PopupKeyboardEvent("keydown", {
      key: "A", code: "KeyA", shiftKey: true, bubbles: true,
    }));
    pressShortcut();
    expect(onClose).not.toHaveBeenCalled();

    shortcutsEnabled = true;
    pressShortcut();
    expect(onClose).toHaveBeenCalledOnce();
    iframe.remove();
  });

  it("does not abort an in-flight turn while moving between hosts", async () => {
    const { popup, iframe } = createPopupWindow();
    vi.spyOn(window, "open").mockReturnValue(popup);
    let requestSignal: AbortSignal | undefined;
    agentCliChat.mockImplementation((...args: unknown[]) => {
      requestSignal = args[2] as AbortSignal;
      return new Promise(() => {});
    });
    const view = render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} hass={{ enableShortcuts: true }} />,
    );

    fireEvent.change(screen.getByRole("textbox", { name: "Message Agent Chat" }), {
      target: { value: "keep working" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(requestSignal).toBeDefined());

    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    expect(requestSignal?.aborted).toBe(false);
    fireEvent.click(within(popup.document.body).getByRole("button", {
      name: "Pop Back into Home Assistant",
    }));
    await waitFor(() => expect(screen.getByRole("dialog", { name: "Agent Chat" })).toBeVisible());
    expect(requestSignal?.aborted).toBe(false);

    view.unmount();
    iframe.remove();
  });

  it("shows recovery guidance when the browser blocks the popup", () => {
    vi.spyOn(window, "open").mockReturnValue(null);
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} hass={{ enableShortcuts: true }} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Your browser blocked the pop-out. Allow pop-ups for Home Assistant, then try again.",
    );
  });

  it("warns before refresh without interrupting a pending approval, then recovers after pagehide", async () => {
    const { popup, iframe } = createPopupWindow();
    vi.spyOn(window, "open").mockReturnValue(popup);
    const PopupEvent = (popup as Window & { Event: typeof Event }).Event;
    const close = vi.spyOn(popup, "close").mockImplementation(() => {
      popup.dispatchEvent(new PopupEvent("pagehide"));
    });
    let emit: (name: string, payload: unknown) => void = () => {};
    let finish: () => void = () => {};
    agentCliChat.mockImplementation((_body, onEvent) => {
      emit = onEvent;
      return new Promise<void>((resolve) => { finish = resolve; });
    });
    patchDurable({ open: true });
    const onClose = vi.fn(() => patchDurable({ open: false }));
    const props = { accessKeys: ACCESS_KEYS, instances: INSTANCES, memoryChars: 960000,
      initialAccessKeyId: "t1", onClose };
    const view = render(<AgentCliWindow {...props} />);
    const idleUnload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(idleUnload);
    expect(idleUnload.defaultPrevented).toBe(false);
    fireEvent.change(screen.getByRole("textbox", { name: "Message Agent Chat" }), {
      target: { value: "await review" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledOnce());
    const signal = agentCliChat.mock.calls[0][2] as AbortSignal;
    act(() => emit("approval_required", { approval_id: "ap-refresh", tool_name: "create_helper" }));
    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    const popupUi = within(popup.document.body);
    expect(popupUi.getByRole("button", { name: "Approve" })).toBeVisible();

    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(true);
    expect(signal.aborted).toBe(false);
    expect(close).not.toHaveBeenCalled();
    expect(popupUi.getByRole("button", { name: "Approve" })).toBeVisible();

    act(() => window.dispatchEvent(new Event("pagehide")));
    expect(signal.aborted).toBe(true);
    expect(close).toHaveBeenCalledOnce();
    expect(focusAgentCliPopup()).toBe(false);
    expect(onClose).not.toHaveBeenCalled();
    expect(getDurable().open).toBe(true);
    // Read the actual persisted snapshot, without depending on a React remount.
    const stored = JSON.parse(localStorage.getItem("phx-agentcli-conversation:test-admin") || "{}");
    expect(stored.draft).toBe("await review");
    expect(stored.turns.at(-1).entries).toEqual(expect.arrayContaining([
      expect.objectContaining({ kind: "approval", approvalId: "ap-refresh", status: "cancelled" }),
    ]));
    expect(stored.turns.at(-1).messages).toEqual([]);
    await act(async () => {
      emit("assistant_delta", { text: "stale reply" });
      finish();
    });
    expect(screen.queryByText("stale reply")).toBeNull();
    // A cached page is usable too; a full reload restores the same saved state.
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
    const recoveredUnload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(recoveredUnload);
    expect(recoveredUnload.defaultPrevented).toBe(false);
    view.unmount();
    __reloadFromStorage();
    render(<AgentCliWindow {...props} />);
    expect(screen.getAllByRole("dialog", { name: "Agent Chat" })).toHaveLength(1);
    expect(screen.getByRole("textbox", { name: "Message Agent Chat" })).toHaveValue("await review");
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByText("Chat ended.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(agentCliChat.mock.calls[1][0].messages).toEqual([]);
    iframe.remove();
  });

  it("closes an idle popout on pagehide and removes navigation listeners on unmount", () => {
    const { popup, iframe } = createPopupWindow();
    vi.spyOn(window, "open").mockReturnValue(popup);
    const close = vi.spyOn(popup, "close").mockImplementation(() => {});
    const view = render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(false);
    act(() => window.dispatchEvent(new Event("pagehide")));
    expect(close).toHaveBeenCalledOnce();
    expect(screen.getByRole("dialog", { name: "Agent Chat" })).toBeVisible();
    view.unmount();
    window.dispatchEvent(new Event("pagehide"));
    expect(close).toHaveBeenCalledOnce();
    iframe.remove();
  });
});

describe("AgentCliWindow streaming", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    clearReasonDraft("ap9");
    clearReasonDraft("ap10");
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  });

  it("verifies restored approvals before showing actions and replaces an ended chat card", async () => {
    setSessionTurns([{ entries: [{ kind: "approval", approvalId: "old-chat", toolName: "create_helper", status: "pending" }], messages: [] }]);
    let resolve: (record: unknown) => void = () => {};
    getApproval.mockImplementationOnce(() => new Promise((done) => { resolve = done; }));
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                           initialAccessKeyId="t1" onClose={() => {}} />);
    expect(getApproval).toHaveBeenCalledWith("old-chat");
    for (const name of ["Review", "Approve", "Reject"]) {
      expect(screen.queryByRole("button", { name: new RegExp(`^${name}`) })).toBeNull();
    }
    await act(async () => resolve({ id: "old-chat", status: "cancelled", closure_reason: "agent_chat_ended" }));
    expect(screen.getByText("Chat ended.")).toBeVisible();
    expect(document.querySelector(".agentcli-approval")).toBeNull();
    expect(getSessionTurns()).toEqual(expect.arrayContaining([
      expect.objectContaining({ entries: [expect.objectContaining({ status: "cancelled", reason: "agent_chat_ended" })] }),
    ]));
  });

  it("retains server-confirmed pending approvals and catches delayed disconnect cleanup", async () => {
    vi.useFakeTimers();
    try {
      setSessionTurns([{ entries: [{ kind: "approval", approvalId: "pending-chat", toolName: "create_helper", status: "pending" }], messages: [] }]);
      getApproval.mockResolvedValueOnce({ id: "pending-chat", status: "pending", closure_reason: null });
      getApproval.mockResolvedValueOnce({ id: "pending-chat", status: "cancelled", closure_reason: "agent_chat_ended" });
      const view = render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                                         initialAccessKeyId="t1" onClose={() => {}} />);
      await act(async () => {});
      expect(screen.getByRole("button", { name: /^Review/ })).toBeVisible();
      await act(async () => vi.advanceTimersByTimeAsync(2000));
      expect(screen.getByText("Chat ended.")).toBeVisible();
      expect(screen.queryByRole("button", { name: /^Review/ })).toBeNull();
      expect(getApproval).toHaveBeenCalledTimes(2);
      view.unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it("settles a restored approval the server no longer holds, and stops asking about it", async () => {
    vi.useFakeTimers();
    try {
      setSessionTurns([{ entries: [{ kind: "approval", approvalId: "gone", toolName: "create_helper", status: "pending" }], messages: [] }]);
      getApproval.mockReset();
      // A failure that says nothing about the request is asked again.
      getApproval.mockRejectedValueOnce(Object.assign(new Error("Busy."), { status: 500 }));
      getApproval.mockRejectedValue(Object.assign(new Error("Approval not found."), { status: 404 }));
      const view = render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                                         initialAccessKeyId="t1" onClose={() => {}} />);
      await act(async () => {});
      const status = () => document.querySelector(".agentcli-approval-status")?.textContent;
      expect(status()).toBe("Loading...");
      await act(async () => vi.advanceTimersByTimeAsync(2000));
      expect(status()).toBe("Resolved");
      await act(async () => vi.advanceTimersByTimeAsync(10000));
      expect(getApproval).toHaveBeenCalledTimes(2);
      view.unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows how a restored approval ended as soon as the bus says so", async () => {
    const handlers: Record<string, (ev: unknown) => void> = {};
    const el = document.createElement("home-assistant");
    (el as unknown as { hass: unknown }).hass = { connection: {
      subscribeEvents: (cb: (ev: unknown) => void, event: string) => {
        handlers[event] = cb;
        return Promise.resolve(() => {});
      },
    } };
    document.body.appendChild(el);
    try {
      setSessionTurns([{ entries: [{ kind: "approval", approvalId: "slow", toolName: "create_helper", status: "pending" }], messages: [] }]);
      getApproval.mockImplementationOnce(() => new Promise(() => {}));
      render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                             initialAccessKeyId="t1" onClose={() => {}} />);
      act(() => handlers.phoenix_mcp_approval_resolved({ data: { approval_id: "slow", status: "approved" } }));
      expect(document.querySelector(".agentcli-approval-status")).toHaveTextContent("Approved");
    } finally {
      el.remove();
    }
  });

  it("does not let a stale restored approval read undo a newer execution claim", async () => {
    const handlers: Record<string, (ev: unknown) => void> = {};
    const el = document.createElement("home-assistant");
    (el as unknown as { hass: unknown }).hass = { connection: {
      subscribeEvents: (cb: (ev: unknown) => void, event: string) => {
        handlers[event] = cb;
        return Promise.resolve(() => {});
      },
    } };
    document.body.appendChild(el);
    try {
      setSessionTurns([{ entries: [{ kind: "approval", approvalId: "claimed-chat", toolName: "create_helper", status: "pending" }], messages: [] }]);
      let resolve: (record: unknown) => void = () => {};
      getApproval.mockImplementationOnce(() => new Promise((done) => { resolve = done; }));
      const view = render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                                         initialAccessKeyId="t1" onClose={() => {}} />);
      act(() => handlers.phoenix_mcp_approval_claimed({ data: { approval_id: "claimed-chat", claimed: true } }));
      await act(async () => resolve({ id: "claimed-chat", status: "pending", closure_reason: null }));
      expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
      view.unmount();
    } finally {
      el.remove();
    }
  });

  it("resizes only chat text in half-point steps and remembers the selection", async () => {
    const view = render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());

    const dialog = screen.getByRole("dialog", { name: "Agent Chat" });
    const textarea = screen.getByLabelText("Message Agent Chat") as HTMLTextAreaElement;
    expect(dialog.style.getPropertyValue("--phx-agentcli-text-size")).toBe("9.75pt");
    expect(textarea.rows).toBe(2);
    expect(Number.parseFloat(textarea.style.height)).toBeGreaterThan(0);

    const textSizeControls = screen.getByRole("group", { name: "Text size" });
    expect(within(textSizeControls).getAllByRole("button").map((button) => button.getAttribute("aria-label")))
      .toEqual(["Decrease Text Size", "Increase Text Size"]);

    fireEvent.click(screen.getByRole("button", { name: "Increase Text Size" }));
    expect(dialog.style.getPropertyValue("--phx-agentcli-text-size")).toBe("10.25pt");
    expect(getDurable().textSizePt).toBe(10.25);

    view.unmount();
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    expect(screen.getByRole("dialog", { name: "Agent Chat" }).style
      .getPropertyValue("--phx-agentcli-text-size")).toBe("10.25pt");
  });

  it.each(["home_companion", "custom"])("keeps visible and sent history consistent for %s", async (persona) => {
    agentCliChat.mockImplementation(async (body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: `Reply to ${body.user}` });
      onEvent("messages", { messages: [{ role: "user", content: body.user }, { role: "assistant", content: "reply" }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(<AgentCliWindow accessKeys={[{ ...ACCESS_KEYS[0], persona } as AccessKeyRecord]} instances={INSTANCES}
                           memoryChars={960000} initialAccessKeyId="t1" onClose={() => {}} />);
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByLabelText("Message Agent Chat");
    for (const prompt of ["first request", "second request"]) {
      fireEvent.change(textarea, { target: { value: prompt } });
      fireEvent.keyDown(textarea, { key: "Enter" });
      await waitFor(() => expect(screen.getAllByText(`Reply to ${prompt}`).length).toBeGreaterThan(0));
      await waitFor(() => expect(textarea).not.toBeDisabled());
    }
    const second = agentCliChat.mock.calls[1][0];
    if (persona === "home_companion") {
      expect(second.messages).toEqual([]);
      expect(screen.queryByText("first request")).toBeNull();
      expect(screen.queryByText("Reply to first request")).toBeNull();
      expect(JSON.stringify(getSessionTurns())).not.toContain("first request");
    } else {
      expect(second.messages).toHaveLength(2);
      expect(screen.getByText("first request")).toBeInTheDocument();
    }
    expect(screen.getByText("second request")).toBeInTheDocument();
  });

  it("retires a running turn when its account is removed and another is selected", async () => {
    const two: AgentCliInstance[] = [INSTANCES[0], { id: "i-other", kind: "chatgpt", name: "Other", model: "gpt" }];
    let emit!: (n: string, p: unknown) => void;
    let finish!: () => void;
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      emit = onEvent;
      await new Promise<void>((r) => { finish = r; });
    });
    const view = render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={two} memoryChars={960000}
                                        initialAccessKeyId="t1" onClose={() => {}} />);
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByLabelText("Message Agent Chat");
    fireEvent.change(textarea, { target: { value: "hello first account" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(agentCliChat.mock.calls[0][0].instance_id).toBe("i-claude");

    view.rerender(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={[two[1]]} memoryChars={960000}
                                  initialAccessKeyId="t1" onClose={() => {}} />);
    await act(async () => {
      emit("assistant_delta", { text: "STALE_REPLY" });
      emit("messages", { messages: [{ role: "assistant", content: "old-format" }] });
      emit("done", { stop_reason: "end_turn" });
      finish();
    });
    expect(screen.queryByText("STALE_REPLY")).toBeNull();

    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("done", { stop_reason: "end_turn" });
    });
    await waitFor(() => expect(textarea).not.toBeDisabled());
    fireEvent.change(textarea, { target: { value: "hello second account" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    expect(agentCliChat.mock.calls[1][0].instance_id).toBe("i-other");
    expect(JSON.stringify(agentCliChat.mock.calls[1][0].messages)).not.toContain("old-format");
  });

  it("does not send on the Enter that finishes an input method's composition", async () => {
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
      initialAccessKeyId={ACCESS_KEYS[0].id} onClose={() => {}} />);
    const textarea = await screen.findByRole("textbox");
    fireEvent.change(textarea, { target: { value: "你好" } });
    fireEvent.keyDown(textarea, { key: "Enter", isComposing: true });
    fireEvent.keyDown(textarea, { key: "Enter", keyCode: 229 });
    expect(agentCliChat).not.toHaveBeenCalled();
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
  });

  it("shows Phoenix's own refusal when it refuses before any reply, not a provider error", async () => {
    agentCliChat.mockImplementationOnce(async () => {
      throw Object.assign(new Error("The kill switch is on. Agent Chat is unavailable."), { status: 503, code: "kill_switch" });
    });
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
      initialAccessKeyId={ACCESS_KEYS[0].id} onClose={() => {}} />);
    const textarea = await screen.findByRole("textbox");
    fireEvent.change(textarea, { target: { value: "hello" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(await screen.findByText("The kill switch is on. Agent Chat is unavailable.")).toBeInTheDocument();
    expect(screen.queryByText("The provider is temporarily unavailable.")).toBeNull();
  });

  it.each(["account removed", "history cleared"])("drops a paused turn's Continue when the %s", async (how) => {
    const two: AgentCliInstance[] = [INSTANCES[0], { id: "i-other", kind: "chatgpt", name: "Other", model: "gpt" }];
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Still investigating." });
      onEvent("continue_required", { iterations: 10 });
      onEvent("done", { stop_reason: "tool_use" });
    });
    const view = render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={two} memoryChars={960000}
                                        initialAccessKeyId="t1" onClose={() => {}} />);
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByLabelText("Message Agent Chat");
    fireEvent.change(textarea, { target: { value: "look into it" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(await screen.findByText("Paused after 10 steps. Continue?")).toBeInTheDocument();

    if (how === "account removed") {
      view.rerender(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={[two[1]]} memoryChars={960000}
                                    initialAccessKeyId="t1" onClose={() => {}} />);
    } else {
      fireEvent.change(textarea, { target: { value: "/clear" } });
      fireEvent.keyDown(textarea, { key: "Enter" });
    }
    await waitFor(() => expect(screen.queryByText("Paused after 10 steps. Continue?")).toBeNull());
    expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
  });

  it("keeps the final events when the stream ends before React renders them", async () => {
    // A network read delivers the last frames and the end of the stream in one
    // task (Home Companion sends its whole answer as one delta right before
    // "done"), so the turn is finalized before any render of those events.
    agentCliChat.mockImplementation(async (body, onEvent: (n: string, p: unknown) => void) => {
      await Promise.resolve();
      onEvent("assistant_delta", { text: "The final answer." });
      onEvent("messages", { messages: [{ role: "user", content: body.user }, { role: "assistant", content: "x" }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                           initialAccessKeyId="t1" onClose={() => {}} />);
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByLabelText("Message Agent Chat");
    fireEvent.change(textarea, { target: { value: "what is the answer" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(textarea).not.toBeDisabled());
    expect(screen.getAllByText("The final answer.").length).toBeGreaterThan(0);
    await waitFor(() => {
      const saved = getSessionTurns() as Turn[];
      expect(saved[saved.length - 1]?.entries.map((e) => e.kind)).toEqual(["user", "assistant"]);
    });
  });

  it("streams a turn: user, assistant text, tool call/result, and approval flow", async () => {
    approveApproval.mockResolvedValue({});
    // Scripted event sequence delivered synchronously when a message is sent.
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("ready", { provider: "claude", model: "claude-opus-4-8" });
      onEvent("assistant_delta", { text: "Turning on " });
      onEvent("assistant_delta", { text: "the light." });
      onEvent("tool_call", { id: "tc1", name: "call_service", arguments: {} });
      onEvent("approval_required", { approval_id: "ap1", tool_name: "call_service", review_url: "/x" });
      onEvent("approval_resolved", { approval_id: "ap1", status: "approved" });
      onEvent("tool_result", { id: "tc1", name: "call_service", is_error: false, summary: "applied" });
      onEvent("tool_image", { id: "cam1", name: "get_entity_image", mime_type: "image/jpeg",
        data: "aW1hZ2U=", alt: "Front door camera" });
      onEvent("messages", { messages: [{ role: "user", content: "hi" }, { role: "assistant", content: "ok" }] });
      onEvent("done", { stop_reason: "end_turn" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());

    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "turn on the light" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    // User bubble + streamed assistant text. The completed reply also appears
    // in the sr-only live announcer, hence getAllByText.
    expect(screen.getByText("turn on the light")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText(/Turning on the light\./).length).toBeGreaterThan(0));
    // The finished reply is announced to assistive tech via the status region.
    await waitFor(() => expect(document.querySelector(".agentcli-window .sr-only[role='status']")?.textContent).toBe("Turning on the light."));
    // The approval card resolved (buttons replaced by the status label, which
    // is the catalog's, never the server's raw slug).
    await waitFor(() => expect(screen.getByText("Approved")).toBeInTheDocument());
    // Verbose is off by default: the tool-result detail is hidden.
    expect(screen.queryByText(/applied/)).toBeNull();
    const image = screen.getByRole("img", { name: "Image returned by get_entity_image" });
    expect(image).toHaveAttribute("src", "data:image/jpeg;base64,aW1hZ2U=");
    expect(image.closest("figure")).toHaveClass("agentcli-tool-image");
  });

  it("names an action a guardrail held by what it is, not by Phoenix's internal tool", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", { approval_id: "ap1", tool_name: "call_service_rule_approved", review_url: "/x" });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000} initialAccessKeyId="t1" onClose={() => {}} />);
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "unlock the door" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(await screen.findByText(t("common.ruleGatedAction"))).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("call_service_rule_approved");
  });

  it("offers Review but no Approve for a request that asks for a typed value", async () => {
    // The value can be typed only in Review, so the chat card cannot approve it.
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("ready", { provider: "claude", model: "claude-opus-4-8" });
      onEvent("approval_required", { approval_id: "ap1", tool_name: "set_esphome_secret", review_url: "/x",
        diff: { kind: "system_action", summary: "Add ESPHome secret 'api_key'", approver_input: { name: "api_key" } } });
      onEvent("approval_required", { approval_id: "ap2", tool_name: "call_service", review_url: "/x",
        diff: { kind: "service_preview", summary: "Turn on" } });
      // A list is not a request for a value, here as in Review and on the server.
      onEvent("approval_required", { approval_id: "ap3", tool_name: "call_service", review_url: "/x",
        diff: { kind: "service_preview", summary: "Turn off", approver_input: ["api_key"] } });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "store the key" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(screen.getAllByRole("button", { name: "Review…" })).toHaveLength(3));
    expect(screen.getAllByRole("button", { name: "Approve" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Reject" })).toHaveLength(3);
  });

  it("pauses at the round-cap checkpoint and resumes with continue:true on Continue", async () => {
    // First turn ends with continue_required; second turn (Continue) must send
    // continue:true and no new user message, re-sending the held conversation.
    agentCliChat
      .mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
        onEvent("tool_call", { id: "tc1", name: "get_history", arguments: {} });
        onEvent("tool_result", { id: "tc1", name: "get_history", is_error: false, summary: "…" });
        onEvent("continue_required", { iterations: 20, turn_started_at: "2026-11-01T09:00:00+00:00" });
        onEvent("messages", { messages: [{ role: "user", content: "why" }, { role: "assistant", content: "looking" }] });
        onEvent("done", { stop_reason: "tool_use" });
      })
      .mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
        onEvent("assistant_delta", { text: "It was the PIR automation." });
        onEvent("messages", { messages: [] });
        onEvent("done", { stop_reason: "end_turn" });
      });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());

    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "why did the light turn on" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    // The checkpoint control appears with the round count.
    const continueBtn = await screen.findByRole("button", { name: "Continue" });
    expect(screen.getByText(/Paused after 20 steps/)).toBeInTheDocument();
    expect(screen.getByText(/Paused after 20 steps/).closest('[role="status"]')).toHaveClass("phx-status-region");

    fireEvent.click(continueBtn);

    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    const secondBody = agentCliChat.mock.calls[1][0] as Record<string, unknown>;
    expect(secondBody.continue).toBe(true);
    expect(secondBody.user).toBeUndefined();
    // The paused turn's start goes back, so the server repeats the time note its reasoning followed.
    expect(secondBody.turn_started_at).toBe("2026-11-01T09:00:00+00:00");
    // The held conversation from the paused turn is re-sent.
    expect((secondBody.messages as unknown[]).length).toBe(2);
    // The resumed answer streams in, and the checkpoint control is gone.
    await waitFor(() => expect(screen.getAllByText(/It was the PIR automation\./).length).toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
  });

  it("shows a Home-focused refusal with no way to override it", async () => {
    agentCliChat.mockImplementationOnce(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "This conversation is in Home-focused mode." });
      onEvent("focus_declined", {});
      onEvent("messages", { messages: [
        { role: "user", content: "write a sort algorithm" },
        { role: "assistant", content: "This conversation is in Home-focused mode." },
      ] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByRole("textbox", { name: "Message Agent Chat" });
    fireEvent.change(textarea, { target: { value: "write a sort algorithm" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(screen.getAllByText("This conversation is in Home-focused mode.").length)
      .toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: "Answer anyway" })).toBeNull();
    expect(agentCliChat).toHaveBeenCalledTimes(1);
    expect(agentCliChat.mock.calls[0][0]).not.toHaveProperty("home_focus_bypass");
  });

  it("shows the rejection reason and the approved-but-failed detail on resolved approvals", async () => {
    // A bare "rejected" hides why: an admin's Approve whose executor failed would
    // read as a refusal. The resolved card must carry the reason.
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", { approval_id: "ap1", tool_name: "add_dashboard_card", review_url: "/x" });
      onEvent("approval_resolved", { approval_id: "ap1", status: "rejected", reason: "wrong sensor, use the outdoor one" });
      onEvent("approval_required", { approval_id: "ap2", tool_name: "edit_dashboard_card", review_url: "/x" });
      onEvent("approval_resolved", { approval_id: "ap2", status: "execution_failed", reason: "This configuration changed since you last read it" });
      onEvent("approval_required", { approval_id: "ap3", tool_name: "call_service", review_url: "/x" });
      onEvent("approval_resolved", { approval_id: "ap3", status: "cancelled", reason: "agent_chat_ended" });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "add the card" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    // The operator's own words ask for a modification, so the card reads as one.
    await waitFor(() => expect(document.querySelector(".agentcli-approval-status")?.textContent).toContain("Modification requested"));
    expect(screen.queryByText(/Rejected/)).toBeNull();
    expect(screen.getByText(/wrong sensor, use the outdoor one/)).toBeInTheDocument();
    // The same label also reaches the live region (the announcement resolves the
    // status through the catalog), so scope this to the card.
    const statuses = Array.from(document.querySelectorAll(".agentcli-approval-status"));
    expect(statuses.map((n) => n.textContent).join(" ")).toContain("Approved, but execution failed");
    expect(screen.getByText(/changed since you last read it/)).toBeInTheDocument();
    expect(screen.getByText("Chat ended.")).toBeInTheDocument();
  });

  it("localizes a keyed server error in both the transcript and live announcement", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("error", {
        code: "provider_retry_exhausted",
        message: "Could not reach the provider after retrying. raw upstream detail",
        message_params: { seconds: 12, detail: "raw upstream detail" },
      });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "retry" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    const localized = "Phoenix retried for about 12 s, but the provider did not answer. raw upstream detail";
    expect(await screen.findByText(localized)).toBeInTheDocument();
    const announcer = document.querySelector(".agentcli-window .sr-only[role='status']");
    await waitFor(() => expect(announcer?.textContent).toBe(`Error: ${localized}`));
  });

  it("replaces Working with the server's status line and drops it once the reply shows", async () => {
    let finish: () => void = () => {};
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("status", { provider: "Gemini", step: 1, tools: 0, phase: "waiting", seconds: 0 });
      await new Promise<void>((resolve) => { finish = resolve; });
      onEvent("status", { provider: "Gemini", step: 2, tools: 1, phase: "retrying", seconds: 0,
                          attempt: 2, detail: "High demand." });
      await new Promise<void>((resolve) => { finish = resolve; });
      onEvent("status", { provider: "Gemini", step: 2, tools: 1, phase: "waiting", seconds: 30,
                          attempt: 2, detail: "High demand." });
      await new Promise<void>((resolve) => { finish = resolve; });
      onEvent("assistant_delta", { text: "There are 12 lights." });
      await new Promise<void>((resolve) => { finish = resolve; });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "how many lights?" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    const line = () => document.querySelector(".agentcli-working")?.textContent;

    await waitFor(() => expect(line()).toBe("Waiting for Gemini"));
    await act(async () => finish());
    await waitFor(() => expect(line()).toBe("Step 2 · 1 tool run · Gemini reported: High demand. Retrying (attempt 2)"));
    await act(async () => finish());
    await waitFor(() => expect(line()).toBe("Step 2 · 1 tool run · Gemini reported: High demand. Retry 2: no reply yet (30 s)"));
    await act(async () => finish());
    await waitFor(() => expect(line()).toBe("Working…"));
    await act(async () => finish());
  });

  it("localizes an explicitly identified exhausted provider rate limit", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("error", {
        code: "provider_rate_limit_exhausted",
        message: "unlocalized fallback",
        message_params: { seconds: 12, detail: "Rate limit exceeded" },
        rate_limit: {
          tokens_minute_limit: 50000,
          tokens_minute_remaining: 0,
          tokens_month_limit: 4000000,
          tokens_month_remaining: 3991234,
          requests_second_limit: 1,
          requests_second_remaining: 0,
          retry_after_seconds: 48,
          authorization: "must never render",
        },
      });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "retry" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    const expected =
      "Phoenix retried for about 12 s, but the provider's rate limit was still exceeded. " +
      "Provider detail: Rate limit exceeded\n" +
      "Tokens this minute: 0 remaining of 50,000.\n" +
      "Tokens this month: 3,991,234 remaining of 4,000,000.\n" +
      "Requests this second: 0 remaining of 1.\n" +
      "Provider retry-after: 48 s.";
    await waitFor(() => expect(document.querySelector(".agentcli-error")?.textContent).toBe(`Error: ${expected}`));
    expect(screen.queryByText(/must never render/)).not.toBeInTheDocument();
  });

  it("shows the provider's own sentence under a refused request", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("error", {
        code: "provider_rejected",
        message: "Provider request failed (HTTP 400).",
        provider_detail: "input_schema does not support oneOf, allOf, or anyOf at the top level",
      });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "error" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "hi" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    // A refused request is not an outage, and the operator sees why it was refused.
    const expected = "The provider refused this request. Phoenix won't retry it.\n"
      + "Provider detail: input_schema does not support oneOf, allOf, or anyOf at the top level";
    await waitFor(() => expect(document.querySelector(".agentcli-error")?.textContent).toBe(`Error: ${expected}`));
  });

  it("shows tool activity only when verbose output is enabled", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("tool_call", { id: "tc1", name: "get_overview", arguments: {} });
      onEvent("tool_result", { id: "tc1", name: "get_overview", is_error: false, summary: "90 entities" });
      onEvent("assistant_delta", { text: "You have 9 lights." });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    // Enable verbose via the gear popover.
    pickChatMenu("Show Verbose Output");
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "how many lights?" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(screen.getByText(/You have 9 lights\./)).toBeInTheDocument());
    // With verbose on, the tool call + result detail are visible.
    expect(screen.getAllByText("get_overview").length).toBeGreaterThan(0);
    expect(screen.getByText(/90 entities/)).toBeInTheDocument();
  });

  it("token-usage footer accumulates across turns, resets on /clear, and hides via the gear toggle", async () => {
    // Turn 1: two usage events (turn-cumulative from the server); the footer
    // shows the newest totals plus the newest call's context size. Locale
    // pinned because the footer renders CLDR's compact form, which differs
    // per language (48.2K in English, 4.8万 in Chinese).
    setFormatLocale({}, "en-US");
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("usage", { input_tokens: 1000, output_tokens: 50, context_tokens: 1000 });
      onEvent("assistant_delta", { text: "Hi." });
      onEvent("usage", { input_tokens: 2600, output_tokens: 80, context_tokens: 1600 });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    // Enabled by default, rendered even before any usage arrives.
    expect(screen.getByText(/Session 0 tokens/)).toBeInTheDocument();

    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "hello" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(screen.getByText(/Session 2\.7K tokens · context 1\.6K/)).toBeInTheDocument());

    // Turn 2 adds onto the session base (2600 in + 80 out carried over).
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("usage", { input_tokens: 3000, output_tokens: 100, context_tokens: 3000 });
      onEvent("assistant_delta", { text: "Again." });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    fireEvent.change(textarea, { target: { value: "more" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    // 2680 + 3100 = 5780 total; context is the newest call's input.
    await waitFor(() => expect(screen.getByText(/Session 5\.8K tokens · context 3K/)).toBeInTheDocument());

    // /clear resets the counter with the conversation.
    fireEvent.change(textarea, { target: { value: "/clear" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(screen.getByText(/Session 0 tokens/)).toBeInTheDocument());

    // The gear toggle hides the entire footer, including both text controls,
    // and persists the choice.
    pickChatMenu("Show Footer");
    expect(screen.queryByText(/Session 0 tokens/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Decrease Text Size" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Increase Text Size" })).toBeNull();
    expect(getDurable().showFooter).toBe(false);
  });

  it("timestamps are off by default and appear on message bubbles via the gear toggle", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Hello there." });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "hi" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(screen.getAllByText("Hello there.").length).toBeGreaterThan(0));
    // Default off: no timestamp elements anywhere.
    expect(document.querySelector(".agentcli-ts")).toBeNull();

    // Toggle on: both the user and assistant bubbles show a time, and the
    // choice persists.
    pickChatMenu("Show Timestamps");
    await waitFor(() => expect(document.querySelectorAll(".agentcli-ts").length).toBe(2));
    for (const el of document.querySelectorAll(".agentcli-ts")) {
      expect(el.textContent?.trim()).toBeTruthy();
    }
    expect(getDurable().showTimestamps).toBe(true);
  });

  it("copies timestamped bubble text and returns from checkmark to copy", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Copy this response." });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "copy it" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(screen.getByText("Copy this response.")).toBeInTheDocument());

    pickChatMenu("Show Timestamps");
    const copyButtons = screen.getAllByRole("button", { name: "Copy" });
    expect(copyButtons).toHaveLength(2);

    vi.useFakeTimers();
    try {
      await act(async () => {
        fireEvent.click(copyButtons[1]);
        await Promise.resolve();
      });
      expect(writeText).toHaveBeenCalledWith("Copy this response.");
      // The check shows for one second, and the button keeps its name throughout.
      expect(document.querySelectorAll(".phx-copy.is-copied")).toHaveLength(1);
      act(() => vi.advanceTimersByTime(999));
      expect(document.querySelectorAll(".phx-copy.is-copied")).toHaveLength(1);
      act(() => vi.advanceTimersByTime(1));
      expect(document.querySelectorAll(".phx-copy.is-copied")).toHaveLength(0);
      expect(screen.getAllByRole("button", { name: "Copy" })).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not render orphaned timestamps for hidden thinking-only messages", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("thinking_delta", { text: "Checking history." });
      onEvent("tool_call", { id: "tool-1", name: "get_history", arguments: {} });
      onEvent("tool_result", { id: "tool-1", name: "get_history", summary: "Found states." });
      onEvent("thinking_delta", { text: "Checking the logbook." });
      onEvent("tool_call", { id: "tool-2", name: "get_logbook", arguments: {} });
      onEvent("tool_result", { id: "tool-2", name: "get_logbook", summary: "Found events." });
      onEvent("assistant_delta", { text: "The AC turned off at 05:14." });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());

    pickChatMenu("Show Timestamps");
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "why did it turn off?" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(screen.getByText("The AC turned off at 05:14.")).toBeInTheDocument());
    expect(document.querySelectorAll(".agentcli-msg-assistant").length).toBe(1);
    expect(document.querySelectorAll(".agentcli-ts").length).toBe(2);

    // Turning verbose output on makes the two thinking-only messages visible,
    // so their timestamps become visible with them rather than on their own.
    pickChatMenu("Show Verbose Output");
    await waitFor(() => expect(document.querySelectorAll(".agentcli-msg-assistant").length).toBe(3));
    expect(document.querySelectorAll(".agentcli-ts").length).toBe(4);
  });

  it("token-usage footer says so when a provider reports no usage, and recovers when one does", async () => {
    // A completed turn with no usage events marks the footer (a forever-zero
    // counter would read as broken); a later turn that DOES report replaces it.
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Quiet provider." });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "hi" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(screen.getByText("No usage data available from this provider")).toBeInTheDocument());

    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("usage", { input_tokens: 500, output_tokens: 20, context_tokens: 500 });
      onEvent("assistant_delta", { text: "Chatty provider." });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    fireEvent.change(textarea, { target: { value: "again" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(screen.getByText(/Session 520 tokens · context 500/)).toBeInTheDocument());
    expect(screen.queryByText("No usage data available from this provider")).toBeNull();
  });

  it("Cancel keeps the partial turn in the transcript instead of wiping it", async () => {
    // A long agentic exchange is one turn, so Cancel must not drop the live
    // entries and erase the visible conversation. It folds the partial turn into
    // the transcript, flips any still-pending approval card to cancelled
    // (matching the server's orphan cleanup), and adds a Cancelled marker, while
    // still restoring the query for editing.
    agentCliChat.mockImplementation((_body, onEvent: (n: string, p: unknown) => void, signal) => {
      onEvent("assistant_delta", { text: "Working on it." });
      onEvent("approval_required", { approval_id: "ap1", tool_name: "add_dashboard_card", review_url: "/x" });
      // Stay in flight until aborted, like a real streaming request.
      return new Promise((_resolve, reject) => {
        (signal as AbortSignal).addEventListener("abort",
          () => reject(new DOMException("Aborted", "AbortError")));
      });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "add a chart card" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(screen.getByText("Working on it.")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Stop" }));

    // The partial turn stays visible with a Cancelled marker appended. The
    // user bubble is asserted via its class because the restored textarea
    // value also matches the raw text.
    // A screen reader hears who wrote it first.
    expect(document.querySelector(".agentcli-msg-user")?.textContent).toBe("You said: add a chart card");
    expect(screen.getByText("Working on it.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Cancelled.")).toBeInTheDocument());
    // The pending approval card resolved to cancelled: buttons gone.
    expect(screen.getByText("Cancelled")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    // The query is restored to the input box for editing and resending.
    expect((textarea as HTMLTextAreaElement).value).toBe("add a chart card");
  });

  it("ignores a cancelled turn's late events and finalizer after a resend starts", async () => {
    const callbacks: Array<(name: string, payload: unknown) => void> = [];
    const resolvers: Array<() => void> = [];
    agentCliChat.mockImplementation((_body, onEvent: (name: string, payload: unknown) => void) => {
      callbacks.push(onEvent);
      return new Promise<void>((resolve) => { resolvers.push(resolve); });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    const textarea = await screen.findByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "turn A" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));

    fireEvent.change(textarea, { target: { value: "turn B" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(2));
    act(() => callbacks[1]("assistant_delta", { text: "current B" }));
    expect(screen.getAllByText("current B").length).toBeGreaterThan(0);

    act(() => callbacks[0]("assistant_delta", { text: "late A" }));
    await act(async () => { resolvers[0](); });
    expect(screen.queryByText("late A")).toBeNull();
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();

    act(() => callbacks[1]("messages", { messages: [] }));
    await act(async () => { resolvers[1](); });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Stop" })).toBeNull());
    expect(screen.getAllByText("current B").length).toBeGreaterThan(0);
  });

  it("the /clear slash command starts a new conversation without calling the model", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Hello there." });
      onEvent("messages", { messages: [{ role: "user", content: "hi" }, { role: "assistant", content: "ok" }] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());

    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "hi" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    // Transcript + sr-only announcer both carry the finished reply.
    await waitFor(() => expect(screen.getAllByText("Hello there.").length).toBeGreaterThan(0));

    // /clear wipes the transcript (including the live announcer), does not call
    // the model, and is not itself rendered as a user message.
    fireEvent.change(textarea, { target: { value: "/clear" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(screen.queryByText("Hello there.")).toBeNull());
    expect(agentCliChat).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("/clear")).toBeNull();
    expect((textarea as HTMLTextAreaElement).value).toBe("");
  });

  it("Claude thinking dropdown folds on/off with effort and persists", async () => {
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    // Single dropdown (no separate effort control), with the connection fields.
    fireEvent.click(screen.getByTitle("Change Connection"));
    const sel = screen.getByLabelText("Thinking") as HTMLSelectElement;
    expect(sel).toBeVisible();
    expect(sel.value).toBe("high");
    fireEvent.change(sel, { target: { value: "off" } });
    expect(getDurable().options.thinking).toBe(false);
    fireEvent.change(sel, { target: { value: "low" } });
    expect(getDurable().options).toMatchObject({ thinking: true, effort: "low" });
  });

  it("Approve button calls the approve endpoint", async () => {
    approveApproval.mockResolvedValue({});
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", { approval_id: "ap9", tool_name: "restart_ha", review_url: "/x" });
      // Do not resolve; leave the buttons up so the test can click Approve.
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "tool_use" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "restart" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(screen.getByText("Approve")).toBeInTheDocument());
    // The card also offers a Review link to the full approval in the panel.
    expect(screen.getByText("Review…")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Approve"));
    expect(approveApproval).toHaveBeenCalledWith("ap9");
  });

  it("keeps the desktop chat open while opening an approval review", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", {
        approval_id: "ap9",
        tool_name: "restart_ha",
        review_url: "javascript:alert(1)",
      });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "tool_use" });
    });
    const locationChanged = vi.fn();
    window.addEventListener("location-changed", locationChanged);
    try {
      render(
        <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                        initialAccessKeyId="t1" onClose={() => {}} />,
      );
      const textarea = await screen.findByPlaceholderText(/Message Agent Chat/i);
      fireEvent.change(textarea, { target: { value: "restart" } });
      fireEvent.keyDown(textarea, { key: "Enter" });

      fireEvent.click(await screen.findByText("Review…"));

      expect(screen.getByRole("dialog", { name: "Agent Chat" }))
        .not.toHaveClass("agentcli-minimized");
      expect(window.location.pathname + window.location.hash)
        .toBe("/phoenix-mcp/approvals/ap9");
      expect(locationChanged).toHaveBeenCalledOnce();

      // A panel decision must not change a desktop window that Review left open.
      notifyAgentChatReviewDecided("ap9");
      expect(screen.getByRole("dialog", { name: "Agent Chat" }))
        .not.toHaveClass("agentcli-minimized");
    } finally {
      window.removeEventListener("location-changed", locationChanged);
    }
  });

  it("returns a mobile chat to its pre-review mode after the review succeeds", async () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    patchDurable({ pillPos: { x: 120, y: 300 } });
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", {
        approval_id: "ap-mobile",
        tool_name: "restart_ha",
        review_url: "/phoenix-mcp/approvals/ap-mobile",
      });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "tool_use" });
    });
    const reviewOpened = vi.fn();
    window.addEventListener(AGENTCHAT_REVIEW_OPENED_EVENT, reviewOpened);
    try {
      render(
        <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                        initialAccessKeyId="t1" onClose={() => {}} />,
      );
      const dialog = screen.getByRole("dialog", { name: "Agent Chat" });
      expect(dialog).toHaveClass("agentcli-maximized");
      const textarea = await screen.findByPlaceholderText(/Message Agent Chat/i);
      fireEvent.change(textarea, { target: { value: "restart" } });
      fireEvent.keyDown(textarea, { key: "Enter" });

      fireEvent.click(await screen.findByText("Review…"));
      await waitFor(() => expect(dialog).toHaveClass("agentcli-minimized"));
      expect(dialog).toHaveClass("agentcli-reviewing");
      expect(dialog.style.left).toBe(`${window.innerWidth - 44 - 8}px`);
      expect(dialog.style.top).not.toBe("300px");
      expect(reviewOpened).toHaveBeenCalledOnce();

      // The global Agent Chat layer is hidden while the panel-owned review modal
      // is open. Closing the modal reveals only the compact mobile restore pill,
      // not the full titlebar, which would cover the approvals panel.
      notifyAgentChatReviewClosed("ap-mobile");
      await waitFor(() => expect(dialog).not.toHaveClass("agentcli-reviewing"));
      expect(dialog).toHaveClass("agentcli-minimized");
      expect(within(dialog).getByRole("button", { name: "Restore" }))
        .toHaveClass("agentcli-mobile-pill");

      notifyAgentChatReviewDecided("ap-mobile");
      await waitFor(() => expect(dialog).toHaveClass("agentcli-maximized"));
      expect(dialog).not.toHaveClass("agentcli-minimized");
    } finally {
      window.removeEventListener(AGENTCHAT_REVIEW_OPENED_EVENT, reviewOpened);
    }
  });

  it("comes back full screen when its phone icon is tapped", () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    const dialog = screen.getByRole("dialog", { name: "Agent Chat" });
    expect(dialog).toHaveClass("agentcli-maximized");
    fireEvent.click(within(dialog).getByRole("button", { name: "Minimize" }));
    expect(dialog).toHaveClass("agentcli-minimized");
    fireEvent.click(within(dialog).getByRole("button", { name: "Restore" }));
    expect(dialog).toHaveClass("agentcli-maximized");
  });

  it("drags the phone circle, keeps it there, and a tap still opens Chat", () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    const dialog = screen.getByRole("dialog", { name: "Agent Chat" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Minimize" }));
    const left = parseInt(dialog.style.left, 10);
    const drag = (dx: number, dy: number) => {
      const circle = within(dialog).getByRole("button", { name: "Restore" });
      fireEvent.pointerDown(circle, { clientX: 300, clientY: 100 });
      fireEvent.pointerMove(window, { clientX: 300 + dx, clientY: 100 + dy });
      fireEvent.pointerUp(window);
      fireEvent.click(circle);
    };

    drag(3, 2);  // a shaky tap is a tap
    expect(dialog).toHaveClass("agentcli-maximized");
    fireEvent.click(within(dialog).getByRole("button", { name: "Minimize" }));
    expect(parseInt(dialog.style.left, 10)).toBe(left);

    drag(-200, 150);
    expect(dialog).toHaveClass("agentcli-minimized");
    expect(parseInt(dialog.style.left, 10)).toBe(left - 200);

    fireEvent.click(within(dialog).getByRole("button", { name: "Restore" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Minimize" }));
    expect(parseInt(dialog.style.left, 10)).toBe(left - 200);
  });

  it("redirects swipes from fixed controls into the transcript", async () => {
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const dialog = screen.getByRole("dialog", { name: "Agent Chat" });
    const controls = dialog.querySelector<HTMLElement>(".agentcli-controls");
    const transcript = dialog.querySelector<HTMLElement>(".agentcli-body");
    if (!controls || !transcript) throw new Error("Agent Chat gesture surfaces not found");
    transcript.scrollTop = 100;
    const leaked = vi.fn();
    document.body.addEventListener("touchmove", leaked);
    try {
      fireEvent.touchStart(controls, { touches: [{ clientY: 220 }] });
      const dispatched = fireEvent.touchMove(controls, {
        touches: [{ clientY: 170 }],
        cancelable: true,
      });
      expect(transcript.scrollTop).toBe(150);
      expect(dispatched).toBe(false);
      expect(leaked).not.toHaveBeenCalled();
    } finally {
      document.body.removeEventListener("touchmove", leaked);
    }
  });

  it("consumes swipes that begin in an empty transcript", async () => {
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const dialog = screen.getByRole("dialog", { name: "Agent Chat" });
    const transcript = dialog.querySelector<HTMLElement>(".agentcli-body");
    if (!transcript) throw new Error("Agent Chat transcript not found");
    expect(transcript).toBeEmptyDOMElement();

    fireEvent.touchStart(transcript, { touches: [{ clientY: 220 }] });
    const dispatched = fireEvent.touchMove(transcript, {
      touches: [{ clientY: 170 }],
      cancelable: true,
    });

    expect(dispatched).toBe(false);
  });

  it("hides the buttons when the approval is acted on somewhere else", async () => {
    // The bubble must learn of a resolution made elsewhere without waiting for the
    // SSE stream, which only carries it once the agent's turn resumes. Otherwise
    // Approve and Reject stay clickable after a panel rejection until the model
    // answers, and the server would answer the click with a 409. Nothing is
    // streamed here after approval_required, which is the point: the update has
    // to arrive without the agent saying anything.
    const handlers: Record<string, (ev: unknown) => void> = {};
    const el = document.createElement("home-assistant");
    (el as unknown as { hass: unknown }).hass = {
      connection: {
        subscribeEvents: (cb: (ev: unknown) => void, event: string) => {
          handlers[event] = cb;
          return Promise.resolve(() => {});
        },
      },
    };
    document.body.appendChild(el);
    try {
      agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
        onEvent("approval_required", { approval_id: "ap9", tool_name: "restart_ha", review_url: "/x" });
        onEvent("messages", { messages: [] });
        onEvent("done", { stop_reason: "tool_use" });
      });

      render(
        <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                        initialAccessKeyId="t1" onClose={() => {}} />,
      );
      await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
      const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
      fireEvent.change(textarea, { target: { value: "restart" } });
      fireEvent.keyDown(textarea, { key: "Enter" });
      await waitFor(() => expect(screen.getByText("Approve")).toBeInTheDocument());

      handlers["phoenix_mcp_approval_resolved"]({
        data: { approval_id: "ap9", status: "rejected" },
      });

      await waitFor(() => expect(screen.queryByText("Approve")).toBeNull());
      expect(rejectApproval).not.toHaveBeenCalled();
    } finally {
      document.body.removeChild(el);
    }
  });

  it("shows an approval claimed elsewhere as in progress, and restores it on release", async () => {
    // A claim is an admin's Approve executing its saved action inline, which has
    // no SSE frame at all. Release means that execution failed and the approval
    // is pending and actionable again, so the buttons have to come back.
    const handlers: Record<string, (ev: unknown) => void> = {};
    const el = document.createElement("home-assistant");
    (el as unknown as { hass: unknown }).hass = {
      connection: {
        subscribeEvents: (cb: (ev: unknown) => void, event: string) => {
          handlers[event] = cb;
          return Promise.resolve(() => {});
        },
      },
    };
    document.body.appendChild(el);
    try {
      agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
        onEvent("approval_required", { approval_id: "ap9", tool_name: "restart_ha", review_url: "/x" });
        onEvent("messages", { messages: [] });
        onEvent("done", { stop_reason: "tool_use" });
      });

      render(
        <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                        initialAccessKeyId="t1" onClose={() => {}} />,
      );
      await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
      const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
      fireEvent.change(textarea, { target: { value: "restart" } });
      fireEvent.keyDown(textarea, { key: "Enter" });
      await waitFor(() => expect(screen.getByText("Approve")).toBeInTheDocument());

      handlers["phoenix_mcp_approval_claimed"]({ data: { approval_id: "ap9", claimed: true } });
      await waitFor(() => expect(screen.queryByText("Approve")).toBeNull());

      handlers["phoenix_mcp_approval_claimed"]({ data: { approval_id: "ap9", claimed: false } });
      await waitFor(() => expect(screen.getByText("Approve")).toBeInTheDocument());
    } finally {
      document.body.removeChild(el);
    }
  });

  it("Reject sends the reason drafted in the panel's approval modal, then clears it", async () => {
    rejectApproval.mockResolvedValue({});
    setReasonDraft("ap9", "put it on the Kitchen view instead");
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", { approval_id: "ap9", tool_name: "add_dashboard_card", review_url: "/x" });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "tool_use" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "add a card" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(screen.getByText("Reject")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Reject"));
    await waitFor(() => expect(rejectApproval).toHaveBeenCalledWith(
      "ap9", { reason: "put it on the Kitchen view instead" }));
    // Consumed: a later rejection of another approval does not inherit it.
    await waitFor(() => expect(getReasonDraft("ap9")).toBe(""));
  });

  it("Reject with no drafted reason sends an empty body", async () => {
    rejectApproval.mockResolvedValue({});
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("approval_required", { approval_id: "ap10", tool_name: "add_dashboard_card", review_url: "/x" });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "tool_use" });
    });

    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "add a card" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(screen.getByText("Reject")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Reject"));
    await waitFor(() => expect(rejectApproval).toHaveBeenCalledWith("ap10", {}));
  });

  describe("modifying or rejecting a request the turn waits on", () => {
    const MODIFY = "Optional: tell the agent what you want to modify";
    const start = async (approvals: string[]) => {
      // The turn stays open while its requests wait, as the server's stream does.
      agentCliChat.mockImplementation((_body, onEvent: (n: string, p: unknown) => void, signal: AbortSignal) => {
        for (const id of approvals) {
          onEvent("approval_required", { approval_id: id, tool_name: "add_dashboard_card", review_url: "/x" });
        }
        return new Promise((_res, rej) => {
          signal.addEventListener("abort", () => rej(new DOMException("aborted", "AbortError")));
        });
      });
      render(
        <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                        initialAccessKeyId="t1" onClose={() => {}} />,
      );
      await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
      const textarea = screen.getByPlaceholderText(/Message Agent Chat/i) as HTMLTextAreaElement;
      fireEvent.change(textarea, { target: { value: "add a card" } });
      fireEvent.keyDown(textarea, { key: "Enter" });
      await waitFor(() => expect(screen.getAllByRole("button", { name: "Modify / Reject" })).toHaveLength(approvals.length));
      return textarea;
    };
    const button = (name: string) => screen.getByRole("button", { name });
    const absent = (name: string) => expect(screen.queryByRole("button", { name })).toBeNull();

    it("asks first, then rejects with Confirm when nothing is typed", async () => {
      rejectApproval.mockResolvedValue({});
      const textarea = await start(["ap20"]);
      expect(textarea.placeholder).toBe(MODIFY);
      fireEvent.click(button("Modify / Reject"));
      expect(rejectApproval).not.toHaveBeenCalled();
      expect(document.activeElement).toBe(textarea);
      absent("Approve");
      expect(button("Stop")).toBeInTheDocument();
      fireEvent.click(button("Confirm"));
      await waitFor(() => expect(rejectApproval).toHaveBeenCalledWith("ap20", {}));
    });

    it("Cancel and Escape bring Approve back without deciding, keeping the text", async () => {
      const textarea = await start(["ap24"]);
      fireEvent.click(button("Modify / Reject"));
      fireEvent.click(button("Cancel"));
      expect(button("Approve")).toBeInTheDocument();
      fireEvent.click(button("Modify / Reject"));
      fireEvent.keyDown(textarea, { key: "Escape" });
      expect(button("Modify / Reject")).toBeInTheDocument();
      expect(rejectApproval).not.toHaveBeenCalled();
    });

    it("turns both buttons into Modify once text is typed, and Enter sends it", async () => {
      rejectApproval.mockResolvedValue({});
      const textarea = await start(["ap25"]);
      fireEvent.change(textarea, { target: { value: "make it a tile card" } });
      expect(screen.getAllByRole("button", { name: "Modify" })).toHaveLength(2);
      absent("Stop");
      fireEvent.keyDown(textarea, { key: "Enter" });
      await waitFor(() => expect(rejectApproval).toHaveBeenCalledWith("ap25", { reason: "make it a tile card" }));
      await waitFor(() => expect(textarea.value).toBe(""));
    });

    it("keeps Cancel where it was once chosen, whatever is typed", async () => {
      const textarea = await start(["ap27"]);
      fireEvent.click(button("Modify / Reject"));
      fireEvent.change(textarea, { target: { value: "another view" } });
      expect(button("Cancel")).toBeInTheDocument();
      absent("Approve");
    });

    it("keeps the typed text when the request cannot be decided", async () => {
      rejectApproval.mockRejectedValue(new Error("Busy."));
      const textarea = await start(["ap21"]);
      fireEvent.change(textarea, { target: { value: "use the Kitchen view" } });
      fireEvent.click(screen.getAllByRole("button", { name: "Modify" })[0]);
      await waitFor(() => expect(screen.getByText("Busy.")).toBeInTheDocument());
      expect(textarea.value).toBe("use the Kitchen view");
    });

    it("with several waiting, applies the text only to the request chosen", async () => {
      rejectApproval.mockResolvedValue({});
      const textarea = await start(["ap22", "ap23"]);
      fireEvent.change(textarea, { target: { value: "change this one" } });
      expect(button("Stop")).toBeInTheDocument();
      absent("Modify");
      fireEvent.click(screen.getAllByRole("button", { name: "Modify / Reject" })[1]);
      fireEvent.click(screen.getAllByRole("button", { name: "Modify" })[0]);
      await waitFor(() => expect(rejectApproval).toHaveBeenCalledWith("ap23", { reason: "change this one" }));
      expect(rejectApproval).toHaveBeenCalledTimes(1);
    });

    it("tells Approvals which request answers a modified one", async () => {
      const heard: unknown[] = [];
      const listen = (event: Event) => heard.push((event as CustomEvent).detail);
      window.addEventListener("phx-agentchat-follow-up", listen);
      agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
        onEvent("approval_required", { approval_id: "ap30", tool_name: "add_dashboard_card", review_url: "/x" });
        onEvent("approval_resolved", { approval_id: "ap30", status: "rejected", reason: "use entities" });
        onEvent("approval_required", { approval_id: "ap31", tool_name: "add_dashboard_card", review_url: "/x", follows: "ap30" });
        onEvent("done", { stop_reason: "end_turn" });
      });
      render(
        <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                        initialAccessKeyId="t1" onClose={() => {}} />,
      );
      await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
      const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
      fireEvent.change(textarea, { target: { value: "add a card" } });
      fireEvent.keyDown(textarea, { key: "Enter" });
      await waitFor(() => expect(heard).toEqual([{ previousId: "ap30", approvalId: "ap31" }]));
      window.removeEventListener("phx-agentchat-follow-up", listen);
    });

    it("moves a reason drafted in Review into the message box, where it can be seen", async () => {
      rejectApproval.mockResolvedValue({});
      setReasonDraft("ap26", "put it on the Kitchen view");
      const textarea = await start(["ap26"]);
      fireEvent.click(button("Modify / Reject"));
      expect(textarea.value).toBe("put it on the Kitchen view");
      fireEvent.change(textarea, { target: { value: "" } });
      fireEvent.click(button("Confirm"));
      // Erased means erased: the draft is not sent behind the operator's back.
      await waitFor(() => expect(rejectApproval).toHaveBeenCalledWith("ap26", {}));
    });
  });

  it("shows an empty-state prompt when no provider is configured", async () => {
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={[]} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    expect(screen.getByText(/No provider account is configured/i)).toBeInTheDocument();
  });

  it("Cancel stops the turn, restores the query, and keeps the partial output", async () => {
    let signalRef: AbortSignal | undefined;
    agentCliChat.mockImplementation((_body, onEvent: (n: string, p: unknown) => void, signal: AbortSignal) => {
      signalRef = signal;
      onEvent("assistant_delta", { text: "half an answer" });
      // Hang until aborted (models can take many seconds; user hits Cancel).
      return new Promise((_res, rej) => {
        signal.addEventListener("abort", () => rej(new DOMException("aborted", "AbortError")));
      });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const ta = screen.getByPlaceholderText(/Message Agent Chat/i) as HTMLTextAreaElement;
    fireEvent.change(ta, { target: { value: "do the thing" } });
    fireEvent.keyDown(ta, { key: "Enter" });

    await waitFor(() => expect(screen.getByText(/half an answer/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));

    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument());
    expect(signalRef?.aborted).toBe(true);
    expect(screen.getByText(/half an answer/)).toBeInTheDocument();  // partial kept in the transcript
    expect(ta.value).toBe("do the thing");                           // query restored for editing
  });

  it("persists selections and restores them on a fresh mount", async () => {
    getAgentCliModels.mockResolvedValue({ models: ["m-a", "m-b"] });
    const { unmount } = render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect((screen.getByLabelText("Model") as HTMLSelectElement).value).toBe("m-a"));
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "m-b" } });
    fireEvent.change(screen.getByLabelText("Access key"), { target: { value: "t2" } });
    pickChatMenu("Show Verbose Output");

    await waitFor(() => expect(getDurable().model).toBe("m-b"));
    expect(getDurable().accessKeyId).toBe("t2");
    expect(getDurable().options.verbose).toBe(true);

    unmount();
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    // Restored from persistence, not reset to defaults.
    await waitFor(() => expect((screen.getByLabelText("Access key") as HTMLSelectElement).value).toBe("t2"));
    expect((screen.getByLabelText("Model") as HTMLSelectElement).value).toBe("m-b");
  });
});

describe("AgentCliWindow header and connection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  });
  const mount = () => render(
    <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                    initialAccessKeyId="t1" onClose={() => {}} />,
  );

  it("keeps the settings in the header menu, drawn inside the window", async () => {
    mount();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    expect(document.querySelector(".agentcli-gear")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Options" }));
    const menu = screen.getByRole("menu", { name: "Options" });
    expect(screen.getByRole("dialog", { name: "Agent Chat" }).contains(menu)).toBe(true);
    const items = [...menu.querySelectorAll('[role^="menuitem"]')];
    expect(items.map((i) => i.textContent)).toEqual([
      "Connection", "Show Verbose Output", "Show Timestamps", "Show Footer", "Decrease Text Size", "Increase Text Size", "Clear Chat History",
    ]);
    expect(items.slice(0, 4).map((i) => [i.getAttribute("role"), i.getAttribute("aria-checked")])).toEqual([
      ["menuitemcheckbox", "false"], ["menuitemcheckbox", "false"], ["menuitemcheckbox", "false"], ["menuitemcheckbox", String(getDurable().showFooter)],
    ]);
    expect(items[1]).toHaveAttribute("title", "Show the agent's tool calls, tool results, and thinking. Replies, images, progress, approvals, and notices show either way.");
    const before = getDurable().textSizePt;
    fireEvent.click(within(menu).getByText("Increase Text Size"));
    expect(screen.queryByRole("menu")).toBeNull();
    expect(getDurable().textSizePt).toBeGreaterThan(before);
  });

  it("names the connection on one line, opened only by the triangle beside it", async () => {
    mount();
    const toggle = await screen.findByTitle("Change Connection");
    // Access key, then provider, then model.
    const head = toggle.parentElement as HTMLElement;
    await waitFor(() => expect(head.textContent).toBe("alpha · Claude · claude-opus-4-8"));
    expect(screen.getByLabelText("Model")).not.toBeVisible();
    // The line itself is text: clicking it does nothing.
    fireEvent.click(head.querySelector(".agentcli-connection-summary") as HTMLElement);
    expect(screen.getByLabelText("Model")).not.toBeVisible();
    fireEvent.click(toggle);
    expect(screen.getByLabelText("Model")).toBeVisible();
    expect(screen.getByLabelText("Thinking")).toBeVisible();
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(screen.getByLabelText("Model"), { key: "Escape" });
    expect(screen.getByTitle("Change Connection")).toHaveAttribute("aria-expanded", "false");
    // The menu's Connection item opens it too, and is checked while it is open.
    pickChatMenu("Connection");
    expect(screen.getByLabelText("Model")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Options" }));
    expect(screen.getByRole("menuitemcheckbox", { name: "Connection" })).toHaveAttribute("aria-checked", "true");
  });

  it("offers Copy on messages while timestamps are off", async () => {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("assistant_delta", { text: "Copy me." });
      onEvent("messages", { messages: [] });
      onEvent("done", { stop_reason: "end_turn" });
    });
    mount();
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "hello" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(screen.getByText("Copy me.")).toBeInTheDocument());
    expect(document.querySelector(".agentcli-ts")).toBeNull();
    expect(screen.getAllByRole("button", { name: "Copy" })).toHaveLength(2);
  });

  it("colours Approve green and Reject red on a request in the conversation", async () => {
    setSessionTurns([{ entries: [{ kind: "approval", approvalId: "ap-colour", toolName: "create_helper", status: "pending" }], messages: [] }]);
    getApproval.mockResolvedValueOnce({ id: "ap-colour", status: "pending" });
    mount();
    expect(await screen.findByRole("button", { name: "Approve" })).toHaveClass("agentcli-approve");
    expect(screen.getByRole("button", { name: "Reject" })).toHaveClass("agentcli-reject");
  });
});

describe("agentcli_state persistence", () => {
  beforeEach(() => __resetAgentCliState());
  it("round-trips durable fields through localStorage", () => {
    patchDurable({ open: true, model: "x", options: { thinking: false, effort: "low", temperature: "0.2", verbose: true } });
    const d = getDurable();
    expect(d.open).toBe(true);
    expect(d.model).toBe("x");
    expect(d.options.verbose).toBe(true);
    expect(d.options.effort).toBe("low");
  });
});

describe("agentCLI cancellation on close/unmount", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
    // A never-resolving promise keeps the request "in flight" so the test can
    // observe whether its abort signal is tripped by Close / unmount.
    agentCliChat.mockReturnValue(new Promise(() => {}));
  });

  async function startTurn() {
    patchDurable({ open: true });
    const onClose = vi.fn();
    const utils = render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={onClose} />,
    );
    fireEvent.change(screen.getByPlaceholderText("Message Agent Chat…"), { target: { value: "hi" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(agentCliChat).toHaveBeenCalled());
    const signal = agentCliChat.mock.calls[0][2] as AbortSignal;
    return { signal, onClose, utils };
  }

  it("keeps the composer editable while a request runs and refuses a duplicate turn", async () => {
    patchDurable({ open: true });
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                           initialAccessKeyId="t1" onClose={() => {}} />);
    const composer = screen.getByPlaceholderText("Message Agent Chat…");
    composer.focus();
    fireEvent.change(composer, { target: { value: "hi" } });
    fireEvent.keyDown(composer, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
    expect(composer).toHaveFocus();
    expect(composer).not.toBeDisabled();
    expect(composer).not.toHaveAttribute("readonly");
    fireEvent.change(composer, { target: { value: "next" } });
    expect(composer).toHaveValue("next");
    fireEvent.keyDown(composer, { key: "Enter" });
    expect(agentCliChat).toHaveBeenCalledTimes(1);
    expect(composer).toHaveValue("next");
  });

  it("Close aborts the in-flight request and calls onClose", async () => {
    const { signal, onClose } = await startTurn();
    expect(signal.aborted).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(signal.aborted).toBe(true);
    expect(onClose).toHaveBeenCalled();
    expect(getSessionTurns()).toEqual(expect.arrayContaining([
      expect.objectContaining({ entries: expect.arrayContaining([
        expect.objectContaining({ kind: "notice", message: "Chat ended." }),
      ]), messages: [] }),
    ]));
  });

  it("unmount aborts the in-flight request", async () => {
    const { signal, utils } = await startTurn();
    expect(signal.aborted).toBe(false);
    utils.unmount();
    expect(signal.aborted).toBe(true);
    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(false);
  });
});

describe("unsent message box survives a panel remount", () => {
  // The panel-hosted window unmounts whenever the user navigates away from the
  // Phoenix MCP panel in Home Assistant. The transcript lives in the session tier
  // and survives, so the half-written prompt must too. The global floating window
  // never unmounts.
  beforeEach(() => {
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
    patchDurable({ open: true, instanceId: "i-claude", model: "claude-opus-4-8" });
  });

  const box = () => screen.getByPlaceholderText(/message/i) as HTMLTextAreaElement;

  function mount() {
    return render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
  }

  it("restores the draft after unmount and remount", async () => {
    const first = mount();
    fireEvent.change(box(), { target: { value: "turn off the kitchen lights" } });
    await waitFor(() => expect(box().value).toBe("turn off the kitchen lights"));

    first.unmount();            // navigating away from the panel
    mount();                    // and back

    await waitFor(() => expect(box().value).toBe("turn off the kitchen lights"));
  });

  it("does not resurrect a draft that was cleared before leaving", async () => {
    const first = mount();
    fireEvent.change(box(), { target: { value: "half a thought" } });
    await waitFor(() => expect(box().value).toBe("half a thought"));
    fireEvent.change(box(), { target: { value: "" } });

    first.unmount();
    mount();

    await waitFor(() => expect(box().value).toBe(""));
  });

  it("the wizard prefill still wins over a stale draft", async () => {
    const first = mount();
    fireEvent.change(box(), { target: { value: "stale draft" } });
    await waitFor(() => expect(box().value).toBe("stale draft"));
    first.unmount();

    patchDurable({ prefill: "How many lights are in my home?" });
    mount();

    await waitFor(() => expect(box().value).toBe("How many lights are in my home?"));
  });

  it("takes no work while Home Assistant is away, and takes it again after", async () => {
    __resetConnectionState();
    const view = mount();
    // By label, not by placeholder: the placeholder is part of what this changes.
    const composer = () => view.container.querySelector("textarea")!;
    await waitFor(() => expect(composer()).toBeInTheDocument());
    expect(composer()).not.toBeDisabled();
    // With something to send, Send is available: that is what going away takes away.
    fireEvent.change(composer(), { target: { value: "turn the kitchen light on" } });
    await waitFor(() => expect(view.getByRole("button", { name: "Send" })).toHaveAttribute("aria-disabled", "false"));

    act(() => noteConnection(false));
    // The panel's notice cannot reach a window floating over another page, so the window says it.
    await waitFor(() => expect(composer()).toBeDisabled());
    expect(composer().placeholder).toBe("Phoenix is unavailable");
    expect(view.getByRole("button", { name: "Send" })).toHaveAttribute("aria-disabled", "true");
    expect(view.container.querySelector(".agentcli-offline")?.textContent).toMatch(/Retrying\.\.\./);

    act(() => noteConnection(true));
    await waitFor(() => expect(composer()).not.toBeDisabled());
    expect(view.getByRole("button", { name: "Send" })).toHaveAttribute("aria-disabled", "false");
    expect(view.container.querySelector(".agentcli-offline")).toBeNull();
    // What was typed while it was away is still there.
    expect(composer().value).toBe("turn the kitchen light on");
  });

  it("starts a new conversation once when the wizard asks for one", async () => {
    setSessionTurns([{ entries: [{ kind: "user", text: "an earlier question", ts: 1 }], messages: [] }]);
    setSessionUsage({ input: 120, output: 40, context: 120, noData: false });
    patchDurable({ prefill: "How many lights are in my home?", freshConversation: true });
    const first = mount();
    await waitFor(() => expect(box().value).toBe("How many lights are in my home?"));
    expect(screen.queryByText("an earlier question")).toBeNull();
    expect(getSessionTurns()).toEqual([]);
    expect(getSessionUsage().input).toBe(0);
    expect(getDurable().freshConversation).toBe(false);
    first.unmount();

    // One-shot: a later open restores the conversation as usual.
    setSessionTurns([{ entries: [{ kind: "user", text: "the wizard's question", ts: 2 }], messages: [] }]);
    mount();
    expect(screen.getByText("the wizard's question")).toBeInTheDocument();
  });
});

describe("AgentCliWindow held-tool progress", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  });

  async function stream(events: Array<[string, unknown]>) {
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("ready", { provider: "claude", model: "claude-opus-4-8" });
      for (const [name, payload] of events) onEvent(name, payload);
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "build it" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
  }

  it("shows build progress even with verbose off", async () => {
    // Verbose is off by default, and that is exactly when this matters: without
    // it a multi-minute firmware build shows the operator nothing at all.
    await stream([
      ["tool_call", { id: "tc1", name: "wait_for_esphome_job", arguments: {} }],
      ["tool_progress", { id: "tc1", message: "Compiling rf-blaster2: 40%" }],
    ]);

    await waitFor(() =>
      expect(screen.getByText("Compiling rf-blaster2: 40%")).toBeInTheDocument());
    // The tool call itself stays hidden; only the progress line surfaces.
    expect(screen.queryByText(/Calling/)).toBeNull();
  });

  it("replaces the line in place instead of stacking one per tick", async () => {
    await stream([
      ["tool_call", { id: "tc1", name: "wait_for_esphome_job", arguments: {} }],
      ["tool_progress", { id: "tc1", message: "Compiling rf-blaster2: 20%" }],
      ["tool_progress", { id: "tc1", message: "Compiling rf-blaster2: 80%" }],
      ["tool_progress", { id: "tc1", message: "Installing rf-blaster2: 50%" }],
    ]);

    await waitFor(() =>
      expect(screen.getByText("Installing rf-blaster2: 50%")).toBeInTheDocument());
    expect(screen.queryByText("Compiling rf-blaster2: 20%")).toBeNull();
    expect(screen.queryByText("Compiling rf-blaster2: 80%")).toBeNull();
    expect(document.querySelectorAll(".agentcli-progress").length).toBe(1);
  });

  it("keeps separate lines for separate calls", async () => {
    await stream([
      ["tool_progress", { id: "tc1", message: "Compiling a: 10%" }],
      ["tool_progress", { id: "tc2", message: "Compiling b: 10%" }],
    ]);

    await waitFor(() =>
      expect(document.querySelectorAll(".agentcli-progress").length).toBe(2));
  });
});

describe("AgentCliWindow generic activity line", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  });

  // Held open, because the whole point of this line is what the operator sees
  // WHILE a turn runs. A completed stream would strip it before any assertion.
  async function running(events: Array<[string, unknown]>) {
    agentCliChat.mockImplementation((_body, onEvent: (n: string, p: unknown) => void, signal) => {
      onEvent("ready", { provider: "claude", model: "claude-opus-4-8" });
      for (const [name, payload] of events) onEvent(name, payload);
      return new Promise((_resolve, reject) => {
        (signal as AbortSignal).addEventListener("abort",
          () => reject(new DOMException("Aborted", "AbortError")));
      });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "do a few things" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(agentCliChat).toHaveBeenCalledTimes(1));
  }

  it("names the running tool with verbose off, where there is otherwise nothing", async () => {
    // With verbose off the window would otherwise render NOTHING for the whole
    // run, and an operator could not tell working from hung.
    await running([["tool_call", { id: "tc1", name: "get_states", arguments: {} }]]);

    await waitFor(() => expect(screen.getByText("Working: get_states")).toBeInTheDocument());
    expect(screen.queryByText(/Calling/)).toBeNull();
  });

  it("moves to the newest call instead of stacking one line per tool", async () => {
    await running([
      ["tool_call", { id: "tc1", name: "get_states", arguments: {} }],
      ["tool_result", { id: "tc1", name: "get_states", is_error: false, summary: "ok" }],
      ["tool_call", { id: "tc2", name: "search_entities", arguments: {} }],
    ]);

    await waitFor(() => expect(screen.getByText("Working: search_entities")).toBeInTheDocument());
    expect(screen.queryByText("Working: get_states")).toBeNull();
    expect(document.querySelectorAll(".agentcli-progress").length).toBe(1);
  });

  it("yields to a tool that reports its own progress", async () => {
    // A build says "Compiling x: 40%", which is strictly more than "Working:",
    // so the two must never be stacked together.
    await running([
      ["tool_call", { id: "tc1", name: "wait_for_esphome_job", arguments: {} }],
      ["tool_progress", { id: "tc1", message: "Compiling rf-blaster2: 40%" }],
    ]);

    await waitFor(() =>
      expect(screen.getByText("Compiling rf-blaster2: 40%")).toBeInTheDocument());
    expect(screen.queryByText(/^Working: /)).toBeNull();
    expect(document.querySelectorAll(".agentcli-progress").length).toBe(1);
  });

  it("is gone once the turn finishes, leaving the reply and not a trail", async () => {
    // It is a live indicator, not history: the transcript should read as the
    // conversation, not as a log of how the answer was produced.
    agentCliChat.mockImplementation(async (_body, onEvent: (n: string, p: unknown) => void) => {
      onEvent("ready", { provider: "claude", model: "claude-opus-4-8" });
      onEvent("tool_call", { id: "tc1", name: "get_states", arguments: {} });
      onEvent("tool_result", { id: "tc1", name: "get_states", is_error: false, summary: "ok" });
      onEvent("assistant_delta", { text: "Three lights are on." });
      onEvent("done", { stop_reason: "end_turn" });
    });
    render(
      <AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000}
                      initialAccessKeyId="t1" onClose={() => {}} />,
    );
    await waitFor(() => expect(getAgentCliModels).toHaveBeenCalled());
    const textarea = screen.getByPlaceholderText(/Message Agent Chat/i);
    fireEvent.change(textarea, { target: { value: "which lights are on" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => expect(screen.getByText("Three lights are on.")).toBeInTheDocument());
    expect(screen.queryByText(/^Working: /)).toBeNull();
    expect(document.querySelectorAll(".agentcli-progress").length).toBe(0);
  });

  it("stays hidden with verbose on, where the calling lines already say it", async () => {
    await running([["tool_call", { id: "tc1", name: "get_states", arguments: {} }]]);
    await waitFor(() => expect(screen.getByText("Working: get_states")).toBeInTheDocument());

    pickChatMenu("Show Verbose Output");

    await waitFor(() => expect(screen.queryByText("Working: get_states")).toBeNull());
    expect(screen.getByText(/Calling/)).toBeInTheDocument();
  });
});

// Declared capabilities only ever REMOVE a control, never add one. A provider
// saying "no reasoning" is authoritative; a provider saying nothing (which is
// most of them) leaves the shipped table standing. That asymmetry makes a failed
// or unsupported lookup fall back to the shipped table instead of stripping a
// working model's controls.
describe("modelCaps with declared capabilities", () => {
  const vals2 = (c: { thinking: { value: string }[] }) => c.thinking.map((o) => o.value);

  it("removes the thinking control when the provider declares no reasoning", () => {
    const c = modelCaps("openrouter", "some/model", false, { thinking: false, tools: true });
    expect(c.thinking).toEqual([]);
  });

  it("a local server: no control until declared, then its levels or an on/off switch", () => {
    expect(modelCaps("local_openai", "example/chat-27b", false).thinking).toEqual([]);
    const levels = modelCaps("local_openai", "example/chat-27b", false, {
      thinking: true, effort_levels: ["none", "low", "medium", "xhigh"], thinking_default: "xhigh",
    });
    expect([levels.style, vals2(levels), levels.defaultLevel]).toEqual(["effort", ["none", "low", "medium", "xhigh"], "xhigh"]);
    const onOff = modelCaps("local_openai", "example/chat-9b", false, { thinking: true, effort: false });
    expect([onOff.style, vals2(onOff), onOff.defaultLevel]).toEqual(["boolean", ["off", "on"], "on"]);
    expect(modelCaps("local_openai", "example/chat-3b", false, { thinking: false }).thinking).toEqual([]);
    // Only the local kind gets a switch created from nothing.
    expect(modelCaps("openrouter", "some/model", false, { thinking: true, effort: false }).thinking).toEqual([]);
  });

  it("removes temperature when the provider declares it unsupported", () => {
    const c = modelCaps("openrouter", "some/model", false, { temperature: false });
    expect(c.temperature).toBe(false);
  });

  it("leaves the shipped answer alone when nothing was declared", () => {
    const shipped = modelCaps("deepseek", "deepseek-v4-flash", false);
    const withEmpty = modelCaps("deepseek", "deepseek-v4-flash", false, {});
    expect(vals2(withEmpty)).toEqual(vals2(shipped));
    expect(withEmpty.temperature).toBe(shipped.temperature);
  });

  it("a declared TRUE never adds a control the table does not offer", () => {
    // Declaring support is not the same as knowing the levels: OpenRouter says
    // "reasoning", not which efforts. Adding a control from a bare boolean would
    // offer levels the model may reject.
    const shipped = modelCaps("claude", "claude-opus-4-8", false);
    const declared = modelCaps("claude", "claude-opus-4-8", false, { thinking: true, temperature: true });
    expect(vals2(declared)).toEqual(vals2(shipped));
    expect(declared.temperature).toBe(shipped.temperature);
  });

  it("an undeclared field is not a limit", () => {
    // Ollama omits temperature entirely because it takes one for every model.
    const shipped = modelCaps("ollama", "llama3", false);
    const declared = modelCaps("ollama", "llama3", false, { tools: true, thinking: true });
    expect(declared.temperature).toBe(shipped.temperature);
  });
});

// Probed levels are the ONE case where discovery may add rather than only remove,
// and it is sound only because the probe proved the field was validated first.
describe("modelCaps with probed effort levels", () => {
  const vals3 = (c: { thinking: { value: string }[] }) => c.thinking.map((o) => o.value);

  it("replaces the guessed level set with what the API accepted", () => {
    const c = modelCaps("deepseek", "deepseek-v4-flash", true, { effort_levels: ["low", "max"] });
    expect(vals3(c)).toEqual(["off", "low", "max"]);
  });

  it("keeps off, which is Phoenix not sending the field rather than a level", () => {
    const c = modelCaps("deepseek", "deepseek-v4-flash", true, { effort_levels: ["high"] });
    expect(vals3(c)[0]).toEqual("off");
  });

  it("moves the default when the probe refused it", () => {
    const c = modelCaps("deepseek", "deepseek-v4-flash", true, { effort_levels: ["low"] });
    expect(c.defaultLevel).toBe("low");
  });

  it("an empty list changes nothing, because it means unknown and not none", () => {
    const shipped = modelCaps("deepseek", "deepseek-v4-flash", true);
    const probed = modelCaps("deepseek", "deepseek-v4-flash", true, { effort_levels: [] });
    expect(vals3(probed)).toEqual(vals3(shipped));
  });

  it("turns a validated Ollama level set into an effort control", () => {
    const c = modelCaps("ollama", "llama3", false, { effort_levels: ["low", "high"] });
    expect(c.style).toBe("effort");
    expect(vals3(c)).toEqual(["off", "low", "high"]);
    expect(buildOptions("ollama", {
      thinking: true, effort: "high", temperature: "0.2", verbose: false,
    }, c)).toEqual({ thinking: true, effort: "high", temperature: 0.2, show_thinking: false });
  });
});

// The aggregator case: one key fronting many vendors, where no built-in answer
// fits, so a reasoning model offers no way to choose its level until probed.
describe("modelCaps for aggregator providers", () => {
  const vals4 = (c: { thinking: { value: string }[] }) => c.thinking.map((o) => o.value);

  it.each(["openrouter", "nvidia", "tencent"] as const)("%s starts with no thinking control", (kind) => {
    expect(modelCaps(kind, "vendor/model", false).thinking).toEqual([]);
  });

  it.each(["openrouter", "nvidia", "tencent"] as const)("probed levels CREATE the control on %s", (kind) => {
    const c = modelCaps(kind, "vendor/reasoner", false, { effort_levels: ["low", "high"] });
    // No synthetic "off": omitting the field leaves the model at its default
    // reasoning. Only an accepted "none" is a real off.
    expect(vals4(c)).toEqual(["low", "high"]);
    expect(c.defaultLevel).toBe("high");
    const withNone = modelCaps(kind, "vendor/reasoner", false, { effort_levels: ["none", "low", "high"] });
    expect(vals4(withNone)).toEqual(["none", "low", "high"]);
  });

  it("a created control still defaults to a level the probe accepted", () => {
    const c = modelCaps("openrouter", "vendor/m", false, { effort_levels: ["low"] });
    expect(c.defaultLevel).toBe("low");
  });

  it("no probed levels means no control, not an empty dropdown", () => {
    // A model the aggregator does not validate establishes nothing, and the
    // starting point stands.
    expect(modelCaps("openrouter", "vendor/m", false, { temperature: true }).thinking).toEqual([]);
  });

  it("Ollama cloud also adopts levels proved by its selected model", () => {
    const c = modelCaps("ollama_cloud", "deepseek-r1:8b", false, { effort_levels: ["low", "high"] });
    expect(vals4(c)).toEqual(["off", "low", "high"]);
  });
});


describe("Xiaomi MiMo controls", () => {
  it("uses a thinking toggle and only offers temperature with thinking off", () => {
    const on = modelCaps("mimo", "mimo-v2.5-pro", true);
    expect(on.style).toBe("boolean");
    expect(on.thinking.map((option) => option.value)).toEqual(["off", "on"]);
    expect(on.temperature).toBe(false);
    expect(modelCaps("mimo", "mimo-v2.5-pro", false).temperature).toBe(true);
  });
});

describe("Agent Chat docked in My Workspace", () => {
  beforeEach(() => { getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] }); });
  const props = { accessKeys: ACCESS_KEYS, instances: INSTANCES, memoryChars: 960000, initialAccessKeyId: "t1", onClose: () => {} };

  it("draws itself into the slot without its floating frame, keeping its menu and pop-out", () => {
    const slot = document.createElement("div");
    document.body.appendChild(slot);
    const toggle = vi.fn();
    render(<AgentCliWindow {...props} dockMount={slot} dock={{ docked: true, toggle }} />);
    const win = slot.querySelector(".agentcli-window") as HTMLElement;
    expect(win).toHaveClass("agentcli-docked");
    expect(win).toHaveAttribute("role", "region");
    const inSlot = within(win);
    // The workspace window's title bar moves, folds, maximizes and closes it.
    for (const name of ["Close", "Minimize", "Maximize"]) expect(inSlot.queryByRole("button", { name })).toBeNull();
    expect(inSlot.getByRole("button", { name: "Pop Out to a Separate Window" })).toBeInTheDocument();
    fireEvent.click(inSlot.getByRole("button", { name: "Options" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Float Agent Chat" }));
    expect(toggle).toHaveBeenCalledOnce();
    slot.remove();
  });

  it("keeps its draft and conversation while it moves between the slot and floating", () => {
    setSessionTurns([{ entries: [{ kind: "user", text: "earlier prompt", ts: 1 }], messages: [] }]);
    const slot = document.createElement("div");
    document.body.appendChild(slot);
    const { rerender, container } = render(<AgentCliWindow {...props} dockMount={slot} dock={{ docked: true, toggle: () => {} }} />);
    fireEvent.change(slot.querySelector("textarea")!, { target: { value: "half-written" } });
    rerender(<AgentCliWindow {...props} dockMount={null} dock={{ docked: true, toggle: () => {} }} />);
    const floating = container.querySelector(".agentcli-window") as HTMLElement;
    expect(floating).not.toHaveClass("agentcli-docked");
    expect(floating).toHaveAttribute("role", "dialog");
    expect(floating.querySelector("textarea")).toHaveValue("half-written");
    expect(within(floating).getByText("earlier prompt")).toBeInTheDocument();
    expect(within(floating).getByRole("button", { name: "Close" })).toBeInTheDocument();
    rerender(<AgentCliWindow {...props} dockMount={slot} dock={{ docked: true, toggle: () => {} }} />);
    expect(slot.querySelector("textarea")).toHaveValue("half-written");
    setSessionTurns([]);
    slot.remove();
  });

  it("offers Add to My Workspace while floating where it can dock, and nothing where it cannot", () => {
    const toggle = vi.fn();
    const { rerender } = render(<AgentCliWindow {...props} dock={{ docked: false, toggle }} />);
    fireEvent.click(screen.getByRole("button", { name: "Options" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Add to My Workspace" }));
    expect(toggle).toHaveBeenCalledOnce();
    rerender(<AgentCliWindow {...props} dock={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Options" }));
    expect(screen.queryByRole("menuitem", { name: "Add to My Workspace" })).toBeNull();
    expect(screen.queryByRole("menuitem", { name: "Float Agent Chat" })).toBeNull();
  });
});

describe("the access key selection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
    getAgentCliModels.mockResolvedValue({ models: ["claude-opus-4-8"] });
  });

  it("takes the first key to arrive when none was selected, the one the select shows", async () => {
    const view = render(<AgentCliWindow accessKeys={[]} instances={INSTANCES} memoryChars={960000} initialAccessKeyId="" onClose={() => {}} />);
    await act(async () => {});
    view.rerender(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={INSTANCES} memoryChars={960000} initialAccessKeyId="" onClose={() => {}} />);
    await act(async () => {});
    expect(getDurable().accessKeyId).toBe(ACCESS_KEYS[0].id);
  });
});

describe("Agent Chat starting thinking state", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetAgentCliState();
  });

  function ollama(thinkingDefault?: string): AgentCliInstance[] {
    return [{ id: "i-ollama", kind: "ollama", name: "Ollama", model: "gemma4:31b",
              capabilities: { "gemma4:31b": { thinking: true, thinking_off: "none",
                                              ...(thinkingDefault ? { thinking_default: thinkingDefault } : {}) } } }];
  }

  it("starts a model Ollama declares as not thinking by default with thinking Off", async () => {
    getAgentCliModels.mockResolvedValue({ models: ["gemma4:31b"] });
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={ollama("off")} memoryChars={960000}
                           initialAccessKeyId="t1" onClose={() => {}} />);
    await waitFor(() => expect((screen.getByLabelText("Thinking (if supported)") as HTMLSelectElement).value)
      .toBe("off"));
  });

  it("leaves thinking on for a model that declares no such default", async () => {
    getAgentCliModels.mockResolvedValue({ models: ["gemma4:31b"] });
    render(<AgentCliWindow accessKeys={ACCESS_KEYS} instances={ollama()} memoryChars={960000}
                           initialAccessKeyId="t1" onClose={() => {}} />);
    await waitFor(() => expect((screen.getByLabelText("Thinking (if supported)") as HTMLSelectElement).value)
      .toBe("on"));
  });
});
