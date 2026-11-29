import { useState } from "react";
import { describe, it, expect, vi } from "vitest";
import { render, fireEvent, screen } from "@testing-library/react";
import { Modal } from "../components/Modal";
import { SelectPopupHost } from "../ui/SelectPopup";

describe("Modal Tab containment", () => {
  it("wraps at the last control Tab can reach, not at one that is hidden, inert or out of Tab order", () => {
    render(
      <>
        <button>behind</button>
        <Modal titleId="t" onClose={() => {}}>
          <div hidden><button>hidden first</button></div>
          <input type="hidden" />
          <button>first</button>
          <button>last</button>
          <div inert><button>inert</button></div>
          <button hidden>hidden itself</button>
          <button tabIndex={-1}>stepper</button>
        </Modal>
      </>,
    );
    const [first, last] = [screen.getByText("first"), screen.getByText("last")];
    expect(document.activeElement).toBe(first);
    expect(fireEvent.keyDown(first, { key: "Tab", shiftKey: true })).toBe(false);
    expect(document.activeElement).toBe(last);
    expect(fireEvent.keyDown(last, { key: "Tab" })).toBe(false);
    expect(document.activeElement).toBe(first);
  });

  it.each([false, true])("keeps focus inside when Tab leaves a dropdown's list drawn outside the dialog (Shift %s)", (shiftKey) => {
    function Dialog() {
      const [root, setRoot] = useState<HTMLDivElement | null>(null);
      const select = (
        <select className="input" aria-label="Mode" defaultValue="a"><option value="a">Alpha</option></select>
      );
      return (
        <div ref={setRoot}>
          <SelectPopupHost root={root} />
          <button>behind</button>
          <Modal titleId="t" onClose={() => {}}>
            {shiftKey ? select : null}
            <button>other</button>
            {shiftKey ? null : select}
          </Modal>
        </div>
      );
    }
    render(<Dialog />);
    const select = screen.getByRole("combobox", { name: "Mode" });
    fireEvent.pointerDown(select, { button: 0, pointerType: "mouse" });
    const list = screen.getByRole("listbox");
    expect(screen.getByRole("dialog").contains(list)).toBe(false);
    expect(fireEvent.keyDown(list, { key: "Tab", shiftKey })).toBe(false);
    expect(document.activeElement).toBe(screen.getByText("other"));
  });
});

