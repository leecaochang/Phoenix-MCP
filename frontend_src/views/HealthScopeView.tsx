/**
 * The Checkup Scope window: every area, label, integration, device and entity, each Included in scans or
 * Excluded from them. Excluding an item leaves out everything in it, so an item that goes with an excluded
 * one shows Excluded too, names what excludes it, and cannot be changed on its own.
 */

import { memo, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { api, currentHass } from "../api";
import { ErrorMsg, Loading, ResultCount } from "../components/common";
import { FilterInput } from "../components/FilterInput";
import { arrowKeys } from "../components/RuleSelector";
import { localeNumber, t, tn } from "../i18n";
import type { EntityTree, HealthExclusions } from "../types";
import { DisplayModeContext, showsIcon } from "../ui/ActionButton";
import { Icon, type IconName } from "../ui/Icon";
import { MenuButton, type MenuEntry } from "../ui/Menu";
import { ConfigTable, type Column } from "../ui/table/ConfigTable";
import { useRowLimit } from "../ui/table/rowLimit";
import { ShownRows } from "../ui/table/ShownRows";
import { SCOPE_KINDS, buildScope, isExcluded, isKind, rowsInView, scopeRows, type HomeDevice, type HomeRegistries, type ScopeKind, type ScopeModel, type ScopeRow, type ScopeView } from "../utils/health_scope";
import { useLatestRequest } from "../utils/latest_request";
import { matchesListSearch } from "../utils/list_search";

/** Rows listed at a time, before Load More. */
const SCOPE_PAGE = 100;
/** Fired with the saved exclusions, for every open Checkup Scope. */
const EXCLUSIONS_EVENT = "phx-health-exclusions-changed";

const KIND_TEXT: Record<ScopeKind, { one: string; many: string; all: string; help: string }> = {
  areas: { one: "health.excludeKindArea", many: "health.excludeAreas", all: "rules.allAreas", help: "help.healthScopeAreas" },
  labels: { one: "health.excludeKindLabel", many: "health.excludeLabels", all: "health.scopeAllLabels", help: "help.healthScopeLabels" },
  integrations: { one: "health.excludeKindIntegration", many: "health.excludeIntegrations", all: "rules.allIntegrations", help: "help.healthScopeIntegrations" },
  devices: { one: "health.excludeKindDevice", many: "health.excludeDevices", all: "health.scopeAllDevices", help: "help.healthScopeDevices" },
  entities: { one: "health.excludeKindEntity", many: "health.excludeEntities", all: "health.scopeAllEntities", help: "help.healthScopeEntities" },
};

type Caller = { callWS?: <T>(msg: object) => Promise<T>; areas?: HomeRegistries["areas"]; devices?: Record<string, HomeDevice> };

/** The home's items; null while they load. A registry that cannot be read leaves out only what it alone names. */
function useScopeModel(): ScopeModel | null {
  const [loaded, setLoaded] = useState<{ tree: EntityTree; home: HomeRegistries } | null>(null);
  useEffect(() => {
    let gone = false;
    const hass = currentHass() as Caller | null;
    const ask = async <T,>(msg: object, otherwise: T): Promise<T> => {
      try {
        return (await hass?.callWS?.<T>(msg)) ?? otherwise;
      } catch {
        return otherwise;
      }
    };
    void (async () => {
      const [tree, labels, entries] = await Promise.all([
        api.getEntityTree().catch((): EntityTree => ({})),
        ask<HomeRegistries["labels"]>({ type: "config/label_registry/list" }, []),
        ask<HomeRegistries["entries"]>({ type: "config_entries/get" }, []),
      ]);
      const manifests = await ask<{ domain: string; name: string }[]>(
        { type: "manifest/list", integrations: [...new Set(entries.map((entry) => entry.domain))] }, []);
      if (gone) return;
      setLoaded({ tree, home: {
        labels, entries, areas: hass?.areas ?? {}, devices: hass?.devices ?? {},
        integrationNames: Object.fromEntries(manifests.map((manifest) => [manifest.domain, manifest.name])),
      } });
    })();
    return () => { gone = true; };
  }, []);
  return useMemo(() => (loaded ? buildScope(loaded.tree, loaded.home) : null), [loaded]);
}

/**
 * The stored exclusions, and setting one item. A change shows at once and saves in turn: each save writes the
 * whole list, so one still waiting when a newer change is made is skipped.
 */
function useExclusions() {
  const [rules, setRules] = useState<HealthExclusions | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** What the list shows, and what the server is known to hold. */
  const shown = useRef<HealthExclusions | null>(null);
  const saved = useRef<HealthExclusions | null>(null);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const newest = useRef(0);
  const latest = useLatestRequest();
  useEffect(() => {
    const accept = (next: HealthExclusions) => { saved.current = next; shown.current = next; setRules(next); };
    const current = latest();
    api.getHealthExclusions().then((next) => { if (current()) accept(next); })
      .catch((e) => { if (current()) setError(e instanceof Error ? e.message : t("health.loadFailed")); });
    // A save writes the whole list, so the window's other copy takes what this one saved before it saves its own.
    const onSaved = (e: Event) => { latest(); accept((e as CustomEvent<HealthExclusions>).detail); };
    window.addEventListener(EXCLUSIONS_EVENT, onSaved);
    return () => window.removeEventListener(EXCLUSIONS_EVENT, onSaved);
  }, [latest]);

  const exclude = (kind: ScopeKind, id: string, excluded: boolean) => {
    if (!shown.current) return;
    const others = shown.current[kind].filter((item) => item !== id);
    const next = { ...shown.current, [kind]: excluded ? [...others, id] : others };
    shown.current = next;
    setRules(next);
    setError(null);
    const save = newest.current += 1;
    const announce = (detail: HealthExclusions) => window.dispatchEvent(new CustomEvent(EXCLUSIONS_EVENT, { detail }));
    queue.current = queue.current.then(async () => {
      if (save !== newest.current) return;
      try {
        const answer = await api.putHealthExclusions(next);
        saved.current = answer;
        if (save === newest.current) announce(answer);
      } catch (e) {
        if (save !== newest.current) return;
        setError(e instanceof Error ? e.message : t("health.actionFailed"));
        // The save may have reached the server before its answer was lost, so the list is read again.
        const held = await api.getHealthExclusions().catch(() => saved.current);
        if (held && save === newest.current) announce(held);
      }
    });
  };
  return { rules, error, exclude };
}

const CHOICES: { excluded: boolean; label: string; help: string; icon: IconName; tone: string }[] = [
  { excluded: false, label: "health.scopeIncluded", help: "help.healthScopeInclude", icon: "check", tone: "active-rule-allow" },
  { excluded: true, label: "health.scopeExcluded", help: "help.healthScopeExclude", icon: "denied", tone: "active-rule-hide" },
];

/** Included or Excluded, for one item. One Tab stop; the arrow keys move between the two, as in Guardrails. */
const ScopeSelector = memo(function ScopeSelector({ excluded, locked, label, onChange }: {
  excluded: boolean;
  /** Another item excludes this one, so its own choice would change nothing. */
  locked: boolean;
  /** Names the row it sets, such as "Scope for Garage". */
  label: string;
  onChange: (excluded: boolean) => void;
}) {
  const mode = useContext(DisplayModeContext);
  const iconsOnly = mode === "icons";
  return (
    <div className="perm-selector phx-scope-selector" role="group" aria-label={label} onKeyDown={arrowKeys}>
      {CHOICES.map((choice) => {
        const active = choice.excluded === excluded;
        const text = t(choice.label);
        return (
          <button key={choice.label} type="button" className={`perm-btn${active ? ` ${choice.tone}` : ""}`} title={text} data-help={choice.help}
            aria-label={t("common.labelValue", { label, value: text })} aria-pressed={active} tabIndex={active ? 0 : -1} disabled={locked}
            onClick={() => { if (!active) onChange(choice.excluded); }}>
            {showsIcon(mode) && <Icon name={choice.icon} size={14} />}
            {!iconsOnly && <span>{text}</span>}
          </button>
        );
      })}
    </div>
  );
});

/**
 * Filter, as the Guardrails window has it: a menu choosing what the list shows, then a list beside it narrowing
 * one kind to one of its items. All, Included and Excluded have nothing to narrow, so there the list only says
 * which of them is on.
 */
function ScopeFilter({ view, chosen, model, excludedCount, onView, onChosen }: {
  view: ScopeView;
  chosen: string;
  model: ScopeModel;
  excludedCount: number;
  onView: (view: ScopeView) => void;
  onChosen: (id: string) => void;
}) {
  const displayMode = useContext(DisplayModeContext);
  const iconsOnly = displayMode === "icons";
  const valueSelect = useRef<HTMLSelectElement | null>(null);
  // Choosing a kind moves focus on to its list, beside the menu.
  const focusValue = useRef(false);
  useEffect(() => {
    if (!focusValue.current) return;
    focusValue.current = false;
    valueSelect.current?.focus();
  }, [view]);
  const choose = (next: ScopeView) => {
    if (next !== view) focusValue.current = isKind(next);
    onView(next);
  };
  const counted = (label: string) => (excludedCount ? `${label} (${localeNumber(excludedCount)})` : label);
  const items: MenuEntry[] = [
    { id: "all", label: t("health.excludeAll"), help: t("help.healthScopeAll"), checked: view === "all", onSelect: () => choose("all") },
    { id: "included", label: t("health.scopeIncluded"), help: t("help.healthScopeIncluded"), checked: view === "included", onSelect: () => choose("included") },
    { id: "excluded", label: counted(t("health.scopeExcluded")), help: t("help.healthScopeExcluded"), checked: view === "excluded", onSelect: () => choose("excluded") },
    "separator",
    ...SCOPE_KINDS.map((kind): MenuEntry => ({
      id: kind, label: t(KIND_TEXT[kind].many), help: t(KIND_TEXT[kind].help), checked: view === kind, onSelect: () => choose(kind),
    })),
  ];
  const narrows = isKind(view);
  const everything = narrows ? t(KIND_TEXT[view].all)
    : view === "all" ? t("health.scopeAllItems") : view === "included" ? t("health.scopeIncludedItems") : counted(t("health.scopeExcludedItems"));
  const choices = !narrows ? [] : view === "entities" ? model.domains.map((domain) => ({ id: domain.id, name: domain.id, count: domain.count }))
    : model.items.filter((item) => item.kind === view).map((item) => ({ id: item.id, name: item.name, count: model.entityCounts.get(item.key) ?? 0 }));
  return (
    <span className="tree-select-by" data-guide="window.healthScope#filter">
      <MenuButton label={t("selectBy.menu")} help="help.healthExcludeKind" icon={showsIcon(displayMode) ? <Icon name="filter" size={16} /> : null} items={items}
        pressed={view !== "all"} className={`btn btn-ghost btn-sm phx-action${iconsOnly ? " is-icon-only" : ""}`}>
        {!iconsOnly && <span>{t("selectBy.menu")}</span>}
      </MenuButton>
      <select ref={valueSelect} className="input input-auto tree-filter-select" data-help="help.healthScopeValue" disabled={!narrows}
        aria-label={everything} value={chosen} onChange={(e) => onChosen(e.target.value)}>
        <option value="">{everything}</option>
        {choices.map((item) => <option key={item.id} value={item.id}>{item.name} ({tn("selectBy.entities", item.count)})</option>)}
      </select>
    </span>
  );
}

const BY_NAME = { column: "name", dir: "asc" } as const;
/** One item and what it holds: the item, then its devices, then their entities. */
const BY_TYPE = { column: "type", dir: "asc" } as const;
/** Excluded items before those that only go with them. */
const BY_SCOPE = { column: "scope", dir: "asc" } as const;
const THEN_BY = ["name"] as const;

/** A cell's padding on both sides, and the list's scrollbar. */
const CELL_PADDING = 22;
const SCROLLBAR = 18;
/** The buttons' width until they are measured; their words differ with the language. */
const BUTTONS_WIDTH = 180;
const NAME_MIN = 120;
const NAME_MAX = 420;

/**
 * The columns' widest, measured from the window: Scope is as wide as its buttons, and Name takes at most what they
 * leave, so the buttons stay in view however narrow the window is. `drawn` is whether the list has replaced Loading.
 */
function useColumnWidths(drawn: boolean): { box: RefObject<HTMLDivElement | null>; name: number; scope: number } {
  const box = useRef<HTMLDivElement | null>(null);
  const [widths, setWidths] = useState({ name: NAME_MAX, scope: BUTTONS_WIDTH + CELL_PADDING });
  const measure = useCallback(() => {
    const room = box.current?.clientWidth ?? 0;
    if (!room) return;
    const style = getComputedStyle(box.current!);
    const inside = room - (parseFloat(style.paddingLeft) || 0) - (parseFloat(style.paddingRight) || 0);
    setWidths((prior) => {
      // With no rows to measure, the buttons keep the width they had.
      const buttons = box.current?.querySelector<HTMLElement>(".phx-scope-selector")?.offsetWidth;
      const scope = buttons ? buttons + CELL_PADDING : prior.scope;
      const name = Math.floor(Math.max(NAME_MIN, Math.min(NAME_MAX, inside - scope - SCROLLBAR)));
      return prior.name === name && prior.scope === scope ? prior : { name, scope };
    });
  }, []);
  // After every render too: a new language changes the buttons without resizing the window.
  useLayoutEffect(measure);
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(box.current);
    return () => observer.disconnect();
  }, [drawn, measure]);
  return { box, ...widths };
}

