// The About section names the running edition and links to the other one.

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";

const info = vi.hoisted(() => ({ edition: "marketplace" as "marketplace" | "pro" }));

vi.mock("../api", () => ({
  api: {
    getConversations: () => Promise.resolve({ bytes: 0, max_bytes: 25000000 }),
    getInfo: () => Promise.resolve({
      version: "1.0.0", min_ha_version: "2026.11.0", edition: info.edition,
      github_url: info.edition === "pro" ? "https://example.invalid/pro" : "https://example.invalid/marketplace",
      marketplace_url: "https://example.invalid/marketplace", pro_url: "https://example.invalid/pro",
    }),
    getSettings: () => Promise.resolve({}),
    patchSettings: () => Promise.resolve({}),
    listAccessKeys: () => Promise.resolve([]),
    getAgentCliProviders: () => Promise.resolve({ instances: [] }),
    getAgentCliModels: () => Promise.resolve({ models: [] }),
    getAiTaskPreferred: () => Promise.resolve({ supported: false }),
    getAssistStatus: () => Promise.resolve({ supported: false }),
    getVoiceAgentPipeline: () => Promise.resolve({ supported: false }),
  },
}));

import { LANGUAGE_AUTO } from "../i18n";
import { SettingsProvider } from "../shell/settings";
import { GeneralSettingsWindow } from "../views/SettingsWindows";
import type { GlobalSettings } from "../types";

function renderGeneral() {
  render(
    <SettingsProvider settings={{} as GlobalSettings} onSettingsChange={vi.fn()} theme="auto"
      onThemeChange={vi.fn()} language={LANGUAGE_AUTO} onLanguageChange={vi.fn()}>
      <GeneralSettingsWindow />
    </SettingsProvider>,
  );
}

describe("About edition", () => {
  beforeEach(() => { info.edition = "marketplace"; });

  it("links the Marketplace edition name to its repository and offers Pro", async () => {
    renderGeneral();
    const name = await screen.findByRole("link", { name: "Marketplace" });
    expect(name).toHaveAttribute("href", "https://example.invalid/marketplace");
    expect(name).toHaveAttribute("target", "_blank");
    expect(name.getAttribute("rel")).toContain("noopener");
    expect(screen.getByText("Also available:")).toBeInTheDocument();
    const pro = screen.getByRole("link", { name: "Phoenix MCP Pro" });
    expect(pro).toHaveAttribute("href", "https://example.invalid/pro");
    expect(pro).toHaveAttribute("target", "_blank");
    expect(pro.getAttribute("rel")).toContain("noopener");
    expect(screen.queryByRole("link", { name: "GitHub Repository" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Phoenix MCP Marketplace Edition" })).toBeNull();
  });

  it("links the Pro edition name to its repository and offers nothing else", async () => {
    info.edition = "pro";
    renderGeneral();
    expect(await screen.findByRole("link", { name: "Pro" })).toHaveAttribute("href", "https://example.invalid/pro");
    expect(screen.queryByText("Also available:")).toBeNull();
    expect(screen.queryByRole("link", { name: "Phoenix MCP Pro" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Phoenix MCP Marketplace Edition" })).toBeNull();
    expect(screen.queryByRole("link", { name: "GitHub Repository" })).toBeNull();
  });
});
