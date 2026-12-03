/**
 * One audit entry: its stable key, outcome wording and icon, and the detail
 * Log Details shows (what was asked, the outcome block, the fields, then the recorded payload). The
 * current name of a renamed access key is shown, with the name recorded on
 * the entry beside it when they differ.
 */

import type { AuditEntry, Outcome } from "../types";
import { YamlView, toYaml } from "./YamlView";
import { friendlyResource } from "../utils";
import { localeDateTime, t } from "../i18n";
import { auditSourceLabel, isNamedAuditSource } from "../utils/audit_source";
import { SignalIcon, outcomeIcon, outcomeSignal } from "./ConversationRecord";
import { DetailFacts, DetailSection, StatusBlock, type DetailFact } from "./DetailParts";

export function auditEntryKey(entry: AuditEntry): string {
  // One approval request intentionally emits approved plus executed/failed
  // lifecycle rows under the same request id. Timestamp and method distinguish
  // those rows for React identity and keyboard detail navigation.
  return `${entry.request_id}:${entry.timestamp}:${entry.method}`;
}

export function formatAccessKeyName(name: string): string {
  return name.replace(/^(admin):(.+)$/, "$1 ($2)");
}

export function formatAccessKeyNameShort(name: string): string {
  return name.replace(/^(admin):(.{4}).+(.{4})$/, "$1 ($2...$3)");
}

const OUTCOME_LABEL_KEYS: Record<Outcome, string> = {
  allowed: "audit.outcomeAllowed",
  denied: "audit.outcomeDenied",
  not_found: "audit.outcomeNotFound",
  rate_limited: "audit.outcomeRateLimited",
  not_implemented: "audit.outcomeNotImplemented",
  invalid_request: "audit.outcomeInvalidRequest",
  pending_approval: "audit.outcomePendingApproval",
  cancelled: "audit.outcomeCancelled",
  unknown: "audit.outcomeUnknown",
};

/** Outcome label, with context for a session DELETE whose target is already gone. */
export function outcomeLabel(entry: AuditEntry): string {
  if (
    entry.method === "DELETE"
    && entry.outcome === "not_found"
    && (entry.resource === "mcp:session" || entry.resource === "[redacted]")
  ) {
    return t("audit.outcomeSessionAlreadyClosed");
  }
  const key = OUTCOME_LABEL_KEYS[entry.outcome];
  return key ? t(key) : entry.outcome;
}

/** "Advisory" when MESA only warned about the request; empty otherwise. */
export function mesaLabel(entry: AuditEntry): string {
  return entry.mesa_advisory ? t("mesa.modeAdvisory") : "";
}

/**
 * How the request's authority was decided: by the access key's permissions, or
 * not at all because the key is pass-through (MESA and approvals still apply).
 */
export function accessLabel(entry: AuditEntry): string {
  return t(entry.pass_through ? "audit.accessPassThrough" : "audit.accessPermissions");
}

/** The outcome as an icon and its words. */
export function AuditOutcome({ entry }: { entry: AuditEntry }) {
  const signal = outcomeSignal(entry.outcome);
  return (
    <span className={`phx-outcome conversation-signal-${signal}`}>
      <SignalIcon name={outcomeIcon(entry.outcome)} signal={signal} />
      <span>{outcomeLabel(entry)}</span>
    </span>
  );
}

/** One audit entry as Log Details shows it: the resource, the outcome and when, the recorded fields and the payload. */
export function AuditEntryDetail({ entry, accessKeyName }: { entry: AuditEntry; accessKeyName: string }) {
  // Render the recorded payload as YAML in HA's code editor (via YamlView);
  // if it is not valid JSON, show the raw string verbatim.
  const prettyPayload = entry.payload
    ? (() => { try { return toYaml(JSON.parse(entry.payload) as Record<string, unknown>); } catch { return entry.payload; } })()
    : null;
  const facts: DetailFact[] = [
    { key: "key", label: t("audit.rowAccessKey"), value: accessKeyName !== entry.access_key_name
      ? `${formatAccessKeyName(accessKeyName)} (${formatAccessKeyName(entry.access_key_name)})`
      : formatAccessKeyName(accessKeyName) },
    ...(entry.provider && entry.model ? [
      { key: "provider", label: t("conversations.providerLabel"), value: entry.provider },
      { key: "model", label: t("conversations.modelLabel"), value: entry.model },
    ] : []),
    { key: "access", label: t("audit.rowAccess"), value: accessLabel(entry) },
    ...(entry.oauth_app ? [{ key: "oauth", label: t("audit.rowOAuthApp"), value: `${entry.oauth_app.name || t("oauth.unnamedApp")} \u00b7 ${entry.oauth_app.host}` }] : []),
    { key: "method", label: t("audit.rowMethod"), value: entry.method, mono: true },
    { key: "source", label: t("audit.rowIp"), value: auditSourceLabel(entry.client_ip, entry.method), mono: !isNamedAuditSource(entry.client_ip) },
    { key: "request", label: t("audit.rowRequestId"), value: entry.request_id, mono: true },
  ];
  return (
    <>
      <h3 className="phx-detail-name">{friendlyResource(entry.resource)}</h3>
      <StatusBlock tone={outcomeSignal(entry.outcome)} icon={outcomeIcon(entry.outcome)}
        words={[outcomeLabel(entry), localeDateTime(entry.timestamp)]}
        notes={entry.mesa_advisory ? [t("common.labelValue", { label: t("audit.rowMesa"), value: t("audit.mesaAdvisory") })] : []} />
      <DetailFacts facts={facts} label={t("audit.detailTitle")} />
      {prettyPayload && (
        <DetailSection icon="code" label={t("audit.rowPayload")}>
          <YamlView value={prettyPayload} label={t("audit.rowPayload")} />
        </DetailSection>
      )}
    </>
  );
}
