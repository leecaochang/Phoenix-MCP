/**
 * Helpers for windows that offer tools: drawing a window's tools inside it
 * when it is not in the shell, a window's own toolbar for actions on what it
 * shows, toggling another window of the workspace open or closed, and
 * bringing a window into view.
 */

import { useCallback, useContext, useEffect, useRef, useSyncExternalStore } from "react";
import { ControllerContext } from "./dock/TitleBar";
import { WindowPlaceContext, type Tool, type ToolGroup } from "./tools";
import { ToolButton } from "./ToolButton";
import { ActionButton, DisplayModeContext, showsIcon } from "../ui/ActionButton";
import { Icon } from "../ui/Icon";
import { MenuButton } from "../ui/Menu";

/** Tools a window offers on the toolbar, or inline when it is not in the shell. */
export function InlineTools({ groups }: { groups: ToolGroup[] }) {
  const mode = useContext(DisplayModeContext);
  const iconsOnly = mode === "icons";
  const tools = groups.flatMap((g) => g.tools);
  if (!tools.length) return null;
  return (
    <div className="phx-window-actions">
      {tools.map((tool: Tool) => tool.menu ? (
        <MenuButton key={tool.id} label={tool.label} help={tool.help} icon={showsIcon(mode) ? <Icon name={tool.icon} size={16} /> : null} items={tool.menu}
          className={`btn btn-outline btn-sm phx-action${iconsOnly ? " is-icon-only" : ""}`}>
          {!iconsOnly && <span>{tool.short ?? tool.label}</span>}
        </MenuButton>
      ) : (
        <ActionButton key={tool.id} icon={tool.icon} label={tool.label} help={tool.help} disabled={tool.disabled} pressed={tool.pressed}
          onClick={() => tool.onSelect?.()} className="btn btn-outline btn-sm" />
      ))}
    </div>
  );
}

/**
 * A window's own toolbar across its full width, for actions on what the window shows: the main
 * toolbar's buttons, theme and display mode, its groups split by bars, wrapping onto a second row
 * when they do not fit. Nothing is drawn when no tool applies.
 */
export function WindowToolbar({ label, groups }: { label: string; groups: ToolGroup[] }) {
  const mode = useContext(DisplayModeContext);
  const place = useContext(WindowPlaceContext);
  const shown = groups.filter((group) => group.tools.length > 0);
  if (!shown.length) return null;
  return (
    <div className="phx-toolbar phx-window-toolbar" role="group" aria-label={label} data-mode={mode} data-orient="horizontal">
      <div className="phx-toolbar-tools" data-workspace={place?.workspace}>
        {shown.map((group) => (
          // One group is the toolbar itself; several are named apart.
          <div key={group.id} className="phx-tool-group" role={shown.length > 1 ? "group" : undefined} aria-label={shown.length > 1 ? group.label : undefined}>
            {group.tools.map((tool) => <ToolButton key={tool.id} tool={tool} onSelect={() => tool.onSelect?.()} />)}
          </div>
        ))}
      </div>
    </div>
  );
}

const noSubscribe = () => () => {};
const noVersion = () => 0;

/**
 * A toolbar toggle that opens a closed window or closes an open one, for the
 * window it belongs to. A window the workspace floats (MESA's findings) opens
 * over the workspace rather than in the grid.
 */
export function useWindowToggle(windowId: string, floating = false): { open: boolean; toggle: () => void; autoOpen: () => void } | null {
  const controller = useContext(ControllerContext);
  useSyncExternalStore(controller?.subscribe ?? noSubscribe, controller?.getVersion ?? noVersion);
  if (!controller) return null;
  return {
    open: !!controller.hostOf(windowId),
    toggle: () => {
      if (floating) { controller.openFloating(windowId); return; }
      const group = controller.groupOf(windowId);
      if (group) controller.close(group);
      else controller.ensureOpen(windowId);
    },
    // Opens it when there is something to show, unless the user closed it.
    autoOpen: () => controller.autoOpen(windowId),
  };
}

/** Forget what this window had chosen when the workspace is reset. */
export function useWorkspaceReset(forget: () => void): void {
  const controller = useContext(ControllerContext);
  const latest = useRef(forget);
  latest.current = forget;
  // My Workspace's copies share their workspace's selection, and its reset only empties it,
  // so they forget nothing: the source workspace keeps its chosen record.
  useEffect(() => (controller && controller.id !== "my" ? controller.onReset(() => latest.current()) : undefined), [controller]);
}

/** Open (or unfold) a window of this workspace; does nothing outside the shell. */
export function useEnsureOpen(): (windowId: string) => void {
  const controller = useContext(ControllerContext);
  return useCallback((windowId: string) => { controller?.ensureOpen(windowId); }, [controller]);
}
