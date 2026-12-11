/**
 * The review of a system action (a delete, a rename, a helper, an integration, a Zigbee
 * operation): why it needs approval, what happens, what uses the item and which Phoenix
 * settings name it, then the guardrails' verdict and the whole preview as YAML, each in a fold, drawn
 * with the parts Finding Details uses.
 */

import { YamlView, toYaml } from "./YamlView";
import { friendlyToolName } from "../utils";
import { localeDateTime, localeNumber } from "../i18n/format";
import { t } from "../i18n";
import { RULE_LABEL_KEYS, RULE_MODES } from "../utils/guardrails";
import { isSentenceSibling, storedText, storedTexts } from "../utils/stored_text";
import { DetailFacts, DetailFold, DetailSection } from "./DetailParts";

type Preview = Record<string, unknown>;

/** Keys drawn in their own section, so they never repeat as plain rows. */
const STRUCTURED_KEYS = new Set(["approval_reason", "warning", "warnings", "relationships", "phoenix_configuration", "rules", "mesa", "entities", "devices"]);

/** Row labels for preview fields that several tools share; any other key shows as it is. */
const FIELD_LABEL_KEYS: Record<string, string> = {
  name: "perms.colName",
  name_change: "perms.colName",
  area_id: "rules.levelArea",
  helper_type: "approvals.previewFieldHelperType",
  domain: "perms.typeDomain",
  state: "perms.colState",
  enabled: "approvals.previewFieldEnabled",
  device: "perms.typeDevice",
  note: "approvals.previewFieldNote",
  issue: "health.readingProblem",
  rows: "approvals.previewFieldRows",
  unit: "health.evidenceUnit",
  unit_of_measurement: "health.evidenceUnit",
  start_time: "approvals.previewFieldHour",
  sum: "approvals.previewFieldSum",
};

/** Field values stored as a slug, said as the reader reads them: a statistic's problem as Health names it. */
const VALUE_LABEL_KEYS: Record<string, Record<string, string>> = {
  issue: {
    entity_not_recorded: "health.problemStatisticNotRecorded",
    entity_no_longer_recorded: "health.problemStatisticNoLongerRecorded",
    no_state: "health.problemStatisticNoState",
    state_class_removed: "health.problemStatisticStateClassRemoved",
    units_changed: "health.problemStatisticUnitsChanged",
    mean_type_changed: "health.problemStatisticMeanTypeChanged",
  },
};

/** Consumer kinds in the order they are listed, each with its heading and count. */
const CONSUMER_KINDS: Array<[string, string]> = [
  ["automation", "approvals.previewKindAutomation"],
  ["script", "approvals.previewKindScript"],
  ["scene", "approvals.previewKindScene"],
  ["group", "approvals.previewKindGroup"],
  ["person", "approvals.previewKindPerson"],
  ["dashboard", "approvals.previewKindDashboard"],
  ["config_entry", "approvals.previewKindConfigEntry"],
];

const ROLE_LABEL_KEYS: Record<string, string> = {
  trigger: "approvals.previewRoleTrigger",
  condition: "approvals.previewRoleCondition",
  action: "approvals.previewRoleAction",
  sequence: "approvals.previewRoleSequence",
  member: "approvals.previewRoleMember",
  reference: "approvals.previewRoleReference",
  target: "approvals.previewRoleTarget",
  card: "approvals.previewRoleCard",
};

/** The guardrails' verdict on a request, in the words the fold's heading uses. */
const DECISION_LABEL_KEYS: Record<string, string> = {
  allow: "approvals.rulesAllowed",
  confirm: "approvals.rulesConfirm",
  deny: "approvals.rulesBlocked",
};

/** The strictest verdict among several: one entity held or blocked holds or blocks the request. */
const DECISION_ORDER = ["allow", "confirm", "deny"];

