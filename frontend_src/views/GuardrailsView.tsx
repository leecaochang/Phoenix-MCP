/**
 * The Guardrails window: every domain, area or integration with its devices and entities, each
 * with the five-button guardrail control. A row shows its own rule, or the rule it inherits and
 * where from. Rules apply to every access key; a change saves at once.
 */

import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ErrorMsg, Loading } from "../components/common";
import { FilterInput } from "../components/FilterInput";
import { matchesTreeSearch } from "../components/EntityTree";
import { RuleSelector, RulesLockedContext } from "../components/RuleSelector";
import { compareStrings } from "../i18n/format";
import { t, tn } from "../i18n";
import { GuardrailsDataProvider, useGuardrailsData, type DeviceRow, type GuardrailsData, type Model } from "../shell/guardrails";
import type { EffectiveRule, RuleLevel, RuleMode, RuleTable } from "../types";
import { DisplayModeContext, showsIcon } from "../ui/ActionButton";
import { Icon } from "../ui/Icon";
import { MenuButton, type MenuEntry } from "../ui/Menu";
import { useStickyState } from "../utils/stickySelection";
import { RULE_LABEL_KEYS, deviceSteps, firstRule, inheritedEntityRule, inheritedText } from "../utils/guardrails";

type GroupBy = "domains" | "areas" | "integrations";

interface Group {
  /** The level and id the group header sets, or null for a header with no rule of its own. */
  level: RuleLevel | null;
  key: string;
  label: string;
  devices: DeviceRow[];
  /** Entities shown straight under the group, with no device row above them. */
  entities: string[];
  /** A guardrail set on a domain, area or integration that nothing in the list belongs to. */
  empty?: boolean;
}

/** The groups for one way of grouping, sorted by label; a group with no rule of its own comes last. */
function buildGroups(model: Model, groupBy: GroupBy, names: Record<string, string>, table: RuleTable,
  nameOf: (level: RuleLevel, key: string) => string): Group[] {
  const groups = new Map<string, Group>();
  const group = (level: RuleLevel | null, key: string, label: string): Group =>
    groups.get(`${level}:${key}`) ?? groups.set(`${level}:${key}`, { level, key, label, devices: [], entities: [] }).get(`${level}:${key}`)!;
  const placed = new Set<string>();
  for (const device of Object.values(model.devices)) {
    if (groupBy === "areas" && device.areaId) {
      group("areas", device.areaId, device.areaName ?? device.areaId).devices.push(device);
      device.entities.filter((id) => model.entities[id]?.area_id === device.areaId).forEach((id) => placed.add(id));
    } else if (groupBy === "integrations" && device.platform) {
      group("integrations", device.platform, names[device.platform] ?? device.platform).devices.push(device);
      device.entities.forEach((id) => placed.add(id));
    }
  }
  for (const [id, entity] of Object.entries(model.entities)) {
    if (groupBy === "domains") {
      const domain = id.split(".", 1)[0];
      const g = group("domains", domain, domain);
      if (!entity.device_id) g.entities.push(id);
      continue;
    }
    if (placed.has(id)) continue;
    if (groupBy === "areas") {
      if (entity.area_id) group("areas", entity.area_id, entity.area_name ?? entity.area_id).entities.push(id);
      else group(null, "none", t("rules.noArea")).entities.push(id);
    } else if (entity.platform) {
      group("integrations", entity.platform, names[entity.platform] ?? entity.platform).entities.push(id);
    } else {
      group(null, "none", t("rules.noIntegration")).entities.push(id);
    }
  }
  if (groupBy === "domains") {
    for (const device of Object.values(model.devices)) {
      for (const domain of new Set(device.entities.map((id) => id.split(".", 1)[0]))) {
        group("domains", domain, domain).devices.push({
          ...device, entities: device.entities.filter((id) => id.startsWith(`${domain}.`)),
        });
      }
    }
  }
  // A guardrail on a domain, area or integration nothing listed belongs to still gets its row, so it
  // can be found, shown from Your Guardrails, and changed.
  for (const key of Object.keys(table[groupBy])) {
    if (!groups.has(`${groupBy}:${key}`)) groups.set(`${groupBy}:${key}`, {
      level: groupBy, key, label: groupBy === "integrations" ? names[key] ?? key : nameOf(groupBy, key),
      devices: [], entities: [], empty: true,
    });
  }
  const sort = (a: DeviceRow, b: DeviceRow) => compareStrings(a.name, b.name);
  const list = [...groups.values()];
  for (const g of list) {
    g.devices.sort(sort);
    g.entities.sort((a, b) => compareStrings(model.entities[a]?.friendly_name ?? a, model.entities[b]?.friendly_name ?? b));
  }
  return list.sort((a, b) => Number(a.level === null) - Number(b.level === null) || compareStrings(a.label, b.label));
}

