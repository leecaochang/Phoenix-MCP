/**
 * Guardrail helpers shared by the Guardrails workspace, the Permissions Tree and the in-context
 * buttons: the modes in order, their label keys, and the rule a row inherits from the levels above
 * it, worked out the way rules.py does (the first level with a rule decides; none reads as Allow).
 */

import type { EffectiveRule, RuleLevel, RuleMode, RuleTable } from "../types";

export const RULE_MODES: readonly RuleMode[] = ["allow", "confirm", "read_only", "hide"];

export const RULE_LABEL_KEYS: Record<RuleMode, string> = {
  allow: "rules.modeAllow",
  confirm: "rules.modeConfirm",
  read_only: "rules.modeReadOnly",
  hide: "rules.modeHide",
};

/** "the Lock domain", "the device Hall Lamp": where an inherited rule is set, ready for a sentence. */
export const RULE_SOURCE_KEYS: Record<RuleLevel, string> = {
  entities: "rules.sourceEntity",
  devices: "rules.sourceDevice",
  areas: "rules.sourceArea",
  integrations: "rules.sourceIntegration",
  domains: "rules.sourceDomain",
};

/** What a row inherits, in words; `name` turns the level's key into what people call it. */
export function inheritedText(t: (key: string, params?: Record<string, string>) => string, rule: EffectiveRule, name: string): string {
  if (rule.level === "unreadable") return t("rules.unreadableShort");
  if (!rule.level) return t("rules.allowByDefault");
  return t("rules.inheritsFrom", { mode: t(RULE_LABEL_KEYS[rule.mode]), source: t(RULE_SOURCE_KEYS[rule.level], { name }) });
}

export const EMPTY_RULES: RuleTable = { entities: {}, devices: {}, areas: {}, integrations: {}, domains: {} };

/** One level a rule can come from, most specific first; a missing key is skipped. */
export type RuleStep = [RuleLevel, string | null | undefined];

/** The first rule along `steps`, or Allow from no level. An unreadable file hides everything from agents. */
export function firstRule(table: RuleTable, steps: RuleStep[], unreadable = false): EffectiveRule {
  if (unreadable) return { mode: "hide", level: "unreadable", key: null };
  for (const [level, key] of steps) {
    if (!key) continue;
    const mode = table[level]?.[key];
    if (mode) return { mode, level, key };
  }
  return { mode: "allow", level: null, key: null };
}

/** The levels above an entity, in the order rules.py reads them. */
export function entitySteps(entity: {
  entityId: string; deviceId?: string | null; parentDeviceId?: string | null; areaId?: string | null; platform?: string | null;
}): RuleStep[] {
  return [
    ["devices", entity.deviceId],
    ["devices", entity.parentDeviceId],
    ["areas", entity.areaId],
    ["integrations", entity.platform],
    ["domains", entity.entityId.split(".", 1)[0]],
  ];
}

/** The levels above a device: its main parent, its area, then its integration. */
export function deviceSteps(device: { parentDeviceId?: string | null; areaId?: string | null; platform?: string | null }): RuleStep[] {
  return [["devices", device.parentDeviceId], ["areas", device.areaId], ["integrations", device.platform]];
}
