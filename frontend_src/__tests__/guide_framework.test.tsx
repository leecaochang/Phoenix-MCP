/**
 * The Guide's framework: topics compile with sections,
 * parents, keywords and covered files checked, and short enough to read
 * beside a window; translations keep English's pages and sections; a page
 * renders as sections a control can point at; Contents lists every page in
 * order; Search forgives typos and narrows with every word; the Guide
 * follows the control the reader selects, scrolling to its section; and one
 * browser-like history with breadcrumbs lets the reader find their way back.
 */

import { describe, it, expect, vi, afterEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { GUIDE_FORMAT, compileGuide, lengthProblems, translationProblems, voiceProblems, type GuideTopic } from "../guide/compile";
import { fold, searchGuide, topicSections } from "../guide/search";
import { GuideTargetContext, GuideWindow, clearGuideCache, guideContents, mergedTopics, pushStep, renderTopic, topicAncestors, topicTitle } from "../shell/guide";
import { GuideTargetTracker, guideTargetFor, parseGuideRef } from "../shell/guideTarget";
import { WorkspaceController } from "../shell/dock/controller";

// Stylesheets read as empty text in tests; a marker shows the window controls' styles reach the popped-out Guide.
vi.mock("../shell/dock/dock.css?inline", () => ({ default: ".phx-window-control { }" }));

const labelExists = (key: string) => key === "workspace.aiProviders" || key === "settings.addAccount";
const file = (header: string, body: string) => `---\n{ ${header} }\n---\n${body}\n`;

describe("compiling topics with sections", () => {
  it("collects section anchors and checks links to pages and sections", () => {
    const { bundle, problems } = compileGuide("en", [
      { file: "a.md", source: file('"id": "window.settingsProviders", "title": "{{label:workspace.aiProviders}}"', "Intro.\n\n## Accounts {#accounts}\n\nText.\n\n### Adding {#adding}\n\nSee [here](guide:#accounts), [there](guide:topic.routing#how) and [nowhere](guide:#missing).") },
      { file: "b.md", source: file('"id": "topic.routing", "title": "Routing", "parent": "window.settingsProviders", "order": 2, "keywords": ["shortcut"]', "## How it works {#how}\n\nText.") },
    ], labelExists);
    expect(bundle.topics["window.settingsProviders"].anchors).toEqual(["accounts", "adding"]);
    expect(bundle.topics["topic.routing"]).toMatchObject({ parent: "window.settingsProviders", order: 2, keywords: ["shortcut"], anchors: ["how"] });
    expect(problems).toEqual(['a.md: link to unknown section "window.settingsProviders#missing"']);
  });

  it("keeps section keywords for sections that exist", () => {
    const { bundle, problems } = compileGuide("en", [
      { file: "a.md", source: file('"id": "topic.a", "title": "A", "sectionKeywords": { "one": ["JEV"], "gone": ["x"] }', "## One {#one}\n\nText.") },
      { file: "b.md", source: file('"id": "topic.b", "title": "B", "sectionKeywords": ["JEV"]', "Text.") },
    ], labelExists);
    expect(bundle.topics["topic.a"].sectionKeywords).toEqual({ one: ["JEV"], gone: ["x"] });
    expect(problems).toEqual([
      "a.md: sectionKeywords names a section that does not exist: #gone",
      "b.md: sectionKeywords must map section anchors to lists of words",
    ]);
  });

  it("refuses headings without anchors, repeated anchors, unknown parents, loops and missing covered files", () => {
    const { problems } = compileGuide("en", [
      { file: "a.md", source: file('"id": "topic.a", "title": "A", "parent": "topic.b", "covers": ["frontend_src/nope.tsx"]', "## No anchor\n\n## One {#one}\n\n## Again {#one}\n\n#### Too deep {#deep}") },
      { file: "b.md", source: file('"id": "topic.b", "title": "B", "parent": "topic.a"', "Text.") },
      { file: "c.md", source: file('"id": "topic.c", "title": "C", "parent": "topic.none"', "Text.") },
    ], labelExists, (path) => path !== "frontend_src/nope.tsx");
    expect(problems).toEqual([
      'a.md: heading without an anchor, or not ## or ###: "## No anchor"',
      "a.md: anchor #one is used twice",
      'a.md: heading without an anchor, or not ## or ###: "#### Too deep {#deep}"',
      "a.md: covers a file that does not exist: frontend_src/nope.tsx",
      'c.md: parent "topic.none" is not a topic',
      "a.md: the parent chain loops through topic.a",
      "b.md: the parent chain loops through topic.b",
    ]);
  });

  it("keeps paragraphs, sentences and list items short, counting a label as one word", () => {
    const long = (n: number) => Array.from({ length: n }, (_, i) => `w${i}`).join(" ");
    expect(lengthProblems(`${long(29)}.`)).toEqual([]);
    expect(lengthProblems(`${long(31)}.`)).toEqual([expect.stringMatching(/^sentence over 30 words/)]);
    expect(lengthProblems(`${long(25)}. ${long(25)}. ${long(15)}.`)).toEqual([expect.stringMatching(/^paragraph over 60 words/)]);
    expect(lengthProblems(`- ${long(20)}. ${long(25)}.`)).toEqual([expect.stringMatching(/^list item over 40 words/)]);
    expect(lengthProblems(`{{label:settings.a.very.long.key}} ${long(28)}.`)).toEqual([]);
    expect(lengthProblems(`\`\`\`\n${long(80)}\n\`\`\``)).toEqual([]);
  });

  it("refuses the phrasings the Writing rules ban, outside code, and only in English", () => {
    expect(voiceProblems("Accounts can be added here.")).toEqual([expect.stringMatching(/^"can be added": talk to the reader/)]);
    expect(voiceProblems("It checks the key. Phoenix then stores it.")).toEqual([expect.stringMatching(/^"Phoenix then": no chains/)]);
    expect(voiceProblems("Show it from the menu, which then applies everywhere.")).toEqual([expect.stringMatching(/^"which then"/)]);
    expect(voiceProblems("When the time runs out, it stops.")).toEqual([expect.stringMatching(/^"runs out"/)]);
    expect(voiceProblems("Add your account, then select the model. Approves several at once.")).toEqual([]);
    expect(voiceProblems("Run `x can be set` here.\n```\nvalue can be set\n```")).toEqual([]);
    const page = (body: string) => [{ file: "a.md", source: `---\n{ "id": "topic.a", "title": "A" }\n---\n${body}` }];
    expect(compileGuide("en", page("Accounts can be added."), () => true).problems).toHaveLength(1);
    expect(compileGuide("de", page("Accounts can be added."), () => true).problems).toEqual([]);
  });

  it("holds text without spaces to the same limits, two characters to a word", () => {
    const han = (n: number) => "字".repeat(n);
    expect(lengthProblems(`${han(58)}。`)).toEqual([]);
    expect(lengthProblems(`${han(62)}。`)).toEqual([expect.stringMatching(/^sentence over 30 words/)]);
    expect(lengthProblems(`${han(50)}。${han(50)}。${han(30)}。`)).toEqual([expect.stringMatching(/^paragraph over 60 words/)]);
  });

  it("reads a page not translated yet in English, and a translated one in its language", () => {
    const topic = (title: string): GuideTopic => ({ title, body: "x", anchors: [] });
    const en = { format: GUIDE_FORMAT, language: "en", topics: { "window.a": topic("Access Keys"), "window.b": topic("Approvals") } };
    const zh = { format: GUIDE_FORMAT, language: "zh-Hans", topics: { "window.a": topic("访问密钥") } };
    const merged = mergedTopics([zh, en]);
    expect(merged["window.a"].title).toBe("访问密钥");
    expect(merged["window.b"].title).toBe("Approvals");
  });

  it("holds a translation to English's pages, sections and places", () => {
    const topic = (anchors: string[], parent?: string): GuideTopic => ({ title: "T", body: "x", anchors, ...(parent ? { parent } : {}) });
    const en = { format: GUIDE_FORMAT, language: "en", topics: { "window.a": topic(["one", "two"]), "topic.b": topic([], "window.a") } };
    const de = { format: GUIDE_FORMAT, language: "de", topics: { "window.a": topic(["one"]), "topic.b": topic([]), "topic.c": topic([]) } };
    expect(translationProblems(en, de)).toEqual([
      "de: topic window.a has sections one, English has one, two",
      "de: topic topic.b sits under (top), English under window.a",
      "de: topic topic.c has no English original",
    ]);
  });
});

describe("rendering a page", () => {
  it("wraps each section and its parts so a control can point at them, and links to sections", () => {
    const html = renderTopic("Intro.\n\n## Accounts {#accounts}\n\nA.\n\n### Adding {#adding}\n\nB. [Up](guide:#accounts) [Away](guide:topic.x#how)\n\n## Checks {#checks}\n\nC.");
    expect(html).toMatch(/^<p>Intro.<\/p>\n<section class="phx-guide-section" data-guide-section="accounts">\n<h4>Accounts<\/h4>/);
    expect(html).toContain('<section class="phx-guide-section" data-guide-section="adding">\n<h5>Adding</h5>');
    expect(html).toContain('<a href="#" class="phx-guide-link" data-guide-anchor="accounts">Up</a>');
    expect(html).toContain('<a href="#" class="phx-guide-link" data-guide-topic="topic.x" data-guide-anchor="how">Away</a>');
    // Adding closes inside Accounts, which closes before Checks opens.
    expect(html).toMatch(/<p>B\..*<\/p>\n<\/section>\n<\/section>\n<section class="phx-guide-section" data-guide-section="checks">/s);
    expect(html.match(/<section/g)).toHaveLength(3);
    expect(html.match(/<\/section>/g)).toHaveLength(3);
  });

  it("names a page with its window's label", () => {
    expect(topicTitle("{{label:workspace.aiProviders}}")).toBe("AI Providers");
  });

  it("lists the pages as a tree, in order and then by title", () => {
    const t = (title: string, parent?: string, order?: number): GuideTopic => ({ title, body: "x", anchors: [], ...(parent ? { parent } : {}), ...(order !== undefined ? { order } : {}) });
    const tree = guideContents({
      "workspace.settings": t("Settings", undefined, 6),
      "workspace.logs": t("Logs", undefined, 5),
      "window.b": t("Beta", "workspace.settings", 2),
      "window.a": t("Alpha", "workspace.settings", 2),
      "window.z": t("Zed", "workspace.settings", 1),
      "topic.deep": t("Deep", "window.a"),
    });
    expect(tree.map((n) => n.title)).toEqual(["Logs", "Settings"]);
    expect(tree[1].children.map((n) => n.title)).toEqual(["Zed", "Alpha", "Beta"]);
    expect(tree[1].children[1].children.map((n) => n.id)).toEqual(["topic.deep"]);
  });
});

describe("searching the Guide", () => {
  const sections = [
    ...topicSections("window.settingsProviders", "{{label:workspace.aiProviders}}", "Accounts for models.\n\n## Decision provider {#decision-provider}\n\nA small model decides whether a command can skip the conversational model.", ["typesafe"], (k) => (k === "workspace.aiProviders" ? "AI Providers" : k)),
    ...topicSections("window.settingsSafety", "Safety", "## Kill switch {#kill-switch}\n\nStops every Phoenix endpoint at once.", [], (k) => k),
  ];

  it("splits a page into its sections as plain text", () => {
    expect(sections.map((s) => [s.topic, s.anchor, s.title, s.heading])).toEqual([
      ["window.settingsProviders", null, "AI Providers", null],
      ["window.settingsProviders", "decision-provider", "AI Providers", "Decision provider"],
      // A page that opens with a heading is still found by its title.
      ["window.settingsSafety", null, "Safety", null],
      ["window.settingsSafety", "kill-switch", "Safety", "Kill switch"],
    ]);
  });

  it("matches whole words, word starts and typos, ranking headings first", () => {
    expect(searchGuide(sections, "kill switch")[0].section.anchor).toBe("kill-switch");
    expect(searchGuide(sections, "decis")[0].section.anchor).toBe("decision-provider");
    expect(searchGuide(sections, "desicion")[0].section.anchor).toBe("decision-provider");
    expect(searchGuide(sections, "typesafe").map((h) => h.section.topic)).toContain("window.settingsProviders");
    expect(searchGuide(sections, "endpoint")[0].snippet).toContain("Stops every Phoenix endpoint");
  });

  it("finds words in Chinese and Japanese, which have no spaces between them", () => {
    const zh = topicSections("window.settingsSafety", "安全", "## 紧急开关 {#kill-switch}\n\n立即拒绝所有代理请求。", [], (k) => k);
    expect(searchGuide(zh, "代理")[0].section.anchor).toBe("kill-switch");
    expect(searchGuide(zh, "紧急开关")[0].section.anchor).toBe("kill-switch");
    const ja = topicSections("window.settingsSafety", "安全", "## キルスイッチ {#kill-switch}\n\nすべてのエージェント要求を拒否します。", [], (k) => k);
    expect(searchGuide(ja, "エージェント")[0].section.anchor).toBe("kill-switch");
  });

  it("puts the section that explains a word before the sections that only share its page", () => {
    const page = topicSections("window.p", "AI Providers",
      "Accounts.\n\n## Accounts {#accounts}\n\nThe table.\n\n## Decision Provider {#decision-provider}\n\nPhoenix offers TypeSafe / JEV.\n\n## Timeout {#timeout}\n\nHow long to wait.",
      ["model"], (k) => k, { "decision-provider": ["JEV"] });
    const routing = topicSections("topic.r", "Routing", "Order.\n\n## Order {#order}\n\nSentences first.\n\n## Follow-ups {#follow-ups}\n\nA follow-up needs a JEV model.", ["JEV"], (k) => k);
    const found = (q: string) => searchGuide([...page, ...routing], q).map((h) => `${h.section.topic}#${h.section.anchor ?? ""}`);
    // The section with the word as a keyword and in its text, then the page with it as a keyword, then the text alone.
    expect(found("JEV")).toEqual(["window.p#decision-provider", "topic.r#", "topic.r#follow-ups"]);
    // A page's keyword lets a section match alongside a word of its own, never alone.
    expect(found("model timeout")).toEqual(["window.p#timeout"]);
    expect(found("decision provider")[0]).toBe("window.p#decision-provider");
  });

  it("counts a near miss only for a word the Guide has nowhere", () => {
    const mesh = topicSections("workspace.mesh", "Mesh", "Radios for every agent.", [], (k) => k);
    const providers = topicSections("window.p", "AI Providers", "Accounts.\n\n## Add an account {#provider-add}\n\nChoose a provider.", [], (k) => k, { "provider-add": ["Meta", "Llama"] });
    const found = (q: string) => searchGuide([...mesh, ...providers], q).map((h) => `${h.section.topic}#${h.section.anchor ?? ""}`);
    // "meta" is a keyword, so Mesh, one letter away, is not a match.
    expect(found("meta")).toEqual(["window.p#provider-add"]);
    // "meshh" is written nowhere, so the near miss still finds Mesh.
    expect(found("meshh")).toEqual(["workspace.mesh#"]);
  });

  it("matches Chinese best on whole words, and inside a word only when nothing better exists", () => {
    const zh = (id: string, text: string) => topicSections(id, id, text, [], (k) => k);
    const all = [...zh("a", "关闭紧急开关。"), ...zh("b", "打开关键设置。"), ...zh("c", "管理访问密钥。"), ...zh("d", "密码学入门。")];
    const found = (q: string) => searchGuide(all, q).map((h) => h.section.topic);
    // 开关 is a word in a; in b it only straddles 打开 and 关键.
    expect(found("开关")).toEqual(["a"]);
    // Written nowhere as a word, the straddling match still counts.
    expect(found("开关键")).toEqual(["b"]);
    // The splitter breaks 密钥 into 密 and 钥; typed whole it still matches them as one, and 密 starts 密码 too.
    expect(found("密钥")).toEqual(["c"]);
    expect(found("密")).toEqual(["c", "d"]);
  });

  it("matches inside words only for scripts written without spaces", () => {
    expect(searchGuide(topicSections("topic.x", "X", "Rapid changes.", [], (k) => k), "api")).toEqual([]);
    expect(searchGuide(topicSections("topic.j", "J", "設定を変更します。", [], (k) => k), "変更")).toHaveLength(1);
  });

  it("needs every word to match, and ignores case and accents", () => {
    expect(searchGuide(sections, "kill model")).toEqual([]);
    expect(searchGuide(sections, "KÏLL")[0].section.anchor).toBe("kill-switch");
    expect(fold("Électricité")).toBe("electricite");
    expect(searchGuide(sections, "  ")).toEqual([]);
  });
});

describe("following the reader's selection", () => {
  const dom = () => {
    document.body.innerHTML = `
      <div id="root">
        <div data-phx-window="settingsProviders">
          <summary id="tagged" data-guide="window.settingsProviders#decision-provider">Decision</summary>
          <div data-guide="topic.routing"><button id="page">Go</button></div>
          <input id="plain" />
          <p id="space">Space</p>
        </div>
        <div data-phx-window="help"><button id="help">Help</button></div>
        <button id="outside">Toolbar</button>
      </div>`;
    return (id: string) => document.getElementById(id)!;
  };

  it("reads a control's own section, a page, or a resolver's answer, and nothing outside a window or in Help", () => {
    const el = dom();
    expect(parseGuideRef("window.a#b")).toEqual({ topic: "window.a", anchor: "b" });
    expect(parseGuideRef("#b")).toEqual({ topic: null, anchor: "b" });
    expect(guideTargetFor(el("tagged"))).toEqual({ windowId: "settingsProviders", topic: "window.settingsProviders", anchor: "decision-provider" });
    expect(guideTargetFor(el("page"))).toEqual({ windowId: "settingsProviders", topic: "topic.routing", anchor: null });
    expect(guideTargetFor(el("plain"), [(e) => (e.id === "plain" ? "provider-add" : null)])).toEqual({ windowId: "settingsProviders", topic: null, anchor: "provider-add" });
    expect(guideTargetFor(el("space"))).toEqual({ windowId: "settingsProviders", topic: null, anchor: null });
    expect(guideTargetFor(el("help"))).toBeNull();
    expect(guideTargetFor(el("outside"))).toBeNull();
  });

  it("follows selection and focus, and keeps the chosen section when the window's empty space is clicked", () => {
    const el = dom();
    const tracker = new GuideTargetTracker();
    const stop = tracker.attach(el("root"));
    const seen = vi.fn();
    tracker.subscribe(seen);
    fireEvent.pointerDown(el("tagged"));
    expect(tracker.current()?.anchor).toBe("decision-provider");
    fireEvent.pointerDown(el("space"));
    expect(tracker.current()?.anchor).toBe("decision-provider");
    fireEvent.focusIn(el("page"));
    expect(tracker.current()?.topic).toBe("topic.routing");
    fireEvent.pointerOver(el("tagged"));
    expect(tracker.current()?.topic).toBe("topic.routing");
    expect(seen).toHaveBeenCalledTimes(2);
    // Focus coming back to the same control changes nothing; selecting it again is a new selection.
    fireEvent.focusIn(el("page"));
    expect(seen).toHaveBeenCalledTimes(2);
    fireEvent.pointerDown(el("page"));
    expect(seen).toHaveBeenCalledTimes(3);
    stop();
    fireEvent.pointerDown(el("tagged"));
    expect(tracker.current()?.topic).toBe("topic.routing");
  });

  it("returns to the window's own page when its title bar is selected", () => {
    document.body.innerHTML = `<div id="root">
      <div data-phx-window-title="settingsProviders"><span id="title">AI Providers</span></div>
      <div data-phx-window="settingsProviders"><button id="tagged" data-guide="window.settingsProviders#tool-loading">T</button>
        <div id="space"></div></div></div>`;
    const tracker = new GuideTargetTracker();
    tracker.attach(document.getElementById("root")!);
    fireEvent.pointerDown(document.getElementById("tagged")!);
    expect(tracker.current()).toMatchObject({ windowId: "settingsProviders", anchor: "tool-loading" });
    fireEvent.pointerDown(document.getElementById("title")!);
    expect(tracker.current()).toMatchObject({ windowId: "settingsProviders", topic: null, anchor: null });
    // Back to the control, then empty space keeps it; the title bar again clears it.
    fireEvent.pointerDown(document.getElementById("tagged")!);
    fireEvent.pointerDown(document.getElementById("space")!);
    expect(tracker.current()?.anchor).toBe("tool-loading");
    fireEvent.focusIn(document.getElementById("title")!);
    expect(tracker.current()?.anchor).toBeNull();
    document.body.innerHTML = "";
  });
});

describe("the Guide window with sections, Contents and Search", () => {
  afterEach(() => { vi.unstubAllGlobals(); clearGuideCache(); document.body.innerHTML = ""; });
  const topics: Record<string, GuideTopic> = {
    "workspace.settings": { title: "Settings", body: "Six windows.", anchors: [], order: 6 },
    "window.settingsProviders": { title: "AI Providers", body: "Accounts.\n\n## Decision provider {#decision-provider}\n\nA small model.", anchors: ["decision-provider"], parent: "workspace.settings" },
  };

  it("opens the selected window's page at the selected section and highlights it", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics }) })));
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    const tracker = new GuideTargetTracker();
    document.body.innerHTML = '<div id="root"><div data-phx-window="settingsProviders"><summary id="s" data-guide="window.settingsProviders#decision-provider">D</summary></div></div>';
    tracker.attach(document.getElementById("root")!);
    render(<GuideTargetContext.Provider value={tracker}>
      <GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={() => {}} />
    </GuideTargetContext.Provider>);
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings"));
    act(() => {
      controller.setActiveWindow("settingsProviders");
      fireEvent.pointerDown(document.getElementById("s")!);
    });
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("AI Providers");
    expect(document.querySelector('[data-guide-section="decision-provider"]')).toHaveClass("is-target");
  });

  it("shows a page a window asked for once, on top of the window's own page", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics }) })));
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    const shown = vi.fn();
    const request = { topic: "window.settingsProviders", anchor: "decision-provider", id: 1 };
    const guide = (asked: typeof request | null) => (
      <GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={() => {}}
        request={asked} onRequestShown={shown} />);
    const { rerender } = render(guide(request));
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("AI Providers"));
    expect(document.querySelector('[data-guide-section="decision-provider"]')).toHaveClass("is-target");
    expect(shown).toHaveBeenCalledTimes(1);
    rerender(guide(null));
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings");
    // Asking for the same page again counts as a new request.
    rerender(guide({ ...request, id: 2 }));
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("AI Providers"));
  });

  it("lists recent searches under an empty field, and a search from the list replaces them with its results", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics }) })));
    localStorage.setItem("phx-guide-searches", JSON.stringify(["accounts", 7, ""]));
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    render(<GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings"));
    fireEvent.click(screen.getByText("Search"));
    const history = screen.getByRole("list", { name: "Search History" });
    expect(within(history).getAllByRole("link").map((a) => a.textContent)).toEqual(["accounts"]);
    // A search that found nothing is not kept; one the reader opened a result of goes first.
    const field = screen.getByRole("searchbox");
    fireEvent.change(field, { target: { value: "zzzz" } });
    fireEvent.change(field, { target: { value: "" } });
    fireEvent.change(field, { target: { value: "decision" } });
    expect(screen.queryByRole("list", { name: "Search History" })).toBeNull();
    fireEvent.keyDown(field, { key: "Enter" });
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("AI Providers");
    expect(JSON.parse(localStorage.getItem("phx-guide-searches")!)).toEqual(["decision", "accounts"]);
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    fireEvent.click(within(screen.getByRole("list", { name: "Search History" })).getByText("accounts"));
    expect(screen.getByRole("searchbox")).toHaveValue("accounts");
    expect(screen.queryByRole("list", { name: "Search History" })).toBeNull();
    expect(screen.getAllByRole("link").some((a) => a.textContent === "AI Providers")).toBe(true);
    localStorage.removeItem("phx-guide-searches");
  });

  it("returns to a control's section when the reader selects it again after going to Search", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics }) })));
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    const tracker = new GuideTargetTracker();
    document.body.innerHTML = '<div id="root"><div data-phx-window="settingsProviders"><summary id="s" data-guide="window.settingsProviders#decision-provider">D</summary></div></div>';
    tracker.attach(document.getElementById("root")!);
    render(<GuideTargetContext.Provider value={tracker}>
      <GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={() => {}} />
    </GuideTargetContext.Provider>);
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings"));
    act(() => { controller.setActiveWindow("settingsProviders"); fireEvent.pointerDown(document.getElementById("s")!); });
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("AI Providers");
    fireEvent.click(screen.getByText("Search"));
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Search");
    act(() => { fireEvent.pointerDown(document.getElementById("s")!); });
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("AI Providers");
    expect(document.querySelector('[data-guide-section="decision-provider"]')).toHaveClass("is-target");
    // Back returns to Search, the page shown before.
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Search");
  });

  it("keeps the workspace's page when the shell opens a window by itself, until the reader selects in it", async () => {
    const withAttention = { ...topics, "window.attention": { title: "Needs Attention", body: "Things to check.", anchors: [], parent: "workspace.settings" } };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics: withAttention }) })));
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    const tracker = new GuideTargetTracker();
    document.body.innerHTML = '<div id="root"><div data-phx-window="attention"><button id="b">Mark Reviewed</button></div></div>';
    tracker.attach(document.getElementById("root")!);
    render(<GuideTargetContext.Provider value={tracker}>
      <GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={() => {}} opensItself={new Set(["attention"])} />
    </GuideTargetContext.Provider>);
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings"));
    act(() => { controller.setActiveWindow("attention"); });
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings");
    act(() => { fireEvent.focusIn(document.getElementById("b")!); });
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Needs Attention");
  });

  it("pops out into its own browser window and back, and closing that window closes the Guide", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics }) })));
    const popupDoc = document.implementation.createHTMLDocument("popup");
    const popupWindow = Object.assign(new EventTarget(), { document: popupDoc, focus: vi.fn(), close: vi.fn(), closed: false });
    const open = vi.fn(() => popupWindow as unknown as Window);
    vi.stubGlobal("open", open);
    const onClose = vi.fn();
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    render(<GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={onClose} />);
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings"));

    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    expect(open).toHaveBeenCalledWith("", "phoenix-mcp-guide", expect.stringContaining("popup=yes"));
    expect(document.querySelector("section.phx-guide")).toBeNull();
    expect(popupDoc.querySelector("section.phx-guide.is-popped h3")?.textContent).toBe("Settings");
    // The title bar's buttons keep their window-control styling there.
    expect(popupDoc.head.querySelector("style")?.textContent).toContain(".phx-window-control");

    act(() => { (popupDoc.querySelector('[aria-label="Pop Back into Home Assistant"]') as HTMLButtonElement).click(); });
    expect(document.querySelector("section.phx-guide")).not.toBeNull();
    await waitFor(() => expect(popupWindow.close).toHaveBeenCalled());
    expect(onClose).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    act(() => { popupWindow.dispatchEvent(new Event("pagehide")); });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("says so when the browser blocks the pop-out, and stays in the panel", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics }) })));
    vi.stubGlobal("open", vi.fn(() => null));
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    render(<GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings"));
    fireEvent.click(screen.getByRole("button", { name: "Pop Out to a Separate Window" }));
    expect(screen.getByRole("alert").textContent).toMatch(/blocked/);
    expect(document.querySelector("section.phx-guide")).not.toBeNull();
  });

  it("lists every page in Contents and finds a section in Search, with Back returning", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics }) })));
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    render(<GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Settings"));
    fireEvent.click(screen.getByRole("button", { name: "Contents" }));
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Contents");
    fireEvent.click(screen.getByRole("link", { name: "AI Providers" }));
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("AI Providers");
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the Guide" }), { target: { value: "decison" } });
    fireEvent.click(screen.getByRole("link", { name: "AI Providers: Decision provider" }));
    expect(document.querySelector('[data-guide-section="decision-provider"]')).toHaveClass("is-target");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe("Search");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the Guide" }), { target: { value: "zebra" } });
    expect(screen.getByText("Nothing in the Guide matches.")).toBeInTheDocument();
  });
});

