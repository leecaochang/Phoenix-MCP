import { createContext } from "react";

/** A page of the Guide a window asked for, and which request this is: a later one for the same page counts again. */
export interface GuideRequest { topic: string; anchor: string | null; id: number }

/** Opens the Guide at a page, or a section of it, from a window or dialog; null outside the shell. */
export const OpenGuideContext = createContext<((topic: string, anchor?: string) => void) | null>(null);
