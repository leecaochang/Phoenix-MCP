/**
 * Windows reaching each other on a phone, where no desktop controller exists: a toolbar toggle opens, shows
 * pressed and closes; choosing a row brings a closed or folded window back; a window that opens by itself stays
 * closed once the user closed it; Log Settings is offered in Logs; and a window My Workspace does not hold gets
 * no toggle there.
 */

import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";

const content = vi.hoisted(() => ({ windows: {} as Record<string, () => unknown> }));
vi.mock("../shell/workspaces", async (original) => {
  const real = await original<typeof import("../shell/workspaces")>();
  return { ...real, WINDOW_CONTENT: new Proxy({}, { get: (_, id) => content.windows[String(id)] ?? (() => <p>{String(id)}</p>) }) };
});

import { PhoneStack } from "../shell/PhoneStack";
import { readPhoneLayout, type PhoneLayout } from "../shell/phoneLayout";
import { useLogSettingsTool } from "../shell/settings";
import { WORKSPACES } from "../shell/workspaces";
import type { WorkspaceId } from "../shell/storage";
import { useEnsureOpen, useWindowToggle, useWorkspaceReset } from "../shell/windowTools";
import { MenuRootContext } from "../ui/Menu";

const saved: { layout?: PhoneLayout } = {};
const scrolled = vi.fn();
const resets = new Set<() => void>();
const onReset = (listener: () => void) => { resets.add(listener); return () => { resets.delete(listener); }; };

/** The stack with its arrangement kept, as the shell keeps it. */
function Stack({ workspace, start, max = null, my = [] }: { workspace: WorkspaceId; start?: PhoneLayout; max?: string | null; my?: string[] }) {
  const [layout, setLayout] = useState(start);
  const [maximized, setMaximized] = useState<string | null>(max);
  return (
    <MenuRootContext.Provider value={document.body}>
      <PhoneStack workspace={workspace} layout={layout} onLayout={(next) => { saved.layout = next; setLayout(next); }}
        maximized={maximized} onMaximize={setMaximized} showAttention={false} settings={null} myWindows={my} onReset={onReset} />
    </MenuRootContext.Provider>
  );
}
const shown = () => [...document.querySelectorAll<HTMLElement>(".phx-phone-body")].filter((el) => !el.hidden).map((el) => el.dataset.phxWindow);
/** Frames asked for, run once what asked for them is drawn, as a browser does. */
const frames: FrameRequestCallback[] = [];
const press = (name: string) => {
  act(() => { fireEvent.click(screen.getByRole("button", { name })); });
  for (const run of frames.splice(0)) run(0);
};
const closeWindow = (id: string) => act(() => {
  fireEvent.click(document.querySelector(`[data-phx-window="${id}"]`)!.closest(".phx-phone-window")!.querySelector('[aria-label="Close"]')!);
});

function Toggle({ id }: { id: string }) {
  const toggle = useWindowToggle(id, true);
  return toggle?.available ? <button aria-pressed={toggle.open} onClick={toggle.toggle}>{`Toggle ${id}`}</button> : <p>{`No ${id}`}</p>;
}
function Opener({ id }: { id: string }) {
  const open = useEnsureOpen();
  return <button onClick={() => open(id)}>{`Open ${id}`}</button>;
}

beforeEach(() => {
  content.windows = {};
  saved.layout = undefined;
  resets.clear();
  scrolled.mockReset();
  Element.prototype.scrollIntoView = function scroll(this: Element) { scrolled(this.querySelector("[data-phx-window]")?.getAttribute("data-phx-window")); };
  frames.length = 0;
  vi.stubGlobal("requestAnimationFrame", (run: FrameRequestCallback) => frames.push(run));
});

