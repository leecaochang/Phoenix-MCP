/**
 * The Guardrails window: every domain, area or integration with its devices and entities, each
 * with the five-button guardrail control. A row shows its own rule, or the rule it inherits and
 * where from. Rules apply to every access key; a change saves at once.
 */

import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../api";
import { ErrorMsg, Loading } from "../components/common";
import { FilterInput } from "../components/FilterInput";
import { matchesTreeSearch } from "../components/EntityTree";
import { RuleSelector } from "../components/RuleSelector";
import { compareStrings } from "../i18n/format";
import { t } from "../i18n";
import type { EffectiveRule, EntityInfo, EntityTree, RuleLevel, RuleMode, RulesResponse, RuleTable } from "../types";
import { Segmented } from "../ui/Segmented";
import { useStickyState } from "../utils/stickySelection";
import {
  EMPTY_RULES, RULE_LABEL_KEYS, deviceSteps, entitySteps, firstRule, inheritedText,
} from "../utils/guardrails";

type GroupBy = "domains" | "areas" | "integrations";

interface DeviceRow {
  id: string;
  name: string;
  parentId: string | null;
  areaId: string | null;
  platform: string | null;
  entities: string[];
}

interface Group {
  /** The level and id the group header sets, or null for a header with no rule of its own. */
  level: RuleLevel | null;
  key: string;
  label: string;
  devices: DeviceRow[];
  /** Entities shown straight under the group, with no device row above them. */
  entities: string[];
}

interface Model {
  entities: Record<string, EntityInfo>;
  devices: Record<string, DeviceRow>;
}

/** One flat view of the tree: every entity, and every device with all of its entities across domains. */
function flatten(tree: EntityTree): Model {
  const entities: Record<string, EntityInfo> = {};
  const devices: Record<string, DeviceRow> = {};
  for (const domain of Object.values(tree)) {
    Object.assign(entities, domain.entity_details);
    for (const device of Object.values(domain.devices)) {
      const row = devices[device.device_id] ??= {
        id: device.device_id, name: device.name, parentId: device.parent_device_id ?? null,
        areaId: device.area_id, platform: null, entities: [],
      };
      row.entities.push(...device.entities);
    }
  }
  for (const row of Object.values(devices)) {
    row.entities.sort((a, b) => compareStrings(entities[a]?.friendly_name ?? a, entities[b]?.friendly_name ?? b));
    row.platform = row.entities.map((id) => entities[id]?.platform).find(Boolean) ?? null;
  }
  return { entities, devices };
}

