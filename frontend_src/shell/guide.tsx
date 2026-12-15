/**
 * The Guide: longer help in a window of its own outside the workspace, fixed
 * on screen like Agent Chat and moved, resized and snapped the same way. It
 * shows the page for the window the reader works in, scrolled to and
 * highlighting the section about the control they selected (see
 * guideTarget.ts), or else the workspace's overview, and keeps its page while
 * focus is inside it. Folded at its top, Contents lists every page and Search
 * finds any section. Breadcrumbs place each page in Contents, and Back and
 * Forward step through every page it showed, whatever opened it. Topics ship with the integration as compiled JSON
 * (`guide/compile.ts`), are drawn by the escape-first Markdown renderer, and
 * link to each other inside the Guide; links to the web open in a new tab. On
 * phones it heads the stack.
 *
 * While the setup wizard runs, the Guide is always shown:
 * placed beside the part of the step it explains, with the step's topic, and
 * it cannot be closed until the wizard ends. A reader who moves or resizes it
 * keeps it where they put it.
 */

import type { GuideRequest } from "./openGuide";
import { createPortal } from "react-dom";
import { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type KeyboardEvent, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type RefObject } from "react";
import { clampPosToViewport, snapResizeRect } from "../components/AgentCliWindow";
import { ANCHOR, GUIDE_FORMAT, HEADING, LABEL, PRO_BADGE, type GuideBundle, type GuideTopic } from "../guide/compile";
import { FOLD_CLOSE, FOLD_OPEN, withReaderText, withRefLabels, withToolText, withoutToolText } from "../guide/reference";
import { fold, searchGuide, topicSections, type SearchSection } from "../guide/search";
import type { GuideTarget, GuideTargetTracker } from "./guideTarget";
import { displayedLanguage, hasMessage, t } from "../i18n";
import { compareStrings } from "../i18n/format";
import { ResultCount } from "../components/common";
import { Icon } from "../ui/Icon";
import { MenuButton, useContextMenu, type MenuEntry } from "../ui/Menu";
import { openPopupWindow, type OpenPopup } from "../ui/popup";
// The title bar's buttons are window controls, styled with the workspace windows.
import DOCK_CSS from "./dock/dock.css?inline";
import { applyThemeClass } from "../ui/theme";
import { renderMarkdown } from "../utils/markdown";
import { JS_BUILD } from "../version";
import type { WorkspaceController } from "./dock/controller";
import type { GuideRect } from "./storage";
import { WELCOME_TOPIC, WelcomeCard, useWelcome, welcomeFirst } from "./guideWelcome";
import { isImeKey } from "../utils/ime";
import { FilterInput } from "../components/FilterInput";

declare const __GUIDE_LANGUAGES__: string[];
/** Languages with Guide topics, read from the topic folders at build time; readers of any other language get English. */
export const GUIDE_LANGUAGES: readonly string[] = __GUIDE_LANGUAGES__;
const GUIDE_URL = "/local/phoenix-mcp/guide";
/** Space kept between the Guide and the screen edges; an edge this close snaps to it. */
const MARGIN = 8;
const SNAP = 56;
const RESIZE_EDGES = ["n", "s", "e", "w", "ne", "nw", "se", "sw"] as const;

const loaded = new Map<string, Promise<GuideBundle | null>>();
/** Forget the fetched topics, so tests can serve their own. */
export function clearGuideCache(): void { loaded.clear(); shared.clear(); }

/** Section keywords as shipped, with anything that is not a list of words left out. */
function sectionKeywordsOf(raw: object): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const [anchor, words] of Object.entries(raw)) {
    if (Array.isArray(words)) out[anchor] = words.filter((w): w is string => typeof w === "string");
  }
  return out;
}

function validBundle(raw: unknown): GuideBundle | null {
  const b = raw as Partial<GuideBundle> | null;
  if (!b || b.format !== GUIDE_FORMAT || !b.topics || typeof b.topics !== "object") return null;
  const topics: Record<string, GuideTopic> = {};
  for (const [id, topic] of Object.entries(b.topics)) {
    if (!topic || typeof topic.title !== "string" || typeof topic.body !== "string") continue;
    topics[id] = {
      title: topic.title, body: topic.body,
      anchors: Array.isArray(topic.anchors) ? topic.anchors.filter((a) => typeof a === "string") : [],
      ...(typeof topic.parent === "string" ? { parent: topic.parent } : {}),
      ...(typeof topic.order === "number" ? { order: topic.order } : {}),
      ...(Array.isArray(topic.keywords) ? { keywords: topic.keywords.filter((k) => typeof k === "string") } : {}),
      ...(topic.sectionKeywords && typeof topic.sectionKeywords === "object" ? { sectionKeywords: sectionKeywordsOf(topic.sectionKeywords) } : {}),
      ...(typeof topic.more === "string" && /^[a-z]+$/.test(topic.more) ? { more: topic.more } : {}),
    };
  }
  const labels = b.labels && typeof b.labels === "object"
    ? Object.fromEntries(Object.entries(b.labels).filter(([, v]) => typeof v === "string"))
    : undefined;
  const refLabels = b.refLabels && typeof b.refLabels === "object"
    ? Object.fromEntries(Object.entries(b.refLabels).filter(([, v]) => typeof v === "string"))
    : undefined;
  const readerText = b.readerText && typeof b.readerText === "object"
    ? Object.fromEntries(Object.entries(b.readerText).filter(([, v]) => typeof v === "string"))
    : undefined;
  return {
    format: GUIDE_FORMAT, language: String(b.language ?? ""), topics,
    ...(labels ? { labels } : {}), ...(refLabels ? { refLabels } : {}), ...(readerText ? { readerText } : {}),
  };
}

/**
 * English pages as a reader of another language gets them: each control is named in
 * English like the sentence around it, never "縮小文字 and 放大文字 change the size", so titles, links,
 * Contents and Search read in English too. The reader's own name for each control joins that section's
 * search words, so typing what the screen says still finds it. Translated pages keep the reader's labels.
 */
export function readAsEnglish(bundle: GuideBundle, readerLabel: (key: string) => string): GuideBundle {
  const english = bundle.labels ?? {};
  const named = (text: string) => text.replace(LABEL, (m, key: string) => english[key] ?? m);
  const theirs = (text: string) => [...text.matchAll(LABEL)].map(([, key]) => key)
    .filter((key) => english[key] !== undefined && readerLabel(key) !== english[key]).map(readerLabel);
  const topics: Record<string, GuideTopic> = {};
  for (const [id, topic] of Object.entries(bundle.topics)) {
    // The reader's words for the labels in each section, and in the title and opening for the page.
    const sectionWords: Record<string, string[]> = {};
    let anchor: string | null = null;
    let opening = theirs(topic.title);
    for (const line of topic.body.split("\n")) {
      const h = HEADING.exec(line);
      if (h) anchor = h[3];
      const words = theirs(line);
      if (!words.length) continue;
      if (anchor === null) opening = [...opening, ...words];
      else sectionWords[anchor] = [...(sectionWords[anchor] ?? []), ...words];
    }
    const sectionKeywords: Record<string, string[]> = { ...topic.sectionKeywords };
    for (const [at, words] of Object.entries(sectionWords)) sectionKeywords[at] = [...new Set([...(sectionKeywords[at] ?? []), ...words])];
    topics[id] = {
      ...topic, title: named(topic.title), body: named(topic.body),
      ...(opening.length ? { keywords: [...new Set([...(topic.keywords ?? []), ...opening])] } : {}),
      ...(Object.keys(sectionKeywords).length ? { sectionKeywords } : {}),
    };
  }
  return { ...bundle, topics };
}

