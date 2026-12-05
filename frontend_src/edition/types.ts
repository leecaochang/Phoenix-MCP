// The shapes an edition declares to the panel. The active edition lives in active.ts,
// the one file the Phoenix MCP Pro build replaces.
import type { CapTier } from "../types";

export type EditionName = "marketplace" | "pro";

/** Holding Home Assistant's close-hidden-pages option aside while an Agent Chat reply runs. */
export interface PageSuspendHold {
  /** Hold the page against suspension; the returned function ends the hold. */
  keepAwake(): () => void;
  /** Give the option back after a page that held it stopped without releasing. */
  releaseAbandoned(): void;
}

/** A capability the edition adds: Deny in every persona, always offering Confirm. */
export interface EditionCapDef<K extends string = string> {
  key: K;
  tier: Exclude<CapTier, "read" | "everyday">;
  /** True when Allow is withheld and every use waits for approval. */
  confirmOnly?: boolean;
}
