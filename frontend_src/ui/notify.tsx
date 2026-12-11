/**
 * Toasts and this session's notification history. A notice shows as a toast
 * near the bottom of the panel for a few seconds, longer while the pointer or
 * keyboard focus is on it; a failure stays above later notices until it is
 * dismissed. Each stays in the history (newest first, capped)
 * until it is cleared or the page reloads. Screen readers hear each notice
 * through the toast's live region.
 */

import { createContext, useCallback, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { t } from "../i18n";
import { Icon } from "./Icon";

export interface Notice {
  id: number;
  text: string;
  /** A failure stays until it is dismissed and is spoken at once; other notices go by themselves. */
  tone?: "error";
  /** When it was raised, in epoch milliseconds. */
  time: number;
}

/** How long a short toast stays on screen; a longer one stays long enough to read. */
export const TOAST_MS = 2800;
const TOAST_MS_PER_CHAR = 60;
const TOAST_MAX_MS = 10000;
/** Han, kana and Hangul say in one character about what three Latin letters do. */
const WIDE_CHAR = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/gu;
const WIDE_CHAR_WEIGHT = 3;
export function toastMs(text: string): number {
  const wide = text.match(WIDE_CHAR)?.length ?? 0;
  const reading = text.length + wide * (WIDE_CHAR_WEIGHT - 1);
  return Math.min(TOAST_MAX_MS, Math.max(TOAST_MS, reading * TOAST_MS_PER_CHAR));
}
/** A toast left by the pointer or focus gets at least this long before it goes. */
const TOAST_RESUME_MS = 1200;
/** Failures on screen at once; an older one is only in the history. */
export const ERROR_LIMIT = 3;
/** Notices kept in the history. */
export const HISTORY_LIMIT = 30;

export class Notifications {
  /** Newest first. */
  history: Notice[] = [];
  /** The notices on screen, newest last: failures not yet dismissed, and at most one other. */
  toasts: Notice[] = [];
  /** The failure being spoken: the newest, until it is dismissed, so an older one is not said again. */
  spoken: Notice | null = null;
  private sequence = 0;
  private version = 0;
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };
  getVersion = (): number => this.version;
  /** The newest notice on screen, if any. */
  get toast(): Notice | null { return this.toasts[this.toasts.length - 1] ?? null; }
  private changed(): void {
    this.version++;
    for (const listener of this.listeners) listener();
  }

  notify(text: string, tone?: "error"): void {
    const notice: Notice = { id: ++this.sequence, text, time: Date.now(), ...(tone ? { tone } : {}) };
    this.history = [notice, ...this.history].slice(0, HISTORY_LIMIT);
    // The same failure again takes the place of the one still showing.
    const errors = this.toasts.filter((n) => n.tone === "error" && !(tone && n.text === text));
    this.toasts = [...errors.slice(-(tone ? ERROR_LIMIT - 1 : ERROR_LIMIT)), notice];
    if (tone) this.spoken = notice;
    this.changed();
  }

  /** Take a notice off the screen: the one with this id, or the newest. */
  dismissToast(id = this.toast?.id): void {
    if (!this.toasts.some((n) => n.id === id)) return;
    this.toasts = this.toasts.filter((n) => n.id !== id);
    if (this.spoken?.id === id) this.spoken = null;
    this.changed();
  }

  clear(id: number): void {
    this.history = this.history.filter((n) => n.id !== id);
    this.changed();
  }

}

export const NotificationsContext = createContext<Notifications | null>(null);

const noSubscribe = () => () => {};
const noVersion = () => 0;

/** Follow a notification store; renders again on every change. */
export function useNotifications(): Notifications | null {
  const center = useContext(NotificationsContext);
  useSyncExternalStore(center?.subscribe ?? noSubscribe, center?.getVersion ?? noVersion);
  return center;
}

/** Raise a notice from anywhere inside the shell. Outside it, notices are dropped. */
export function useNotify(): (text: string, tone?: "error") => void {
  const center = useContext(NotificationsContext);
  return useCallback((text: string, tone?: "error") => center?.notify(text, tone), [center]);
}

/** One notice on screen. The pointer or focus holds it; a failure has no time limit. */
function Toast({ center, toast }: { center: Notifications; toast: Notice }) {
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const held = hovered || focused;
  const shown = useRef<number | null>(null);
  const remaining = useRef(TOAST_MS);
  if (shown.current !== toast.id) {
    shown.current = toast.id;
    remaining.current = toastMs(toast.text);
  }

  // Count down while nothing holds the toast; the pointer or focus pauses it.
  useEffect(() => {
    if (held || toast.tone === "error") return;
    const id = toast.id;
    const started = Date.now();
    const timer = window.setTimeout(() => center.dismissToast(id), remaining.current);
    return () => {
      window.clearTimeout(timer);
      if (shown.current === id) remaining.current = Math.max(TOAST_RESUME_MS, remaining.current - (Date.now() - started));
    };
  }, [center, toast, held]);

  const error = toast.tone === "error";
  return (
    <div className={`phx-toast${error ? " is-error" : ""}`}
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocused(false); }}>
      {error && <Icon name="warning" size={16} />}
      <span className="phx-toast-text" aria-hidden={error || undefined}>{toast.text}</span>
      <button type="button" className="phx-toast-dismiss" data-help="help.dismissToast" aria-label={t("notifications.dismiss")} title={t("notifications.dismiss")}
        onClick={() => center.dismissToast(toast.id)}>
        <Icon name="close" size={14} />
      </button>
    </div>
  );
}

/** The toasts, near the bottom of the panel. The live regions stay mounted so each new notice is announced. */
export function Toasts({ center }: { center: Notifications }) {
  useSyncExternalStore(center.subscribe, center.getVersion);
  return (
    <>
    {/* A failure is spoken at once from its own region; other notices wait their turn. */}
    <div className="sr-only" role="alert">{center.spoken?.text ?? ""}</div>
    {/* Not read whole: a new notice would repeat the buttons of the failures still showing. */}
    <div className="phx-toasts" role="status" aria-live="polite" aria-atomic="false">
      {/* A notice that replaces another keeps its place, and with it the pointer holding it. */}
      {center.toasts.map((n) => <Toast key={n.tone === "error" ? n.id : "notice"} center={center} toast={n} />)}
    </div>
    </>
  );
}
