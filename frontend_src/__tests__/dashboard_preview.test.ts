import React from "react";
import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { cardHasTemplate, collectConfigErrors, collectPreviewViews, DashboardPreview, readsDashboardTemplate, wrapCardPreviewConfig } from "../components/DashboardPreview";
import { loadLovelaceResources } from "../utils/card_harvest";

vi.mock("../utils/card_harvest", () => ({ loadLovelaceResources: vi.fn().mockResolvedValue(undefined) }));

describe("collectPreviewViews", () => {
  it("returns null for non-dict configs", () => {
    expect(collectPreviewViews(null)).toBeNull();
    expect(collectPreviewViews("x")).toBeNull();
    expect(collectPreviewViews(42)).toBeNull();
    expect(collectPreviewViews([{ views: [] }])).toBeNull();
  });

  it("returns null when views is missing or not a list", () => {
    expect(collectPreviewViews({})).toBeNull();
    expect(collectPreviewViews({ views: {} })).toBeNull();
    expect(collectPreviewViews({ views: "nope" })).toBeNull();
  });

  it("returns null for a strategy dashboard (views only exist at runtime)", () => {
    expect(collectPreviewViews({ strategy: { type: "original-states" }, views: [] })).toBeNull();
  });

  it("returns an empty list for an empty views list", () => {
    expect(collectPreviewViews({ views: [] })).toEqual([]);
  });

  it("turns a plain view's cards into one untitled section, preserving card dicts by reference", () => {
    const card = { type: "light", entity: "light.desk" };
    const views = collectPreviewViews({ views: [{ title: "Home", cards: [card] }] })!;
    expect(views).toHaveLength(1);
    expect(views[0].kind).toBe("cards");
    expect(views[0].title).toBe("Home");
    expect(views[0].sections).toHaveLength(1);
    expect(views[0].sections[0].title).toBeNull();
    expect(views[0].sections[0].cards).toEqual([{ kind: "card", config: card }]);
    expect((views[0].sections[0].cards[0] as { config: unknown }).config).toBe(card);
  });

  it("flags a non-dict card entry as invalid without dropping it", () => {
    const views = collectPreviewViews({ views: [{ cards: [{ type: "markdown" }, "garbage", 7] }] })!;
    expect(views[0].sections[0].cards.map((c) => c.kind)).toEqual(["card", "invalid", "invalid"]);
  });

  it("groups a sections view per section with titles, skipping non-dict sections", () => {
    const views = collectPreviewViews({
      views: [{
        type: "sections",
        sections: [
          { title: "Lights", cards: [{ type: "light" }] },
          "garbage",
          { title: "", cards: [{ type: "sensor" }] },
        ],
      }],
    })!;
    expect(views[0].kind).toBe("cards");
    expect(views[0].sections).toHaveLength(2);
    expect(views[0].sections[0].title).toBe("Lights");
    expect(views[0].sections[1].title).toBeNull();
  });

  it("concatenates plain cards before sections when a view carries both", () => {
    const views = collectPreviewViews({
      views: [{
        cards: [{ type: "button" }],
        sections: [{ title: "S", cards: [{ type: "light" }] }],
      }],
    })!;
    expect(views[0].sections).toHaveLength(2);
    expect(views[0].sections[0].title).toBeNull();
    expect(views[0].sections[1].title).toBe("S");
  });

  it("marks a strategy view as strategy with no sections", () => {
    const views = collectPreviewViews({ views: [{ title: "Auto", strategy: { type: "area" } }] })!;
    expect(views[0]).toEqual({ title: "Auto", kind: "strategy", sections: [] });
  });

  it("keeps a strategy section as a placeholder beside ordinary sections, ignoring its stored cards", () => {
    const views = collectPreviewViews({ views: [{ sections: [
      { cards: [{ type: "tile", entity: "light.a" }] },
      { title: "Generated", strategy: { type: "common-controls" }, cards: [{ type: "tile", entity: "light.b" }] },
    ] }] })!;
    expect(views[0].kind).toBe("cards");
    expect(views[0].sections).toEqual([
      { title: null, cards: [{ kind: "card", config: { type: "tile", entity: "light.a" } }] },
      { title: "Generated", cards: [], strategy: true },
    ]);
  });

  it("previews a view made only of strategy sections instead of calling it empty", () => {
    const views = collectPreviewViews({ views: [{ sections: [{ strategy: { type: "common-controls" } }] }] })!;
    expect(views[0].kind).toBe("cards");
    expect(views[0].sections).toEqual([{ title: null, cards: [], strategy: true }]);
  });

  it("marks a non-dict view entry as invalid, keeping the tab count", () => {
    const views = collectPreviewViews({ views: [{ cards: [{ type: "light" }] }, "garbage"] })!;
    expect(views).toHaveLength(2);
    expect(views[1]).toEqual({ title: "View 2", kind: "invalid", sections: [] });
  });

  it("marks a view with no renderable cards as empty", () => {
    const views = collectPreviewViews({ views: [{ title: "Bare" }, { cards: [] }, { sections: [{ cards: [] }] }] })!;
    expect(views.map((v) => v.kind)).toEqual(["empty", "empty", "empty"]);
  });

  it("falls back through title, path, then a positional name", () => {
    const views = collectPreviewViews({
      views: [{ title: "T", cards: [] }, { path: "p", cards: [] }, { title: "", path: "", cards: [] }],
    })!;
    expect(views.map((v) => v.title)).toEqual(["T", "p", "View 3"]);
  });
});