/** Dashboard path segments that name a place a reader can find; other keys are skipped. */
const PATH_LABEL_KEYS: Record<string, string> = {
  views: "approvals.previewPathView",
  sections: "approvals.previewPathSection",
  cards: "approvals.previewPathCard",
  badges: "approvals.previewPathBadge",
};

/** The most consumers listed under one kind before the rest are counted. */
export const CONSUMER_ROW_CAP = 8;

type Consumer = {
  kind?: unknown; id?: unknown; name?: unknown; entity_id?: unknown; roles?: unknown; paths?: unknown;
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);

const strings = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === "string" && item !== "") : [];

const label = (key: string | undefined, raw: string) => (key ? t(key) : raw);

function scalarText(value: unknown): string {
  if (value === null || value === undefined) return t("common.none");
  if (typeof value === "boolean") return t(value ? "common.yes" : "common.no");
  if (typeof value === "number") return localeNumber(value);
  return String(value);
}

/** One side of a changed field: a scalar as a row shows it, a list joined, a small mapping as label: value. */
function sideText(value: unknown): string {
  if (Array.isArray(value)) {
    const items = value.map((item) => (item === null || typeof item !== "object" ? scalarText(item) : JSON.stringify(item)));
    return items.length > 0 ? items.join(t("common.listSeparator")) : t("common.none");
  }
  if (isRecord(value)) {
    const pairs = Object.entries(value).map(([k, v]) => `${k}: ${v === null || typeof v !== "object" ? scalarText(v) : JSON.stringify(v)}`);
    return pairs.length > 0 ? pairs.join(t("common.listSeparator")) : t("common.none");
  }
  return scalarText(value);
}

/** A field the request changes, stored as {before, after}. */
const isChange = (value: unknown): value is { before: unknown; after: unknown } =>
  isRecord(value) && "before" in value && "after" in value;

function decisionLabel(decision: unknown): string {
  return typeof decision === "string" ? label(DECISION_LABEL_KEYS[decision], decision) : "";
}

function roleText(roles: unknown): string {
  return strings(roles).map((role) => label(ROLE_LABEL_KEYS[role], role)).join(t("common.listSeparator"));
}

/** A dashboard hit's patch path as the places it names: "view 1 > card 3". */
function dashboardPlace(path: unknown): string {
  if (!Array.isArray(path)) return "";
  const parts: string[] = [];
  for (let i = 0; i < path.length - 1; i++) {
    const key = PATH_LABEL_KEYS[String(path[i])];
    const index = path[i + 1];
    if (key && typeof index === "number") {
      parts.push(t(key, { number: localeNumber(index + 1) }));
      i++;
    }
  }
  return parts.join(" > ");
}

function consumerDetail(consumer: Consumer): string {
  if (consumer.kind === "dashboard" && Array.isArray(consumer.paths)) {
    const places = [...new Set(consumer.paths.map(dashboardPlace).filter(Boolean))];
    if (places.length) return places.join(t("common.listSeparator"));
  }
  return roleText(consumer.roles);
}

function consumerName(consumer: Consumer): string {
  for (const value of [consumer.name, consumer.entity_id, consumer.id]) {
    if (typeof value === "string" && value) return value;
  }
  return t("common.none");
}

function ConsumerGroup({ heading, consumers }: { heading: string; consumers: Consumer[] }) {
  const shown = consumers.slice(0, CONSUMER_ROW_CAP);
  const hidden = consumers.length - shown.length;
  return (
    <div className="action-preview-group">
      <h5 className="action-preview-subheading">{heading}</h5>
      <ul className="action-preview-list">
        {shown.map((consumer, index) => (
          <li key={`${String(consumer.id ?? "")}/${index}`} className="action-preview-consumer">
            <span className="action-preview-name">{consumerName(consumer)}</span>
            <span className="action-preview-detail">{consumerDetail(consumer)}</span>
          </li>
        ))}
        {hidden > 0 && <li className="action-preview-more">{t("approvals.previewMore", { count: localeNumber(hidden) })}</li>}
      </ul>
    </div>
  );
}

