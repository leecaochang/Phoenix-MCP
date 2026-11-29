/**Accessible modal with focus trap, ARIA dialog role, and Escape to close.*/
import React, { useContext, useEffect, useRef, useState } from "react";
import { announceDialog } from "../utils/dialog_presence";
import { createPortal } from "react-dom";
import { ActionButton } from "../ui/ActionButton";
import { MenuRootContext } from "../ui/Menu";
import { isImeKey } from "../utils/ime";

interface Props {
  titleId: string;
  onClose?: () => void;
  /** Move through the ordered records behind this dialog. Omit at a boundary. */
  onNavigatePrevious?: () => void;
  onNavigateNext?: () => void;
  /** Consume vertical arrows even at list boundaries, preventing page scroll. */
  recordNavigation?: boolean;
  /** Widen the dialog (e.g. for side-by-side diffs that need more room). */
  wide?: boolean;
  /** Opened from inside a window: draw it over the whole workspace, so the window cannot clip it. */
  overWorkspace?: boolean;
  /**
   * What closes the dialog besides its own buttons. "all" (the default): Escape and a click
   * outside it. "escape": Escape only, for a dialog that shows something once and must not be
   * lost to a stray click. "buttons": neither, for a decision that cannot be started again here.
   */
  dismiss?: "all" | "escape" | "buttons";
  children: React.ReactNode;
}

// A stack of open modals so Escape only closes the topmost one (nested dialogs
// like the discard-confirm prompt must not also dismiss the editor behind them).
// Module-scoped per bundle; the panel and the injector never share a render tree.
const modalStack: Array<() => void> = [];

const VERTICAL_ARROW_OWNER = [
  "input",
  "textarea",
  "select",
  "[contenteditable='true']",
  "ha-code-editor",
  ".cm-editor",
  "[role='listbox']",
  "[role='menu']",
  "[role='tree']",
  "[role='grid']",
  "[role='slider']",
  "[role='spinbutton']",
].join(", ");

const TABBABLE = "button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), "
  + "textarea:not([disabled]), summary, [tabindex]:not([tabindex='-1'])";

/** The controls Tab can reach, in order. A control inside a closed <details>,
 *  under something hidden or inert, or taken out of Tab order matches the
 *  selector but is not reachable, and treating it as one end of the trap lets
 *  Tab leave the dialog. A closed <details> still shows its own summary. */
function tabbable(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(TABBABLE)).filter((el) => {
    if (el.getAttribute("tabindex") === "-1" || el.getAttribute("type") === "hidden") return false;
    const ownDetails = el.tagName === "SUMMARY" ? el.parentElement : null;
    for (let node: HTMLElement | null = el; node && node !== root; node = node.parentElement) {
      if (node.hasAttribute("hidden") || node.hasAttribute("inert")) return false;
      if (node !== el && node.tagName === "DETAILS" && !node.hasAttribute("open") && node !== ownDetails) return false;
    }
    return true;
  });
}

/** Wrap Tab at either end of a dialog, so focus never reaches what is behind it. */
function keepTabInside(e: KeyboardEvent, modal: HTMLElement): void {
  const active = activeElement();
  if (!active || !modal.contains(active)) return;
  const focusable = tabbable(modal);
  if (focusable.length === 0) {
    // Nothing tabbable inside: keep focus pinned on the dialog itself.
    e.preventDefault();
    modal.focus();
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  // A click on the dialog's plain text focuses the dialog itself, which sits before its first control.
  if (e.shiftKey && (active === first || active === modal)) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && active === last) {
    e.preventDefault();
    first.focus();
  }
}

/** Put focus in a dialog: on its first control, or on the dialog itself when it has none. */
export function focusDialog(dialog: HTMLElement): void {
  (tabbable(dialog)[0] ?? dialog).focus();
}

/** Whether an element has a box on the page, outside anything hidden. */
export function shown(el: Element | null): el is HTMLElement {
  if (!(el instanceof HTMLElement) || el.closest("[hidden]")) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0;
}

/** Whether focus left `el` because it went away: removed, hidden, made inert or disabled. */
export function gone(el: Element): boolean {
  return !el.isConnected || !!el.closest("[hidden], [inert]") || el.matches(":disabled") || !shown(el);
}

/**
 * Keep focus in a dialog when its focused control goes away; the browser would
 * drop it to the page, behind the backdrop. Only the top dialog acts. This needs
 * nothing around the dialog, because the injected editors open one with no panel.
 */