/** One language's topics, fetched once per page; a failed fetch is tried again next time. */
export function loadGuide(language: string): Promise<GuideBundle | null> {
  let pending = loaded.get(language);
  if (!pending) {
    pending = fetch(`${GUIDE_URL}/${encodeURIComponent(language)}.json?v=${encodeURIComponent(JS_BUILD)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then(validBundle)
      .catch(() => null);
    loaded.set(language, pending);
    void pending.then((b) => { if (!b) loaded.delete(language); });
  }
  return pending;
}

const shared = new Map<string, Promise<Record<string, string> | null>>();

/**
 * Text a page leaves to a file every language shares (`guide/<name>.json`), fetched once per page
 * when the reader first opens such a page; a failed fetch is tried again next time.
 */
export function loadShared(name: string): Promise<Record<string, string> | null> {
  let pending = shared.get(name);
  if (!pending) {
    pending = fetch(`${GUIDE_URL}/${encodeURIComponent(name)}.json?v=${encodeURIComponent(JS_BUILD)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((raw: unknown) => {
        const file = raw as { format?: unknown; blocks?: unknown } | null;
        if (!file || file.format !== GUIDE_FORMAT || !file.blocks || typeof file.blocks !== "object") return null;
        return Object.fromEntries(Object.entries(file.blocks).filter(([, v]) => typeof v === "string")) as Record<string, string>;
      })
      .catch(() => null);
    shared.set(name, pending);
    const settled = pending;
    void settled.then((b) => { if (!b && shared.get(name) === settled) shared.delete(name); });
  }
  return pending;
}

/** The languages to read, in order: the reader's own when the Guide has it, then English. */
export function guideLanguages(language: string): string[] {
  return [...new Set([...(GUIDE_LANGUAGES.includes(language) ? [language] : []), "en"])];
}

/** A topic found for the reader, with the language it is written in (English where theirs has none). */
export type FoundTopic = GuideTopic & { id: string; lang?: string };

/** A topic by id, in the first language that has it. */
export function topicById(bundles: ReadonlyArray<GuideBundle | null>, id: string): FoundTopic | null {
  for (const bundle of bundles) {
    const topic = bundle?.topics[id];
    if (topic) return { id, ...topic, lang: bundle!.language || undefined };
  }
  return null;
}

/**
 * The language a topic is written in, for its `lang`: a page the reader's language lacks is English,
 * and a screen reader must read it with an English voice, not the reader's.
 */
export function topicLang(bundles: ReadonlyArray<GuideBundle | null> | null, id: string): string | undefined {
  for (const bundle of bundles ?? []) if (bundle?.topics[id]) return bundle.language || undefined;
  return undefined;
}

/** The focused window's topic, else the workspace overview: in the reader's language first, then in English. */
export function findTopic(bundles: ReadonlyArray<GuideBundle | null>, workspace: string, windowId: string | null): FoundTopic | null {
  const ids = [...(windowId ? [`window.${windowId}`] : []), `workspace.${workspace}`];
  for (const bundle of bundles) {
    for (const id of ids) {
      const topic = bundle?.topics[id];
      if (topic) return { id, ...topic, lang: bundle!.language || undefined };
    }
  }
  return null;
}

const escapeHtml = (s: string): string => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** A UI label from the catalog, or the key itself when the catalog lacks it. */
const labelText = (key: string): string => (hasMessage(key) ? t(key) : key);

/** A topic's title as shown: its `{{label:<key>}}` placeholders in the reader's language. */
export function topicTitle(title: string): string {
  return title.replace(LABEL, (_m, key: string) => labelText(key));
}

/**
 * A topic's body as safe HTML: Markdown with topic links and UI labels taken
 * from the catalog, each `## Heading {#anchor}` opening a section the panel's
 * controls can point at, and each `###` a part inside it.
 */
export function renderTopic(body: string): string {
  const out: string[] = [];
  const open: number[] = [];
  let chunk: string[] = [];
  let inCode = false;
  const flush = () => { if (chunk.length) { out.push(renderMarkdown(chunk.join("\n"), { guideLinks: true, stackTables: true, nestedLists: true })); chunk = []; } };
  for (const line of body.split("\n")) {
    if (/^```/.test(line)) inCode = !inCode;
    // A folded list: `+++ <summary>` opens it and `+++` closes it.
    const fold = inCode ? null : FOLD_OPEN.exec(line);
    if (fold) { flush(); out.push(`<details class="phx-guide-fold"><summary>${escapeHtml(fold[1])}</summary>`); continue; }
    if (!inCode && line === FOLD_CLOSE) { flush(); out.push("</details>"); continue; }
    const h = inCode ? null : HEADING.exec(line);
    if (!h || !ANCHOR.test(h[3])) { chunk.push(line); continue; }
    flush();
    const level = h[1].length;
    while (open.length && open[open.length - 1] >= level) { out.push("</section>"); open.pop(); }
    out.push(`<section class="phx-guide-section" data-guide-section="${h[3]}">`);
    out.push(renderMarkdown(`${"#".repeat(level + 2)} ${h[2]}`, { guideLinks: true, stackTables: true }));
    open.push(level);
  }
  flush();
  while (open.pop() !== undefined) out.push("</section>");
  return out.join("\n").replace(PRO_BADGE, (_m, space: string) => (
    // Both editions show it, so a reader of either knows which sections need Pro.
    // Its name says where it goes, since "PRO" alone does not, and a title is not read by every screen reader.
    `${space}<a href="#" class="phx-guide-link phx-pro-badge" data-guide-topic="topic.pro" aria-label="${
      escapeHtml(t("guide.proBadgeName"))}" title="${escapeHtml(t("guide.proBadgeTitle"))}">${escapeHtml(t("guide.proBadge"))}</a>`
  )).replace(LABEL, (_m, key: string) => (
    hasMessage(key) ? escapeHtml(t(key)) : `<code class="phx-guide-missing">${escapeHtml(key)}</code>`
  ));
}

/** The Guide's pages as a tree: top-level pages first, each with the pages under it, in order. */
export interface ContentsNode { id: string; title: string; children: ContentsNode[] }
export function guideContents(topics: Record<string, GuideTopic>): ContentsNode[] {
  const byParent = new Map<string, string[]>();
  for (const [id, topic] of Object.entries(topics)) {
    const parent = topic.parent && topics[topic.parent] ? topic.parent : "";
    byParent.set(parent, [...(byParent.get(parent) ?? []), id]);
  }
  const build = (parent: string, seen: Set<string>): ContentsNode[] => (byParent.get(parent) ?? [])
    .filter((id) => !seen.has(id))
    .sort((a, b) => (topics[a].order ?? 100) - (topics[b].order ?? 100) || compareStrings(topicTitle(topics[a].title), topicTitle(topics[b].title)))
    .map((id) => ({ id, title: topicTitle(topics[id].title), children: build(id, new Set([...seen, id])) }));
  return build("", new Set());
}

/** Every topic, in the reader's language where it has one and in English otherwise. */
export function mergedTopics(bundles: ReadonlyArray<GuideBundle | null>): Record<string, GuideTopic> {
  const all: Record<string, GuideTopic> = {};
  for (const bundle of [...bundles].reverse()) Object.assign(all, bundle?.topics ?? {});
  return all;
}

/** Where the Guide opens the first time: along the right side, below the toolbar. */
export function defaultGuideRect(vw: number, vh: number): GuideRect {
  const w = Math.min(400, Math.max(320, vw - 2 * MARGIN));
  const h = Math.min(560, Math.max(280, vh - 160));
  return { x: Math.max(MARGIN, vw - w - 24), y: Math.min(120, Math.max(MARGIN, vh - h - MARGIN)), w, h };
}

/** The wizard step on screen: its id, the part of the step its topic explains, and the step's content. */
export interface WizardGuideStep {
  step: string;
  part: HTMLElement;
  content: HTMLElement;
}

/** How the setup wizard tells the shell its step, and whether the Guide sits beside it. */
export const WizardGuideContext = createContext<{
  /** The step on screen, or null when the wizard closes. */
  report: (step: WizardGuideStep | null) => void;
  guideBeside: boolean;
} | null>(null);

/**
 * The wizard's step in Access Keys. While there is one, the shell shows the
 * Guide pinned beside it, without touching the Guide's own open state, so the
 * Guide is back as the user left it when the wizard ends.
 */
export function useWizardGuide() {
  const [step, setStep] = useState<WizardGuideStep | null>(null);
  const report = useCallback((next: WizardGuideStep | null) => setStep(next), []);
  return { step, report };
}

type Box = { left: number; top: number; right: number; bottom: number };

/** The Guide's width beside the wizard; the wizard's stylesheet leaves room for it (`.wizard-root.is-guided`). */
export const GUIDE_BESIDE_WIDTH = 400;

/**
 * Where the Guide sits during the wizard: to the right of the step's content,
 * level with the part it explains, inside the workspace. Without room beside
 * the content it keeps to the workspace's right edge. The size is kept where it fits.
 */
export function besideRect(content: Box, part: Box, frame: Box, size: { w: number; h: number }): GuideRect {
  const GAP = 16;
  const MIN_W = 280;
  let x = content.right + GAP;
  let w = Math.min(size.w, frame.right - MARGIN - x);
  if (w < MIN_W) {
    w = Math.min(size.w, frame.right - frame.left - 2 * MARGIN);
    x = frame.right - MARGIN - w;
  }
  const h = Math.max(Math.min(240, frame.bottom - frame.top - 2 * MARGIN), Math.min(size.h, frame.bottom - frame.top - 2 * MARGIN));
  const y = Math.max(frame.top + MARGIN, Math.min(part.top, frame.bottom - MARGIN - h));
  return { x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(h) };
}

/** A page the Guide showed: a page and section, Contents or Search. */
type Step = { kind: "topic"; id: string; anchor: string | null } | { kind: "contents" } | { kind: "search" };
const stepKey = (step: Step): string => (step.kind === "topic" ? `${step.id}#${step.anchor ?? ""}` : step.kind);
/** How many pages Back can return through. */
const HISTORY_LIMIT = 50;

/** One browser-like history: a new page drops the pages ahead of it, and repeating the page shown adds nothing. */
interface History { steps: Step[]; at: number }
export function pushStep(history: History, step: Step): History {
  const current = history.steps[history.at];
  if (current && stepKey(current) === stepKey(step)) return history;
  const steps = [...history.steps.slice(0, history.at + 1), step].slice(-HISTORY_LIMIT);
  return { steps, at: steps.length - 1 };
}

/** The pages above a page in Contents, from the top: a breadcrumb trail. */
export function topicAncestors(topics: Record<string, GuideTopic>, id: string): string[] {
  const chain: string[] = [];
  for (let at = topics[id]?.parent; at && topics[at] && !chain.includes(at); at = topics[at].parent) chain.unshift(at);
  return chain;
}

/** What the reader's selection points at, from the shell; none outside it. */
export const GuideTargetContext = createContext<GuideTargetTracker | null>(null);

const noSubscribe = () => () => {};
const noVersion = () => 0;

/** The topics and the chosen page and section, shared by the floating Guide and the phone one. */
function useGuideTopic(workspace: string, windowId: string | null, language: string, topicId: string | null = null,
  request: GuideRequest | null = null, onRequestShown?: () => void) {
  const [bundles, setBundles] = useState<Array<GuideBundle | null> | null>(null);
  // The catalog the labels come from. A language switch shows the new pages before that
  // language's catalog arrives, so the pages, Contents and Search are built again when it does.
  const catalog = displayedLanguage();
  useEffect(() => {
    let live = true;
    void Promise.all(guideLanguages(language).map(loadGuide)).then((b) => {
      if (!live) return;
      setBundles(language === "en" ? b : b.map((bundle) => (bundle?.language === "en" ? readAsEnglish(bundle, labelText) : bundle)));
    });
    return () => { live = false; };
  }, [language, catalog]);
  const tracker = useContext(GuideTargetContext);
  const selectionVersion = useSyncExternalStore(tracker?.subscribe ?? noSubscribe, tracker?.getVersion ?? noVersion);
  // The page follows whichever moved last: the reader's selection, or the workspace's active window
  // (a keyboard move, or a window the shell opened). Dockview does not see every press inside a
  // window's content, so the selection, which does, names its window itself.
  const [lead, setLead] = useState<"selection" | "window">("window");
  useEffect(() => { setLead("window"); }, [workspace, windowId]);
  useEffect(() => { if (selectionVersion) setLead("selection"); }, [selectionVersion]);
  // Welcome stays on screen while the reader tries things: selecting something in a
  // window ticks its Select step and offers that window's page as a link, instead of turning to it.
  const welcome = useWelcome();
  const markRef = useRef(welcome?.mark);
  markRef.current = welcome?.mark;
  const onWelcomeRef = useRef(false);
  const [picked, setPicked] = useState(false);
  const openedAt = useRef(selectionVersion);
  useEffect(() => {
    if (selectionVersion === openedAt.current || !onWelcomeRef.current || !holdWelcome.current) return;
    markRef.current?.("select");
    setPicked(true);
  }, [selectionVersion]);
  // Welcome is always the first page of the history, so Back reaches it. The Guide opens
  // on it while it has steps left and was not dismissed. Beside the wizard it plays no part.
  const welcomeBase = useRef(!topicId && !!welcome);
  const startOnWelcome = useRef(welcomeBase.current && welcomeFirst(welcome!.state));
  // Only the Welcome the Guide opens on, the first time, holds the page while the reader tries things.
  // Once they leave it, Welcome opened again from Contents, Search or Back gives way to their next selection.
  const holdWelcome = useRef(startOnWelcome.current);
  const markSeenRef = useRef(welcome?.markSeen);
  markSeenRef.current = welcome?.markSeen;
  const latest = tracker?.current() ?? null;
  const selected: GuideTarget | null = latest && (lead === "selection" || latest.windowId === windowId) ? latest : null;
  if (selected?.windowId) windowId = selected.windowId;
  // What the workspace points at now: the wizard step's page, the selected control's section, or the window's page.
  let auto: Step | null = null;
  if (bundles) {
    const found = (topicId ? topicById(bundles, topicId) : null)
      ?? (selected?.topic ? topicById(bundles, selected.topic) : null)
      ?? findTopic(bundles, workspace, windowId);
    if (found) auto = { kind: "topic", id: found.id, anchor: !topicId && selected && (!selected.topic || found.id === selected.topic) ? selected.anchor : null };
  }
  // One history, as in a browser: every page shown, whether the reader followed a
  // link, used Contents or Search, or selected a control, so Back always returns to the page seen before.
  const [history, setHistory] = useState<History>({ steps: [], at: -1 });
  const autoRef = useRef(auto);
  autoRef.current = auto;
  const autoKey = auto ? stepKey(auto) : "";
  // The automatic page is shown before the effect below records it, so a step the reader takes in
  // between records it first: otherwise the late effect would push it on top of the reader's page.
  const recordedAuto = useRef("");
  // A selection the reader makes again turns the Guide back to its page, even from Search or another page.
  const recordedSelection = useRef(selectionVersion);
  const welcomePage: Step | null = welcomeBase.current && bundles && topicById(bundles, WELCOME_TOPIC) ? { kind: "topic", id: WELCOME_TOPIC, anchor: null } : null;
  useEffect(() => {
    const reselected = !!selected && selectionVersion !== recordedSelection.current;
    recordedSelection.current = selectionVersion;
    if (!autoRef.current || (recordedAuto.current === autoKey && !reselected)) return;
    recordedAuto.current = autoKey;
    // Welcome goes first; shown first, the page in front of the reader now is left for when they move on.
    if (welcomePage) {
      welcomeBase.current = false;
      setHistory(startOnWelcome.current ? { steps: [welcomePage], at: 0 } : { steps: [welcomePage, autoRef.current], at: 1 });
      // Shown first once: from now on the Guide opens on the reader's page, and Back reaches Welcome.
      if (startOnWelcome.current) markSeenRef.current?.();
      return;
    }
    // Welcome holds the page; the reader opens the new one from its link. A wizard step's page is not
    // the reader's selection, so it always turns to it.
    if (onWelcomeRef.current && holdWelcome.current && !topicId) return;
    setHistory((h) => pushStep(h, autoRef.current!));
  }, [autoKey, selectionVersion]); // eslint-disable-line react-hooks/exhaustive-deps
  const step = history.steps[history.at] ?? (startOnWelcome.current ? welcomePage : null) ?? auto;
  const onWelcome = step?.kind === "topic" && step.id === WELCOME_TOPIC;
  onWelcomeRef.current = onWelcome;
  if (!onWelcome && step) holdWelcome.current = false;
  const view = step?.kind === "contents" || step?.kind === "search" ? step.kind : "topic";
  let topic: FoundTopic | null = null;
  let anchor: string | null = null;
  if (bundles && step?.kind === "topic") {
    topic = topicById(bundles, step.id);
    anchor = step.anchor;
  }
  if (topic && anchor && !topic.anchors.includes(anchor)) anchor = null;
  // Counts the reader's own moves, so the page they asked for can take focus from the link that went with the page before.
  const [moves, setMoves] = useState(0);
  const go = (next: Step) => {
    const shown = autoRef.current;
    const unrecorded = shown && recordedAuto.current !== autoKey ? shown : null;
    recordedAuto.current = autoKey;
    setHistory((h) => pushStep(unrecorded ? pushStep(h, unrecorded) : h, next));
    setMoves((n) => n + 1);
  };
  // A page a window asked for goes on top of the page the workspace points at, once the pages have loaded.
  const shownRequest = useRef<number | null>(null);
  useEffect(() => {
    if (!request || !bundles || shownRequest.current === request.id) return;
    shownRequest.current = request.id;
    if (topicById(bundles, request.topic)) go({ kind: "topic", id: request.topic, anchor: request.anchor });
    onRequestShown?.();
  }, [request, bundles]); // eslint-disable-line react-hooks/exhaustive-deps
  return {
    loading: bundles === null,
    failed: !!bundles && bundles.every((b) => !b),
    bundles,
    /** The language of the catalog the page's labels are read from. */
    catalog,
    view,
    topic,
    anchor,
    moves,
    canGoBack: history.at > 0,
    canGoForward: history.at < history.steps.length - 1,
    back: () => { setHistory((h) => ({ ...h, at: Math.max(0, h.at - 1) })); setMoves((n) => n + 1); },
    forward: () => { setHistory((h) => ({ ...h, at: Math.min(h.steps.length - 1, h.at + 1) })); setMoves((n) => n + 1); },
    /** Open a page, or a section of it; a section alone stays on the page shown. */
    open: (id: string | null, at: string | null = null) => {
      const to = id || topic?.id;
      if (bundles && to && topicById(bundles, to)) go({ kind: "topic", id: to, anchor: at });
    },
    show: (kind: "contents" | "search") => go({ kind }),
    /** Leave Welcome for the page the workspace points at now, or Contents when it points at none. */
    leave: () => go(autoRef.current ?? { kind: "contents" }),
    /** On Welcome, the page of what the reader selected there, which Welcome offers as a link. */
    held: onWelcome && picked && auto?.kind === "topic" && bundles ? topicById(bundles, auto.id) : null,
    heldAnchor: auto?.kind === "topic" ? auto.anchor : null,
  };
}

export type Guide = ReturnType<typeof useGuideTopic>;

/** Follow a link inside the Guide: to another page, or a section of this one. */
function followLink(guide: Guide, e: ReactMouseEvent<HTMLElement>): void {
  const link = (e.target as HTMLElement).closest<HTMLAnchorElement>("a.phx-guide-link");
  if (!link) return;
  e.preventDefault();
  guide.open(link.dataset.guideTopic ?? null, link.dataset.guideAnchor ?? null);
}

/** Contents and Search, two links at the top of every page, with no fold to open first. */
function GuideTools({ guide }: { guide: Guide }) {
  return (
    <div className="phx-guide-tools">
      <button type="button" className="phx-guide-tool" data-help="help.guideContents" onClick={() => guide.show("contents")}>{t("guide.contents")}</button>
      <button type="button" className="phx-guide-tool" data-help="help.guideSearch" onClick={() => guide.show("search")}>{t("guide.search")}</button>
    </div>
  );
}

function ContentsList({ nodes, guide }: { nodes: ContentsNode[]; guide: Guide }) {
  return (
    <ul className="phx-guide-contents">
      {nodes.map((node) => (
        <li key={node.id}>
          <a href="#" className="phx-guide-link" data-help="help.guideLink" lang={topicLang(guide.bundles, node.id)} onClick={(e) => { e.preventDefault(); guide.open(node.id); }}>{node.title}</a>
          {node.children.length > 0 && <ContentsList nodes={node.children} guide={guide} />}
        </li>
      ))}
    </ul>
  );
}

function ContentsView({ guide }: { guide: Guide }) {
  const nodes = useMemo(() => guideContents(mergedTopics(guide.bundles ?? [])), [guide.bundles]);
  return (
    <article className="phx-guide-topic">
      <h3>{t("guide.contents")}</h3>
      <ContentsList nodes={nodes} guide={guide} />
    </article>
  );
}

/** What Search matches a query against, in Contents order so equally good matches are listed as the pages are. */
export function useSearchSections(bundles: Guide["bundles"]): SearchSection[] {
  return useMemo<SearchSection[]>(() => {
    const topics = mergedTopics(bundles ?? []);
    const order: string[] = [];
    const walk = (nodes: ContentsNode[]) => { for (const n of nodes) { order.push(n.id); walk(n.children); } };
    walk(guideContents(topics));
    return order.flatMap((id) => topicSections(id, topics[id].title, withoutToolText(topics[id].body), topics[id].keywords ?? [], labelText, topics[id].sectionKeywords));
  }, [bundles]);
}

/** Where this browser keeps the reader's recent Guide searches, newest first. */
const SEARCH_HISTORY_KEY = "phx-guide-searches";
const SEARCH_HISTORY_LIMIT = 10;

export function readSearchHistory(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(SEARCH_HISTORY_KEY) ?? "[]");
    return Array.isArray(saved) ? saved.filter((q): q is string => typeof q === "string" && !!q.trim()).slice(0, SEARCH_HISTORY_LIMIT) : [];
  } catch { return []; }
}

