/**
 * What Checkup Scope lists, and what each item is part of. Excluding an area, label, integration or hub also
 * leaves out everything in it, as health/context.py decides it: a device goes with its area, labels and
 * integrations, with the device it is part of, and with every hub it connects through; an entity goes with its
 * device and with its own area, labels and integration.
 */

import { compareStrings } from "../i18n/format";
import type { EntityTree, HealthExclusions } from "../types";

export type ScopeKind = keyof HealthExclusions;
/** Widest first: the order the kinds list in. */
export const SCOPE_KINDS: readonly ScopeKind[] = ["areas", "labels", "integrations", "devices", "entities"];

/** Home Assistant's own device, as its frontend holds it. */
export interface HomeDevice {
  name?: string | null;
  name_by_user?: string | null;
  area_id?: string | null;
  labels?: string[];
  config_entries?: string[];
  parent_device_id?: string | null;
  via_device_id?: string | null;
}

/** The registries the entity tree does not carry. */
export interface HomeRegistries {
  areas: Record<string, { name?: string }>;
  devices: Record<string, HomeDevice>;
  labels: { label_id: string; name: string }[];
  entries: { entry_id: string; domain: string }[];
  /** Integration domain to the name people know it by. */
  integrationNames: Record<string, string>;
}

export interface ScopeItem {
  /** `<kind>:<id>`, unique across the kinds. */
  key: string;
  kind: ScopeKind;
  id: string;
  name: string;
  /** Keys of the other items that leave this one out when they are excluded, nearest first. */
  within: readonly string[];
}

export interface ScopeModel {
  items: ScopeItem[];
  byKey: ReadonlyMap<string, ScopeItem>;
  /** How many entities each item holds, by its key; none for an item that holds none. */
  entityCounts: ReadonlyMap<string, number>;
  /** Every entity domain, with how many entities it has. */
  domains: { id: string; count: number }[];
}

export const scopeKey = (kind: ScopeKind, id: string): string => `${kind}:${id}`;
const domainOf = (entityId: string): string => entityId.split(".", 1)[0];

export function buildScope(tree: EntityTree, home: HomeRegistries): ScopeModel {
  const entryDomain = new Map(home.entries.map((entry) => [entry.entry_id, entry.domain]));
  const items: ScopeItem[] = [];
  const add = (kind: ScopeKind, id: string, name: string | null | undefined, within: readonly string[] = []) => {
    items.push({ key: scopeKey(kind, id), kind, id, name: name || id, within });
  };
  const treeDevices = new Map(Object.values(tree).flatMap((domain) => Object.values(domain.devices)).map((row) => [row.device_id, row]));

  const areas = new Map(Object.entries(home.areas).map(([id, area]) => [id, area.name || id]));
  const labels = new Map(home.labels.map((label) => [label.label_id, label.name]));
  for (const row of treeDevices.values()) if (row.area_id && !areas.has(row.area_id)) areas.set(row.area_id, row.area_name || row.area_id);
  for (const domain of Object.values(tree)) {
    for (const entity of Object.values(domain.entity_details)) {
      if (entity.area_id && !areas.has(entity.area_id)) areas.set(entity.area_id, entity.area_name || entity.area_id);
      for (const label of entity.labels) if (!labels.has(label.id)) labels.set(label.id, label.name);
    }
  }
  for (const [id, name] of areas) add("areas", id, name);
  for (const [id, name] of labels) add("labels", id, name);
  for (const id of new Set(home.entries.map((entry) => entry.domain))) add("integrations", id, home.integrationNames[id]);

  // A device's own area, labels and integrations, then each device above it with its own, however far up.
  const aboveDevice = new Map<string, string[]>();
  const above = (deviceId: string): string[] => {
    const known = aboveDevice.get(deviceId);
    if (known) return known;
    const out = new Set<string>();
    const seen = new Set<string>();
    const waiting = [deviceId];
    for (let id = waiting.shift(); id !== undefined; id = waiting.shift()) {
      if (seen.has(id)) continue;
      seen.add(id);
      const live = home.devices[id];
      const row = treeDevices.get(id);
      if (id !== deviceId) out.add(scopeKey("devices", id));
      const area = live?.area_id ?? row?.area_id;
      if (area) out.add(scopeKey("areas", area));
      for (const label of live?.labels ?? []) out.add(scopeKey("labels", label));
      for (const entry of live?.config_entries ?? []) {
        const domain = entryDomain.get(entry);
        if (domain) out.add(scopeKey("integrations", domain));
      }
      for (const next of [live?.parent_device_id ?? row?.parent_device_id, live?.via_device_id]) if (next) waiting.push(next);
    }
    const list = [...out];
    aboveDevice.set(deviceId, list);
    return list;
  };
  for (const row of treeDevices.values()) add("devices", row.device_id, row.name, above(row.device_id));

  const entityCounts = new Map<string, number>();
  const domains = new Map<string, number>();
  for (const domain of Object.values(tree)) {
    for (const entity of Object.values(domain.entity_details)) {
      const within = new Set<string>();
      if (entity.device_id) within.add(scopeKey("devices", entity.device_id));
      if (entity.area_id) within.add(scopeKey("areas", entity.area_id));
      for (const label of entity.labels) within.add(scopeKey("labels", label.id));
      if (entity.platform) within.add(scopeKey("integrations", entity.platform));
      if (entity.device_id) for (const key of above(entity.device_id)) within.add(key);
      add("entities", entity.entity_id, entity.friendly_name, [...within]);
      for (const key of within) entityCounts.set(key, (entityCounts.get(key) ?? 0) + 1);
      const name = domainOf(entity.entity_id);
      domains.set(name, (domains.get(name) ?? 0) + 1);
    }
  }
  items.sort((a, b) => compareStrings(a.name, b.name));
  return {
    items, entityCounts, byKey: new Map(items.map((item) => [item.key, item])),
    domains: [...domains].map(([id, count]) => ({ id, count })).sort((a, b) => compareStrings(a.id, b.id)),
  };
}

