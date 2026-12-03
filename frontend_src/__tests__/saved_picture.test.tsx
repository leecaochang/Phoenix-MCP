import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

const callWS = vi.fn();
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  currentHass: () => ({ callWS }),
}));

import { SavedPicture } from "../components/ConversationRecord";
import { t } from "../i18n";

const NAME = "2026-12-03_223238_luna_test.png";

describe("SavedPicture", () => {
  beforeEach(() => {
    callWS.mockReset();
    callWS.mockResolvedValue({ path: `/ai_task/image/${NAME}?authSig=signed` });
  });

  it("signs the saved file's path when shown and links the preview to it", async () => {
    render(<SavedPicture mediaId={`media-source://ai_task/image/${NAME}`} />);
    const link = await screen.findByRole("link", { name: t("conversations.pictureOpen", { name: NAME }) });
    expect(callWS).toHaveBeenCalledWith({ type: "auth/sign_path", path: `/ai_task/image/${NAME}`, expires: 600 });
    expect(link.getAttribute("href")).toBe(`/ai_task/image/${NAME}?authSig=signed`);
    expect(screen.getByRole("img", { name: t("conversations.pictureAlt", { name: NAME }) }).getAttribute("src"))
      .toBe(`/ai_task/image/${NAME}?authSig=signed`);
  });

  it("names where Home Assistant keeps it and opens that folder in place", async () => {
    render(<SavedPicture mediaId={`media-source://ai_task/image/${NAME}`} />);
    const path = await screen.findByRole("link", { name: t("conversations.pictureMediaPath", { media: t("conversations.mediaPanel") }) });
    expect(path.getAttribute("href")).toBe("/media-browser/browser/app%2Cmedia-source%3A%2F%2Fai_task");
    const changed = vi.fn();
    window.addEventListener("location-changed", changed);
    fireEvent.click(path);
    window.removeEventListener("location-changed", changed);
    expect(window.location.pathname).toBe("/media-browser/browser/app%2Cmedia-source%3A%2F%2Fai_task");
    expect(changed).toHaveBeenCalled();
    // The file name opens the picture itself.
    expect(screen.getByText(NAME).closest("a")?.getAttribute("href")).toBe(`/ai_task/image/${NAME}?authSig=signed`);
  });

  it("tells Quick Help which picture or folder each link opens", async () => {
    render(<SavedPicture mediaId={`media-source://ai_task/image/${NAME}`} />);
    const preview = await screen.findByRole("link", { name: t("conversations.pictureOpen", { name: NAME }) });
    const opensPicture = t("help.pictureLink", { name: NAME });
    expect(opensPicture).toContain(NAME);
    expect(preview.getAttribute("data-help-text")).toBe(opensPicture);
    expect(screen.getByText(NAME).closest("a")?.getAttribute("data-help-text")).toBe(opensPicture);
    const folder = screen.getByRole("link", { name: t("conversations.pictureMediaPath", { media: t("conversations.mediaPanel") }) });
    expect(folder.getAttribute("data-help-text")).toBe(t("help.pictureFolderLink", { folder: "AI generated images" }));
    expect(folder.getAttribute("data-help-text")).toContain("AI generated images");
  });

  it("says the picture is gone once Home Assistant no longer has it", async () => {
    render(<SavedPicture mediaId={`media-source://ai_task/image/${NAME}`} />);
    fireEvent.error(await screen.findByRole("img"));
    expect(screen.getByText(t("conversations.pictureRemoved", { name: NAME }))).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it.each([
    "media-source://media_source/local/private.png",
    "media-source://ai_task/image/../../secrets.yaml",
    "media-source://ai_task/image/sub/x.png",
  ])("never signs a path outside the generated pictures: %s", async (mediaId) => {
    render(<SavedPicture mediaId={mediaId} />);
    await waitFor(() => expect(screen.getByText(mediaId)).toBeTruthy());
    expect(callWS).not.toHaveBeenCalled();
    expect(screen.queryByRole("img")).toBeNull();
  });
});