/** Put a search first in the history, dropping an earlier copy of it. */
export function rememberSearch(query: string): void {
  const q = query.trim().replace(/\s+/g, " ");
  if (!q) return;
  const next = [q, ...readSearchHistory().filter((old) => fold(old) !== fold(q))].slice(0, SEARCH_HISTORY_LIMIT);
  try { localStorage.setItem(SEARCH_HISTORY_KEY, JSON.stringify(next)); } catch { /* storage blocked: no history */ }
}

/**
 * Search, with the reader's recent searches under an empty field. A search is kept once
 * it found something and the reader moved on: opened a result, left Search, or typed a different search.
 */
function SearchView({ guide }: { guide: Guide }) {
  const [query, setQuery] = useState("");
  const sections = useSearchSections(guide.bundles);
  const hits = useMemo(() => searchGuide(sections, query), [sections, query]);
  const welcome = useWelcome();
  const [history] = useState(readSearchHistory);
  const input = useRef<HTMLInputElement>(null);
  const historyId = useId();
  const found = useRef("");
  found.current = hits.length ? query : "";
  useEffect(() => () => rememberSearch(found.current), []);
  const change = (next: string) => {
    // A search that found something is kept when the reader starts another, not when they add to it or trim it.
    const was = fold(found.current.trim()), now = fold(next.trim());
    if (was && !now.startsWith(was) && !was.startsWith(now)) rememberSearch(found.current);
    setQuery(next);
    if (next.trim()) welcome?.mark("search");
  };
  return (
    <article className="phx-guide-topic">
      <h3>{t("guide.search")}</h3>
      <FilterInput onClear={() => change("")} wrapClassName="phx-guide-search-wrap" ref={input} type="search" className="input phx-guide-search" data-help="help.guideSearchInput" autoFocus value={query} placeholder={t("guide.searchPlaceholder")}
        aria-label={t("guide.searchPlaceholder")} onChange={(e) => change(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && hits[0] && !isImeKey(e)) { e.preventDefault(); guide.open(hits[0].section.topic, hits[0].section.anchor); } }} />
      {!query.trim() && history.length > 0 && (
        <>
          <h4 className="phx-guide-history-title" id={historyId}>{t("guide.searchHistory")}</h4>
          <ul className="phx-guide-history" aria-labelledby={historyId}>
            {history.map((q) => (
              <li key={q}>
                <a href="#" className="phx-guide-link" data-help="help.guideSearchAgain" onClick={(e) => { e.preventDefault(); change(q); input.current?.focus(); }}>{q}</a>
              </li>
            ))}
          </ul>
        </>
      )}
      <ResultCount count={hits.length} query={query} />
      {query.trim() && !hits.length && <p className="phx-guide-note">{t("guide.noResults")}</p>}
      <ul className="phx-guide-results">
        {hits.map(({ section, snippet }) => (
          <li key={`${section.topic}#${section.anchor ?? ""}`}>
            <a href="#" className="phx-guide-link" data-help="help.guideLink" lang={topicLang(guide.bundles, section.topic)} onClick={(e) => { e.preventDefault(); guide.open(section.topic, section.anchor); }}>
              {section.heading ? t("common.labelValue", { label: section.title, value: section.heading }) : section.title}
            </a>
            {snippet && <p className="phx-guide-snippet" lang={topicLang(guide.bundles, section.topic)}>{snippet}</p>}
          </li>
        ))}
      </ul>
    </article>
  );
}

