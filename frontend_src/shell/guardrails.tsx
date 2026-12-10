/**
 * The data the Guardrails workspace's windows share: the entity tree, the guardrails, saving a
 * change, and the target the main list should show next. The tree window and the list of set
 * guardrails read one copy, so a change made in either shows in both at once.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { compareStrings } from "../i18n/format";
import { t } from "../i18n";
import type { EffectiveRule, EntityInfo, EntityTree, RuleLevel, RuleMode, RulesResponse, RuleTable } from "../types";
import { EMPTY_RULES, announceRulesChanged, watchRules } from "../utils/guardrails";

const GUARDRAILS_SOURCE = "guardrails";

export interface DeviceRow {
  id: string;
  name: string;
  parentId: string | null;
  areaId: string | null;
  areaName: string | null;
  platform: string | null;
  entities: string[];
}

export interface Model {
  entities: Record<string, EntityInfo>;
  devices: Record<string, DeviceRow>;
}

/** One flat view of the tree: every entity, and every device with all of its entities across domains. */
export function flatten(tree: EntityTree): Model {
  const entities: Record<string, EntityInfo> = {};
  const devices: Record<string, DeviceRow> = {};
  for (const domain of Object.values(tree)) {
    Object.assign(entities, domain.entity_details);
    for (const device of Object.values(domain.devices)) {
      const row = devices[device.device_id] ??= {
        id: device.device_id, name: device.name, parentId: device.parent_device_id ?? null,
        areaId: device.area_id, areaName: device.area_name ?? null, platform: null, entities: [],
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

/** A target the main list should show, counted so the same target can be asked for twice. */
export interface RevealRequest {
  level: RuleLevel;
  key: string;
  n: number;
}

export interface GuardrailsData {
  model: Model | null;
  rules: RulesResponse | null;
  table: RuleTable;
  names: Record<string, string>;
  unreadable: boolean;
  error: string | null;
  saveError: string | null;
  change: (level: RuleLevel, key: string, mode: RuleMode | null) => Promise<void>;
  /** The name people know a target by: a device's or area's name rather than its id. */
  nameOf: (level: RuleLevel, key: string) => string;
  /** What to call the place a rule is set, for an inherited rule's note; empty when nothing set it. */
  describe: (rule: EffectiveRule) => string;
  reveal: (level: RuleLevel, key: string) => void;
  revealed: RevealRequest | null;
}

const GuardrailsDataContext = createContext<GuardrailsData | null>(null);

export function useGuardrailsData(): GuardrailsData | null {
  return useContext(GuardrailsDataContext);
}

/** Loads once the workspace is first shown, so a panel that never opens it fetches nothing. */
export function GuardrailsDataProvider({ active = true, children }: { active?: boolean; children: ReactNode }) {
  const [tree, setTree] = useState<EntityTree | null>(null);
  const [rules, setRules] = useState<RulesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [revealed, setRevealed] = useState<RevealRequest | null>(null);
  const started = useRef(false);
  /** Every save begun, and the newest one for each rule: an older one that fails leaves a newer value alone. */
  const saved = useRef(0);
  const newest = useRef(new Map<string, number>());
  // The rules a save rolls back to; read through a ref so overlapping saves see the latest.
  const current = useRef<RulesResponse | null>(null);
  current.current = rules;

  useEffect(() => {
    if (!active || started.current) return;
    started.current = true;
    void (async () => {
      try {
        const [entityTree, ruleList] = await Promise.all([api.getEntityTree(), api.getRules()]);
        setTree(entityTree);
        setRules(ruleList);
        setError(null);
      } catch (e) {
        started.current = false;
        setError(e instanceof Error ? e.message : t("rules.loadFailed"));
      }
    })();
  }, [active]);

  // A rule changed elsewhere on the page (the buttons on Home Assistant's pages) or in another tab. Nothing is
  // watched while another workspace shows, so coming back reads them again.
  const left = useRef(false);
  useEffect(() => {
    if (!active) return undefined;
    const read = () => {
      const saves = saved.current;
      api.getRules().then((ruleList) => {
        // An answer asked for before a save began would put the old rule back.
        if (started.current && saves === saved.current) setRules(ruleList);
      }).catch(() => undefined);
    };
    if (left.current && started.current) read();
    const stop = watchRules(read, GUARDRAILS_SOURCE);
    return () => { left.current = true; stop(); };
  }, [active]);

  const model = useMemo(() => (tree ? flatten(tree) : null), [tree]);
  const names = useMemo(() => rules?.integration_names ?? {}, [rules]);

  const change = useCallback(async (level: RuleLevel, key: string, mode: RuleMode | null) => {
    const before = current.current;
    if (!before) return;
    const had = before.rules[level][key];
    // One rule at a time: another save may be in flight, so only this key is set and, on a
    // failure, put back. The whole table is never replaced by an older copy.
    const put = (value: RuleMode | undefined) => setRules((now) => {
      if (!now) return now;
      const table = { ...now.rules[level] };
      if (value) table[key] = value; else delete table[key];
      return { ...now, rules: { ...now.rules, [level]: table } };
    });
    const save = saved.current += 1;
    const target = `${level}:${key}`;
    newest.current.set(target, save);
    put(mode ?? undefined);
    setSaveError(null);
    try {
      if (mode) await api.setRule(level, key, mode); else await api.removeRule(level, key);
      announceRulesChanged(GUARDRAILS_SOURCE);
    } catch (e) {
      if (newest.current.get(target) === save) put(had);
      setSaveError(e instanceof Error ? e.message : t("rules.saveFailed"));
    }
  }, []);

  const nameOf = useCallback((level: RuleLevel, key: string): string => {
    const name = level === "devices" ? model?.devices[key]?.name
      : level === "areas" ? rules?.area_names?.[key]
          ?? Object.values(model?.entities ?? {}).find((e) => e.area_id === key)?.area_name
          ?? Object.values(model?.devices ?? {}).find((d) => d.areaId === key)?.areaName
        : level === "integrations" ? names[key]
          : level === "entities" ? model?.entities[key]?.friendly_name : key;
    return name || key;
  }, [model, names, rules]);

  const describe = useCallback((rule: EffectiveRule): string => {
    if (!rule.level || rule.level === "unreadable" || !rule.key) return "";
    return nameOf(rule.level, rule.key);
  }, [nameOf]);

  const reveal = useCallback((level: RuleLevel, key: string) => {
    setRevealed((prior) => ({ level, key, n: (prior?.n ?? 0) + 1 }));
  }, []);

  const value = useMemo<GuardrailsData>(() => ({
    model, rules, table: rules?.rules ?? EMPTY_RULES, names, unreadable: !!rules?.unreadable,
    error, saveError, change, nameOf, describe, reveal, revealed,
  }), [model, rules, names, error, saveError, change, nameOf, describe, reveal, revealed]);

  return <GuardrailsDataContext.Provider value={value}>{children}</GuardrailsDataContext.Provider>;
}