/** One row of the list: the item, whether it is excluded itself, and the other excluded item it goes with. */
export interface ScopeRow extends ScopeItem {
  own: boolean;
  by: string | null;
}

/**
 * Every item with where it stands. An excluded item the home no longer lists (a deleted device, a disabled
 * entity) keeps its row under its ID, so it can still be included again.
 */
export function scopeRows(model: ScopeModel, rules: HealthExclusions): ScopeRow[] {
  const excluded = new Set(SCOPE_KINDS.flatMap((kind) => rules[kind].map((id) => scopeKey(kind, id))));
  const rows = model.items.map((item): ScopeRow => {
    const by = item.within.find((key) => excluded.has(key));
    return { ...item, own: excluded.has(item.key), by: by === undefined ? null : model.byKey.get(by)?.name ?? by.slice(by.indexOf(":") + 1) };
  });
  for (const kind of SCOPE_KINDS) {
    for (const id of rules[kind]) {
      const key = scopeKey(kind, id);
      if (!model.byKey.has(key)) rows.push({ key, kind, id, name: id, within: [], own: true, by: null });
    }
  }
  return rows;
}

export const isExcluded = (row: ScopeRow): boolean => row.own || row.by !== null;

/** What the list shows: everything, one side of the scope, or one kind. */
export type ScopeView = "all" | "included" | "excluded" | ScopeKind;

export const isKind = (view: ScopeView): view is ScopeKind => (SCOPE_KINDS as readonly string[]).includes(view);

/**
 * The rows a view shows. A kind lists its own items; with one of them chosen, that item and everything that goes
 * with it. Entities narrow by domain, since a list of every entity would only repeat the rows.
 */
export function rowsInView(rows: ScopeRow[], view: ScopeView, chosen: string): ScopeRow[] {
  if (view === "all") return rows;
  if (view === "included") return rows.filter((row) => !isExcluded(row));
  if (view === "excluded") return rows.filter(isExcluded);
  if (!chosen) return rows.filter((row) => row.kind === view);
  if (view === "entities") return rows.filter((row) => row.kind === "entities" && domainOf(row.id) === chosen);
  const key = scopeKey(view, chosen);
  return rows.filter((row) => row.key === key || row.within.includes(key));
}