/**
 * After the reader moves to another page, the link they followed has gone with the page before,
 * and focus with it: the new page's heading, or the chosen section's, takes focus, so a screen
 * reader reads where they are and Tab goes on from there.
 */
function useFocusAfterMove(guide: Guide, frame: RefObject<HTMLElement | null>) {
  useLayoutEffect(() => {
    const el = frame.current;
    if (!el || !guide.moves) return;
    const scope = el.getRootNode() as Document | ShadowRoot;
    const active = scope.activeElement;
    if (active && active !== document.body) return;
    const section = guide.anchor ? el.querySelector(`[data-guide-section="${guide.anchor}"]`) : null;
    const heading = section?.querySelector<HTMLElement>("h3, h4, h5, h6") ?? el.querySelector<HTMLElement>(".phx-guide-topic h3");
    if (!heading) return;
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }, [guide.moves, guide.view, guide.topic?.id, guide.anchor]); // eslint-disable-line react-hooks/exhaustive-deps
}

/**
 * A page's body as shown: one that leaves text to a shared file shows its headings and
 * summaries until that file loads, and in full after.
 */
function useTopicBody(topic: FoundTopic | null, bundles: ReadonlyArray<GuideBundle | null> | null): string {
  const [blocks, setBlocks] = useState<{ name: string; blocks: Record<string, string> } | null>(null);
  const more = topic?.more;
  useEffect(() => {
    if (!more) return;
    let live = true;
    void loadShared(more).then((b) => { if (live && b) setBlocks({ name: more, blocks: b }); });
    return () => { live = false; };
  }, [more]);
  if (!topic) return "";
  if (!more) return topic.body;
  const full = blocks?.name === more ? withToolText(topic.body, blocks.blocks) : null;
  // The details' words and reader copy come in the page's own language, from its Guide file.
  const own = bundles?.find((b) => b?.language === (topic.lang ?? "en"));
  return full ? withReaderText(withRefLabels(full, own?.refLabels ?? {}), own?.readerText ?? {}) : withoutToolText(topic.body);
}

