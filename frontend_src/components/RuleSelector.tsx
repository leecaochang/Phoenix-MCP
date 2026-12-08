/**
 * The five-button guardrail control: Inherit, Allow, Confirm, Read-Only and Hide. One Tab stop;
 * the arrow keys move between the buttons and Enter or Space sets the one with focus. Choosing the
 * active button again returns the row to Inherit. Used by the Guardrails tree and the in-context
 * popover, so both read the same.
 */

import React from "react";
import type { RuleMode } from "../types";
import { t } from "../i18n";

const BUTTONS: { mode: RuleMode | null; letterKey: string; titleKey: string; helpKey: string }[] = [
  { mode: null, letterKey: "rules.letterInherit", titleKey: "rules.modeInherit", helpKey: "help.ruleInherit" },
  { mode: "allow", letterKey: "rules.letterAllow", titleKey: "rules.modeAllow", helpKey: "help.ruleAllow" },
  { mode: "confirm", letterKey: "rules.letterConfirm", titleKey: "rules.modeConfirm", helpKey: "help.ruleConfirm" },
  { mode: "read_only", letterKey: "rules.letterReadOnly", titleKey: "rules.modeReadOnly", helpKey: "help.ruleReadOnly" },
  { mode: "hide", letterKey: "rules.letterHide", titleKey: "rules.modeHide", helpKey: "help.ruleHide" },
];

function arrowKeys(e: React.KeyboardEvent<HTMLDivElement>) {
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

export const RuleSelector = React.memo(function RuleSelector({ value, onChange, disabled, label }: {
  /** The row's own rule; null when it inherits. */
  value: RuleMode | null;
  onChange: (mode: RuleMode | null) => void;
  disabled?: boolean;
  /** Names the row it sets, such as "Guardrail for Kitchen light". */
  label: string;
}) {
  return (
    <div className="perm-selector rule-selector" role="group" aria-label={label} onKeyDown={arrowKeys}
      data-guide="window.guardrails#rules">
      {BUTTONS.map(({ mode, letterKey, titleKey, helpKey }) => {
        const title = t(titleKey);
        const active = value === mode;
        return (
          <button key={mode ?? "inherit"} type="button" title={title} data-help={helpKey}
            className={`perm-btn${active ? ` active-rule-${mode ?? "inherit"}` : ""}`}
            onClick={() => onChange(active ? null : mode)}
            disabled={disabled} aria-pressed={active} aria-label={`${label}: ${title}`}
            tabIndex={active ? 0 : -1}>
            {t(letterKey)}
          </button>
        );
      })}
    </div>
  );
});