export function HealthScopeWindow() {
  const model = useScopeModel();
  const { rules, error, exclude } = useExclusions();
  const widths = useColumnWidths(!!model && !!rules);
  const [view, setView] = useState<ScopeView>("all");
  const [chosen, setChosen] = useState("");
  const [search, setSearch] = useState("");
  // A new filter or search starts again from the first page.
  const rowLimit = useRowLimit(SCOPE_PAGE);
  const resetRows = rowLimit.reset;
  useEffect(() => { resetRows(); }, [view, chosen, search, resetRows]);
  const all = useMemo(() => (model && rules ? scopeRows(model, rules) : []), [model, rules]);
  const rows = useMemo(() => rowsInView(all, view, chosen).filter((row) => matchesListSearch(`${row.name} ${row.id}`, search)),
    [all, view, chosen, search]);
  if (error && !rules) return <ErrorMsg msg={error} />;
  if (!rules || !model) return <Loading />;

  const typeOf = (row: ScopeRow) => t(KIND_TEXT[row.kind].one);
  // The name over what it is and its ID, as in Your Guardrails. An area's, label's or device's ID says nothing to a reader.
  const detailOf = (row: ScopeRow) => ((row.kind === "entities" || row.kind === "integrations") && row.name !== row.id ? `${typeOf(row)} · ${row.id}` : typeOf(row));
  const columns: Column<ScopeRow>[] = [
    { id: "type", label: t("perms.colType"), width: 90, hidden: true, sortValue: (row) => SCOPE_KINDS.indexOf(row.kind), cell: typeOf },
    { id: "name", label: t("perms.colName"), width: 220, maxWidth: widths.name, sortValue: (row) => row.name,
      title: (row) => (row.name !== row.id ? `${row.name} (${row.id})` : row.id),
      cell: (row) => (
        <span className="rule-list-name">
          <span className="tree-friendly">{row.name}</span>
          <span className="tree-entity-id">{detailOf(row)}</span>
        </span>
      ) },
    { id: "scope", label: t("health.colScope"), width: 202, maxWidth: widths.scope, sortValue: (row) => (row.own ? 0 : row.by !== null ? 1 : 2),
      cell: (row) => (
        <span className="phx-scope-cell" onKeyDown={(e) => e.stopPropagation()}>
          <ScopeSelector excluded={isExcluded(row)} locked={!row.own && row.by !== null} label={t("health.scopeFor", { name: row.name })}
            onChange={(excluded) => exclude(row.kind, row.id, excluded)} />
          {row.by !== null && <span className="tree-effective" title={t("health.scopeExcludedWith", { name: row.by })}>{t("health.scopeExcludedWith", { name: row.by })}</span>}
        </span>
      ) },
  ];
  return (
    <div ref={widths.box} className="phx-list-view phx-health-scope" data-guide="window.healthScope">
      <div className="tree-filter">
        <ScopeFilter view={view} chosen={chosen} model={model} excludedCount={all.filter(isExcluded).length}
          onView={(next) => { setView(next); setChosen(""); }} onChosen={setChosen} />
        <FilterInput onClear={() => setSearch("")} type="search" className="input" value={search} onChange={(e) => setSearch(e.target.value)}
          placeholder={t("health.scopeSearch")} aria-label={t("health.scopeSearch")} data-help="help.healthExcludeSearch" />
      </div>
      {error && <ErrorMsg msg={error} />}
      <ConfigTable
        id="healthScope"
        label={t("health.scopeTitle")}
        defaultSort={view === "excluded" ? BY_SCOPE : chosen && view !== "entities" ? BY_TYPE : BY_NAME}
        thenBy={THEN_BY}
        columns={columns}
        rows={rows}
        maxRows={rowLimit.limit}
        rowKey={(row) => row.key}
        empty={t("health.excludeNone")}
      />
      <ResultCount count={rows.length} query={`${view}|${chosen}|${search}`} />
      <ShownRows count={rows.length} rowLimit={rowLimit} always />
    </div>
  );
}