/** "Inherits Confirm from the lock domain", or the row's own rule in words. */
function RuleNote({ own, inherited, describe }: { own: RuleMode | undefined; inherited: EffectiveRule; describe: (rule: EffectiveRule) => string }) {
  if (own) return <span className={`tree-effective rule-note rule-note-${own}`}>{t(RULE_LABEL_KEYS[own])}</span>;
  return <span className={`tree-effective rule-note rule-note-${inherited.mode} rule-note-inherited`}>{inheritedText(t, inherited, describe(inherited))}</span>;
}

function Row({ label, sublabel, level, ruleKey, own, inherited, describe, onChange, expanded, onToggle, selected, onSelect, children }: {
  label: string;
  sublabel?: string;
  level: RuleLevel | null;
  ruleKey: string;
  own: RuleMode | undefined;
  inherited: EffectiveRule;
  describe: (rule: EffectiveRule) => string;
  onChange: (level: RuleLevel, key: string, mode: RuleMode | null) => void;
  expanded?: boolean;
  onToggle?: () => void;
  /** Whether this is the row last chosen, which wears the same border as in the Permissions Tree. */
  selected?: boolean;
  onSelect?: () => void;
  children?: ReactNode;
}) {
  // Choosing a row's name chooses the row, and opens or closes it when it holds others.
  const choose = () => { onSelect?.(); onToggle?.(); };
  return (
    <>
      <div className={`tree-node${selected ? " tree-node-revealed" : ""}`} data-rule-row={level ? `${level}:${ruleKey}` : undefined}>
        {onToggle ? (
          <button type="button" className="tree-expand" tabIndex={-1} data-help="help.treeExpand" onClick={onToggle}
            aria-expanded={expanded} aria-label={expanded ? t("perms.treeCollapse", { name: label }) : t("perms.treeExpand", { name: label })}>
            <span className={`collapsible-chevron${expanded ? " open" : ""}`} aria-hidden="true" />
          </button>
        ) : <span className="tree-spacer" />}
        {onToggle ? (
          <button type="button" className="tree-name tree-cursor-pointer" data-help="help.treeExpand" onClick={choose} aria-expanded={expanded}>
            <span className="tree-friendly">{label}</span>
            {sublabel && <span className="tree-entity-id">{sublabel}</span>}
          </button>
        ) : (
          <span className="tree-name tree-cursor-pointer" onClick={choose}>
            <span className="tree-friendly">{label}</span>
            {sublabel && <span className="tree-entity-id">{sublabel}</span>}
          </span>
        )}
        {level && <RuleNote own={own} inherited={inherited} describe={describe} />}
        {level && (
          <RuleSelector value={own ?? null} label={t("rules.ruleFor", { name: label })}
            onChange={(mode) => { onSelect?.(); onChange(level, ruleKey, mode); }} />
        )}
      </div>
      {expanded && children && <div className="tree-children" role="group">{children}</div>}
    </>
  );
}

/** How many entities a group covers, for the Filter list's counts. */
const groupSize = (g: Group) => g.entities.length + g.devices.reduce((n, d) => n + d.entities.length, 0);

const ALL_KEYS: Record<GroupBy, string> = { domains: "rules.allDomains", areas: "rules.allAreas", integrations: "rules.allIntegrations" };

/**
 * Filter, as the Permissions Tree has it: a menu choosing how the list is grouped (domain, area or
 * integration), then a list beside it narrowing the list to one of those groups. Reset goes back to
 * every domain. Grouping never changes a guardrail, and every group header keeps its own control.
 */
