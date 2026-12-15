/**
 * The five-button guardrail control: Inherit, Allow, Confirm, Read-Only and Hide. One Tab stop;
 * the arrow keys move between the buttons and Enter or Space sets the one with focus. Choosing the
 * active button again returns the row to Inherit. Pressing a button and dragging across other rows
 * sets them the same way, as the Permissions Tree does. Used by the Guardrails windows and the
 * in-context popover, so they all read the same.
 */

import React, { createContext, useContext } from "react";
import type { RuleMode } from "../types";
import { t } from "../i18n";
import { lockScroll } from "./PermissionSelector";

/** True while the rules cannot be changed, such as an unreadable rules file: every control under it is off. */
export const RulesLockedContext = createContext(false);

const BUTTONS: { mode: RuleMode | null; letterKey: string; titleKey: string; helpKey: string }[] = [
  { mode: null, letterKey: "rules.letterInherit", titleKey: "rules.modeInherit", helpKey: "help.ruleInherit" },
  { mode: "allow", letterKey: "rules.letterAllow", titleKey: "rules.modeAllow", helpKey: "help.ruleAllow" },
  { mode: "confirm", letterKey: "rules.letterConfirm", titleKey: "rules.modeConfirm", helpKey: "help.ruleConfirm" },
  { mode: "read_only", letterKey: "rules.letterReadOnly", titleKey: "rules.modeReadOnly", helpKey: "help.ruleReadOnly" },
  { mode: "hide", letterKey: "rules.letterHide", titleKey: "rules.modeHide", helpKey: "help.ruleHide" },
];

/** Moves focus between a group's buttons with the arrow keys, Home and End, keeping one Tab stop. */
export function arrowKeys(e: React.KeyboardEvent<HTMLDivElement>) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
  const buttons = [...e.currentTarget.querySelectorAll<HTMLButtonElement>("button.perm-btn")];
  const at = buttons.indexOf(e.target as HTMLButtonElement);
  if (at < 0) return;
  const next = step !== undefined ? (at + step + buttons.length) % buttons.length
    : e.key === "Home" ? 0 : e.key === "End" ? buttons.length - 1 : -1;
  if (next < 0) return;
  e.preventDefault();
  for (const [i, b] of buttons.entries()) b.tabIndex = i === next ? 0 : -1;
  buttons[next].focus();
}

// A paint gesture belongs to the pointer that started it, and a release the page never sees ends
// it too, so a later hover with no button held cannot paint (as in the Permissions Tree).
let _drag: { mode: RuleMode | null; pointerId: number } | null = null;
if (typeof document !== "undefined") {
  const end = (e: PointerEvent) => { if (_drag?.pointerId === e.pointerId) _drag = null; };
  document.addEventListener("pointerup", end);
  document.addEventListener("pointercancel", end);
  window.addEventListener("blur", () => { _drag = null; });
  window.addEventListener("pagehide", () => { _drag = null; });
}

export const RuleSelector = React.memo(function RuleSelector({ value, onChange, disabled: disabledByCaller, label }: {
  /** The row's own rule; null when it inherits. */
  value: RuleMode | null;
  onChange: (mode: RuleMode | null) => void;
  disabled?: boolean;
  /** Names the row it sets, such as "Guardrail for Kitchen light". */
  label: string;
}) {
  const locked = useContext(RulesLockedContext);
  const disabled = disabledByCaller || locked;
  return (
    <div className="perm-selector rule-selector" role="group" aria-label={label} onKeyDown={arrowKeys}
      data-guide="window.guardrails#rules" style={{ touchAction: "none" }}
      onPointerEnter={(e) => {
        if (_drag === null || _drag.pointerId !== e.pointerId) return;
        if ((e.buttons & 1) === 0) { _drag = null; return; }
        if (!disabled && _drag.mode !== value) {
          lockScroll(e.currentTarget.closest<HTMLElement>(".phx-content"));
          onChange(_drag.mode);
        }
      }}>
      {BUTTONS.map(({ mode, letterKey, titleKey, helpKey }) => {
        const title = t(titleKey);
        const active = value === mode;
        return (
          <button key={mode ?? "inherit"} type="button" title={title} data-help={helpKey}
            className={`perm-btn${active ? ` active-rule-${mode ?? "inherit"}` : ""}`}
            onPointerDown={(e) => {
              // Only the primary button of the primary contact paints.
              if (disabled || e.button !== 0 || e.isPrimary === false) return;
              e.preventDefault();
              e.currentTarget.releasePointerCapture?.(e.pointerId);
              lockScroll(e.currentTarget.closest<HTMLElement>(".phx-content"));
              const next = active ? null : mode;
              _drag = { mode: next, pointerId: e.pointerId };
              onChange(next);
              e.currentTarget.blur();
            }}
            // The keyboard (and assistive technology) path: a pointer press already set it above.
            onClick={(e) => { if (!disabled && e.detail === 0) onChange(active ? null : mode); }}
            disabled={disabled} aria-pressed={active} aria-label={t("common.labelValue", { label, value: title })}
            tabIndex={active ? 0 : -1}>
            {t(letterKey)}
          </button>
        );
      })}
    </div>
  );
});
