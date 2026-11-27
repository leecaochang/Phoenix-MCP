/**
 * The setup wizard's progress, kept by the shell above its two layouts. A
 * panel that crosses the phone width swaps the docked windows for the phone
 * stack, which mounts every window's content again; the wizard reads its
 * progress back from here and carries on at the same step, with the access
 * key it already created. The shell empties it when the wizard closes, so the
 * next run starts fresh.
 */

import { createContext, useContext, useEffect, useState, type Dispatch, type SetStateAction } from "react";

/** Each remembered value by its name. */
export type WizardProgress = Map<string, unknown>;

export const WizardProgressContext = createContext<WizardProgress | null>(null);

/**
 * A wizard value that survives the wizard being mounted again: it starts
 * from the remembered value, else `initial`, and is remembered on every change.
 * Without a provider it is plain component state.
 */
export function useWizardValue<T>(key: string, initial: T): [T, Dispatch<SetStateAction<T>>] {
  const progress = useContext(WizardProgressContext);
  const [value, setValue] = useState<T>(() => (progress?.has(key) ? progress.get(key) as T : initial));
  useEffect(() => { progress?.set(key, value); }, [progress, key, value]);
  return [value, setValue];
}

/** Whether this mount picks up a run already under way, read once when it mounts. */
export function useWizardResumed(): boolean {
  const progress = useContext(WizardProgressContext);
  const [resumed] = useState(() => !!progress && progress.size > 0);
  return resumed;
}