describe("wrapCardPreviewConfig", () => {
  it("returns null for anything but a card object", () => {
    for (const value of [null, undefined, "", 42, [1, 2, 3], '{"type":"markdown"}']) expect(wrapCardPreviewConfig(value)).toBeNull();
  });

  it("wraps a valid card into a one-card, one-view dashboard config", () => {
    const wrapped = wrapCardPreviewConfig({ type: "markdown", content: "hi" });
    expect(wrapped).toEqual({ views: [{ cards: [{ type: "markdown", content: "hi" }] }] });
    // The wrapped config must itself be previewable by collectPreviewViews.
    const views = collectPreviewViews(wrapped)!;
    expect(views).toHaveLength(1);
    expect(views[0].kind).toBe("cards");
    expect(views[0].sections[0].cards).toEqual([{ kind: "card", config: { type: "markdown", content: "hi" } }]);
  });
});

describe("collectConfigErrors", () => {
  function errorCard(config?: { error?: unknown; message?: unknown }, text?: string): HTMLElement {
    const el = document.createElement("hui-error-card");
    if (config) (el as unknown as { _config: unknown })._config = config;
    if (text) el.textContent = text;
    return el;
  }

  it("returns [] for a tree with no error cards", () => {
    const host = document.createElement("div");
    host.appendChild(document.createElement("ha-card"));
    expect(collectConfigErrors(host)).toEqual([]);
  });

  it("extracts the config error and message from a light-DOM error card", () => {
    const host = document.createElement("div");
    host.appendChild(errorCard({ error: "value.series[0] is not valid", message: "check the docs" }));
    expect(collectConfigErrors(host)).toEqual(["value.series[0] is not valid - check the docs"]);
  });

  it("falls back to rendered text when the error card has no config", () => {
    const host = document.createElement("div");
    host.appendChild(errorCard(undefined, "Configuration error: boom"));
    expect(collectConfigErrors(host)).toEqual(["Configuration error: boom"]);
  });

  it("falls back to a generic message when there is no config and no text", () => {
    const host = document.createElement("div");
    host.appendChild(errorCard());
    expect(collectConfigErrors(host)).toEqual(["Configuration error (no detail available)"]);
  });

  it("finds an error card nested inside an open shadow root", () => {
    const host = document.createElement("div");
    const wrapper = document.createElement("some-card");
    const shadow = wrapper.attachShadow({ mode: "open" });
    shadow.appendChild(errorCard({ error: "nested row failed" }));
    host.appendChild(wrapper);
    expect(collectConfigErrors(host)).toEqual(["nested row failed"]);
  });

  it("collects multiple error cards in document order", () => {
    const host = document.createElement("div");
    host.appendChild(errorCard({ error: "first" }));
    const inner = document.createElement("div");
    inner.appendChild(errorCard({ error: "second" }));
    host.appendChild(inner);
    expect(collectConfigErrors(host)).toEqual(["first", "second"]);
  });
});

