/** Filter and search boxes show a clear button only while they hold text; it empties the box and keeps focus there. */
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { FilterInput } from "../components/FilterInput";

function Box({ initial = "", type }: { initial?: string; type?: string }) {
  const [value, setValue] = useState(initial);
  return <FilterInput type={type} aria-label="Filter" value={value} onChange={(e) => setValue(e.target.value)} onClear={() => setValue("")} />;
}

describe("FilterInput", () => {
  it("has no clear button while the box is empty", () => {
    render(<Box />);
    expect(screen.queryByRole("button", { name: "Clear Text" })).toBeNull();
  });

  it("shows the clear button once text is typed, and clearing empties the box and focuses it", () => {
    render(<Box type="search" />);
    const field = screen.getByRole("searchbox", { name: "Filter" }) as HTMLInputElement;
    fireEvent.change(field, { target: { value: "kitchen" } });
    const clear = screen.getByRole("button", { name: "Clear Text" });
    expect(clear).toHaveAttribute("type", "button");
    expect(clear).toHaveAttribute("data-help", "help.clearText");
    fireEvent.click(clear);
    expect(field.value).toBe("");
    expect(field).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Clear Text" })).toBeNull();
  });

  it("marks a search box's wrapper, so the row lays it out as the search", () => {
    const { container } = render(<><Box type="search" /><Box /></>);
    const wraps = container.querySelectorAll(".phx-filter-input");
    expect(wraps[0]).toHaveClass("is-search");
    expect(wraps[1]).not.toHaveClass("is-search");
  });

  it("keeps the box's own classes and attributes", () => {
    render(<FilterInput className="input phx-guide-search" wrapClassName="phx-guide-search-wrap" data-help="help.x" aria-label="Find" value="a" onChange={() => {}} onClear={() => {}} />);
    const field = screen.getByRole("textbox", { name: "Find" });
    expect(field).toHaveClass("phx-guide-search");
    expect(field).toHaveAttribute("data-help", "help.x");
    expect(field.parentElement).toHaveClass("phx-guide-search-wrap");
  });
});