describe("finding the way back", () => {
  afterEach(() => { vi.unstubAllGlobals(); clearGuideCache(); document.body.innerHTML = ""; });
  const page = (id: string, anchor: string | null = null) => ({ kind: "topic" as const, id, anchor });

  it("keeps one history: a repeat adds nothing, a new page drops those ahead, and it holds 50 pages", () => {
    let h = pushStep({ steps: [], at: -1 }, page("a"));
    h = pushStep(h, page("b", "x"));
    expect(pushStep(h, page("b", "x"))).toBe(h);
    h = pushStep(h, { kind: "search" });
    expect(h.at).toBe(2);
    h = pushStep({ ...h, at: 0 }, page("c"));
    expect(h.steps.map((s) => (s.kind === "topic" ? s.id : s.kind))).toEqual(["a", "c"]);
    for (let i = 0; i < 60; i++) h = pushStep(h, page(`p${i}`));
    expect(h.steps).toHaveLength(50);
    expect(h.at).toBe(49);
  });

  it("lists the pages above a page in Contents, from the top", () => {
    const t = (parent?: string): GuideTopic => ({ title: "T", body: "x", anchors: [], ...(parent ? { parent } : {}) });
    const topics = { "workspace.settings": t(), "window.settingsChat": t("workspace.settings"), "topic.commandRouting": t("window.settingsChat") };
    expect(topicAncestors(topics, "topic.commandRouting")).toEqual(["workspace.settings", "window.settingsChat"]);
    expect(topicAncestors(topics, "workspace.settings")).toEqual([]);
  });

  it("goes Back and Forward through selections and links, greyed out at each end, with breadcrumbs above the title", async () => {
    const topics: Record<string, GuideTopic> = {
      "workspace.settings": { title: "Settings", body: "Six windows.", anchors: [] },
      "window.settingsChat": { title: "Agent Chat", body: "## History {#chat-memory}\n\nLines. See [routing](guide:topic.commandRouting).", anchors: ["chat-memory"], parent: "workspace.settings" },
      "window.settingsSafety": { title: "Safety", body: "## Kill switch {#kill-switch}\n\nStops.", anchors: ["kill-switch"], parent: "workspace.settings" },
      "topic.commandRouting": { title: "How a Command Is Routed", body: "Order.", anchors: [], parent: "window.settingsChat" },
    };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ format: GUIDE_FORMAT, language: "en", topics }) })));
    const controller = new WorkspaceController("settings", [], () => {}, (id) => id);
    const tracker = new GuideTargetTracker();
    document.body.innerHTML = `<div id="root">
      <div data-phx-window="settingsChat"><input id="memory" data-guide="window.settingsChat#chat-memory" /></div>
      <div data-phx-window="settingsSafety"><input id="kill" data-guide="window.settingsSafety#kill-switch" /></div></div>`;
    tracker.attach(document.getElementById("root")!);
    render(<GuideTargetContext.Provider value={tracker}>
      <GuideWindow workspace="settings" controller={controller} language="en" rect={{ x: 10, y: 10, w: 360, h: 400 }} onRect={() => {}} onClose={() => {}} />
    </GuideTargetContext.Provider>);
    const title = () => screen.getByRole("heading", { level: 3 }).textContent;
    const back = () => screen.getByRole("button", { name: "Back" });
    const forward = () => screen.getByRole("button", { name: "Forward" });
    await waitFor(() => expect(title()).toBe("Settings"));
    expect(back()).toHaveAttribute("aria-disabled", "true");
    expect(forward()).toHaveAttribute("aria-disabled", "true");
    expect(screen.queryByRole("navigation", { name: "Where this page sits" })).toBeNull();
    act(() => { fireEvent.pointerDown(document.getElementById("memory")!); });
    expect(title()).toBe("Agent Chat");
    act(() => { fireEvent.pointerDown(document.getElementById("kill")!); });
    expect(title()).toBe("Safety");
    fireEvent.click(back());
    expect(title()).toBe("Agent Chat");
    expect(document.querySelector('[data-guide-section="chat-memory"]')).toHaveClass("is-target");
    fireEvent.click(back());
    expect(title()).toBe("Settings");
    expect(back()).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(forward());
    fireEvent.click(forward());
    expect(title()).toBe("Safety");
    expect(forward()).toHaveAttribute("aria-disabled", "true");
    // A link after going back drops the pages ahead.
    fireEvent.click(back());
    // The link goes with the page it was on: the new page's title takes focus instead of the page.
    const link = screen.getByText("routing");
    link.focus();
    fireEvent.click(link);
    expect(title()).toBe("How a Command Is Routed");
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 3 }));
    expect(forward()).toHaveAttribute("aria-disabled", "true");
    // At the end of the history Forward keeps focus and does nothing.
    forward().focus();
    fireEvent.click(forward());
    expect(document.activeElement).toBe(forward());
    expect(title()).toBe("How a Command Is Routed");
    const crumbs = screen.getByRole("navigation", { name: "Where this page sits" });
    expect([...crumbs.querySelectorAll("a")].map((a) => a.textContent)).toEqual(["Settings", "Agent Chat"]);
    fireEvent.click(within(crumbs).getByText("Settings"));
    expect(title()).toBe("Settings");
    fireEvent.click(back());
    expect(title()).toBe("How a Command Is Routed");
  });
});