function GuardrailsSelectBy({ groupBy, only, groups, onGroupBy, onOnly }: {
  groupBy: GroupBy;
  only: string;
  groups: Group[];
  onGroupBy: (groupBy: GroupBy) => void;
  onOnly: (key: string) => void;
}) {
  const displayMode = useContext(DisplayModeContext);
  const iconsOnly = displayMode === "icons";
  const valueSelect = useRef<HTMLSelectElement | null>(null);
  // Choosing a grouping moves focus on to its list, beside the menu.
  const focusValue = useRef(false);
  useEffect(() => {
    if (!focusValue.current) return;
    focusValue.current = false;
    valueSelect.current?.focus();
  }, [groupBy]);
  const choose = (next: GroupBy) => {
    if (next !== groupBy) focusValue.current = true;
    onGroupBy(next);
    onOnly("");
  };
  const items: MenuEntry[] = [
    { id: "reset", label: t("selectBy.reset"), help: t("help.ruleSelectByReset"), disabled: groupBy === "domains" && !only,
      onSelect: () => { onGroupBy("domains"); onOnly(""); } },
    "separator",
    { id: "domains", label: t("perms.typeDomain"), help: t("help.ruleSelectByDomain"), checked: groupBy === "domains", onSelect: () => choose("domains") },
    { id: "areas", label: t("selectBy.area"), help: t("help.ruleSelectByArea"), checked: groupBy === "areas", onSelect: () => choose("areas") },
    { id: "integrations", label: t("selectBy.integration"), help: t("help.ruleSelectByIntegration"), checked: groupBy === "integrations", onSelect: () => choose("integrations") },
  ];
  // Only groups that can carry a guardrail are offered; No Area and No Integration stay in the full list.
  const choices = groups.filter((g) => g.level !== null);
  return (
    <span className="tree-select-by" data-guide="window.guardrails#group-by">
      <MenuButton label={t("selectBy.menu")} help="help.ruleSelectBy" icon={showsIcon(displayMode) ? <Icon name="filter" size={16} /> : null} items={items}
        pressed={!!only} className={`btn btn-ghost btn-sm phx-action${iconsOnly ? " is-icon-only" : ""}`}>
        {!iconsOnly && <span>{t("selectBy.menu")}</span>}
      </MenuButton>
      <select ref={valueSelect} className="input input-auto tree-filter-select" data-help="help.ruleSelectByValue"
        aria-label={t(ALL_KEYS[groupBy])} value={only} onChange={(e) => onOnly(e.target.value)}>
        <option value="">{t(ALL_KEYS[groupBy])}</option>
        {choices.map((g) => <option key={g.key} value={g.key}>{g.label} ({tn("selectBy.entities", groupSize(g))})</option>)}
      </select>
    </span>
  );
}

/** The level a revealed target is grouped under, so its own row is on screen. */
const GROUP_FOR: Partial<Record<RuleLevel, GroupBy>> = { domains: "domains", areas: "areas", integrations: "integrations" };

export function GuardrailsWindow() {
  const shared = useGuardrailsData();
  if (shared) return <GuardrailsTree data={shared} />;
  // Outside the shell, such as in a test, the window keeps its own copy.
  return <GuardrailsDataProvider><OwnData /></GuardrailsDataProvider>;
}

function OwnData() {
  const data = useGuardrailsData();
  return data ? <GuardrailsTree data={data} /> : null;
}

