// The shapes an edition declares to the panel. The active edition lives in active.ts,
// the one file the Phoenix MCP Pro build replaces.
import type { CapTier } from "../types";

export type EditionName = "marketplace" | "pro";

/** A capability the edition adds: Deny in every persona, always offering Confirm. */
export interface EditionCapDef<K extends string = string> {
  key: K;
  tier: Exclude<CapTier, "read" | "everyday">;
  /** True when Allow is withheld and every use waits for approval. */
  confirmOnly?: boolean;
}
