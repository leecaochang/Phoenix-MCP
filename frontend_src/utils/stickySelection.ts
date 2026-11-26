/**
 * What each window had chosen, and its Filters, kept for this browser tab. Following a link into Home Assistant closes the
 * panel, and coming back opens it anew; each workspace reads its choice back from here, so the same row is
 * chosen again. Kept per tab (sessionStorage), so another tab chooses for itself and a closed tab forgets.
 */

import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

const PREFIX = "phx-selected:";

/** The id a workspace had chosen, or null. */
export function readSticky(name: string): string | null {
  try {
    return window.sessionStorage.getItem(PREFIX + name);
  } catch {
    return null;
  }
}

/** Remember a workspace's chosen id; null forgets it. */
export function writeSticky(name: string, id: string | null): void {
  try {
    if (id) window.sessionStorage.setItem(PREFIX + name, id);
    else window.sessionStorage.removeItem(PREFIX + name);
  } catch {
    // Storage off: the choice lasts while the panel stays open.
  }
}

const STATE_PREFIX = "phx-state:";

/**
 * useState whose value outlives a reload of the page in this tab: a window's Filters, kept open with the
 * values set in them. A value of another type than the default (an older build's) is ignored.
 */
export function useStickyState<T>(name: string, initial: T): [T, Dispatch<SetStateAction<T>>] {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = window.sessionStorage.getItem(STATE_PREFIX + name);
      if (raw === null) return initial;
      const parsed = JSON.parse(raw) as unknown;
      return typeof parsed === typeof initial ? parsed as T : initial;
    } catch {
      return initial;
    }
  });
  useEffect(() => {
    try {
      if (JSON.stringify(value) === JSON.stringify(initial)) window.sessionStorage.removeItem(STATE_PREFIX + name);
      else window.sessionStorage.setItem(STATE_PREFIX + name, JSON.stringify(value));
    } catch {
      // Storage off: the value lasts while the window stays open.
    }
  }, [name, value]); // eslint-disable-line react-hooks/exhaustive-deps
  return [value, setValue];
}
