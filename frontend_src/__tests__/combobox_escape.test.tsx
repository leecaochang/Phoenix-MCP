/** Escape in an open list closes the list; only the next Escape reaches the dialog around it. */
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Modal } from "../components/Modal";
import { SelectPopupHost } from "../ui/SelectPopup";

/** A dropdown inside a dialog, with Phoenix's list in the dialog's own root. */
function DialogDropdown({ onClose }: { onClose: () => void }) {
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const [value, setValue] = useState("b");
  return (
    <Modal titleId="t" onClose={onClose}>
      <h3 id="t">Title</h3>
      <div ref={setRoot}>
        <SelectPopupHost root={root} />
        <select className="input" aria-label="Letter" value={value} onChange={(e) => setValue(e.target.value)}>
          <option value="a">Alpha</option>
          <option value="b">Bravo</option>
        </select>
      </div>
    </Modal>
  );
}

it("closes the dropdown's list and keeps the dialog and the choice", async () => {
  const onClose = vi.fn();
  render(<DialogDropdown onClose={onClose} />);
  const select = screen.getByRole("combobox", { name: "Letter" }) as HTMLSelectElement;
  fireEvent.pointerDown(select, { button: 0, pointerType: "mouse" });
  const list = screen.getByRole("listbox");

  fireEvent.keyDown(list, { key: "Escape" });
  // The list fades out before it leaves the page.
  await waitFor(() => expect(screen.queryByRole("listbox")).toBeNull());
  expect(onClose).not.toHaveBeenCalled();
  expect(select.value).toBe("b");

  fireEvent.keyDown(document, { key: "Escape" });
  expect(onClose).toHaveBeenCalledTimes(1);
});

it("names the list from the dropdown only while the list is on the page", async () => {
  render(<DialogDropdown onClose={() => {}} />);
  const select = screen.getByRole("combobox", { name: "Letter" });
  fireEvent.pointerDown(select, { button: 0, pointerType: "mouse" });
  expect(select.getAttribute("aria-controls")).toBe(screen.getByRole("listbox").id);

  fireEvent.keyDown(screen.getByRole("listbox"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("listbox")).toBeNull());
  expect(select.hasAttribute("aria-expanded")).toBe(false);
  expect(select.hasAttribute("aria-controls")).toBe(false);
});
