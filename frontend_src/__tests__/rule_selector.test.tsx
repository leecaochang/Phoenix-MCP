/**
 * The five-button guardrail control. Each button is a toggle that says whether it
 * is on, choosing the active one again returns the row to Inherit, and the group
 * is one Tab stop that the arrow keys, Home and End move through.
 */

import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";

import { RuleSelector } from "../components/RuleSelector";
import type { RuleMode } from "../types";

const LABEL = "Guardrail for Kitchen light";
const NAMES = ["Inherit", "Allow", "Confirm", "Read-Only", "Hide"];

function group() {
  return screen.getByRole("group", { name: LABEL });
}

function buttons(): HTMLButtonElement[] {
  return within(group()).getAllByRole("button") as HTMLButtonElement[];
}

function button(name: string): HTMLButtonElement {
  return within(group()).getByRole("button", { name: `${LABEL}: ${name}` }) as HTMLButtonElement;
}

/** Holds the value, as the Guardrails window and the popover do. */
function Harness({ initial = null, onChange = vi.fn() }: { initial?: RuleMode | null; onChange?: (mode: RuleMode | null) => void }) {
  const [value, setValue] = useState<RuleMode | null>(initial);
  return <RuleSelector value={value} label={LABEL} onChange={(mode) => { setValue(mode); onChange(mode); }} />;
}

describe("RuleSelector", () => {
  it("offers Inherit, Allow, Confirm, Read-Only and Hide in that order, named for the row", () => {
    render(<RuleSelector value={null} label={LABEL} onChange={vi.fn()} />);
    expect(buttons().map((b) => b.getAttribute("aria-label"))).toEqual(NAMES.map((name) => `${LABEL}: ${name}`));
    expect(buttons().map((b) => b.textContent)).toEqual(["I", "A", "C", "R", "H"]);
    expect(buttons().map((b) => b.title)).toEqual(NAMES);
  });

  it("presses only the row's own rule, and Inherit when it has none", () => {
    const { rerender } = render(<RuleSelector value={null} label={LABEL} onChange={vi.fn()} />);
    expect(buttons().map((b) => b.getAttribute("aria-pressed"))).toEqual(["true", "false", "false", "false", "false"]);
    rerender(<RuleSelector value="read_only" label={LABEL} onChange={vi.fn()} />);
    expect(buttons().map((b) => b.getAttribute("aria-pressed"))).toEqual(["false", "false", "false", "true", "false"]);
    expect(button("Read-Only").className).toContain("active-rule-read_only");
  });

  it("sends the mode chosen, and Inherit as null", () => {
    const onChange = vi.fn();
    render(<RuleSelector value="allow" label={LABEL} onChange={onChange} />);
    fireEvent.click(button("Confirm"));
    fireEvent.click(button("Hide"));
    fireEvent.click(button("Inherit"));
    expect(onChange.mock.calls).toEqual([["confirm"], ["hide"], [null]]);
  });

  it("returns the row to Inherit when the active button is chosen again", () => {
    const onChange = vi.fn();
    render(<Harness initial="hide" onChange={onChange} />);
    fireEvent.click(button("Hide"));
    expect(onChange).toHaveBeenLastCalledWith(null);
    expect(button("Inherit").getAttribute("aria-pressed")).toBe("true");
    expect(button("Hide").getAttribute("aria-pressed")).toBe("false");
  });

  it("keeps Inherit as it is when chosen while already inheriting", () => {
    const onChange = vi.fn();
    render(<RuleSelector value={null} label={LABEL} onChange={onChange} />);
    fireEvent.click(button("Inherit"));
    expect(onChange).toHaveBeenCalledWith(null);
  });

  it("is one Tab stop, on the active button", () => {
    const { rerender } = render(<RuleSelector value={null} label={LABEL} onChange={vi.fn()} />);
    expect(buttons().filter((b) => b.tabIndex === 0)).toEqual([button("Inherit")]);
    rerender(<RuleSelector value="confirm" label={LABEL} onChange={vi.fn()} />);
    expect(buttons().filter((b) => b.tabIndex === 0)).toEqual([button("Confirm")]);
  });

  it("moves focus and the Tab stop with the arrow keys, wrapping at both ends, without choosing", () => {
    const onChange = vi.fn();
    render(<RuleSelector value={null} label={LABEL} onChange={onChange} />);
    const tabStop = () => buttons().filter((b) => b.tabIndex === 0);
    button("Inherit").focus();
    fireEvent.keyDown(button("Inherit"), { key: "ArrowRight" });
    expect(document.activeElement).toBe(button("Allow"));
    expect(tabStop()).toEqual([button("Allow")]);
    fireEvent.keyDown(button("Allow"), { key: "ArrowDown" });
    expect(document.activeElement).toBe(button("Confirm"));
    fireEvent.keyDown(button("Confirm"), { key: "ArrowUp" });
    fireEvent.keyDown(button("Allow"), { key: "ArrowLeft" });
    expect(document.activeElement).toBe(button("Inherit"));
    fireEvent.keyDown(button("Inherit"), { key: "ArrowLeft" });
    expect(document.activeElement).toBe(button("Hide"));
    fireEvent.keyDown(button("Hide"), { key: "ArrowRight" });
    expect(document.activeElement).toBe(button("Inherit"));
    expect(tabStop()).toEqual([button("Inherit")]);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("jumps to the first and last buttons with Home and End", () => {
    render(<RuleSelector value="confirm" label={LABEL} onChange={vi.fn()} />);
    button("Confirm").focus();
    fireEvent.keyDown(button("Confirm"), { key: "End" });
    expect(document.activeElement).toBe(button("Hide"));
    fireEvent.keyDown(button("Hide"), { key: "Home" });
    expect(document.activeElement).toBe(button("Inherit"));
    expect(buttons().filter((b) => b.tabIndex === 0)).toEqual([button("Inherit")]);
  });

  it("leaves other keys alone", () => {
    render(<RuleSelector value={null} label={LABEL} onChange={vi.fn()} />);
    button("Inherit").focus();
    const event = new KeyboardEvent("keydown", { key: "a", bubbles: true, cancelable: true });
    button("Inherit").dispatchEvent(event);
    expect(event.defaultPrevented).toBe(false);
    expect(document.activeElement).toBe(button("Inherit"));
  });

  it("disables every button and sends nothing while disabled", () => {
    const onChange = vi.fn();
    render(<RuleSelector value="allow" label={LABEL} onChange={onChange} disabled />);
    expect(buttons().every((b) => b.disabled)).toBe(true);
    fireEvent.click(button("Hide"));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("offers each button's Help text", () => {
    render(<RuleSelector value={null} label={LABEL} onChange={vi.fn()} />);
    expect(buttons().map((b) => b.dataset.help)).toEqual([
      "help.ruleInherit", "help.ruleAllow", "help.ruleConfirm", "help.ruleReadOnly", "help.ruleHide",
    ]);
  });
});