function holdFocus(modal: HTMLElement, isTop: () => boolean): () => void {
  const scope = modal.getRootNode() as Document | ShadowRoot;
  const page = modal.ownerDocument;
  // Opening the dialog put focus on a control before this listens.
  let last: Element | null = activeElement();
  const onFocus = (e: FocusEvent) => { last = e.composedPath()[0] as Element; };
  const check = () => {
    if (!last || !isTop() || modal.closest("[hidden]")) return;
    // Focus that moved on purpose landed somewhere; focus whose control went away landed on the page.
    const inScope = scope.activeElement;
    if ((inScope && inScope !== page.body) || (page.activeElement && page.activeElement !== page.body)) return;
    if (gone(last)) focusDialog(modal);
  };
  const observer = new MutationObserver(check);
  observer.observe(modal, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "disabled", "inert"] });
  modal.addEventListener("focusin", onFocus);
  return () => {
    observer.disconnect();
    modal.removeEventListener("focusin", onFocus);
  };
}

function activeElement(): HTMLElement | null {
  let active = document.activeElement;
  while (active?.shadowRoot?.activeElement) active = active.shadowRoot.activeElement;
  return active instanceof HTMLElement ? active : null;
}

function ownsVerticalArrows(target: EventTarget | null): boolean {
  return target instanceof Element && Boolean(target.closest(VERTICAL_ARROW_OWNER));
}

/** Find a scroll region inside this modal that can consume the current finger
 * movement. composedPath includes editors' shadow-DOM scrollers, which a plain
 * closest() walk cannot see. Never search past the modal into the page below. */
function touchScrollOwner(
  event: TouchEvent,
  modal: HTMLElement,
  backdrop: HTMLElement,
  deltaY: number,
): HTMLElement | null {
  for (const node of event.composedPath()) {
    if (node instanceof HTMLElement) {
      const maxScroll = node.scrollHeight - node.clientHeight;
      const scrollableOverflow = node === modal
        || /^(auto|scroll|overlay)$/.test(window.getComputedStyle(node).overflowY);
      if (scrollableOverflow && maxScroll > 0) {
        const canScroll = deltaY > 0
          ? node.scrollTop < maxScroll
          : deltaY < 0 && node.scrollTop > 0;
        if (canScroll) return node;
      }
    }
    if (node === modal || node === backdrop) break;
  }
  return null;
}