function GuideBody({ guide }: { guide: Guide }) {
  const text = useTopicBody(guide.topic, guide.bundles);
  // Labels are read from the catalog, so a newly arrived catalog renders the page again.
  const html = useMemo(() => (text ? renderTopic(text) : ""), [text, guide.catalog]); // eslint-disable-line react-hooks/exhaustive-deps
  const body = useRef<HTMLDivElement | null>(null);
  const frame = useRef<HTMLDivElement | null>(null);
  useFocusAfterMove(guide, frame);
  // The selected section is scrolled to the top of the Guide and highlighted until something else is selected.
  useLayoutEffect(() => {
    const el = body.current;
    if (!el) return;
    for (const s of el.querySelectorAll(".phx-guide-section.is-target")) s.classList.remove("is-target");
    const scroller = el.closest(".phx-guide-body, .phx-phone-body");
    const section = guide.anchor ? el.querySelector<HTMLElement>(`[data-guide-section="${guide.anchor}"]`) : null;
    if (section) {
      section.classList.add("is-target");
      if (scroller) scroller.scrollTop += section.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 8;
    } else if (scroller) {
      scroller.scrollTop = 0;
    }
  }, [html, guide.anchor]);
  return <div ref={frame} className="phx-guide-page">{guidePage(guide, html, body)}</div>;
}

function guidePage(guide: Guide, html: string, body: RefObject<HTMLDivElement | null>) {
  if (guide.loading) return <p className="phx-guide-note">{t("common.loading")}</p>;
  if (guide.failed) return <p className="phx-guide-note">{t("guide.unavailable")}</p>;
  if (guide.view === "contents") return <><GuideTools guide={guide} /><ContentsView guide={guide} /></>;
  if (guide.view === "search") return <><GuideTools guide={guide} /><SearchView guide={guide} /></>;
  if (!guide.topic) return <><GuideTools guide={guide} /><p className="phx-guide-note">{t("guide.noTopic")}</p></>;
  if (guide.topic.id === WELCOME_TOPIC) return <><GuideTools guide={guide} /><WelcomeCard guide={guide} topic={guide.topic} onDismiss={guide.leave} /></>;
  return (
    <>
      <GuideTools guide={guide} />
      <article className={`phx-guide-topic${guide.topic.more ? " phx-guide-reference" : ""}`} lang={guide.topic.lang}>
        <Breadcrumbs guide={guide} id={guide.topic.id} />
        <h3>{topicTitle(guide.topic.title)}</h3>
        {/* Escape-first renderer output: source text is escaped before the fixed set of tags is added. */}
        <div ref={body} onClick={(e) => followLink(guide, e)} dangerouslySetInnerHTML={{ __html: html }} />
      </article>
    </>
  );
}