describe("Modal Escape handling", () => {
  it("closes on Escape even when focus is on document.body", () => {
    const onClose = vi.fn();
    render(
      <Modal titleId="t" onClose={onClose}>
        <p>body content with no focusable element</p>
      </Modal>
    );
    // Simulate focus having fallen outside the dialog (e.g. clicking a label).
    (document.activeElement as HTMLElement | null)?.blur?.();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("Escape closes only the topmost modal when dialogs are nested", () => {
    const onCloseOuter = vi.fn();
    const onCloseInner = vi.fn();
    const { rerender } = render(
      <>
        <Modal titleId="outer" onClose={onCloseOuter}><p>outer</p></Modal>
        <Modal titleId="inner" onClose={onCloseInner}><p>inner</p></Modal>
      </>
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onCloseInner).toHaveBeenCalledTimes(1);
    expect(onCloseOuter).not.toHaveBeenCalled();

    // The inner dialog closes (unmounts); Escape now reaches the outer one.
    rerender(
      <>
        <Modal titleId="outer" onClose={onCloseOuter}><p>outer</p></Modal>
      </>
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onCloseOuter).toHaveBeenCalledTimes(1);
  });
});

describe("Modal focus handling", () => {
  it("wraps Shift+Tab from the dialog itself, where a click on its text puts focus", () => {
    render(
      <>
        <button>behind</button>
        <Modal titleId="t" onClose={() => {}}>
          <p>text</p>
          <button>first</button>
          <button>last</button>
        </Modal>
      </>,
    );
    const dialog = document.querySelector<HTMLElement>("[role='dialog']")!;
    dialog.focus();
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(document.activeElement?.textContent).toBe("last");
  });

  it("focuses the dialog itself when no focusable child exists", () => {
    render(
      <Modal titleId="t" onClose={() => {}}>
        <p>loading, nothing focusable</p>
      </Modal>
    );
    const dialog = document.querySelector<HTMLElement>("[role='dialog']")!;
    expect(dialog.tabIndex).toBe(-1);
    expect(document.activeElement).toBe(dialog);
  });

  it("keeps Tab pinned inside an empty dialog instead of escaping", () => {
    render(
      <Modal titleId="t" onClose={() => {}}>
        <p>nothing focusable</p>
      </Modal>
    );
    const dialog = document.querySelector<HTMLElement>("[role='dialog']")!;
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(document.activeElement).toBe(dialog);
  });

  it("focuses the first enabled control on mount, skipping disabled ones", () => {
    render(
      <Modal titleId="t" onClose={() => {}}>
        <button disabled>disabled first</button>
        <button>real first</button>
      </Modal>
    );
    expect((document.activeElement as HTMLElement).textContent).toBe("real first");
  });
});

describe("Modal touch containment", () => {
  it("consumes a swipe when no region inside the dialog can scroll", () => {
    render(
      <Modal titleId="t" onClose={() => {}}>
        <p>short modal</p>
      </Modal>,
    );
    const dialog = screen.getByRole("dialog");
    const leaked = vi.fn();
    document.body.addEventListener("touchmove", leaked);
    try {
      fireEvent.touchStart(dialog, { touches: [{ clientY: 220 }] });
      const dispatched = fireEvent.touchMove(dialog, {
        touches: [{ clientY: 170 }],
        cancelable: true,
      });
      expect(dispatched).toBe(false);
      expect(leaked).not.toHaveBeenCalled();
    } finally {
      document.body.removeEventListener("touchmove", leaked);
    }
  });

  it("consumes a swipe on the backdrop without inspecting the page scroller", () => {
    render(
      <Modal titleId="t" onClose={() => {}}>
        <p>short modal</p>
      </Modal>,
    );
    const backdrop = document.querySelector<HTMLElement>(".modal-backdrop")!;
    Object.defineProperty(document.body, "scrollHeight", { configurable: true, value: 1000 });
    Object.defineProperty(document.body, "clientHeight", { configurable: true, value: 500 });
    document.body.scrollTop = 100;

    fireEvent.touchStart(backdrop, { touches: [{ clientY: 220 }] });
    expect(fireEvent.touchMove(backdrop, {
      touches: [{ clientY: 170 }],
      cancelable: true,
    })).toBe(false);
  });

  it("keeps native modal scrolling until the gesture reaches its boundary", () => {
    render(
      <Modal titleId="t" onClose={() => {}}>
        <p>long modal</p>
      </Modal>,
    );
    const dialog = screen.getByRole("dialog");
    Object.defineProperty(dialog, "scrollHeight", { configurable: true, value: 400 });
    Object.defineProperty(dialog, "clientHeight", { configurable: true, value: 100 });
    dialog.scrollTop = 100;

    fireEvent.touchStart(dialog, { touches: [{ clientY: 220 }] });
    expect(fireEvent.touchMove(dialog, {
      touches: [{ clientY: 170 }],
      cancelable: true,
    })).toBe(true);

    dialog.scrollTop = 300;
    fireEvent.touchStart(dialog, { touches: [{ clientY: 220 }] });
    expect(fireEvent.touchMove(dialog, {
      touches: [{ clientY: 170 }],
      cancelable: true,
    })).toBe(false);
  });
});

describe("Modal record navigation", () => {
  it("uses Up and Down only when that direction is available", () => {
    const previous = vi.fn();
    const next = vi.fn();
    const { rerender } = render(
      <Modal titleId="t" onNavigatePrevious={previous} onNavigateNext={next} recordNavigation>
        <button>first control</button>
      </Modal>,
    );

    fireEvent.keyDown(document, { key: "ArrowUp" });
    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(previous).toHaveBeenCalledTimes(1);
    expect(next).toHaveBeenCalledTimes(1);

    rerender(
      <Modal titleId="t" onNavigateNext={next} recordNavigation>
        <button>first control</button>
      </Modal>,
    );
    expect(fireEvent.keyDown(document, { key: "ArrowUp" })).toBe(false);
    expect(previous).toHaveBeenCalledTimes(1);
  });

  it("leaves vertical arrow keys to editable controls", () => {
    const previous = vi.fn();
    const next = vi.fn();
    render(
      <Modal titleId="t" onNavigatePrevious={previous} onNavigateNext={next} recordNavigation>
        <input aria-label="reason" />
      </Modal>,
    );
    const input = document.querySelector("input")!;
    expect(fireEvent.keyDown(input, { key: "ArrowUp" })).toBe(true);
    expect(fireEvent.keyDown(input, { key: "ArrowDown" })).toBe(true);
    expect(previous).not.toHaveBeenCalled();
    expect(next).not.toHaveBeenCalled();
  });

  it("navigates only the topmost nested modal", () => {
    const outer = vi.fn();
    const inner = vi.fn();
    render(
      <>
        <Modal titleId="outer" onNavigateNext={outer} recordNavigation><p>outer</p></Modal>
        <Modal titleId="inner" onNavigateNext={inner} recordNavigation><p>inner</p></Modal>
      </>,
    );
    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(inner).toHaveBeenCalledTimes(1);
    expect(outer).not.toHaveBeenCalled();
  });
});

it("restores the shadow-root opener even when a child auto-focuses during commit", () => {
  const host = document.createElement("div");
  document.body.append(host);
  const shadow = host.attachShadow({ mode: "open" });
  const opener = document.createElement("button");
  shadow.append(opener);
  opener.focus();
  const mount = document.createElement("div");
  shadow.append(mount);
  const view = render(<Modal titleId="autofocus"><h3 id="autofocus">Confirm</h3><input autoFocus /></Modal>, { container: mount });
  expect(shadow.activeElement).toBe(mount.querySelector("input"));
  view.unmount();
  expect(shadow.activeElement).toBe(opener);
  host.remove();
});