function GuardrailsTree({ data }: { data: GuardrailsData }) {
  const { model, rules, table, names, unreadable, error, saveError, change, describe, nameOf, revealed } = data;
  const [groupBy, setGroupBy] = useStickyState<GroupBy>("guardrails-group", "domains");
  const [only, setOnly] = useState("");
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const groups = useMemo(() => (model ? buildGroups(model, groupBy, names, table, nameOf) : []),
    [model, groupBy, names, table, nameOf]);

  // A guardrail chosen in the list: group so its row exists, filter to it, then bring it into view.
  const scrollTo = useRef<string | null>(null);
  // Read through a ref: names load again with every change to the guardrails, which must not show the target again.
  const nameOfRef = useRef(nameOf);
  nameOfRef.current = nameOf;
  useEffect(() => {
    if (!revealed) return;
    const grouping = GROUP_FOR[revealed.level];
    // A group is its own row: show only it, unfolded, so what it covers shows too.
    if (grouping) {
      setGroupBy(grouping);
      setOnly(revealed.key);
      setFilter("");
      setOpen((prior) => new Set(prior).add(`${revealed.level}:${revealed.key}`));
    } else {
      setOnly("");
      setFilter(revealed.level === "entities" ? revealed.key : nameOfRef.current(revealed.level, revealed.key));
    }
    setSelected(`${revealed.level}:${revealed.key}`);
    scrollTo.current = `${revealed.level}:${revealed.key}`;
  }, [revealed, setGroupBy]);
  // A chosen group that no longer exists (its last entity moved) shows the whole list again.
  useEffect(() => {
    if (only && model && !groups.some((g) => g.key === only)) setOnly("");
  }, [only, groups, model]);
  useEffect(() => {
    const target = scrollTo.current;
    if (!target) return;
    const row = root.current?.querySelector<HTMLElement>(`[data-rule-row="${CSS.escape(target)}"]`);
    if (!row) return;
    scrollTo.current = null;
    row.scrollIntoView?.({ block: "nearest" });
    row.querySelector<HTMLButtonElement>("button.perm-btn[tabindex='0']")?.focus({ preventScroll: true });
  });

  if (error) return <ErrorMsg msg={error} />;
  if (!model || !rules) return <Loading />;

  const query = filter.trim();
  const entityMatches = (id: string) => !query || matchesTreeSearch(query, id, model.entities[id]?.friendly_name);
  const toggle = (id: string) => setOpen((prior) => {
    const nextOpen = new Set(prior);
    if (nextOpen.has(id)) nextOpen.delete(id); else nextOpen.add(id);
    return nextOpen;
  });

  const entityRow = (id: string, all = false) => {
    const entity = model.entities[id];
    if (!all && !entityMatches(id)) return null;
    const inherited = inheritedEntityRule(table, { ...entity, entity_id: id },
      (deviceId) => model.devices[deviceId]?.parentId, unreadable);
    return (
      <Row key={id} label={entity?.friendly_name ?? id} sublabel={id} level="entities" ruleKey={id}
        own={table.entities[id]} inherited={inherited} describe={describe} onChange={change}
        selected={selected === `entities:${id}`} onSelect={() => setSelected(`entities:${id}`)} />
    );
  };

  // Within a group the filter matched, every device shows, as every entity already does.
  const deviceRow = (device: DeviceRow, groupId: string, groupHit = false) => {
    const shown = groupHit ? device.entities : device.entities.filter(entityMatches);
    const deviceHit = !!query && (groupHit || matchesTreeSearch(query, device.name));
    if (query && !deviceHit && shown.length === 0) return null;
    const id = `${groupId}/${device.id}`;
    const inherited = firstRule(table, deviceSteps({ parentDeviceId: device.parentId, areaId: device.areaId, platform: device.platform }), unreadable);
    return (
      <Row key={id} label={device.name} level="devices" ruleKey={device.id} own={table.devices[device.id]}
        inherited={inherited} describe={describe} onChange={change}
        selected={selected === `devices:${device.id}`} onSelect={() => setSelected(`devices:${device.id}`)}
        expanded={open.has(id) || (!!query && shown.length > 0)} onToggle={() => toggle(id)}>
        {(deviceHit ? device.entities : shown).map((id) => entityRow(id, deviceHit))}
      </Row>
    );
  };

  const rendered = groups.filter((g) => !only || g.key === only).map((g) => {
    const id = `${g.level}:${g.key}`;
    const groupHit = !!query && matchesTreeSearch(query, g.label, g.key);
    const devices = g.devices.map((device) => deviceRow(device, id, groupHit)).filter(Boolean);
    const entities = g.entities.filter(entityMatches);
    if (query && !groupHit && devices.length === 0 && entities.length === 0) return null;
    return (
      <div key={id} className="tree-domain-group">
        <Row label={g.label} sublabel={g.empty ? t("rules.groupEmpty") : g.level === "integrations" ? g.key : undefined}
          level={g.level} ruleKey={g.key}
          own={g.level ? table[g.level][g.key] : undefined} inherited={firstRule(table, [], unreadable)} describe={describe}
          onChange={change} expanded={open.has(id) || (!!query && !groupHit)} onToggle={g.empty ? undefined : () => toggle(id)}
          selected={!!g.level && selected === id} onSelect={g.level ? () => setSelected(id) : undefined}>
          {devices}
          {(groupHit ? g.entities : entities).map((id) => entityRow(id, groupHit))}
        </Row>
      </div>
    );
  }).filter(Boolean);

  return (
    <RulesLockedContext.Provider value={unreadable}>
    <div className="guardrails phx-window-pad" data-guide="window.guardrails" ref={root}>
      {unreadable && <div className="banner banner-error" role="alert">{t("rules.unreadableBanner")}</div>}
      {saveError && <ErrorMsg msg={saveError} />}
      <div className="tree-filter">
        <GuardrailsSelectBy groupBy={groupBy} only={only} groups={groups} onGroupBy={setGroupBy} onOnly={setOnly} />
        <FilterInput onClear={() => setFilter("")} className="input" placeholder={t("rules.filterPlaceholder")}
          value={filter} onChange={(e) => setFilter(e.target.value)} aria-label={t("rules.filterAria")}
          data-help="help.ruleFilter" data-guide="window.guardrails#search" />
      </div>
      <div role="group" aria-label={t("rules.treeAria")} data-guide="window.guardrails#tree">{rendered}</div>
      <p className={rendered.length ? "sr-only" : "tree-empty"} role="status">{rendered.length ? "" : t("perms.filterEmpty")}</p>
    </div>
    </RulesLockedContext.Provider>
  );
}
