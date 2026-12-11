/**
 * Toasts and the Notifications window: a notice shows briefly and stays in the
 * session's history, the pointer or focus holds a toast on screen, and the
 * window clears one notice at a time.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { ERROR_LIMIT, HISTORY_LIMIT, Notifications, NotificationsContext, TOAST_MS, Toasts, toastMs } from "../ui/notify";
import { setFormatLocale } from "../i18n";
import { NotificationsWindow } from "../shell/notifications";
import { ToolRegistry, ToolRegistryContext, WindowPlaceContext } from "../shell/tools";

it("gives a sentence the same reading time in Chinese, Japanese or Korean as its English source", () => {
  const english = "The access key was saved and its new permissions apply to the next request.";
  const chinese = "\u8bbf\u95ee\u5bc6\u94a5\u5df2\u4fdd\u5b58\uff0c\u65b0\u6743\u9650\u5c06\u5728\u4e0b\u4e00\u4e2a\u8bf7\u6c42\u4e2d\u751f\u6548\u3002";
  expect(toastMs(chinese)).toBeGreaterThan(TOAST_MS);
  expect(toastMs(chinese) / toastMs(english)).toBeGreaterThan(0.7);
  // Kana and Hangul weigh the same as Han; Latin text is timed as before.
  expect(toastMs("\u30ab\u30bf\u30ab\u30ca\u3072\u3089\u304c\u306a\u30ab\u30bf\u30ab\u30ca\u3072\u3089\u304c\u306a")).toBe(toastMs("\ud55c\uae00\ud55c\uae00\ud55c\uae00\ud55c\uae00\ud55c\uae00\ud55c\uae00\ud55c\uae00\ud55c\uae00"));
  expect(toastMs("x".repeat(100))).toBe(6000);
});

describe("notification history", () => {
  it("keeps notices newest first, shows the latest as the toast, and caps the history", () => {
    const center = new Notifications();
    for (let i = 1; i <= HISTORY_LIMIT + 5; i++) center.notify(`notice ${i}`);
    expect(center.history).toHaveLength(HISTORY_LIMIT);
    expect(center.history[0].text).toBe(`notice ${HISTORY_LIMIT + 5}`);
    expect(center.toast?.text).toBe(`notice ${HISTORY_LIMIT + 5}`);
    center.dismissToast(center.history[1].id);
    expect(center.toast).not.toBeNull();
    center.dismissToast();
    expect(center.toast).toBeNull();
    expect(center.history).toHaveLength(HISTORY_LIMIT);
  });
});

describe("toasts", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("announces a notice and hides it after a few seconds", () => {
    const center = new Notifications();
    render(<Toasts center={center} />);
    const region = screen.getByRole("status");
    expect(region.textContent).toBe("");
    act(() => center.notify("Saved."));
    expect(region.textContent).toContain("Saved.");
    act(() => { vi.advanceTimersByTime(TOAST_MS - 100); });
    expect(region.textContent).toContain("Saved.");
    act(() => { vi.advanceTimersByTime(200); });
    expect(region.textContent).toBe("");
    expect(center.history.map((n) => n.text)).toEqual(["Saved."]);
  });

  it("stays while the pointer or focus is on it, and goes once both leave", () => {
    const center = new Notifications();
    render(<Toasts center={center} />);
    act(() => center.notify("Saved."));
    const toast = screen.getByText("Saved.").parentElement!;
    fireEvent.pointerEnter(toast);
    act(() => { vi.advanceTimersByTime(TOAST_MS * 3); });
    expect(center.toast).not.toBeNull();
    fireEvent.focus(screen.getByRole("button"));
    fireEvent.pointerLeave(toast);
    act(() => { vi.advanceTimersByTime(TOAST_MS * 3); });
    expect(center.toast).not.toBeNull();
    fireEvent.blur(screen.getByRole("button"));
    act(() => { vi.advanceTimersByTime(TOAST_MS); });
    expect(center.toast).toBeNull();
  });

  it("gives each new notice its full time and can be dismissed", () => {
    const center = new Notifications();
    render(<Toasts center={center} />);
    act(() => center.notify("First."));
    act(() => { vi.advanceTimersByTime(TOAST_MS - 500); });
    act(() => center.notify("Second."));
    act(() => { vi.advanceTimersByTime(TOAST_MS - 500); });
    expect(center.toast?.text).toBe("Second.");
    fireEvent.click(screen.getByRole("button"));
    expect(center.toast).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("");
  });
});

describe("a failure among other notices", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());
  const onScreen = () => [...document.querySelectorAll(".phx-toast-text")].map((el) => el.textContent);

  it("stays until it is dismissed, while a later notice comes and goes", () => {
    const center = new Notifications();
    render(<Toasts center={center} />);
    act(() => center.notify("Restore failed.", "error"));
    act(() => center.notify("Saved."));
    expect(onScreen()).toEqual(["Restore failed.", "Saved."]);
    act(() => { vi.advanceTimersByTime(TOAST_MS + 100); });
    expect(onScreen()).toEqual(["Restore failed."]);
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(onScreen()).toEqual([]);
  });

  it("is spoken once: not again when a later failure is dismissed", () => {
    const center = new Notifications();
    render(<Toasts center={center} />);
    act(() => center.notify("First failure.", "error"));
    act(() => center.notify("Second failure.", "error"));
    expect(screen.getByRole("alert").textContent).toBe("Second failure.");
    act(() => center.dismissToast());
    expect(onScreen()).toEqual(["First failure."]);
    expect(screen.getByRole("alert").textContent).toBe("");
  });

  it("shows a repeated failure once, and only the latest few", () => {
    const center = new Notifications();
    render(<Toasts center={center} />);
    act(() => { center.notify("Offline.", "error"); center.notify("Offline.", "error"); });
    expect(onScreen()).toEqual(["Offline."]);
    act(() => { for (let i = 1; i <= ERROR_LIMIT; i++) center.notify(`Failure ${i}.`, "error"); });
    expect(onScreen()).toEqual(Array.from({ length: ERROR_LIMIT }, (_, i) => `Failure ${i + 1}.`));
  });
});

describe("the Notifications window", () => {
  it("lists notices with their time, clears one, and adds nothing to the toolbar", () => {
    const center = new Notifications();
    center.notify("First.");
    center.notify("Second.");
    const registry = new ToolRegistry();
    render(
      <ToolRegistryContext.Provider value={registry}>
        <NotificationsContext.Provider value={center}>
          <WindowPlaceContext.Provider value={{ workspace: "logs", window: "notifications" }}>
            <NotificationsWindow />
          </WindowPlaceContext.Provider>
        </NotificationsContext.Provider>
      </ToolRegistryContext.Provider>,
    );
    expect(screen.getAllByRole("listitem").map((li) => li.querySelector("p")!.textContent)).toEqual(["Second.", "First."]);
    expect(screen.getAllByRole("listitem")[0].querySelector("time")).not.toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: "Clear Notification" })[0]);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    // Clear All was removed: one notice at a time only.
    expect(registry.groupsFor("logs", ["notifications"]).flatMap((g) => g.tools)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Clear Notification" }));
    expect(screen.getByText("No notifications in this session.")).toBeTruthy();
  });

  it("tells days apart in the time zone the panel shows", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const server = { language: "en", locale: { language: "en", time_format: "24", time_zone: "server" } };
    try {
      setFormatLocale({ ...server, config: { time_zone: "Pacific/Kiritimati" } }, "en", "en");
      // Midnight in Kiritimati (UTC+14) passes between the two.
      vi.setSystemTime(new Date("2026-12-11T09:58:00Z"));
      const center = new Notifications();
      center.notify("Saved.");
      const time = () => {
        const view = render(<NotificationsContext.Provider value={center}><NotificationsWindow /></NotificationsContext.Provider>);
        const text = view.container.querySelector("time")!.textContent;
        view.unmount();
        return text;
      };
      expect(time()).toBe("23:58");
      vi.setSystemTime(new Date("2026-12-11T10:05:00Z"));
      expect(time()).toContain("12/11");
    } finally {
      vi.useRealTimers();
      setFormatLocale({}, "en", "en");
    }
  });

  it("dates a notice from another day", () => {
    const center = new Notifications();
    center.notify("Today.");
    center.notify("Yesterday.");
    center.history[0].time -= 86_400_000;
    render(
      <NotificationsContext.Provider value={center}>
        <WindowPlaceContext.Provider value={{ workspace: "logs", window: "notifications" }}>
          <NotificationsWindow />
        </WindowPlaceContext.Provider>
      </NotificationsContext.Provider>,
    );
    const [older, today] = screen.getAllByRole("listitem").map((li) => li.querySelector("time")!.textContent!);
    expect(older.length).toBeGreaterThan(today.length);
  });
});