function UsedBy({ relationships }: { relationships: Record<string, unknown> }) {
  const consumers = (Array.isArray(relationships.consumers) ? relationships.consumers : []).filter(isRecord) as Consumer[];
  const searched = strings(relationships.searched);
  const notChecked = (Array.isArray(relationships.not_searched) ? relationships.not_searched : [])
    .filter(isRecord)
    .map((gap) => storedText(gap, "reason") || (typeof gap.kind === "string" ? gap.kind : ""))
    .filter(Boolean);
  if (!consumers.length && !searched.length && !notChecked.length) return null;
  const known = new Set(CONSUMER_KINDS.map(([kind]) => kind));
  const others = [...new Set(consumers.map((c) => String(c.kind ?? "")).filter((kind) => !known.has(kind)))];
  const heading = (kind: string, key: string | undefined, count: number) => key
    ? t(key, { count: localeNumber(count) })
    : t("common.labelValue", { label: kind, value: localeNumber(count) });
  const groups: Array<[string, string | undefined]> = [...CONSUMER_KINDS, ...others.map((kind): [string, undefined] => [kind, undefined])];
  const count = typeof relationships.consumer_count === "number" ? relationships.consumer_count : consumers.length;
  return (
    <DetailSection icon="automation" className="action-preview-section"
      label={consumers.length ? t("approvals.previewUsedByCount", { count: localeNumber(count) }) : t("approvals.previewUsedByHeading")}>
      {consumers.length === 0 && searched.length > 0 && <p className="action-preview-text">{t("approvals.previewNothingUses")}</p>}
      {groups.map(([kind, key]) => {
        const members = consumers.filter((c) => String(c.kind ?? "") === kind);
        return members.length ? <ConsumerGroup key={kind} heading={heading(kind, key, members.length)} consumers={members} /> : null;
      })}
      {notChecked.length > 0 && (
        <ul className="preview-warnings">
          {[...new Set(notChecked)].map((reason) => <li key={reason}>{t("approvals.previewNotChecked", { reason })}</li>)}
        </ul>
      )}
    </DetailSection>
  );
}

function phoenixReferenceText(ref: Record<string, unknown>): string {
  const text = (value: unknown) => (typeof value === "string" || typeof value === "number" ? String(value) : "");
  switch (ref.kind) {
    case "access_key_permission":
      return t("approvals.previewRefAccessKey", { name: text(ref.access_key_name) || text(ref.access_key_id) });
    case "preset_permission":
      return t("approvals.previewRefPreset", {
        preset: text(ref.preset_name) || text(ref.preset_id), name: text(ref.access_key_name) || text(ref.access_key_id),
      });
    case "global_hint":
      return t("approvals.previewRefHint");
    case "pending_approval":
      return t("approvals.previewRefPending", { tool: friendlyToolName(text(ref.tool_name)), id: text(ref.approval_id) });
    default:
      return text(ref.kind);
  }
}

/** One decision of a registry-shaped guardrail verdict: its entity or device, if it names one, the decision and its reason. */
type RuleDecision = { entity: string; decision: string; reason: string };

/** The registry shapes of a guardrail verdict (one decision, or one per entity) as decisions. */
function ruleDecisions(verdict: unknown): RuleDecision[] {
  const items = Array.isArray(verdict) ? verdict.filter(isRecord) : isRecord(verdict) ? [verdict] : [];
  return items.flatMap((item) => {
    if (typeof item.decision !== "string" || !DECISION_LABEL_KEYS[item.decision]) return [];
    const reason = storedText(item, "reason");
    const entity = typeof item.entity_id === "string" ? item.entity_id : typeof item.device_id === "string" ? item.device_id : "";
    return [{ entity, decision: item.decision, reason }];
  });
}

/** The guardrail that blocked an entity, stored as "rule:read_only", by the name its button has. */
function ruleName(rule: unknown): string {
  const text = String(rule ?? "");
  const mode = RULE_MODES.find((m) => text === m || text === `rule:${m}`);
  return mode ? t(RULE_LABEL_KEYS[mode]) : text;
}

