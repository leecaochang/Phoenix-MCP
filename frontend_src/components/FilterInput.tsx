/** A filter or search box that shows a small clear button while it holds text. */

import { forwardRef, useImperativeHandle, useRef } from "react";
import type { InputHTMLAttributes } from "react";
import { t } from "../i18n";
import { Icon } from "../ui/Icon";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "value"> & {
  value: string;
  /** Empties the box: the caller sets its own state, as its change handler does. */
  onClear: () => void;
  /** A class for the wrapper, which takes the box's place in its row. */
  wrapClassName?: string;
};

/**
 * The box sits in a wrapper that takes its place in the layout, so the clear
 * button can sit inside its right edge. Clearing puts focus back in the box,
 * so typing can carry on. The browser's own clear button for search boxes is
 * hidden in CSS, so there is only ever one.
 */
export const FilterInput = forwardRef<HTMLInputElement, Props>(function FilterInput(
  { value, onClear, wrapClassName, className = "input", ...props }, ref,
) {
  const input = useRef<HTMLInputElement>(null);
  useImperativeHandle(ref, () => input.current as HTMLInputElement);
  const kind = props.type === "search" ? " is-search" : "";
  return (
    <span className={`phx-filter-input${kind}${wrapClassName ? ` ${wrapClassName}` : ""}`}>
      <input ref={input} {...props} className={className} value={value} />
      {value && (
        <button type="button" className="phx-filter-clear" aria-label={t("common.clearText")} title={t("common.clearText")}
          data-help="help.clearText" onClick={() => { onClear(); input.current?.focus(); }}>
          <Icon name="close" size={14} />
        </button>
      )}
    </span>
  );
});