/** The groups for one way of grouping, sorted by label; a group with no rule of its own comes last. */
function buildGroups(model: Model, groupBy: GroupBy, names: Record<string, string>): Group[] {
  const groups = new Map<string, Group>();
  const group = (level: RuleLevel | null, key: string, label: string): Group =>
    groups.get(`${level}:${key}`) ?? groups.set(`${level}:${key}`, { level, key, label, devices: [], entities: [] }).get(`${level}:${key}`)!;
  const placed = new Set<string>();
  for (const device of Object.values(model.devices)) {
    if (groupBy === "areas" && device.areaId) {
      const area = model.entities[device.entities[0]]?.area_id === device.areaId
        ? model.entities[device.entities[0]]?.area_name : null;
      group("areas", device.areaId, area ?? device.areaId).devices.push(device);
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

function Row({ label, sublabel, level, ruleKey, own, inherited, describe, onChange, expanded, onToggle, children }: {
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
  children?: ReactNode;
}) {
  return (
    <>
      <div className="tree-node">
        {onToggle ? (
          <button type="button" className="tree-expand" tabIndex={-1} data-help="help.treeExpand" onClick={onToggle}
            aria-expanded={expanded} aria-label={expanded ? t("perms.treeCollapse", { name: label }) : t("perms.treeExpand", { name: label })}>
            <span className={`collapsible-chevron${expanded ? " open" : ""}`} aria-hidden="true" />
          </button>
        ) : <span className="tree-spacer" />}
        {onToggle ? (
          <button type="button" className="tree-name tree-cursor-pointer" data-help="help.treeExpand" onClick={onToggle} aria-expanded={expanded}>
            <span className="tree-friendly">{label}</span>
            {sublabel && <span className="tree-entity-id">{sublabel}</span>}
          </button>
        ) : (
          <span className="tree-name">
            <span className="tree-friendly">{label}</span>
            {sublabel && <span className="tree-entity-id">{sublabel}</span>}
          </span>
        )}
        {level && <RuleNote own={own} inherited={inherited} describe={describe} />}
        {level && (
          <RuleSelector value={own ?? null} label={t("rules.ruleFor", { name: label })}
            onChange={(mode) => onChange(level, ruleKey, mode)} />
        )}
      </div>
      {expanded && children && <div className="tree-children" role="group">{children}</div>}
    </>
  );
}

export function GuardrailsWindow() {
  const [tree, setTree] = useState<EntityTree | null>(null);
  const [rules, setRules] = useState<RulesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [groupBy, setGroupBy] = useStickyState<GroupBy>("guardrails-group", "domains");
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState<Set<string>>(new Set());

  const load = useCallback(async (force = false) => {
    try {
      const [entityTree, ruleList] = await Promise.all([api.getEntityTree(force), api.getRules()]);
      setTree(entityTree);
      setRules(ruleList);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("rules.loadFailed"));
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const model = useMemo(() => (tree ? flatten(tree) : null), [tree]);
  const table: RuleTable = rules?.rules ?? EMPTY_RULES;
  const unreadable = !!rules?.unreadable;
  const names = useMemo(() => rules?.integration_names ?? {}, [rules]);
  const groups = useMemo(() => (model ? buildGroups(model, groupBy, names) : []), [model, groupBy, names]);

  /** What people call the place a rule is set: a device's or area's name rather than its id. */
  const describe = useCallback((rule: EffectiveRule): string => {
    if (!rule.level || rule.level === "unreadable" || !rule.key) return "";
    const name = rule.level === "devices" ? model?.devices[rule.key]?.name
      : rule.level === "areas" ? Object.values(model?.entities ?? {}).find((e) => e.area_id === rule.key)?.area_name
        : rule.level === "integrations" ? names[rule.key]
          : rule.level === "entities" ? model?.entities[rule.key]?.friendly_name : rule.key;
    return name ?? rule.key;
  }, [model, names]);

  async function change(level: RuleLevel, key: string, mode: RuleMode | null) {
    if (!rules) return;
    const before = rules;
    const next = { ...rules.rules[level] };
    if (mode) next[key] = mode; else delete next[key];
    setRules({ ...rules, rules: { ...rules.rules, [level]: next } });
    setSaveError(null);
    try {
      if (mode) await api.setRule(level, key, mode); else await api.removeRule(level, key);
    } catch (e) {
      setRules(before);
      setSaveError(e instanceof Error ? e.message : t("rules.saveFailed"));
    }
  }

  if (error) return <ErrorMsg msg={error} />;
  if (!model || !rules) return <Loading />;

  const query = filter.trim();
  const entityMatches = (id: string) => !query || matchesTreeSearch(query, id, model.entities[id]?.friendly_name);
  const toggle = (id: string) => setOpen((prior) => {
    const nextOpen = new Set(prior);
    if (nextOpen.has(id)) nextOpen.delete(id); else nextOpen.add(id);
    return nextOpen;
  });

  const entityRow = (id: string) => {
    const entity = model.entities[id];
    if (!entityMatches(id)) return null;
    const device = entity?.device_id ? model.devices[entity.device_id] : undefined;
    const inherited = firstRule(table, entitySteps({
      entityId: id, deviceId: entity?.device_id, parentDeviceId: device?.parentId, areaId: entity?.area_id, platform: entity?.platform,
    }), unreadable);
    return (
      <Row key={id} label={entity?.friendly_name ?? id} sublabel={id} level="entities" ruleKey={id}
        own={table.entities[id]} inherited={inherited} describe={describe} onChange={change} />
    );
  };

  const deviceRow = (device: DeviceRow, groupId: string) => {
    const shown = device.entities.filter(entityMatches);
    const deviceHit = !!query && matchesTreeSearch(query, device.name);
    if (query && !deviceHit && shown.length === 0) return null;
    const id = `${groupId}/${device.id}`;
    const inherited = firstRule(table, deviceSteps({ parentDeviceId: device.parentId, areaId: device.areaId, platform: device.platform }), unreadable);
    return (
      <Row key={id} label={device.name} level="devices" ruleKey={device.id} own={table.devices[device.id]}
        inherited={inherited} describe={describe} onChange={change}
        expanded={open.has(id) || (!!query && shown.length > 0)} onToggle={() => toggle(id)}>
        {(deviceHit ? device.entities : shown).map(entityRow)}
      </Row>
    );
  };

  const rendered = groups.map((g) => {
    const id = `${g.level}:${g.key}`;
    const groupHit = !!query && matchesTreeSearch(query, g.label, g.key);
    const devices = g.devices.map((device) => deviceRow(device, id)).filter(Boolean);
    const entities = g.entities.filter(entityMatches);
    if (query && !groupHit && devices.length === 0 && entities.length === 0) return null;
    return (
      <div key={id} className="tree-domain-group">
        <Row label={g.label} sublabel={g.level === "integrations" ? g.key : undefined} level={g.level} ruleKey={g.key}
          own={g.level ? table[g.level][g.key] : undefined} inherited={firstRule(table, [], unreadable)} describe={describe}
          onChange={change} expanded={open.has(id) || (!!query && !groupHit)} onToggle={() => toggle(id)}>
          {devices}
          {(groupHit ? g.entities : entities).map(entityRow)}
        </Row>
      </div>
    );
  }).filter(Boolean);

  return (
    <div className="guardrails" data-guide="window.guardrails">
      {unreadable && <div className="banner banner-error" role="alert">{t("rules.unreadableBanner")}</div>}
      {saveError && <ErrorMsg msg={saveError} />}
      <div className="tree-filter">
        <span data-help="help.ruleGroupBy" data-guide="window.guardrails#group-by">
          <Segmented<GroupBy> label={t("rules.groupBy")} value={groupBy} onChange={setGroupBy} segments={[
            { value: "domains", label: t("rules.groupDomains") },
            { value: "areas", label: t("rules.groupAreas") },
            { value: "integrations", label: t("rules.groupIntegrations") },
          ]} />
        </span>
        <FilterInput onClear={() => setFilter("")} className="input" placeholder={t("rules.filterPlaceholder")}
          value={filter} onChange={(e) => setFilter(e.target.value)} aria-label={t("rules.filterAria")}
          data-help="help.ruleFilter" data-guide="window.guardrails#search" />
      </div>
      <div role="group" aria-label={t("rules.treeAria")} data-guide="window.guardrails#tree">{rendered}</div>
      <p className={rendered.length ? "sr-only" : "tree-empty"} role="status">{rendered.length ? "" : t("perms.filterEmpty")}</p>
    </div>
  );
}
