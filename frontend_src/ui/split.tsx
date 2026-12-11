/**
 * A movable divider between two side-by-side columns: drag it, or focus it and press Left or Right, to give one
 * side more room. The first column's share is kept, in thousandths, as a table setting's one width, so it is saved
 * and synced with the workspace and set back to half by Reset This Workspace. Used by Finding Details and by
 * Review beside a Health plan.
 */

import { useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { useTableSettings } from "./table/settings";

/** The narrowest share either side keeps, so neither column can be dragged away. */
export const SPLIT_MIN = 0.25;

export function useSplit({ id, label, help, className = "" }: {
  /** The table setting the share is kept under. */
  id: string;
  /** The divider's accessible name. */
  label: string;
  /** Its Help catalog key. */
  help: string;
  /** Extra classes, for rules of the window it sits in. */
  className?: string;
}): { boxRef: RefObject<HTMLDivElement | null>; style: CSSProperties; divider: ReactNode } {
  const [settings, save] = useTableSettings(id);
  const saved = settings.widths?.text;
  const clamp = (ratio: number) => Math.min(1 - SPLIT_MIN, Math.max(SPLIT_MIN, ratio));
  const ratio = typeof saved === "number" ? clamp(saved / 1000) : 0.5;
  const [dragging, setDragging] = useState<number | null>(null);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const keep = (next: number) => {
    const share = Math.round(clamp(next) * 1000);
    save(share === 500 ? {} : { widths: { text: share } });
  };
  // The panel keeps its own direction, whichever way Home Assistant's document runs.
  const mirrored = () => boxRef.current?.closest("[dir]")?.getAttribute("dir") === "rtl";
  const at = (clientX: number) => {
    const box = boxRef.current?.getBoundingClientRect();
    if (!box || box.width <= 0) return ratio;
    const from = mirrored() ? box.right - clientX : clientX - box.left;
    return clamp(from / box.width);
  };
  const shown = dragging ?? ratio;
  const divider = (
    <div className={`phx-split${className ? ` ${className}` : ""}`} role="separator" aria-orientation="vertical" tabIndex={0} aria-label={label}
      data-help={help} aria-valuenow={Math.round(shown * 100)} aria-valuemin={SPLIT_MIN * 100} aria-valuemax={(1 - SPLIT_MIN) * 100}
      onPointerDown={(event) => {
        // A right press opens the browser's menu, which can take the release and leave the divider following the pointer.
        if (event.button !== 0) return;
        event.preventDefault();
        event.currentTarget.setPointerCapture(event.pointerId);
        setDragging(at(event.clientX));
      }}
      onPointerMove={(event) => { if (dragging !== null) setDragging(at(event.clientX)); }}
      onPointerUp={(event) => { if (dragging !== null) { keep(at(event.clientX)); setDragging(null); } }}
      onPointerCancel={() => setDragging(null)}
      onKeyDown={(event) => {
        const step = event.key === "ArrowLeft" ? -0.05 : event.key === "ArrowRight" ? 0.05 : 0;
        if (step) { event.preventDefault(); keep(ratio + (mirrored() ? -step : step)); }
      }} />
  );
  return { boxRef, style: { "--phx-split": String(shown) } as CSSProperties, divider };
}
