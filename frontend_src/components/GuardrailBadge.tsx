/**
 * The guardrail an Access Keys tree row is held to, as a small badge: Confirm, Read-Only or Hide.
 * Allow shows nothing. The tree provides the rules and its own entity and device data; the badge
 * works the rule out the way rules.py does.
 */

import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { t } from "../i18n";
import type { DeviceInfo, EffectiveRule, EntityInfo, EntityTree, RuleTable } from "../types";
import { RULE_LABEL_KEYS, deviceSteps, firstRule, inheritedEntityRule, watchRules } from "../utils/guardrails";

interface Guardrails {
  table: RuleTable;
  unreadable: boolean;
  entities: Record<string, EntityInfo>;
  devices: Record<string, DeviceInfo & { platform: string | null }>;
}

export const GuardrailsContext = createContext<Guardrails | null>(null);

/** The rules and the tree's entity and device data, merged across domains; null until the rules load. */
export function useGuardrails(tree: EntityTree | null): Guardrails | null {
  const [rules, setRules] = useState<{ table: RuleTable; unreadable: boolean } | null>(null);
  useEffect(() => {
    let live = true;
    // Read again whenever a rule changes, so a mounted tree never shows a guardrail that is gone.
    const load = () => {
      api.getRules().then((r) => { if (live) setRules({ table: r.rules, unreadable: !!r.unreadable }); }).catch(() => undefined);
    };
    load();
    const stop = watchRules(load);
    return () => { live = false; stop(); };
  }, []);
  return useMemo(() => {
    if (!rules || !tree) return null;
    const entities: Guardrails["entities"] = {};
    const devices: Guardrails["devices"] = {};
    for (const domain of Object.values(tree)) {
      Object.assign(entities, domain.entity_details);
      for (const device of Object.values(domain.devices)) devices[device.device_id] ??= { ...device, platform: null };
    }
    for (const entity of Object.values(entities)) {
      const device = entity.device_id ? devices[entity.device_id] : undefined;
      if (device && !device.platform && entity.platform) device.platform = entity.platform;
    }
    return { ...rules, entities, devices };
  }, [rules, tree]);
}

export function GuardrailBadge({ entityId, deviceId, domain }: { entityId?: string; deviceId?: string; domain?: string }) {
  const g = useContext(GuardrailsContext);
  if (!g) return null;
  const parentOf = (id: string) => g.devices[id]?.parent_device_id;
  let rule: EffectiveRule = firstRule(g.table, [], g.unreadable);
  if (entityId) {
    rule = firstRule(g.table, [["entities", entityId]], g.unreadable);
    if (!rule.level) {
      const entity = { ...g.entities[entityId], entity_id: entityId };
      rule = inheritedEntityRule(g.table, entity, parentOf, g.unreadable);
    }
  } else if (deviceId) {
    const device = g.devices[deviceId];
    rule = firstRule(g.table, [["devices", deviceId],
      ...deviceSteps({ parentDeviceId: device?.parent_device_id, areaId: device?.area_id, platform: device?.platform })], g.unreadable);
  } else if (domain) {
    rule = firstRule(g.table, [["domains", domain]], g.unreadable);
  }
  if (rule.mode === "allow") return null;
  const label = t(RULE_LABEL_KEYS[rule.mode]);
  return (
    <span className={`tree-badge rule-badge rule-badge-${rule.mode}`} title={t("rules.badgeTitle", { mode: label })}>
      <span aria-hidden="true">{label}</span><span className="sr-only">{t("rules.badgeTitle", { mode: label })}</span>
    </span>
  );
}
