// The active edition: the Marketplace edition, which adds nothing to the panel.
// The Phoenix MCP Pro build replaces this one file; edition.py on the backend must agree.
import type { EditionCapDef, EditionName } from "./types";

export const EDITION: EditionName = "marketplace";

/** Names of the capabilities this edition adds. */
export type EditionCapName = never;

export const EDITION_CAPS: readonly EditionCapDef<EditionCapName>[] = [];

/** Configuration file history types this edition can restore; core shows them as history only. */
export const EDITION_RESTORABLE_TYPES: readonly string[] = [];
