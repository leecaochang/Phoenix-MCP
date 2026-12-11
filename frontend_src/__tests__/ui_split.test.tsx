/**
 * The divider between two columns follows the pointer and the arrow keys in the
 * direction the panel is laid out, and leaves a right press to the browser.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render } from "@testing-library/react";
import { useSplit } from "../ui/split";

function Split() {
  const { boxRef, divider } = useSplit({ id: "split-test", label: "Divider", help: "help.idle" });
  return <div ref={boxRef} data-testid="box">{divider}</div>;
}

/** The first column's share after pressing the divider 300 of 1000 pixels from the left. */
function dragTo300(dir: "ltr" | "rtl") {
  const view = render(<div dir={dir}><Split /></div>);
  view.getByTestId("box").getBoundingClientRect = () => ({ left: 0, right: 1000, width: 1000 }) as DOMRect;
  const bar = view.getByRole("separator");
  bar.setPointerCapture = () => undefined;
  fireEvent(bar, new MouseEvent("pointerdown", { bubbles: true, clientX: 300 }));
  return Number(bar.getAttribute("aria-valuenow"));
}

afterEach(() => { document.dir = ""; });

describe("the column divider", () => {
  it.each(["ltr", "rtl"])("follows the pointer in a left-to-right panel when Home Assistant's document is %s", (page) => {
    document.dir = page;
    expect(dragTo300("ltr")).toBe(30);
  });

  it("leaves a right press alone, whose menu can take the release", () => {
    const view = render(<Split />);
    view.getByTestId("box").getBoundingClientRect = () => ({ left: 0, right: 1000, width: 1000 }) as DOMRect;
    const bar = view.getByRole("separator");
    bar.setPointerCapture = vi.fn();
    const press = new MouseEvent("pointerdown", { bubbles: true, cancelable: true, button: 2, clientX: 300 });
    fireEvent(bar, press);
    fireEvent(bar, new MouseEvent("pointermove", { bubbles: true, clientX: 400 }));
    expect(bar).toHaveAttribute("aria-valuenow", "50");
    expect(press.defaultPrevented).toBe(false);
    expect(bar.setPointerCapture).not.toHaveBeenCalled();
  });

  it("measures from the right in a right-to-left panel, where Left widens the first column", () => {
    expect(dragTo300("rtl")).toBe(70);
    cleanup();
    const view = render(<div dir="rtl"><Split /></div>);
    const bar = view.getByRole("separator");
    expect(bar).toHaveAttribute("aria-valuenow", "50");
    fireEvent.keyDown(bar, { key: "ArrowLeft" });
    expect(bar).toHaveAttribute("aria-valuenow", "55");
  });
});