describe("windows on a phone", () => {
  // Every window a toolbar tool opens by floating it, in the workspace whose tool it is.
  it.each([["health", "healthFindings", "healthScope"], ["health", "healthFindings", "settingsHealth"], ["health", "healthFindings", "healthIgnored"]] as const)(
    "in %s, %s opens, shows and closes %s", (workspace, from, id) => {
      content.windows[from] = () => <Toggle id={id} />;
      render(<Stack workspace={workspace} />);
      const button = () => screen.getByRole("button", { name: `Toggle ${id}` });
      expect(button()).toHaveAttribute("aria-pressed", "false");
      press(`Toggle ${id}`);
      expect(shown()).toContain(id);
      expect(button()).toHaveAttribute("aria-pressed", "true");
      expect(scrolled).toHaveBeenLastCalledWith(id);
      press(`Toggle ${id}`);
      expect(shown()).not.toContain(id);
      expect(button()).toHaveAttribute("aria-pressed", "false");
    });

  it("offers Log Settings in Logs, and both logs asking at once open it once", () => {
    function Log() {
      const [tool] = useLogSettingsTool();
      return tool ? <button aria-pressed={tool.pressed} onClick={() => { tool.onSet!(true); tool.onSet!(true); }}>{tool.label}</button> : null;
    }
    content.windows.auditLog = Log;
    render(<Stack workspace="logs" />);
    press("Log Settings");
    expect(shown()).toContain("settingsLogs");
    expect(screen.getByRole("button", { name: "Log Settings" })).toHaveAttribute("aria-pressed", "true");
  });

  it("brings back the window a chosen row shows, closed or folded, and steps a maximized one back", () => {
    content.windows.healthFindings = () => <Opener id="healthDetails" />;
    render(<Stack workspace="health" start={{ closed: ["healthDetails"], folded: [] }} max="healthFindings" />);
    press("Open healthDetails");
    expect(shown()).toContain("healthDetails");
    expect(document.querySelector(".is-maximized")).toBeNull();
    expect(scrolled).toHaveBeenLastCalledWith("healthDetails");
    act(() => { fireEvent.click(document.querySelector('[data-phx-window="healthDetails"]')!.closest("section")!.querySelector(".phx-phone-fold")!); });
    expect(shown()).not.toContain("healthDetails");
    press("Open healthDetails");
    expect(shown()).toContain("healthDetails");
  });

  it("opens Item History by itself until the user closes it, then only after a reopen", () => {
    function Auto() {
      const history = useWindowToggle("itemHistory");
      return <><button onClick={() => history?.autoOpen()}>Has history</button><button onClick={history?.toggle}>Reopen</button></>;
    }
    content.windows.comparison = Auto;
    render(<Stack workspace="changes" />);
    expect(shown()).not.toContain("itemHistory");
    press("Has history");
    expect(shown()).toContain("itemHistory");
    // It opens where it stands: the page stays at the change being read.
    expect(scrolled).not.toHaveBeenCalled();
    closeWindow("itemHistory");
    press("Has history");
    expect(shown()).not.toContain("itemHistory");
    // The choice is part of the saved arrangement.
    expect(readPhoneLayout(JSON.parse(JSON.stringify(saved.layout))).dismissed).toEqual(["itemHistory"]);
    press("Reopen");
    expect(shown()).toContain("itemHistory");
    expect(saved.layout?.dismissed).toEqual([]);
  });

  it("offers no tool in My Workspace for a window it does not hold", () => {
    content.windows.healthFindings = () => <Toggle id="healthScope" />;
    const { unmount } = render(<Stack workspace="my" my={["healthFindings"]} start={{ closed: [], folded: [] }} />);
    expect(screen.getByText("No healthScope")).toBeInTheDocument();
    unmount();
    render(<Stack workspace="my" my={["healthFindings", "healthScope"]} start={{ closed: [], folded: [] }} />);
    expect(screen.getByRole("button", { name: "Toggle healthScope" })).toHaveAttribute("aria-pressed", "true");
  });

  it("tells its windows when the workspace is reset, except in My Workspace", () => {
    const forget = vi.fn();
    content.windows.healthFindings = function Findings() { useWorkspaceReset(forget); return null; };
    const { unmount } = render(<Stack workspace="health" />);
    for (const reset of resets) reset();
    expect(forget).toHaveBeenCalledTimes(1);
    unmount();
    expect(resets.size).toBe(0);
    render(<Stack workspace="my" my={["healthFindings"]} start={{ closed: [], folded: [] }} />);
    expect(resets.size).toBe(0);
  });

  it("can hold every window a workspace's tools open, so no tool is left without one", () => {
    // The routing statistics unfold inside the window that shows them instead, and the archived keys follow Show Archived.
    const elsewhere = ["chatRoutingStatistics", "voiceRoutingStatistics", "aiTaskRoutingStatistics", "archivedAccessKeys"];
    for (const [workspace, def] of Object.entries(WORKSPACES)) {
      const tools = (def.toolWindows ?? []).filter((id) => !elsewhere.includes(id));
      if (!tools.length) continue;
      const first = def.windows.find((id) => !tools.includes(id) && !(id in (def.closedAt ?? {})))!;
      content.windows = { [first]: () => <>{tools.map((id) => <Toggle key={id} id={id} />)}</> };
      const { unmount } = render(<Stack workspace={workspace as WorkspaceId} />);
      for (const id of tools) expect(screen.getByRole("button", { name: `Toggle ${id}` })).toBeInTheDocument();
      unmount();
    }
  });
});