describe("DashboardPreview view controls", () => {
  it("uses ordinary pressed buttons instead of incomplete tab semantics", async () => {
    if (!customElements.get("hui-card")) {
      customElements.define("hui-card", class extends HTMLElement {});
    }
    render(React.createElement(DashboardPreview, { config: { views: [
      { title: "First", cards: [] },
      { title: "Second", cards: [] },
    ] } }));

    const group = await screen.findByRole("group", { name: "Dashboard views" });
    const first = screen.getByRole("button", { name: "First" });
    const second = screen.getByRole("button", { name: "Second" });
    expect(group).toContainElement(first);
    expect(first).toHaveAttribute("aria-pressed", "true");
    expect(second).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("tab")).toBeNull();

    fireEvent.click(second);
    expect(first).toHaveAttribute("aria-pressed", "false");
    expect(second).toHaveAttribute("aria-pressed", "true");
  });
});

describe("DashboardPreview strategy sections", () => {
  it("draws a placeholder for a strategy section next to the cards of an ordinary one", () => {
    if (!customElements.get("hui-card")) {
      customElements.define("hui-card", class extends HTMLElement {});
    }
    const { container } = render(React.createElement(DashboardPreview, { config: { views: [{ sections: [
      { cards: [{ type: "tile", entity: "light.a" }] },
      { strategy: { type: "common-controls" } },
    ] }] } }));
    const placeholders = container.querySelectorAll(".dash-preview-placeholder");
    expect(placeholders).toHaveLength(1);
    expect(placeholders[0].textContent).toBe(
      "This section is generated by a strategy at runtime, so there are no static cards to preview.");
    expect(container.querySelectorAll(".dash-preview-card-slot")).toHaveLength(1);
    expect(screen.queryByText("This view has no cards.")).toBeNull();
  });
});

describe("DashboardPreview custom card resources", () => {
  it("waits for dashboard resources before drawing a custom card, but not a built-in one", async () => {
    if (!customElements.get("hui-card")) {
      customElements.define("hui-card", class extends HTMLElement {});
    }
    let release!: () => void;
    vi.mocked(loadLovelaceResources).mockClear().mockReturnValueOnce(new Promise<void>((resolve) => { release = resolve; }));
    const custom = render(React.createElement(DashboardPreview, { config: { views: [{ cards: [{ type: "custom:x-card" }] }] } }));
    expect(custom.container.querySelector(".dash-preview-card-slot")).toBeNull();
    expect(custom.getByRole("status")).toBeTruthy();
    release();
    await waitFor(() => expect(custom.container.querySelector(".dash-preview-card-slot")).toBeTruthy());
    expect(loadLovelaceResources).toHaveBeenCalledTimes(1);
    custom.unmount();

    const builtIn = render(React.createElement(DashboardPreview, { config: { views: [{ cards: [{ type: "tile", entity: "light.x" }] }] } }));
    expect(builtIn.container.querySelector(".dash-preview-card-slot")).toBeTruthy();
    expect(loadLovelaceResources).toHaveBeenCalledTimes(1);
  });
});