/** The service-call shape, which lists the entities the guardrails hold, allow and block. */
function isServiceVerdict(verdict: unknown): verdict is Record<string, unknown> {
  return isRecord(verdict) && ("confirm_entities" in verdict || "allowed_entities" in verdict || "blocked" in verdict);
}

/**
 * The guardrails' verdict folded under one line, "Guardrails: Permitted", with why inside: the entities they
 * hold, allow or block, each decision's reason and any warnings. An approval from before the guardrails keeps
 * its MESA verdict, which reads the same way. A reason that only restates a permit is left out when a warning
 * says more.
 */
export function RulesFold({ verdict }: { verdict: unknown }) {
  const service = isServiceVerdict(verdict) ? verdict : null;
  const decisions = service ? [] : ruleDecisions(verdict);
  const record = !service && isRecord(verdict) ? verdict : null;
  const notes = service ? storedTexts(service, "warnings")
    : record ? [...storedTexts(record, "warnings"), storedText(record, "note")].filter(Boolean) : [];
  const confirm = service ? strings(service.confirm_entities) : [];
  const allowed = service ? strings(service.allowed_entities) : [];
  const blocked = service && Array.isArray(service.blocked) ? service.blocked.filter(isRecord) : [];
  const verdicts = service
    ? [blocked.length ? "deny" : confirm.length ? "confirm" : "allow"]
    : decisions.map((d) => d.decision);
  if (!verdicts.length && !notes.length) return null;
  const worst = verdicts.reduce((most, d) => (DECISION_ORDER.indexOf(d) > DECISION_ORDER.indexOf(most) ? d : most), "allow");
  const none = t("common.none");
  const list = (items: string[]) => (items.length ? items.join(t("common.listSeparator")) : none);
  // One decision says its reason alone, as the heading already gives the verdict; several each name their entity.
  const lines = decisions
    .filter((d) => d.reason && !(d.decision === "allow" && notes.length))
    .map((d) => {
      const said = decisions.length > 1 || d.entity ? t("common.labelValue", { label: decisionLabel(d.decision), value: d.reason }) : d.reason;
      return d.entity ? t("common.labelValue", { label: d.entity, value: said }) : said;
    });
  return (
    <DetailFold icon="guardrails" className="action-preview-rules" help="help.rulesVerdict"
      label={t("common.labelValue", { label: t("approvals.rulesFold"), value: decisionLabel(worst) })}>
      {service && (
        <DetailFacts facts={[
          { key: "confirm", label: decisionLabel("confirm"), value: <code>{list(confirm)}</code> },
          { key: "allow", label: decisionLabel("allow"), value: <code>{list(allowed)}</code> },
          ...(blocked.length ? [{ key: "deny", label: decisionLabel("deny"),
            value: <code>{list(blocked.map((b) => `${String(b.entity_id ?? "")} (${ruleName(b.rule)})`))}</code> }] : []),
        ]} />
      )}
      {[...lines, ...notes].map((line, i) => <p key={i} className="action-preview-text">{line}</p>)}
    </DetailFold>
  );
}

/** A system action's preview, laid out for a decision, with the full data folded below. */
/** One entity or device of a batch: its name and ID, then each field it changes. */
function entityRowText(row: Record<string, unknown>): string {
  const id = typeof row.entity_id === "string" ? row.entity_id : typeof row.device_id === "string" ? row.device_id : "";
  const name = typeof row.name === "string" && row.name && row.name !== id ? row.name : "";
  const who = name ? t("approvals.previewEntityNamed", { name, id }) : id;
  const changes = Object.entries(row)
    .filter((entry): entry is [string, { before: unknown; after: unknown }] => isChange(entry[1]))
    .map(([key, value]) => t("common.labelValue", {
      label: label(FIELD_LABEL_KEYS[key], key),
      value: t("approvals.previewChange", { before: sideText(value.before), after: sideText(value.after) }),
    }));
  return changes.length > 0 ? t("common.labelValue", { label: who, value: changes.join(t("common.listSeparator")) }) : who;
}

