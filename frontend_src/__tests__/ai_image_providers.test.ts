import { describe, it, expect } from "vitest";
import { imageProviderUsable } from "../components/AiImageSettings";

describe("which accounts Image Generation offers", () => {
  it("offers every kind whose image API Phoenix calls", () => {
    for (const kind of ["chatgpt", "gemini", "grok", "openrouter", "meta", "qwen"] as const)
      expect(imageProviderUsable(kind, null)).toBe(true);
    expect(imageProviderUsable("claude", null)).toBe(false);
    expect(imageProviderUsable("deepseek", "global")).toBe(false);
  });

  it("leaves out endpoints that have no image API", () => {
    expect(imageProviderUsable("grok", "us")).toBe(false);
    expect(imageProviderUsable("grok", "global")).toBe(true);
    expect(imageProviderUsable("chatgpt", "eu")).toBe(true);
    expect(imageProviderUsable("chatgpt", "jp")).toBe(false);
    expect(imageProviderUsable("minimax", undefined)).toBe(true);
    expect(imageProviderUsable("minimax", "china")).toBe(false);
  });

  it("takes only OpenCode's Console route, and an account saved without a route is on Zen", () => {
    expect(imageProviderUsable("opencode", "console")).toBe(true);
    expect(imageProviderUsable("opencode", "zen")).toBe(false);
    expect(imageProviderUsable("opencode", null)).toBe(false);
  });
});