describe("DashboardPreview template cards", () => {
  const built: unknown[] = [];
  function defineRecordingHuiCard(): void {
    if (!customElements.get("hui-card")) {
      customElements.define("hui-card", class extends HTMLElement {});
    }
    const proto = customElements.get("hui-card")!.prototype as { config?: unknown };
    Object.defineProperty(proto, "config", {
      configurable: true,
      set(value: unknown) { built.push(value); },
      get() { return undefined; },
    });
  }

  const plain = { type: "tile", entity: "light.a" };
  const templated = [
    { type: "markdown", content: "{{ states('lock.front') }}" },
    { type: "markdown", content: "{% if true %}x{% endif %}" },
    { type: "markdown", content: "{# note #}" },
    { type: "vertical-stack", cards: [{ type: "markdown", content: "{{ 9 ** 9 }}" }] },
    { type: "entities", entities: [{ entity: "light.a", name: "{{ now() }}" }] },
    { type: "markdown", "{{ key }}": "x" },
  ];

  it.each(templated)("shows a pending card with Jinja as its text and never builds it: %j", async (card) => {
    defineRecordingHuiCard();
    built.length = 0;
    const { container } = render(React.createElement(DashboardPreview, { config: { views: [{ cards: [card, plain] }] } }));
    const tile = container.querySelector(".dash-preview-template-card")!;
    expect(tile).toBeTruthy();
    expect(tile.textContent).toContain("Template not previewed");
    expect(tile.querySelector("pre")!.textContent).toBe(JSON.stringify(card, null, 2));
    // Positive control: the plain card next to it is still built through hui-card.
    await waitFor(() => expect(built).toEqual([plain]));
  });

  it("renders a card with Jinja when the caller draws a saved layout", async () => {
    defineRecordingHuiCard();
    built.length = 0;
    const { container } = render(React.createElement(DashboardPreview, {
      config: { views: [{ cards: [templated[0]] }] }, renderTemplates: true,
    }));
    expect(container.querySelector(".dash-preview-template-card")).toBeNull();
    await waitFor(() => expect(built).toEqual([templated[0]]));
  });

  const fromDashboard = [
    { type: "custom:button-card", entity: "light.a", template: "room" },
    { type: "custom:button-card", entity: "light.a", template: ["base", "room"] },
    { type: "vertical-stack", cards: [plain, { type: "custom:button-card", template: "room" }] },
    { type: "custom:apexcharts-card", config_templates: "base", series: [] },
    { type: "custom:decluttering-card", template: "room", variables: [] },
    { type: "custom:streamline-card", template: "room" },
    { type: "custom:button-card", custom_fields: { lamp: { card: { type: "custom:button-card", template: "room" } } } },
  ];

  it.each(fromDashboard)("shows a card that names a dashboard template as its text, saved or pending: %j", async (card) => {
    defineRecordingHuiCard();
    for (const renderTemplates of [false, true]) {
      built.length = 0;
      const { container, unmount } = render(React.createElement(DashboardPreview, { config: { views: [{ cards: [card, plain] }] }, renderTemplates }));
      // A custom card waits for the dashboard resources first.
      await waitFor(() => expect(container.querySelector(".dash-preview-template-card")).toBeTruthy());
      const tile = container.querySelector(".dash-preview-template-card")!;
      expect(tile.textContent).toContain("this card reads a template from the dashboard");
      expect(tile.querySelector("pre")!.textContent).toBe(JSON.stringify(card, null, 2));
      await waitFor(() => expect(built).toEqual([plain]));
      unmount();
    }
  });

  it("draws these cards without a dashboard template, and other cards with a template option", () => {
    for (const card of [
      plain,
      { type: "custom:button-card", entity: "light.a", name: "[[[ return 'x' ]]]" },
      { type: "custom:button-card", template: "" },
      { type: "custom:button-card", template: [] },
      { type: "custom:apexcharts-card", config_templates: [], series: [] },
      { type: "custom:apexcharts-card", template: "base", series: [] },
      { type: "custom:decluttering-card" },
      { type: "custom:other-card", template: "room" },
    ]) expect(readsDashboardTemplate(card)).toBe(false);
    for (const card of fromDashboard) expect(readsDashboardTemplate(card)).toBe(true);
  });

  it("detects markers anywhere and nothing else", () => {
    expect(cardHasTemplate(plain)).toBe(false);
    expect(cardHasTemplate({ type: "markdown", content: "{ single } and [[[ js ]]]" })).toBe(false);
    for (const card of templated) expect(cardHasTemplate(card)).toBe(true);
  });
});