export function ActionPreview({ preview }: { preview: Preview }) {
  if (Object.keys(preview).length === 0) return null;
  const reason = storedText(preview, "approval_reason");
  const warnings = [storedText(preview, "warning"), ...storedTexts(preview, "warnings")].filter(Boolean);
  const rows = [
    ...Object.entries(preview)
      .filter(([key, value]) => !STRUCTURED_KEYS.has(key) && !isSentenceSibling(key) && (value === null || typeof value !== "object" || isChange(value)))
      .map(([key, value]) => ({
        key,
        label: label(FIELD_LABEL_KEYS[key], key),
        value: isChange(value)
          ? t("approvals.previewChange", { before: sideText(value.before), after: sideText(value.after) })
          : key === "note" && typeof value === "string" && value ? storedText(preview, key)
          : typeof value === "string" && VALUE_LABEL_KEYS[key]?.[value] ? t(VALUE_LABEL_KEYS[key][value])
          : key === "start_time" && typeof value === "string" && !Number.isNaN(Date.parse(value)) ? localeDateTime(value) : scalarText(value),
      })),
  ];
  const relationships = isRecord(preview.relationships) ? preview.relationships : null;
  const references = (Array.isArray(preview.phoenix_configuration) ? preview.phoenix_configuration : []).filter(isRecord);
  const entities = (Array.isArray(preview.entities) ? preview.entities : []).filter(isRecord);
  const devices = (Array.isArray(preview.devices) ? preview.devices : []).filter(isRecord);
  const happens = warnings.length > 0 || rows.length > 0;
  return (
    <div className="action-preview">
      {reason && (
        <DetailSection icon="hint" label={t("approvals.previewWhyHeading")} className="action-preview-section">
          <p className="action-preview-text">{reason}</p>
        </DetailSection>
      )}
      {happens && (
        <DetailSection icon="actionStep" label={t("approvals.previewWhatHeading")} className="action-preview-section">
          {warnings.length > 0 && (
            <div className="action-preview-warning" role="note">
              {warnings.map((w, i) => <p key={i} className="action-preview-text">{w}</p>)}
            </div>
          )}
          <DetailFacts className="action-preview-facts" facts={rows.map((row) => ({ key: row.key, label: row.label, value: row.value }))} />
        </DetailSection>
      )}
      {entities.length > 0 && (
        <DetailSection icon="entity" label={t("approvals.previewEntitiesHeading", { count: entities.length })} className="action-preview-section">
          <ul className="action-preview-list">
            {entities.map((row, i) => <li key={i}>{entityRowText(row)}</li>)}
          </ul>
        </DetailSection>
      )}
      {devices.length > 0 && (
        <DetailSection icon="device" label={t("approvals.previewDevicesHeading", { count: devices.length })} className="action-preview-section">
          <ul className="action-preview-list">
            {devices.map((row, i) => <li key={i}>{entityRowText(row)}</li>)}
          </ul>
        </DetailSection>
      )}
      {relationships && <UsedBy relationships={relationships} />}
      {references.length > 0 && (
        <DetailSection icon="settings" label={t("approvals.previewPhoenixHeading")} className="action-preview-section">
          <ul className="action-preview-list">
            {references.map((ref, i) => <li key={i}>{phoenixReferenceText(ref)}</li>)}
          </ul>
        </DetailSection>
      )}
      {(preview.rules ?? preview.mesa) != null && <RulesFold verdict={preview.rules ?? preview.mesa} />}
      <DetailFold icon="code" className="action-preview-details" help="help.previewAllDetails" label={t("approvals.previewAllDetails")}>
        <YamlView value={toYaml(preview)} />
      </DetailFold>
    </div>
  );
}
