// The active edition: the Marketplace edition, which adds nothing to the panel.
// The Phoenix MCP Pro build replaces this one file; edition.py on the backend must agree.
import type { EditionCapDef, EditionName, PageSuspendHold } from "./types";

export const EDITION: EditionName = "marketplace";

/** Names of the capabilities this edition adds. */
export type EditionCapName = never;

export const EDITION_CAPS: readonly EditionCapDef<EditionCapName>[] = [];

/** Configuration file history types this edition can restore; core shows them as history only. */
export const EDITION_RESTORABLE_TYPES: readonly string[] = [];

/** The edition capabilities each persona grants, all at Confirm; edition.py's persona_caps must agree. */
export const EDITION_PERSONA_CAPS: Readonly<Record<string, Readonly<Record<string, string>>>> = {};

/** Whether Settings > Logs offers capturing every integration's debug logs; edition.py's debug_wide_read_cap must agree. */
export const DEBUG_CAPTURE_ALL_SETTING: boolean = false;

/** The Marketplace edition leaves Home Assistant's close-hidden-pages option alone. */
export const PAGE_SUSPEND: PageSuspendHold | null = null;