/** Back and Forward through the pages the Guide showed, as in a browser; each is greyed out at its end, keeping focus. */
function HistoryButtons({ guide, iconSize = WINDOW_ICON }: { guide: Guide; iconSize?: number }) {
  return (
    <>
      <button type="button" className="phx-window-control" aria-label={t("guide.back")} title={t("guide.back")} data-help="help.guideBack" aria-disabled={!guide.canGoBack} onClick={() => { if (guide.canGoBack) guide.back(); }}>
        <Icon name="back" size={iconSize} />
      </button>
      <button type="button" className="phx-window-control" aria-label={t("guide.forward")} title={t("guide.forward")} data-help="help.guideForward" aria-disabled={!guide.canGoForward} onClick={() => { if (guide.canGoForward) guide.forward(); }}>
        <Icon name="forward" size={iconSize} />
      </button>
    </>
  );
}

/** Where the page sits in Contents, each page above it a link; none on a top-level page. */
function Breadcrumbs({ guide, id }: { guide: Guide; id: string }) {
  const topics = useMemo(() => mergedTopics(guide.bundles ?? []), [guide.bundles]);
  const chain = topicAncestors(topics, id);
  if (!chain.length) return null;
  return (
    <nav className="phx-guide-crumbs" aria-label={t("guide.breadcrumbs")}>
      {chain.map((at, i) => (
        <span key={at} className="phx-guide-crumb">
          {i > 0 && <Icon name="folded" size={12} className="phx-guide-crumb-sep" />}
          <a href="#" className="phx-guide-link" data-help="help.guideLink" lang={topicLang(guide.bundles, at)} onClick={(e) => { e.preventDefault(); guide.open(at); }}>{topicTitle(topics[at].title)}</a>
        </span>
      ))}
    </nav>
  );
}

const NO_WINDOWS: ReadonlySet<string> = new Set();
const POPUP_NAME = "phoenix-mcp-guide";
// Inside the panel the Guide's controls match the workspace windows'; popped out, they match
// Agent Chat's popped-out window, the other window of its own.
const WINDOW_ICON = 14;
const POPUP_ICON = 16;
const POPUP_MOUNT_ID = "phx-guide-popout-root";

/** How far one arrow key moves or resizes the Guide. */
const KEY_STEP = 24;
const MIN_W = 320;
const MIN_H = 280;

/**
 * The Guide's place on this screen: a size saved on a larger screen shrinks to
 * fit a smaller one, such as an iPad, and the whole window stays on screen.
 * The fit is not saved, so the larger screen keeps its size.
 */
export function fitGuideRect(r: GuideRect, vw: number, vh: number): GuideRect {
  const w = Math.min(r.w, Math.max(MIN_W, vw - 2 * MARGIN));
  const h = Math.min(r.h, Math.max(MIN_H, vh - 2 * MARGIN));
  return { ...clampPosToViewport({ x: r.x, y: r.y }, { w, h }, vw, vh), w, h };
}

/**
 * The floating Guide on a desktop: one window over every workspace. It has
 * the window controls every window has: Fold, the window
 * menu with keyboard Move and Resize, Maximize and Close, but no Dock, since
 * a Guide docked in one workspace would not fit the others.
 */
