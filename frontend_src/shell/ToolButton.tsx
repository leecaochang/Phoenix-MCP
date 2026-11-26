/**
 * One toolbar tool as a button, or a menu button for a tool with a menu. The
 * main toolbar's tools row and a window's own toolbar draw their tools with
 * it, so both look and behave the same in every theme and display mode.
 */

import { localeNumber } from "../i18n";
import { Icon } from "../ui/Icon";
import { MenuButton, type MenuEntry } from "../ui/Menu";
import type { Tool } from "./tools";

export function ToolButton({ tool, onSelect, menu }: {
  tool: Tool;
  /** Runs the tool; the main toolbar passes the newest handler the window registered. */
  onSelect: () => void;
  /** The tool's menu entries when it opens; the tool's own when not given. */
  menu?: () => MenuEntry[];
}) {
  const className = `phx-toolbar-button${tool.tone === "danger" ? " is-danger" : ""}${tool.busy ? " is-busy" : ""}`;
  if (tool.menu) {
    return (
      <MenuButton label={tool.label} help={tool.help} icon={<Icon name={tool.icon} size={16} />} items={menu ?? tool.menu}
        className={className} disabled={tool.disabled}>
        <span className="phx-toolbar-label">{tool.short ?? tool.label}</span>
      </MenuButton>
    );
  }
  return (
    // A busy tool keeps focus, so it is marked unavailable rather than disabled.
    <button type="button" className={className} data-tool={tool.id}
      aria-label={tool.label} title={tool.label} data-help={tool.help} disabled={tool.disabled} aria-pressed={tool.pressed}
      aria-disabled={tool.busy || undefined} aria-busy={tool.busy || undefined}
      onClick={() => { if (!tool.busy) onSelect(); }}>
      <Icon name={tool.icon} size={16} />
      <span className="phx-toolbar-label">{tool.short ?? tool.label}</span>
      {tool.badge ? <span className="phx-toolbar-badge" aria-hidden="true">{localeNumber(tool.badge)}</span> : null}
    </button>
  );
}