export function Modal({ titleId, onClose, onNavigatePrevious, onNavigateNext, recordNavigation, wide, overWorkspace, dismiss = "all", children }: Props) {
  const shellRoot = useContext(MenuRootContext);
  const backdropRef = useRef<HTMLDivElement>(null);
  const modalRef = useRef<HTMLDivElement>(null);
  // Capture before React commits an autoFocus child inside this dialog.
  const [previousFocus] = useState(activeElement);
  const onCloseRef = useRef(onClose);
  const onNavigatePreviousRef = useRef(onNavigatePrevious);
  const onNavigateNextRef = useRef(onNavigateNext);
  const recordNavigationRef = useRef(recordNavigation);
  const dismissRef = useRef(dismiss);
  dismissRef.current = dismiss;
  onCloseRef.current = onClose;
  onNavigatePreviousRef.current = onNavigatePrevious;
  onNavigateNextRef.current = onNavigateNext;
  recordNavigationRef.current = recordNavigation;

  // Announced so the floating Agent Chat window steps aside instead of covering it.
  useEffect(() => {
    const node = modalRef.current;
    if (!node) return;
    announceDialog(node, true);
    return () => announceDialog(node, false);
  }, []);

  useEffect(() => {
    // Falls back to the dialog itself (tabIndex={-1}) so focus never stays
    // behind the backdrop when a modal has no focusable child (e.g. loading).
    if (modalRef.current && !modalRef.current.contains(activeElement())) focusDialog(modalRef.current);
    return () => { if (previousFocus?.isConnected) previousFocus.focus(); };
  }, [previousFocus]);

  // A fixed backdrop does not automatically own a touch scroll gesture. On
  // mobile, swipes from an empty dialog area, or outward at a scroll boundary,
  // can otherwise chain into the Phoenix panel underneath. Let a modal or
  // nested editor scroll natively while it has room; consume the gesture only
  // when nothing inside the dialog can move in that direction.
  useEffect(() => {
    const backdrop = backdropRef.current;
    const modal = modalRef.current;
    if (!backdrop || !modal) return;
    let lastY: number | null = null;
    const start = (event: TouchEvent) => {
      event.stopPropagation();
      lastY = event.touches.length === 1 ? event.touches[0].clientY : null;
    };
    const move = (event: TouchEvent) => {
      event.stopPropagation();
      if (lastY === null || event.touches.length !== 1) return;
      const nextY = event.touches[0].clientY;
      const deltaY = lastY - nextY;
      lastY = nextY;
      if (touchScrollOwner(event, modal, backdrop, deltaY)) return;
      if (event.cancelable) event.preventDefault();
    };
    const end = (event: TouchEvent) => {
      event.stopPropagation();
      lastY = null;
    };
    backdrop.addEventListener("touchstart", start, { passive: true });
    backdrop.addEventListener("touchmove", move, { passive: false });
    backdrop.addEventListener("touchend", end, { passive: true });
    backdrop.addEventListener("touchcancel", end, { passive: true });
    return () => {
      backdrop.removeEventListener("touchstart", start);
      backdrop.removeEventListener("touchmove", move);
      backdrop.removeEventListener("touchend", end);
      backdrop.removeEventListener("touchcancel", end);
    };
  }, []);

  // Keys are bound on the document, not the modal div, so Escape fires even when
  // focus has fallen outside the dialog (e.g. after clicking a non-focusable
  // label, which lands focus on <body>), and Tab is kept inside even when it
  // comes from a list drawn outside the dialog for a control inside it. Keyboard
  // events are composed, so this also hears the injector's shadow-root modal.
  useEffect(() => {
    const close = () => onCloseRef.current?.();
    modalStack.push(close);
    const onKey = (e: KeyboardEvent) => {
      if (modalStack[modalStack.length - 1] !== close) return;
      if (isImeKey(e)) return;
      if (e.key === "Tab") {
        if (modalRef.current) keepTabInside(e, modalRef.current);
        return;
      }
      if (e.key === "Escape") {
        // Taken even when it closes nothing, so it cannot reach a dialog or window behind this one.
        e.stopPropagation();
        if (dismissRef.current !== "buttons") close();
        return;
      }
      if (
        (e.key !== "ArrowUp" && e.key !== "ArrowDown")
        || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey
        || ownsVerticalArrows(e.composedPath()[0] ?? e.target)
      ) return;
      if (!recordNavigationRef.current) return;
      // Consume the key before resolving a direction. At the first/last item,
      // doing nothing is intentional; allowing the browser default here scrolls
      // the page behind the modal and makes the dialog appear to drift.
      e.preventDefault();
      e.stopPropagation();
      const navigate = e.key === "ArrowUp"
        ? onNavigatePreviousRef.current
        : onNavigateNextRef.current;
      if (!navigate) return;
      navigate();
    };
    document.addEventListener("keydown", onKey);
    const releaseFocus = modalRef.current
      ? holdFocus(modalRef.current, () => modalStack[modalStack.length - 1] === close)
      : undefined;
    return () => {
      releaseFocus?.();
      document.removeEventListener("keydown", onKey);
      const i = modalStack.lastIndexOf(close);
      if (i !== -1) modalStack.splice(i, 1);
    };
  }, []);

  const dialog = (
    <div ref={backdropRef} className="modal-backdrop" onClick={dismiss === "all" ? onClose : undefined}>
      <div
        ref={modalRef}
        className={`modal${wide ? " modal-wide" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
      >
        {children}
      </div>
    </div>
  );
  return overWorkspace && shellRoot ? createPortal(dialog, shellRoot) : dialog;
}

/**
 * A dialog's title row, held at the top while its content scrolls, with the close button at
 * its right so a long dialog can always be closed. `closeTitle` explains a close that is
 * not yet allowed.
 */
export function ModalHeader({ id, title, closeLabel, onClose, closeDisabled = false, closeTitle }: {
  id: string;
  title: React.ReactNode;
  closeLabel: string;
  onClose: () => void;
  closeDisabled?: boolean;
  closeTitle?: string;
}) {
  return (
    <div className="modal-header">
      <h3 className="modal-title" id={id}>{title}</h3>
      {/* Follows the display mode like every other action: icon, or icon and the word. */}
      <ActionButton icon="close" label={closeLabel} className="btn btn-ghost btn-sm modal-close"
        title={closeTitle} disabled={closeDisabled} onClick={onClose} />
    </div>
  );
}