export function GuideWindow({ workspace, controller, language, rect, onRect, onClose, folded = false, onFold, topicId = null, follow = null, opensItself = NO_WINDOWS, request = null, onRequestShown }: {
  workspace: string;
  controller: WorkspaceController | null;
  language: string;
  rect: GuideRect | undefined;
  onRect: (rect: GuideRect) => void;
  onClose: () => void;
  /** Folded into its title bar; remembered with its place. */
  folded?: boolean;
  onFold?: (folded: boolean) => void;
  /** A topic shown ahead of the focused window's, such as the wizard step's. */
  topicId?: string | null;
  /**
   * The wizard step to sit beside: the Guide is placed there for each step and cannot be closed.
   * The reader can still drag or resize it; from then on it stays where they put it.
   */
  follow?: WizardGuideStep | null;
  /**
   * Windows the shell opens by itself, such as Needs Attention while items wait. Their opening is
   * not the reader turning to them, so they lead the Guide only when the reader selects something
   * in them; otherwise the workspace's own page stays.
   */
  opensItself?: ReadonlySet<string>;
  /** A page a window asked for, shown once. */
  request?: GuideRequest | null;
  onRequestShown?: () => void;
}) {
  useSyncExternalStore(controller?.subscribe ?? noSubscribe, controller?.getVersion ?? noVersion);
  const active = controller?.activeWindow ?? null;
  const guide = useGuideTopic(workspace, active && opensItself.has(active) ? null : active, language, topicId, request, onRequestShown);
  const placed = () => fitGuideRect(rect ?? defaultGuideRect(window.innerWidth, window.innerHeight), window.innerWidth, window.innerHeight);
  const [live, setLive] = useState<GuideRect>(placed);
  // A saved place applies unless the Guide is pinned beside the wizard; after the wizard it returns there.
  const following = !!follow;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (!following) setLive(placed()); }, [rect, following]);
  // Moved or resized by the reader during the wizard: it stops following the steps until the wizard ends.
  const [placedByReader, setPlacedByReader] = useState(false);
  useEffect(() => { if (!following) setPlacedByReader(false); }, [following]);
  const liveRef = useRef(live);
  liveRef.current = live;
  const frame = useRef<HTMLElement | null>(null);
  const menuButton = useRef<HTMLButtonElement | null>(null);
  // Maximized over the workspace area, below the toolbar; never saved, as no window's is.
  const [maxRect, setMaxRect] = useState<GuideRect | null>(null);
  const maximized = !!maxRect && !following;
  const isFolded = folded && !following;
  // Moving or resizing with the arrow keys, from the window menu.
  const [keys, setKeys] = useState<"move" | "resize" | null>(null);
  // Popped out into a browser window of its own, like Agent Chat. The same
  // component renders there, so it keeps following selections in the panel, with its history.
  const [popup, setPopup] = useState<OpenPopup | null>(null);
  const [popupBlocked, setPopupBlocked] = useState(false);
  const popupRef = useRef<OpenPopup | null>(null);
  popupRef.current = popup;
  // Set while Phoenix closes the popup itself, so its closing is not read as the reader's Close.
  const closingPopup = useRef(false);
  // The panel element, whose theme class the popup follows.
  const themeHost = useRef<Element | null>(null);

  // Stay on screen when the browser window shrinks.
  useLayoutEffect(() => {
    const fit = () => {
      const r = liveRef.current;
      const next = fitGuideRect(r, window.innerWidth, window.innerHeight);
      if (next.x !== r.x || next.y !== r.y || next.w !== r.w || next.h !== r.h) setLive(next);
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);

  // Maximized: follow the workspace area as the screen or the toolbar changes.
  const workspaceArea = () => frame.current?.closest(".phx-shell")?.querySelector<HTMLElement>(".phx-workspaces") ?? null;
  const areaRect = (): GuideRect => {
    const r = workspaceArea()?.getBoundingClientRect() ?? { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight };
    return { x: r.left + MARGIN, y: r.top + MARGIN, w: Math.max(MIN_W, r.width - 2 * MARGIN), h: Math.max(MIN_H, r.height - 2 * MARGIN) };
  };
  const isMaximized = !!maxRect;
  useLayoutEffect(() => {
    if (!isMaximized) return undefined;
    const place = () => setMaxRect(areaRect());
    const area = workspaceArea();
    const observer = area && typeof ResizeObserver !== "undefined" ? new ResizeObserver(place) : null;
    if (area) observer?.observe(area);
    window.addEventListener("resize", place);
    return () => { observer?.disconnect(); window.removeEventListener("resize", place); };
  }, [isMaximized]); // eslint-disable-line react-hooks/exhaustive-deps

  // Beside the wizard step: placed again when the step, its layout or the screen changes.
  // The placement is not saved; only a move by the user is.
  useLayoutEffect(() => {
    if (!follow || placedByReader) return;
    const place = () => {
      const frame = follow.content.closest(".phx-workspace")?.getBoundingClientRect()
        ?? { left: 0, top: 0, right: window.innerWidth, bottom: window.innerHeight };
      setLive((r) => besideRect(follow.content.getBoundingClientRect(), follow.part.getBoundingClientRect(), frame, { w: GUIDE_BESIDE_WIDTH, h: r.h }));
    };
    place();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(place);
    observer?.observe(follow.content);
    const root = follow.content.closest(".wizard-root");
    if (root) observer?.observe(root);
    window.addEventListener("resize", place);
    return () => { observer?.disconnect(); window.removeEventListener("resize", place); };
  }, [follow, placedByReader]);

  const track = (move: (ev: PointerEvent) => GuideRect, settle: (r: GuideRect) => GuideRect) => {
    let latest = liveRef.current;
    let moved = false;
    const onMove = (ev: PointerEvent) => {
      latest = move(ev);
      setLive(latest);
      if (!moved && following) setPlacedByReader(true);
      moved = true;
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      const final = settle(latest);
      setLive(final);
      // A click on the title bar beside the wizard saves nothing: the place there is the step's, not the reader's.
      if (moved || !following) onRect(final);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  };

  // Drag by the title bar; on release an edge near the screen's side snaps to it.
  const startDrag = (e: ReactPointerEvent<HTMLElement>) => {
    if (maximized || e.button !== 0 || (e.target as HTMLElement).closest("button")) return;
    e.preventDefault();
    const o = liveRef.current;
    const x0 = e.clientX, y0 = e.clientY;
    track(
      (ev) => {
        const p = clampPosToViewport({ x: o.x + ev.clientX - x0, y: o.y + ev.clientY - y0 }, o, window.innerWidth, window.innerHeight);
        return { ...o, ...p };
      },
      (r) => {
        const vw = window.innerWidth, vh = window.innerHeight;
        let { x, y } = r;
        if (x <= SNAP) x = MARGIN;
        else if (vw - (x + r.w) <= SNAP) x = Math.max(MARGIN, vw - r.w - MARGIN);
        if (y <= SNAP) y = MARGIN;
        else if (vh - (y + r.h) <= SNAP) y = Math.max(MARGIN, vh - r.h - MARGIN);
        return { ...r, x, y };
      },
    );
  };
  // Resize from any edge or corner, snapping the dragged edge to the screen's side.
  const startResize = (dir: string) => (e: ReactPointerEvent<HTMLElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const o = liveRef.current;
    const x0 = e.clientX, y0 = e.clientY;
    track((ev) => snapResizeRect(dir, o, ev.clientX - x0, ev.clientY - y0, window.innerWidth, window.innerHeight), (r) => r);
  };

  const toggleFold = () => {
    setKeys(null);
    if (!isFolded) setMaxRect(null);
    onFold?.(!isFolded);
  };
  const toggleMaximize = () => {
    setKeys(null);
    if (maximized) { setMaxRect(null); return; }
    if (isFolded) onFold?.(false);
    setMaxRect(areaRect());
  };
  const startKeys = (mode: "move" | "resize") => {
    setKeys(mode);
    requestAnimationFrame(() => menuButton.current?.focus());
  };
  // The arrow keys move or resize by a step, kept on screen; Esc, Enter or Tab finishes and saves.
  const keyStep = (e: KeyboardEvent<HTMLButtonElement>): boolean => {
    if (!keys) return false;
    const dx = e.key === "ArrowRight" ? KEY_STEP : e.key === "ArrowLeft" ? -KEY_STEP : 0;
    const dy = e.key === "ArrowDown" ? KEY_STEP : e.key === "ArrowUp" ? -KEY_STEP : 0;
    if (dx || dy) {
      const vw = window.innerWidth, vh = window.innerHeight;
      setLive((r) => (keys === "move"
        ? { ...r, ...clampPosToViewport({ x: r.x + dx, y: r.y + dy }, r, vw, vh) }
        : { ...r, w: Math.min(Math.max(MIN_W, r.w + dx), vw - r.x - MARGIN), h: Math.min(Math.max(MIN_H, r.h + dy), vh - r.y - MARGIN) }));
      e.preventDefault();
      return true;
    }
    if (e.key === "Escape" || e.key === "Enter" || e.key === "Tab") {
      endKeys();
      return e.key !== "Tab";
    }
    return false;
  };
  const endKeys = () => {
    setKeys(null);
    onRect(liveRef.current);
  };
  const popOut = () => {
    if (following) return;
    const root = frame.current?.getRootNode();
    themeHost.current = root instanceof ShadowRoot ? root.host : null;
    const opened = openPopupWindow({
      name: POPUP_NAME, mountId: POPUP_MOUNT_ID, width: liveRef.current.w, height: liveRef.current.h,
      title: t("guide.title"), language: displayedLanguage(), background: "var(--phx-surface)", extraCss: DOCK_CSS,
    });
    setPopupBlocked(!opened);
    if (!opened) return;
    closingPopup.current = false;
    setKeys(null);
    setMaxRect(null);
    if (isFolded) onFold?.(false);
    setPopup(opened);
  };
  const popIn = useCallback(() => {
    const current = popupRef.current;
    if (!current) return;
    closingPopup.current = true;
    setPopup(null);
    // Let React take the content out before its window goes away.
    window.setTimeout(() => current.window.close(), 0);
  }, []);
  // Beside the wizard the Guide stays in the panel.
  useEffect(() => { if (following) popIn(); }, [following, popIn]);
  // The popup's document names the language on display, also after the panel's language changes.
  useEffect(() => { if (popup) popup.window.document.documentElement.lang = displayedLanguage(); });
  // The popup follows the panel's theme, and its own close button closes the Guide, as Agent Chat's does.
  useEffect(() => {
    if (!popup) return undefined;
    const sync = () => {
      const host = themeHost.current;
      applyThemeClass(popup.window.document.documentElement,
        host?.classList.contains("phx-theme-dark") ? "phx-theme-dark" : host?.classList.contains("phx-theme-light") ? "phx-theme-light" : null);
    };
    sync();
    const observer = themeHost.current ? new MutationObserver(sync) : null;
    if (themeHost.current) observer?.observe(themeHost.current, { attributes: true, attributeFilter: ["class", "data-phx-palette"] });
    const closed = () => {
      if (closingPopup.current) return;
      setPopup(null);
      onClose();
    };
    popup.window.addEventListener("pagehide", closed);
    return () => {
      observer?.disconnect();
      popup.window.removeEventListener("pagehide", closed);
    };
  }, [popup, onClose]);
  // The popup belongs to this page: leaving or reloading it, or closing the Guide, closes the popup.
  useEffect(() => {
    const end = () => {
      const current = popupRef.current;
      if (!current) return;
      closingPopup.current = true;
      current.window.close();
    };
    window.addEventListener("pagehide", end);
    return () => { window.removeEventListener("pagehide", end); end(); };
  }, []);

  const menu = (): MenuEntry[] => [
    { id: "move", label: t("workspace.moveKeyboard"), disabled: maximized, onSelect: () => startKeys("move") },
    { id: "resize", label: t("workspace.resizeKeyboard"), disabled: maximized || isFolded, onSelect: () => startKeys("resize") },
    "separator",
    { id: "fold", label: isFolded ? t("workspace.unfold") : t("workspace.fold"), onSelect: toggleFold },
    { id: "maximize", label: maximized ? t("agentchat.restore") : t("agentchat.maximize"), onSelect: toggleMaximize },
    { id: "close", label: t("common.close"), onSelect: onClose },
  ];
  const showMenu = useContextMenu();

  // Welcome fits without scrolling, also in languages longer than English: shown in a
  // Guide too short for it, the Guide grows by what is missing, as far as the screen allows. The growth is
  // not saved and goes when Welcome does; a size the reader sets meanwhile wins.
  const onWelcome = guide.view === "topic" && guide.topic?.id === WELCOME_TOPIC;
  const [welcomeExtra, setWelcomeExtra] = useState(0);
  const welcomeFitFor = useRef("");
  useLayoutEffect(() => {
    if (!onWelcome) { welcomeFitFor.current = ""; setWelcomeExtra(0); return; }
    if (maximized || isFolded || following || popup || welcomeFitFor.current === language) return;
    welcomeFitFor.current = language;
    const body = frame.current?.querySelector<HTMLElement>(".phx-guide-body");
    const missing = body ? body.scrollHeight - body.clientHeight : 0;
    const room = window.innerHeight - MARGIN - (liveRef.current.y + liveRef.current.h);
    if (missing > 0 && room > 0) setWelcomeExtra(Math.min(missing, room));
  }, [onWelcome, language, maximized, isFolded, following, popup]);
  const sizeSeen = useRef(`${live.w}x${live.h}`);
  useEffect(() => {
    const size = `${live.w}x${live.h}`;
    if (sizeSeen.current !== size) { sizeSeen.current = size; setWelcomeExtra(0); }
  }, [live.w, live.h]);

  if (popup) {
    return createPortal(
      <section className="phx-guide is-popped" aria-label={t("guide.title")}>
        <header className="phx-guide-titlebar">
          <HistoryButtons guide={guide} iconSize={POPUP_ICON} />
          <h2 className="phx-guide-title">{t("guide.title")}</h2>
          <div className="phx-window-controls">
            <button type="button" className="phx-window-control" aria-label={t("agentchat.popIn")} title={t("agentchat.popIn")} onClick={popIn}>
              <Icon name="popIn" size={POPUP_ICON} />
            </button>
            <button type="button" className="phx-window-control" aria-label={t("common.close")} title={t("common.close")} onClick={onClose}>
              <Icon name="close" size={POPUP_ICON} />
            </button>
          </div>
        </header>
        <div className="phx-guide-body"><GuideBody guide={guide} /></div>
      </section>,
      popup.mount,
    );
  }

  const shown = maximized ? maxRect! : { ...live, h: live.h + welcomeExtra };
  const classes = ["phx-guide", following && "is-pinned", isFolded && "is-folded", maximized && "is-maximized"].filter(Boolean).join(" ");
  return (
    <section ref={frame} className={classes} aria-label={t("guide.title")}
      style={{ left: shown.x, top: shown.y, width: shown.w, height: isFolded ? undefined : shown.h }}>
      <header className="phx-guide-titlebar" onPointerDown={startDrag} data-help="help.guideTitle"
        onContextMenu={following || !showMenu ? undefined : (e) => showMenu(e, t("workspace.windowMenu"), menu())}>
        {!following && !keys && (
          <button type="button" className="phx-window-control" aria-label={isFolded ? t("workspace.unfold") : t("workspace.fold")}
            title={isFolded ? t("workspace.unfold") : t("workspace.fold")} data-help="help.fold" aria-expanded={!isFolded} onClick={toggleFold}>
            <Icon name={isFolded ? "folded" : "expand"} size={14} />
          </button>
        )}
        {/* Moving or sizing by keyboard, the title bar holds the hint in the title's place, beside the
            menu button that takes the keys and Close; the rest returns when it ends. */}
        {/* The live region is in the page before the hint arrives in it, so the hint is spoken. */}
        <span className={keys ? "phx-window-resize-hint phx-guide-keys-hint" : "sr-only"} role="status">
          {keys ? t(keys === "move" ? "workspace.moveHint" : "workspace.resizeHint") : ""}
        </span>
        {!keys && <><HistoryButtons guide={guide} /><h2 className="phx-guide-title">{t("guide.title")}</h2></>}
        {!following && (
          <div className="phx-window-controls">
            <MenuButton label={t("workspace.windowMenu")} help="help.guideMenu" icon={<Icon name="more" size={14} />} items={menu}
              className="phx-window-control" buttonRef={(el) => { menuButton.current = el; }} pressed={!!keys} onButtonKeyDown={keyStep}
              onButtonBlur={keys ? endKeys : undefined} />
            {!keys && (
              <button type="button" className="phx-window-control" aria-label={t("agentchat.popOut")} title={t("agentchat.popOut")} data-help="help.guidePopOut" onClick={popOut}>
                <Icon name="popOut" size={14} />
              </button>
            )}
            {!keys && (
              <button type="button" className="phx-window-control" aria-label={maximized ? t("agentchat.restore") : t("agentchat.maximize")}
                title={maximized ? t("agentchat.restore") : t("agentchat.maximize")} data-help="help.maximizeWindow" onClick={toggleMaximize}>
                <Icon name={maximized ? "restore" : "maximize"} size={14} />
              </button>
            )}
            <button type="button" className="phx-window-control" aria-label={t("common.close")} title={t("common.close")} data-help="help.closeGuide" onClick={onClose}>
              <Icon name="close" size={14} />
            </button>
          </div>
        )}
      </header>
      <div className="phx-guide-body" hidden={isFolded}>
        {popupBlocked && <p className="banner banner-error" role="alert">{t("agentchat.popOutBlocked")}</p>}
        <GuideBody guide={guide} />
      </div>
      {!isFolded && !maximized && RESIZE_EDGES.map((d) => <div key={d} className={`agentcli-resize agentcli-resize-${d}`} data-help="help.guideResize" onPointerDown={startResize(d)} />)}
    </section>
  );
}

/** The phone Guide, heading the workspace's stack; without `onClose` (during the wizard) it cannot be closed. */
export function PhoneGuide({ workspace, language, onClose, topicId = null, request = null, onRequestShown }: {
  workspace: string; language: string; onClose?: () => void; topicId?: string | null; request?: GuideRequest | null; onRequestShown?: () => void;
}) {
  const guide = useGuideTopic(workspace, null, language, topicId, request, onRequestShown);
  return (
    <section className="phx-phone-window phx-guide-phone" aria-label={t("guide.title")}>
      <header className="phx-phone-title">
        <HistoryButtons guide={guide} />
        <h2 className="phx-window-title-text">{t("guide.title")}</h2>
        {onClose && (
          <button type="button" className="phx-window-control phx-guide-phone-close" aria-label={t("common.close")} title={t("common.close")} onClick={onClose}>
            <Icon name="close" size={14} />
          </button>
        )}
      </header>
      <div className="phx-phone-body"><GuideBody guide={guide} /></div>
    </section>
  );
}
