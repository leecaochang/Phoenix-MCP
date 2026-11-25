/**
 * The Health workspace's windows. Health Summary holds your Health access, the
 * scan and its coverage; Findings is the ranked list; Finding Details shows one
 * finding with its evidence and actions; Ignored Findings, Health Settings and
 * Health Exclusions are tool windows. Their shared state is `shell/health.tsx`.
 *
 * Many findings of one kind (statistics, mostly) fold into one row, so a
 * single noisy kind never buries the rest of the report. Findings a reviewing
 * model or an administrator judged normal for the home fold into one Probably
 * Fine row at the end: never hidden, and each can be judged again.
 */

import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, currentHass } from "../api";
import { BusySelect } from "../components/BusyButton";
import { ErrorMsg, Loading, ResultCount } from "../components/common";
import { HealthChart } from "../components/HealthChart";
import { SubjectIcons } from "../components/HealthSubjectIcon";
import { compareStrings, displayedLanguage, localeNumber, t, tn } from "../i18n";
import { localeClock, localePercent, regionName } from "../i18n/format";
import { SEVERITY_ORDER, useHealth, type HealthState } from "../shell/health";
import { useSettings } from "../shell/settings";
import { HEALTH_SETTINGS_EVENT } from "../utils/health_bridge";
import { useOnToolbar, useToolbarTools, type ToolGroup } from "../shell/tools";
import { InlineTools, useEnsureOpen, useWindowToggle, useWorkspaceReset } from "../shell/windowTools";
import type { AgentCliInstance, EntityTree, HealthExclusions, HealthFinding, HealthPlaces, HealthReport, HealthSeries, HealthSettings } from "../types";
import { ActionButton, DisplayModeContext } from "../ui/ActionButton";
import { CopyButton } from "../ui/CopyButton";
import { Icon, type IconName } from "../ui/Icon";
import { useClickAway } from "../ui/useClickAway";
import { Disclosure } from "../ui/Disclosure";
import { MenuButton, type MenuEntry } from "../ui/Menu";
import { NumberField } from "../ui/NumberField";
import { SettingLabel, helpRow } from "../ui/SettingLabel";
import { ConfigTable, type Column } from "../ui/table/ConfigTable";
import { formatDateTime, modelLabel } from "../utils";
import { isImeKey } from "../utils/ime";
import { matchesListSearch } from "../utils/list_search";

/** A kind of finding folds into one row once it has more rows than this. */
const GROUP_AT = 8;
/** The row key of the findings judged probably fine; it sorts after every severity. */
const FINE_KEY = "fine";
const VERDICT_KEYS: Record<string, string> = { expected: "health.verdictExpected", real: "health.verdictReal", unsure: "health.verdictUnsure" };

export const SECTION_KEYS: Record<string, string> = {
  integrations: "health.sectionIntegrations",
  devices: "health.sectionDevices",
  silent: "health.sectionSilent",
  system: "health.sectionSystem",
  problems: "health.sectionProblems",
  batteries: "health.sectionBatteries",
  updates: "health.sectionUpdates",
  repairs: "health.sectionRepairs",
  statistics: "health.sectionStatistics",
  automations: "health.sectionAutomations",
  references: "health.sectionReferences",
  control: "health.sectionControl",
  tidy: "health.sectionTidy",
  radio: "health.sectionRadio",
  logs: "health.sectionLogs",
  database: "health.sectionDatabase",
  signin: "health.sectionSignin",
  access: "health.sectionAccess",
  exposure: "health.sectionExposure",
  secrets: "health.sectionSecrets",
  phoenix: "health.sectionPhoenix",
  apps: "health.sectionApps",
  core_changes: "health.sectionCoreChanges",
  outside: "health.sectionOutside",
};

/** The Security Checkup's sections, run only while it is switched on. */
export const SECURITY_SECTIONS = new Set(["signin", "access", "exposure", "secrets", "phoenix", "apps", "core_changes"]);

const PROBLEM_KEYS: Record<string, string> = {
  references_broken: "health.problemReferencesBroken",
  references_possibly_broken: "health.problemReferencesPossiblyBroken",
  backup_failed: "health.problemBackupFailed",
  backup_unreachable: "health.problemBackupUnreachable",
  control_conflict: "health.problemControlConflict",
  control_redundant: "health.problemControlRedundant",
  device_no_area: "health.problemDeviceNoArea",
  sensor_no_device_class: "health.problemSensorNoDeviceClass",
  integration_sign_in: "health.problemIntegrationSignIn",
  integration_glitch: "health.problemIntegrationGlitch",
  integration_broken: "health.problemIntegrationBroken",
  device_offline: "health.problemDeviceOffline",
  integration_devices_offline: "health.problemIntegrationDevicesOffline",
  entity_left_over: "health.problemEntityLeftOver",
  protected_offline: "health.problemProtectedOffline",
  device_silent: "health.problemDeviceSilent",
  device_drop_outs: "health.problemDeviceDropOuts",
  reading_stuck: "health.problemReadingStuck",
  reading_impossible: "health.problemReadingImpossible",
  battery_low_reported: "health.problemBatteryLowReported",
  battery_empty_soon: "health.problemBatteryEmptySoon",
  battery_low: "health.problemBatteryLow",
  battery_low_steady: "health.problemBatteryLowSteady",
  protected_battery_low: "health.problemProtectedBatteryLow",
  problem_reported: "health.problemReported",
  update_pending: "health.problemUpdatePending",
  firmware_pending: "health.problemFirmwarePending",
  repair_open: "health.problemRepairOpen",
  statistic_entity_not_recorded: "health.problemStatisticNotRecorded",
  statistic_entity_no_longer_recorded: "health.problemStatisticNoLongerRecorded",
  statistic_no_state: "health.problemStatisticNoState",
  statistic_state_class_removed: "health.problemStatisticStateClassRemoved",
  statistic_units_changed: "health.problemStatisticUnitsChanged",
  statistic_mean_type_changed: "health.problemStatisticMeanTypeChanged",
  automation_failing: "health.problemAutomationFailing",
  automation_never_triggered: "health.problemAutomationNeverTriggered",
  automation_idle: "health.problemAutomationIdle",
  log_errors: "health.problemLogErrors",
  log_warnings: "health.problemLogWarnings",
  crash_recorded: "health.problemCrashRecorded",
  entity_chatty: "health.problemEntityChatty",
  disk_low: "health.problemDiskLow",
  database_large: "health.problemDatabaseLarge",
  under_voltage: "health.problemUnderVoltage",
  backup_old: "health.problemBackupOld",
  backup_none: "health.problemBackupNone",
  zigbee_bridge_offline: "health.problemZigbeeBridgeOffline",
  zigbee_availability_off: "health.problemZigbeeAvailabilityOff",
  zigbee_no_routers: "health.problemZigbeeNoRouters",
  zigbee_interview_failed: "health.problemZigbeeInterviewFailed",
  zigbee_rejoins: "health.problemZigbeeRejoins",
  zigbee_chatty: "health.problemZigbeeChatty",
  zigbee_mesh_unmapped: "health.problemZigbeeMeshUnmapped",
  zigbee_single_point: "health.problemZigbeeSinglePoint",
  zigbee_weak_link: "health.problemZigbeeWeakLink",
  zigbee_backup_old: "health.problemZigbeeBackupOld",
  zigbee_backup_none: "health.problemZigbeeBackupNone",
  zigbee_mqtt_backlog: "health.problemZigbeeMqttBacklog",
  matter_mesh_unmapped: "health.problemMatterMeshUnmapped",
  matter_single_point: "health.problemMatterSinglePoint",
  matter_weak_link: "health.problemMatterWeakLink",
  matter_unreachable: "health.problemMatterUnreachable",
  zwave_dead: "health.problemZwaveDead",
  zwave_dead_long: "health.problemZwaveDeadLong",
  zwave_single_point: "health.problemZwaveSinglePoint",
  zwave_weak_link: "health.problemZwaveWeakLink",
  zwave_interview_unfinished: "health.problemZwaveInterviewUnfinished",
  zwave_controller_drops: "health.problemZwaveControllerDrops",
  signin_failed: "health.problemSigninFailed",
  signin_bans_off: "health.problemSigninBansOff",
  signin_admin_no_mfa: "health.problemSigninAdminNoMfa",
  signin_many_admins: "health.problemSigninManyAdmins",
  signin_new_place: "health.problemSigninNewPlace",
  signin_addresses_hidden: "health.problemSigninAddressesHidden",
  token_unused: "health.problemTokenUnused",
  token_used_outside: "health.problemTokenUsedOutside",
  user_added: "health.problemUserAdded",
  user_new_admin: "health.problemUserNewAdmin",
  integrations_added: "health.problemIntegrationsAdded",
  restarts: "health.problemRestarts",
  exposure_trusted_networks: "health.problemExposureTrustedNetworks",
  exposure_wide_proxies: "health.problemExposureWideProxies",
  exposure_webhook_open: "health.problemExposureWebhookOpen",
  exposure_plain_http: "health.problemExposurePlainHttp",
  exposure_no_monitor: "health.problemExposureNoMonitor",
  secret_in_yaml: "health.problemSecretInYaml",
  secret_in_url: "health.problemSecretInUrl",
  phoenix_key_unused: "health.problemPhoenixKeyUnused",
  phoenix_passthrough_forever: "health.problemPhoenixPassthroughForever",
  phoenix_oauth_unused: "health.problemPhoenixOauthUnused",
  phoenix_mesa_off: "health.problemPhoenixMesaOff",
  package_vulnerable: "health.problemPackageVulnerable",
  app_unprotected_powers: "health.problemAppUnprotectedPowers",
  app_unprotected: "health.problemAppUnprotected",
  app_supervisor_admin: "health.problemAppSupervisorAdmin",
  app_open_port: "health.problemAppOpenPort",
  app_apparmor_off: "health.problemAppApparmorOff",
  integration_overrides_core: "health.problemIntegrationOverridesCore",
  integration_replaces_command: "health.problemIntegrationReplacesCommand",
  integration_auth_provider: "health.problemIntegrationAuthProvider",
  integration_http_middleware: "health.problemIntegrationHttpMiddleware",
  integration_patches_core: "health.problemIntegrationPatchesCore",
  helper_unused: "health.problemHelperUnused",
  script_unused: "health.problemScriptUnused",
  thread_no_credentials: "health.problemThreadNoCredentials",
  thread_no_preferred: "health.problemThreadNoPreferred",
  thread_preferred_unseen: "health.problemThreadPreferredUnseen",
  thread_single_router: "health.problemThreadSingleRouter",
  thread_networks_split: "health.problemThreadNetworksSplit",
  thread_router_unconfigured: "health.problemThreadRouterUnconfigured",
};

const MANUAL_KEYS: Record<string, string> = {
  device_visit: "health.manualDeviceVisit",
  replace_battery: "health.manualReplaceBattery",
  yaml_edit: "health.manualYamlEdit",
  sign_in: "health.manualSignIn",
  remove_in_ha: "health.manualRemoveInHa",
  free_space: "health.manualFreeSpace",
  open_in_ha: "health.manualOpenInHa",
  battery_too_low_for_firmware: "health.manualBatteryTooLow",
  no_fix: "health.manualNoFix",
  check_backups: "health.manualCheckBackups",
  zigbee2mqtt_setting: "health.manualZigbee2mqttSetting",
  check_zigbee2mqtt: "health.manualCheckZigbee2mqtt",
  check_mqtt_broker: "health.manualCheckMqttBroker",
  check_signins: "health.manualCheckSignins",
  network_settings: "health.manualNetworkSettings",
  set_up_mfa: "health.manualSetUpMfa",
  review_users: "health.manualReviewUsers",
  review_sessions: "health.manualReviewSessions",
  delete_token: "health.manualDeleteToken",
  review_token: "health.manualReviewToken",
  review_integrations: "health.manualReviewIntegrations",
  thread_credentials: "health.manualThreadCredentials",
  thread_settings: "health.manualThreadSettings",
  thread_border_router: "health.manualThreadBorderRouter",
  thread_add_router: "health.manualThreadAddRouter",
  thread_one_network: "health.manualThreadOneNetwork",
  webhook_local_only: "health.manualWebhookLocalOnly",
  set_up_monitor: "health.manualSetUpMonitor",
  use_secrets: "health.manualUseSecrets",
  phoenix_key_revoke: "health.manualPhoenixKeyRevoke",
  phoenix_key_expiry: "health.manualPhoenixKeyExpiry",
  phoenix_oauth_revoke: "health.manualPhoenixOauthRevoke",
  phoenix_mesa_on: "health.manualPhoenixMesaOn",
  update_custom_integration: "health.manualUpdateCustomIntegration",
  forwarded_headers: "health.manualForwardedHeaders",
  review_app: "health.manualReviewApp",
  app_port: "health.manualAppPort",
  review_integration_change: "health.manualReviewIntegrationChange",
  zwave_ping: "health.manualZwavePing",
  zwave_usb: "health.manualZwaveUsb",
};

/** What the update review found, said beside the release link. */
const REVIEW_KEYS: Record<string, string> = {
  not_read: "health.releaseNotesNotRead",
  breaking: "health.reviewBreaking",
  checked: "health.reviewChecked",
  bug_fixes: "health.reviewBugFixes",
  unverified: "health.reviewUnverified",
};

const SEVERITY_KEYS: Record<string, string> = { high: "health.severityHigh", medium: "health.severityMedium", low: "health.severityLow" };
const SEVERITY_ICONS: Record<string, IconName> = { high: "error", medium: "warning", low: "info" };

const COVERAGE_KEYS: Record<string, string> = {
  scanned: "health.coverageScanned",
  off: "health.coverageOff",
  skipped: "health.coverageSkipped",
  timed_out: "health.coverageTimedOut",
  cancelled: "health.coverageCancelled",
  failed: "health.coverageFailed",
};
/** Why a section was skipped, when the reason is the operator's to act on. */
const COVERAGE_REASON_KEYS: Record<string, string> = {
  no_model: "health.coverageNoModel",
  model_answer: "health.coverageModelAnswer",
  no_zigbee: "health.coverageNoZigbee",
  no_radio: "health.coverageNoRadio",
  no_apps: "health.coverageNoApps",
};

const STATUS_KEYS: Record<string, string> = {
  fixed: "health.statusFixed",
  remains: "health.statusRemains",
  firmware_not_back: "health.statusFirmwareNotBack",
};

const PROGRESS_KEYS: Record<string, string> = {
  waiting: "health.progressWaiting",
  running: "health.progressRunning",
  done: "health.progressDone",
  off: "health.coverageOff",
  timed_out: "health.coverageTimedOut",
  failed: "health.coverageFailed",
  cancelled: "health.coverageCancelled",
};

const IGNORE_HELP = {
  until_changed: "help.healthIgnoreUntilChanged",
  seven_days: "help.healthIgnoreSevenDays",
  always: "help.healthIgnoreAlways",
} as const;

const IGNORE_KEYS = {
  until_changed: "health.ignoreUntilChanged",
  seven_days: "health.ignoreSevenDays",
  always: "health.ignoreAlways",
} as const;

export function sectionLabel(section: string): string {
  return SECTION_KEYS[section] ? t(SECTION_KEYS[section]) : section;
}

function textParams(params: Record<string, unknown>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(params)) {
    if (typeof value === "number") out[key] = localeNumber(value);
    else if (typeof value === "string") out[key] = value;
  }
  return out;
}

/** The finding's problem in one line, from its code and parameters. */
export function problemText(finding: Pick<HealthFinding, "problem" | "params">): string {
  const key = PROBLEM_KEYS[finding.problem];
  return key ? t(key, textParams(finding.params ?? {})) : finding.problem;
}

function FineChip() {
  return (
    <span className="phx-outcome phx-health-severity phx-health-fine">
      <Icon name="success" size={14} />
      {t("health.verdictExpected")}
    </span>
  );
}

function SeverityChip({ severity }: { severity: string }) {
  return (
    <span className={`phx-outcome phx-health-severity phx-health-${severity}`}>
      <Icon name={SEVERITY_ICONS[severity] ?? "info"} size={14} />
      {t(SEVERITY_KEYS[severity] ?? "health.severityLow")}
    </span>
  );
}

/** A Findings row: one finding, or every finding of one kind folded together. */
interface Row {
  key: string;
  severity: string;
  section: string;
  problem: string;
  name: string;
  area: string | null;
  since: string | null;
  members: HealthFinding[];
}

function rowsOf(findings: HealthFinding[]): Row[] {
  const kinds = new Map<string, HealthFinding[]>();
  const fine = findings.filter((f) => f.verdict === "expected");
  for (const finding of findings.filter((f) => f.verdict !== "expected")) {
    const kind = `${finding.section}|${finding.problem}`;
    kinds.set(kind, [...(kinds.get(kind) ?? []), finding]);
  }
  const rows: Row[] = [];
  for (const [kind, members] of kinds) {
    if (members.length > GROUP_AT) {
      const worst = members.reduce((a, b) => (SEVERITY_ORDER[a.severity] <= SEVERITY_ORDER[b.severity] ? a : b));
      rows.push({ key: `group:${kind}`, severity: worst.severity, section: worst.section, problem: worst.problem,
        name: tn("health.groupName", members.length), area: null, since: null, members });
    } else {
      rows.push(...members.map((f) => ({ key: f.ref, severity: f.severity, section: f.section, problem: f.problem,
        name: f.name, area: f.area, since: f.since, members: [f] })));
    }
  }
  if (fine.length) {
    rows.push({ key: FINE_KEY, severity: "low", section: "", problem: "", name: tn("health.fineGroupName", fine.length),
      area: null, since: null, members: fine });
  }
  return rows;
}

function rowProblem(row: Row): string {
  if (row.key === FINE_KEY) return t("health.fineGroupProblem");
  return row.members.length > 1 ? t("health.groupProblem") : problemText(row.members[0]);
}

function statusText(finding: HealthFinding): string {
  if (finding.status && STATUS_KEYS[finding.status]) return t(STATUS_KEYS[finding.status]);
  if (finding.ignored) return t("health.statusIgnored");
  if (finding.not_scanned) return t("health.statusNotScanned");
  if (finding.new) return t("health.statusNew");
  return "";
}

// ---- Health Summary ------------------------------------------------------------------------

/** Before the first scan: a short welcome and one large Scan the Home button, or, with no provider account, what to add first. */
function HealthWelcome({ h }: { h: HealthState }) {
  const iconsOnly = useContext(DisplayModeContext) === "icons";
  const settings = useSettings();
  const label = t("health.scanStart");
  if (h.report?.providers === 0) {
    const add = t("health.addProvider");
    return (
      <div className="phx-health-welcome" data-guide="window.healthSummary#scan">
        <h3 className="phx-health-welcome-title">{t("health.welcomeTitle")}</h3>
        <p className="phx-health-welcome-text">{t("health.noProvider")}</p>
        <button type="button" className={`phx-health-scan-button${iconsOnly ? " is-icon-only" : ""}`} data-help="help.healthAddProvider"
          title={add} aria-label={iconsOnly ? add : undefined} onClick={() => settings?.reveal("providerAdd")}>
          <Icon name="add" size={40} />
          {!iconsOnly && <span>{add}</span>}
        </button>
      </div>
    );
  }
  return (
    <div className="phx-health-welcome" data-guide="window.healthSummary#scan">
      <h3 className="phx-health-welcome-title">{t("health.welcomeTitle")}</h3>
      <p className="phx-health-welcome-text">{t("health.welcomeText", { scan: label })}</p>
      <button type="button" className={`phx-health-scan-button${iconsOnly ? " is-icon-only" : ""}`} data-help="help.healthScanStart"
        title={label} aria-label={iconsOnly ? label : undefined} onClick={() => void h.startScan()}>
        <Icon name="scan" size={40} />
        {!iconsOnly && <span>{label}</span>}
      </button>
    </div>
  );
}

/** A red heart whose pulse line is swept by a highlight from left to right, like a heart monitor. */
function PulsingHeart({ size }: { size: number }) {
  const pulse = "M3.22 13H9.5l.5-1 2 4.5 2-7 1.5 3.5h5.27";
  return (
    <svg className="phx-pulsing-heart" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path className="phx-pulsing-heart-body" d="M2 9.5a5.5 5.5 0 0 1 9.591-3.676.56.56 0 0 0 .818 0A5.49 5.49 0 0 1 22 9.5c0 2.29-1.5 4-3 5.5l-5.492 5.313a2 2 0 0 1-3 .019L5 15c-1.5-1.5-3-3.2-3-5.5" />
      <path className="phx-pulsing-heart-line" d={pulse} pathLength={100} />
      <path className="phx-pulsing-heart-trace" d={pulse} pathLength={100} />
    </svg>
  );
}

/**
 * How far the model's review is: its steps (the findings' review is one or a few long calls, then the
 * control review and the summary), or the time it has run against how long this model took last time,
 * whichever is further. By time it reaches 90% when that time is up, then keeps creeping toward 99%, so
 * a slower review never looks stuck; only the end shows 100%.
 */
function reviewPercent(scan: HealthState["scan"]): number | null {
  if (typeof scan?.review !== "number") return null;
  const started = scan.review_started ? Date.parse(scan.review_started) : NaN;
  const expected = scan.review_expected ?? 0;
  const ratio = Number.isFinite(started) && expected > 0 ? Math.max(0, (Date.now() - started) / 1000 / expected) : 0;
  const byTime = ratio <= 1 ? 90 * ratio : 90 + 9 * (1 - Math.exp(-(ratio - 1)));
  return Math.min(99, Math.max(scan.review, Math.floor(byTime)));
}

/** While a scan runs: the large button in Scan the Home's place, which cancels the scan. */
function HealthScanning({ h }: { h: HealthState }) {
  const iconsOnly = useContext(DisplayModeContext) === "icons";
  const status = h.scan?.status;
  // Once the model reviews, the label never goes back to scanning; a stop reads as cancelling until the report is back.
  const analyzing = !h.cancelling && (status === "summarizing" || status === "done");
  const review = reviewPercent(h.scan);
  const label = h.cancelling || status === "cancelled" || status === "failed" ? t("health.cancelling")
    : analyzing ? (review !== null ? t("health.analyzingPercent", { percent: localePercent(status === "done" ? 100 : review) }) : t("health.analyzing"))
    : t("health.scanningNow");
  const cancel = t("health.scanPressCancel");
  return (
    <div className="phx-health-welcome phx-health-scanning" data-guide="window.healthSummary#scan">
      <button type="button" className={`phx-health-scan-button is-scanning${iconsOnly ? " is-icon-only" : ""}`} data-help="help.healthScanCancel"
        title={h.cancelling ? label : cancel} aria-label={h.cancelling ? label : `${label} ${cancel}`} disabled={h.cancelling} onClick={() => void h.cancelScan()}>
        <PulsingHeart size={iconsOnly ? 48 : 44} />
        {!iconsOnly && <span className="phx-health-scan-button-label">{label}</span>}
        {!iconsOnly && !h.cancelling && <span className="phx-health-scan-button-hint">{cancel}</span>}
      </button>
      {/* The model's review is most of a scan's wait, often minutes. */}
      {analyzing && <p className="phx-health-scan-patience">{t("health.analyzingTime")}<br />{t("health.analyzingPatience")}</p>}
    </div>
  );
}

const SUMMARY_GROUPS = [
  { key: "high", icon: "error", label: "health.severityHigh" },
  { key: "medium", icon: "warning", label: "health.severityMedium" },
  { key: "noteworthy", icon: "noteworthy", label: "health.noteworthy" },
] as const;

/**
 * The scan in brief: how many open findings, then the Health model's notable findings under High,
 * Medium and Noteworthy, each item led by icons of what it is about. A summary written before
 * items existed shows as its paragraphs.
 */
function HealthSummaryCard({ report, total }: { report: HealthReport; total: number }) {
  const summary = report.summary;
  const gone = report.resolved.length;
  const byRef = new Map(report.findings.map((f) => [f.ref, f]));
  const about = (refs: string[]) => refs.map((ref) => byRef.get(ref)).filter((f): f is HealthFinding => !!f);
  const items = summary?.items;
  const groups = items ? SUMMARY_GROUPS.filter((group) => (items[group.key]?.length ?? 0) > 0) : [];
  return (
    <section className="phx-health-summary-card" aria-labelledby="health-summary-heading" data-guide="window.healthSummary#results">
      <h3 className="phx-health-summary-title" id="health-summary-heading">{t("health.summaryHeading")}</h3>
      <p className="phx-health-summary-total">{tn("health.findingsTotal", total, { count: localeNumber(total) })}</p>
      {groups.length > 0 && <>
        <h4 className="phx-health-notable">{t("health.notableFindings")}</h4>
        {groups.map((group) => (
          <div key={group.key} className={`phx-health-notable-group phx-health-${group.key}`}>
            <p className="phx-health-notable-label"><Icon name={group.icon} size={16} />{t(group.label)}</p>
            <ul className="phx-health-notable-items">
              {items![group.key]!.map((item, i) => (
                <li key={i}>
                  <SubjectIcons findings={about(item.refs)} />
                  <span>{item.text}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </>}
      {!items && summary?.text && <>
        <h4 className="phx-health-notable">{t("health.notableFindings")}</h4>
        {summary.text.split(/\n\s*\n/).map((part) => part.trim()).filter(Boolean).map((part, i) => <p key={i} className="phx-health-summary-text">{part}</p>)}
      </>}
      {gone > 0 && (
        <ul className="phx-health-notable-items phx-health-gone">
          <li>
            <span className="phx-subject-icons" data-slots={2}><span className="phx-subject-icon"><Icon name="success" size={16} /></span></span>
            <span>{tn("health.resolvedCount", gone, { count: localeNumber(gone) })}</span>
          </li>
        </ul>
      )}
    </section>
  );
}

/** Why a scan that did not finish stopped, by the reason the server kept. */
const FAILURE_KEYS: Record<string, string> = {
  cancelled: "health.failureCancelled", access_ended: "health.failureAccessEnded", turned_off: "health.failureTurnedOff",
  restarted: "health.failureRestarted", no_model: "health.failureNoModel", rate_limit: "health.failureRateLimit",
  network: "health.failureNetwork", auth: "health.failureAuth", quota: "health.failureQuota", too_large: "health.failureTooLarge",
  internal_error: "health.failureInternal",
};

/** Health access and the last finished scan, one labelled line each, and why the newest scan failed. */
function HealthStatus({ h }: { h: HealthState }) {
  const scan = h.report?.scan;
  const failure = h.scanning ? null : h.report?.failure;
  return (
    <dl className="phx-health-status">
      <div>
        <dt>{t("health.accessStatusLabel")}</dt>
        <dd>{h.grant?.active ? t("health.accessStatusOn", { time: h.grant.expires_at ? localeClock(h.grant.expires_at) : "" }) : t("health.accessStatusOff")}</dd>
      </div>
      {scan && (
        <div>
          <dt>{t("health.lastScanLabel")}</dt>
          <dd>{formatDateTime(scan.finished_at)}</dd>
        </div>
      )}
      {failure && (
        <div className="phx-health-failure">
          <dt><Icon name="warning" size={16} />{t("health.scanFailedLabel")}</dt>
          <dd title={[formatDateTime(failure.at), failure.detail].filter(Boolean).join("\n")}>{t(FAILURE_KEYS[failure.reason] ?? "health.failureProvider")}</dd>
        </div>
      )}
    </dl>
  );
}

/** How many open findings the last scan has at each severity, as large tiles; one shows those findings in Findings. */
function HealthTiles({ counts, fine, shown, onShow }: { counts: Record<string, number>; fine: number; shown: string; onShow: (severity: string) => void }) {
  const tiles = [
    ...(["high", "medium", "low"] as const).map((severity) => ({
      key: severity, icon: SEVERITY_ICONS[severity] ?? "info", label: t(SEVERITY_KEYS[severity] ?? "health.severityLow"), count: counts[severity] ?? 0,
    })),
    ...(fine > 0 ? [{ key: "fine", icon: "success" as IconName, label: t("health.verdictExpected"), count: fine }] : []),
  ];
  return (
    <ul className="phx-health-tiles" aria-label={t("health.findings")}>
      {tiles.map((tile) => (
        <li key={tile.key}>
          <button type="button" className={`phx-health-tile phx-health-${tile.key}${tile.count ? "" : " is-zero"}`} disabled={!tile.count}
            aria-pressed={shown === tile.key} data-help="help.healthSeverityTile" onClick={() => onShow(tile.key)}>
            <Icon name={tile.icon} size={22} />
            <span className="phx-health-tile-count">{localeNumber(tile.count)}</span>
            <span className="phx-health-tile-label">{tile.label}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** How each section of a running scan stands, as a colored icon. */
const PROGRESS_ICONS: Record<string, IconName> = {
  waiting: "pending", running: "processing", done: "success", off: "denied", timed_out: "warning", failed: "error", cancelled: "statusCancelled",
};

function ScanProgress({ h }: { h: HealthState }) {
  const analyzing = h.scan?.status === "summarizing";
  return (
    <div className="phx-health-scan">
      <p className="sr-only" role="status">{t(analyzing ? "health.analyzing" : "health.scanningNow")}</p>
      <ul className="phx-health-progress">
        {Object.entries(h.scan?.sections ?? {}).map(([name, state]) => (
          <li key={name} className={`phx-health-progress-${state}`}>
            <Icon name={PROGRESS_ICONS[state] ?? "pending"} size={16} />
            <span>{sectionLabel(name)}</span>
            <span className="conversation-secondary">{t(PROGRESS_KEYS[state] ?? "health.progressWaiting")}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Who reviewed the last scan's findings, and the causes behind several of them, each with its findings folded away. */
function TriageNote({ report }: { report: HealthReport | null }) {
  const triage = report?.scan?.triage;
  if (!triage) return null;
  if (!triage.by) return <p className="conversation-secondary" data-guide="window.healthSummary#review">{t("health.triageNone")}</p>;
  const byRef = new Map((report?.findings ?? []).map((f) => [f.ref, f]));
  if (!(triage.unjudged ?? 0) && !(triage.causes?.length ?? 0)) return null;
  return (
    <div className="phx-health-triage" data-guide="window.healthSummary#review">
      {(triage.unjudged ?? 0) > 0 && <p className="conversation-secondary">{tn("health.triageUnjudged", triage.unjudged ?? 0)}</p>}
      {(triage.causes?.length ?? 0) > 0 && (
        <section className="phx-health-causes" aria-labelledby="health-causes-title">
          <h4 className="phx-health-heading" id="health-causes-title">{t("health.causesTitle")}</h4>
          {triage.causes!.map((cause, i) => (
            <div key={i} className="phx-health-cause">
              <p className="phx-health-cause-text"><SubjectIcons findings={cause.refs.map((ref) => byRef.get(ref)).filter((f): f is HealthFinding => !!f)} /><strong>{cause.cause}</strong></p>
              <details>
                <summary>{tn("health.causeFindings", cause.refs.length)}</summary>
                <ul className="phx-health-cause-findings">
                  {cause.refs.map((ref) => {
                    const member = byRef.get(ref);
                    return <li key={ref}>{member ? <><SubjectIcons findings={[member]} most={1} /><FindingName finding={member} /></> : ref}</li>;
                  })}
                </ul>
              </details>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}

const ENTITY_ID = /^[a-z0-9_]+\.[a-z0-9_]+$/;

/** Opens a Home Assistant page inside Home Assistant, as its own links do. */
function openHaPage(event: MouseEvent, path: string) {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  window.history.pushState(null, "", path);
  window.dispatchEvent(new CustomEvent("location-changed"));
}

/**
 * What a finding's copy button copies: an entity ID where there is one (an automation, script or scene
 * found by its config id is looked up in Home Assistant's states), else a device's ID, else the
 * object's own id, such as a dashboard's path. Nothing for people, sign-ins or tokens.
 */
function copyTarget(finding: HealthFinding): { text: string; label: string } | null {
  const id = finding.object_id;
  if (!id || SECURITY_SECTIONS.has(finding.section) || finding.agent_hidden) return null;
  if (ENTITY_ID.test(id)) return { text: id, label: t("health.copyEntityId") };
  if (finding.object_kind === "device") return { text: id, label: t("health.copyDeviceId") };
  if (["automation", "script", "scene"].includes(finding.object_kind)) {
    const states = (currentHass() as { states?: Record<string, { attributes?: Record<string, unknown> }> } | null)?.states ?? {};
    const direct = `${finding.object_kind}.${id}`;
    const entity = finding.object_kind === "script" && states[direct] ? direct
      : Object.keys(states).find((entityId) => entityId.startsWith(`${finding.object_kind}.`) && states[entityId].attributes?.id === id);
    if (entity) return { text: entity, label: t("health.copyEntityId") };
  }
  return { text: id, label: t("health.copyId") };
}

/** A finding's name, linked to where Home Assistant shows it, with a copy button for its ID. */
function FindingName({ finding }: { finding: HealthFinding }) {
  const path = haPath(finding);
  const copy = copyTarget(finding);
  return (
    <span className="phx-health-finding-ref">
      {path
        ? <a href={path} onClick={(event) => openHaPage(event.nativeEvent, path)}>{finding.name || finding.object_id}</a>
        : <span>{finding.name || finding.object_id}</span>}
      {copy && <CopyButton text={copy.text} label={copy.label} help="help.healthCopyEntityId" />}
    </span>
  );
}

/** Exactly what left the home for the AI provider: the summary's payload and the review's. */
function SentToModel({ report }: { report: HealthReport }) {
  const review = report.scan?.triage?.sent || report.scan?.control_review?.sent
    ? { ...(report.scan?.triage?.sent ? { findings: report.scan.triage.sent.findings } : {}),
        ...(report.scan?.control_review?.sent ? { control: report.scan.control_review.sent.items } : {}) }
    : null;
  const summary = report.summary?.sent ?? null;
  if (!review && !summary) return null;
  return (
    <Disclosure title={t("health.sentTitle")} guide="window.healthSummary#results" help="help.healthSent">
      {summary && <>
        <h5 className="phx-health-sent-part">{t("health.sentSummary")}</h5>
        <pre className="phx-health-sent">{JSON.stringify(summary, null, 2)}</pre>
      </>}
      {review && <>
        <h5 className="phx-health-sent-part">{t("health.sentReview")}</h5>
        <pre className="phx-health-sent">{JSON.stringify(review, null, 2)}</pre>
      </>}
    </Disclosure>
  );
}

export function HealthSummaryWindow() {
  const h = useHealth();
  const ensureOpen = useEnsureOpen();
  // The severity Findings shows, while its filters apply: that tile is on.
  const filtersApply = !useOnToolbar() || !!h?.findingsFiltersOpen;
  const tileShown = filtersApply ? h?.findingsSeverity ?? "" : "";
  // Rescan the Home leads the workspace toolbar once a scan exists; before it, the welcome has Scan the Home.
  const scanGroups: ToolGroup[] = h?.enabled && h.report?.scan ? [{
    id: "healthScan",
    label: t("health.summaryTitle"),
    tools: [{ id: "rescan", label: t("health.rescan"), icon: "scan", help: "help.healthScanStart", disabled: h.scanning, onSelect: () => void h.startScan() }],
  }] : [];
  const scanOnToolbar = useToolbarTools(scanGroups);
  if (!h) return null;
  if (!h.enabled) return <p className="audit-empty">{t("health.turnedOff")}</p>;
  const report = h.report;
  const scan = report?.scan;
  const counts = { high: 0, medium: 0, low: 0 } as Record<string, number>;
  let fine = 0;
  for (const finding of report?.findings ?? []) {
    if (finding.ignored || finding.status === "fixed") continue;
    if (finding.verdict === "expected") fine += 1;
    else counts[finding.severity] = (counts[finding.severity] ?? 0) + 1;
  }
  const total = fine + Object.values(counts).reduce((sum, n) => sum + n, 0);
  return (
    <div className="phx-health-summary" data-guide="window.healthSummary">
      {!scanOnToolbar && scanGroups.length > 0 && <InlineTools groups={scanGroups} />}
      {(scan || h.scanning || h.grant?.active || h.report?.failure) && <HealthStatus h={h} />}
      {h.actionError && <ErrorMsg msg={h.actionError} />}
      {h.error && <ErrorMsg msg={h.error} />}
      {h.scanning ? <><HealthScanning h={h} /><ScanProgress h={h} /></> : (
        <>
      {h.loading && !report && <Loading />}
      {report && !scan && <HealthWelcome h={h} />}
      {scan && (
        <>
          <HealthTiles counts={counts} fine={fine} shown={tileShown} onShow={(severity) => {
            // The tile that is on turns the filter off again.
            if (severity === tileShown) { h.setFindingsSeverity(""); return; }
            h.chooseTile(severity);
            ensureOpen("healthFindings");
          }} />
          {report && <HealthSummaryCard report={report} total={total} />}
          <TriageNote report={report} />
          <Disclosure title={t("health.coverage")} guide="window.healthSummary#results" help="help.healthCoverage">
            <dl className="phx-health-coverage">
              {Object.entries(scan.coverage).map(([name, cover]) => (
                <div key={name}>
                  <dt>{sectionLabel(name)}</dt>
                  <dd>
                    {t(COVERAGE_KEYS[cover.status] ?? "health.coverageScanned")}
                    {cover.reason && COVERAGE_REASON_KEYS[cover.reason] ? ` ${t(COVERAGE_REASON_KEYS[cover.reason])}` : ""}
                    {cover.checked ? ` ${t("health.coverageChecked", { count: localeNumber(cover.checked) })}` : ""}
                  </dd>
                </div>
              ))}
            </dl>
          </Disclosure>
          {report && <SentToModel report={report} />}
        </>
      )}
        </>
      )}
    </div>
  );
}

// ---- Findings -----------------------------------------------------------------------------

/** Health access (re-opened after it ended, or extended and ended while it runs) and clearing the results: a group of its own, after a divider. */
function accessTools(h: HealthState): ToolGroup[] {
  const active = !!h.grant?.active;
  const tools: ToolGroup["tools"] = [
    // Access that ended can start again on its own, after consent, without a new scan.
    ...(!active && h.report?.scan ? [
      { id: "reopen", label: t("health.accessReopen"), icon: "timer" as IconName, help: "help.healthAccessReopen", disabled: h.busy === "grant", onSelect: () => h.requestAccess() },
    ] : []),
    ...(active ? [
      { id: "extend", label: t("health.accessExtend"), short: t("health.accessExtendShort"), icon: "timer" as IconName, help: "help.healthAccessExtend", disabled: h.busy === "extend", onSelect: () => void h.extend() },
      { id: "end", label: t("health.accessEnd"), icon: "timerOff" as IconName, help: "help.healthAccessEnd", disabled: h.busy === "end", onSelect: () => void h.end() },
    ] : []),
    ...(h.report?.scan ? [
      { id: "clear", label: t("health.clearResults"), icon: "clearList" as IconName, help: "help.healthClearResults", disabled: h.scanning || h.busy === "clear", onSelect: h.askClear },
    ] : []),
  ];
  return tools.length ? [{ id: "healthAccess", label: t("health.accessTools"), tools }] : [];
}

export function HealthFindingsWindow() {
  const h = useHealth();
  useWorkspaceReset(() => h?.select(null));
  const ensureOpen = useEnsureOpen();
  const ignoredWindow = useWindowToggle("healthIgnored", true);
  const exclusionsWindow = useWindowToggle("healthExclusions", true);
  const settingsWindow = useWindowToggle("settingsHealth", true);
  const [section, setSection] = useState("");
  // Shared with Health Summary, whose tiles show one severity here.
  const severity = h?.findingsSeverity ?? "";
  const setSeverity = (value: string) => h?.setFindingsSeverity(value);
  const [search, setSearch] = useState("");
  const filtersOpen = !!h?.findingsFiltersOpen;
  const setFiltersOpen = (open: boolean | ((was: boolean) => boolean)) => h?.setFindingsFiltersOpen(typeof open === "function" ? open(filtersOpen) : open);
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const filtersApply = !useOnToolbar() || filtersOpen;
  const activeFilters = filtersApply ? (section ? 1 : 0) + (severity ? 1 : 0) + (search.trim() ? 1 : 0) : 0;
  // A tile chosen in Health Summary shows its severity alone, so the other filters clear.
  const tileChoices = h?.tileChoices ?? 0;
  const seenChoices = useRef(tileChoices);
  useEffect(() => {
    if (tileChoices === seenChoices.current) return;
    seenChoices.current = tileChoices;
    setSection("");
    setSearch("");
  }, [tileChoices]);
  const groups: ToolGroup[] = h ? [{
    id: "health",
    label: t("health.findings"),
    tools: [
      { id: "filters", label: activeFilters ? t("logs.filtersCount", { count: localeNumber(activeFilters) }) : t("logs.filters"), short: t("logs.filters"),
        icon: "filter", help: "help.filters", pressed: filtersOpen, badge: activeFilters || undefined, onSelect: () => setFiltersOpen((open) => !open) },
      // Selecting needs findings from a finished scan; Ignored Findings needs one ignored, or its window open.
      ...(h.report?.scan ? [{ id: "select", label: t("health.selectMany"), icon: "selectMultiple" as IconName, help: "help.healthSelectMany", pressed: selecting,
        onSelect: () => { setSelecting((on) => !on); setPicked(new Set()); } }] : []),
      ...(h.report?.findings.some((f) => f.ignored) || ignoredWindow?.open ? [{ id: "ignored", label: t("health.ignoredTitle"), icon: "ignore" as IconName,
        help: "help.healthIgnoredOpen", pressed: !!ignoredWindow?.open, onSelect: () => ignoredWindow?.toggle() }] : []),
      { id: "exclusions", label: t("health.exclusionsTitle"), icon: "clearFilters", help: "help.healthExclusionsOpen", pressed: !!exclusionsWindow?.open, onSelect: () => exclusionsWindow?.toggle() },
      { id: "settings", label: t("health.healthSettings"), icon: "settings", help: "help.healthSettingsOpen", pressed: !!settingsWindow?.open, onSelect: () => settingsWindow?.toggle() },
    ],
  }, ...accessTools(h)] : [];
  const onToolbar = useToolbarTools(groups);
  const rows = useMemo(() => {
    const visible = (h?.report?.findings ?? []).filter((f) => !f.ignored);
    const filtered = !filtersApply ? visible : visible.filter((f) => (!section || f.section === section)
      // Probably fine is its own choice, as on Health Summary's tiles, and the severities leave it out.
      && (!severity || (severity === "fine" ? f.verdict === "expected" : f.severity === severity && f.verdict !== "expected"))
      && matchesListSearch(`${f.name} ${f.object_id} ${sectionLabel(f.section)} ${problemText(f)} ${f.area ?? ""}`, search));
    return rowsOf(filtered);
  }, [h?.report, filtersApply, section, severity, search]);
  if (!h) return null;
  if (!h.enabled) return <p className="audit-empty">{t("health.turnedOff")}</p>;
  // The last results stay out of sight while a scan runs, and come back if it does not finish.
  if (h.scanning) return <p className="audit-empty">{t("health.whileScanning")}</p>;
  const showFilters = !onToolbar || filtersOpen;
  const columns: Column<Row>[] = [
    { id: "severity", label: t("health.colSeverity"), width: 110, sortValue: (r) => (r.key === FINE_KEY ? 4 : SEVERITY_ORDER[r.severity] ?? 3),
      cell: (r) => (r.key === FINE_KEY ? <FineChip /> : <SeverityChip severity={r.severity} />) },
    { id: "section", label: t("health.colSection"), width: 140, sortValue: (r) => sectionLabel(r.section), cell: (r) => sectionLabel(r.section) },
    { id: "name", label: t("health.colItem"), width: 220, maxWidth: 360, sortValue: (r) => r.name, title: (r) => r.name, cell: (r) => r.name },
    { id: "problem", label: t("health.colProblem"), width: 280, maxWidth: 480, sortValue: (r) => rowProblem(r), title: (r) => rowProblem(r), cell: (r) => rowProblem(r) },
    { id: "area", label: t("health.colArea"), width: 120, sortValue: (r) => r.area ?? "", cell: (r) => r.area ?? "" },
    { id: "status", label: t("health.colStatus"), width: 120, sortValue: (r) => (r.members.length === 1 ? statusText(r.members[0]) : ""),
      cell: (r) => (r.members.length === 1 ? statusText(r.members[0]) : "") },
  ];
  const pickedFindings = rows.filter((r) => picked.has(r.key)).flatMap((r) => r.members).filter((f) => !f.agent_hidden);
  return (
    <div className="phx-list-view phx-health-findings">
      {!onToolbar && <InlineTools groups={groups} />}
      <div className="phx-filters" hidden={!showFilters} data-guide="window.healthFindings#filters">
        <div className="filter-row">
          <select className="input input-auto" data-help="help.healthSectionFilter" value={section} onChange={(e) => setSection(e.target.value)} aria-label={t("health.colSection")}>
            <option value="">{t("health.allSections")}</option>
            {Object.keys(SECTION_KEYS).map((name) => <option key={name} value={name}>{sectionLabel(name)}</option>)}
          </select>
          <select className="input input-auto" data-help="help.healthSeverityFilter" value={severity} onChange={(e) => setSeverity(e.target.value)} aria-label={t("health.colSeverity")}>
            <option value="">{t("health.allSeverities")}</option>
            {(["high", "medium", "low"] as const).map((s) => <option key={s} value={s}>{t(SEVERITY_KEYS[s])}</option>)}
            <option value="fine">{t("health.verdictExpected")}</option>
          </select>
        </div>
        <div className="filter-row">
          <input type="search" className="input" value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder={t("health.search")} aria-label={t("health.search")} data-help="help.healthSearch" />
        </div>
      </div>
      {selecting && (
        <div className="phx-health-batch">
          <ActionButton icon="askAgent" label={t("health.askSelected", { count: localeNumber(pickedFindings.length) })} help="help.healthAskSelected"
            disabled={!pickedFindings.length || !!h.scanning} onClick={() => h.askAgent(pickedFindings)} />
        </div>
      )}
      {h.loading && !h.report && <Loading />}
      <div className="changes-table" data-guide="window.healthFindings#list">
        <ConfigTable
          id="healthFindings"
          label={t("health.findings")}
          defaultSort={{ column: "severity", dir: "asc" }}
          columns={columns}
          rows={rows}
          rowKey={(r) => r.key}
          selectedKey={h.selectedRef}
          onSelect={(r) => { h.select(r.key); ensureOpen("healthDetails"); }}
          rowLabel={(r) => (r.key === FINE_KEY ? [t("health.verdictExpected"), r.name] : [t(SEVERITY_KEYS[r.severity]), sectionLabel(r.section), r.name, rowProblem(r)]).join(t("common.listSeparator"))}
          rowHelp="help.healthRow"
          selection={selecting ? {
            picked,
            selectable: (r) => r.members.some((f) => !f.agent_hidden),
            onToggle: (key) => setPicked((prev) => { const next = new Set(prev); if (next.has(key)) next.delete(key); else next.add(key); return next; }),
            onToggleAll: () => setPicked((prev) => (rows.length > 0 && rows.every((r) => prev.has(r.key)) ? new Set() : new Set(rows.map((r) => r.key)))),
            all: rows.length > 0 && rows.every((r) => picked.has(r.key)),
            label: (r) => r.name,
            allLabel: t("health.pickAll"),
            help: "help.healthPick",
            allHelp: "help.healthPickAll",
          } : undefined}
          empty={h.loading ? null : <p className="audit-empty">{h.report?.scan ? t("health.noFindings") : t("health.neverScanned")}</p>}
        />
      </div>
      <ResultCount count={rows.length} query={`${section}|${severity}|${search}`} loading={h.loading} />
    </div>
  );
}

// ---- Finding Details ----------------------------------------------------------------------

/**
 * An automation's, script's or scene's own editor, from its entity ID: a script's id is its object id;
 * an automation's or scene's is the `id` attribute Home Assistant gives one it can edit. One without an
 * id (written in YAML without one) opens its list, searched for it.
 */
function editorPath(kind: string, entityId: string): string {
  const states = (currentHass() as { states?: Record<string, { attributes?: Record<string, unknown> }> } | null)?.states ?? {};
  const objectId = entityId.startsWith(`${kind}.`) ? entityId.slice(kind.length + 1) : entityId;
  const configId = kind === "script" ? objectId : states[entityId]?.attributes?.id;
  return typeof configId === "string" && configId
    ? `/config/${kind}/edit/${encodeURIComponent(configId)}`
    : `/config/${kind}/dashboard?search=${encodeURIComponent(entityId)}`;
}

/** Where Home Assistant shows this finding's object, by the kind of object it is. */
function haPath(finding: HealthFinding): string | null {
  const id = encodeURIComponent(finding.object_id);
  if (finding.section === "references") {
    // A reference holder's id is its config id, or a dashboard's url path.
    switch (finding.object_kind) {
      case "automation": case "script": case "scene": return `/config/${finding.object_kind}/edit/${id}`;
      case "dashboard": return `/${id}`;
      case "group": return `/config/entities?search=${encodeURIComponent(`group.${finding.object_id}`)}`;
      case "config_entry": return "/config/helpers";
      default: return null;
    }
  }
  if (finding.section === "apps") {
    // The app's own page, as the running Home Assistant routes it (it moved between versions).
    const page = finding.evidence?.page;
    return typeof page === "string" && page.startsWith("/") ? page : null;
  }
  if (finding.section === "core_changes") return `/config/integrations/integration/${id}`;
  if (SECURITY_SECTIONS.has(finding.section)) {
    // Where Home Assistant shows people, sessions and its own settings.
    if (finding.object_kind === "user") return "/config/users";
    if (finding.object_kind === "token") return "/profile/security";
    if (finding.object_kind === "automation") return `/config/automation/edit/${id}`;
    // Secrets sit in files Home Assistant has no page for; Phoenix's own access is in this panel.
    if (finding.object_kind === "file" || finding.section === "phoenix") return null;
    switch (finding.object_id) {
      case "http_bans": return "/config/network";
      case "admins": return "/config/users";
      case "integrations_added": return "/config/integrations/dashboard";
      case "http_proxies": case "external_url": case "proxy_sessions": return "/config/network";
      case "uptime_monitor": return "/config/integrations/dashboard";
      default: return "/config/logs";
    }
  }
  if (finding.object_kind === "package") return "/config/integrations/dashboard";
  if (finding.section === "radio" && finding.object_kind === "system") {
    // A network as a whole: its own page in Home Assistant, never the log.
    if (finding.object_id.startsWith("thread")) return "/config/thread";
    if (finding.object_id.startsWith("zha")) return "/config/zha/dashboard";
    if (finding.object_id.startsWith("matter")) return "/config/matter/dashboard";
    return "/config/integrations/integration/mqtt";
  }
  switch (finding.object_kind) {
    case "device": return `/config/devices/device/${id}`;
    case "entry": return `/config/integrations/integration/${encodeURIComponent(String(finding.params.domain ?? ""))}`;
    case "automation": case "script": case "scene": return editorPath(finding.object_kind, finding.object_id);
    case "repair": return "/config/repairs";
    case "statistic": return "/developer-tools/statistics";
    case "logger": case "system": return finding.object_id === "backup" ? "/config/backup" : "/config/logs";
    case "entity": return `/config/entities?search=${id}`;
    default: return null;
  }
}

/** The evidence fields an operator can act on, by key, with their labels. The battery estimate's
 * internals, entity and device ids, and raw issue data stay out: the problem text, the chart and
 * the item's name already say them. */
const EVIDENCE_KEYS: Record<string, string> = {
  reason: "health.evidenceReason",
  entities: "health.evidenceEntities",
  value: "health.evidenceState",
  spells: "health.evidenceSpells",
  battery_type: "health.evidenceBatteryType",
  release_url: "health.evidenceReleaseNotes",
  last_error: "health.evidenceLastError",
  samples: "health.evidenceSamples",
  drivers: "health.evidenceDrivers",
  last_automatic_backup: "health.evidenceLastAutomaticBackup",
  last_attempt: "health.evidenceLastAttempt",
  area_hints: "health.evidenceAreaHints",
  unit: "health.evidenceUnit",
  device_classes: "health.evidenceDeviceClasses",
  missing_entities: "health.evidenceMissingEntities",
  similar_entities: "health.evidenceSimilarEntities",
  card_paths: "health.evidenceCardPaths",
  backup_name: "health.evidenceBackupName",
  backup_locations: "health.evidenceBackupLocations",
  backup_destinations: "health.evidenceBackupDestinations",
  unreadable_locations: "health.evidenceUnreadableLocations",
  lqi: "health.evidenceLqi",
  rssi: "health.evidenceRssi",
  map_taken: "health.evidenceMapTaken",
  leaves: "health.evidenceLeaves",
  rejoins: "health.evidenceRejoins",
  since_days: "health.evidenceSinceDays",
  per_minute: "health.evidencePerMinute",
  last_backup: "health.evidenceLastBackup",
  thread_networks: "health.evidenceThreadNetworks",
  border_routers: "health.evidenceBorderRouters",
  channel: "health.evidenceChannel",
  queued: "health.evidenceQueued",
  last_triggered: "health.evidenceLastTriggered",
  addresses: "health.evidenceAddresses",
  address: "health.evidenceAddress",
  login_attempts_threshold: "health.evidenceLoginThreshold",
  ip_ban_enabled: "health.evidenceIpBanEnabled",
  users: "health.evidenceUsers",
  user: "health.evidenceUser",
  client: "health.evidenceClient",
  last_used: "health.evidenceLastUsed",
  signed_in: "health.evidenceSignedIn",
  created: "health.evidenceCreated",
  added: "health.evidenceAdded",
  integrations: "health.evidenceIntegrations",
  restarts: "health.evidenceRestarts",
  crashed: "health.evidenceCrashed",
  networks: "health.evidenceNetworks",
  allow_bypass_login: "health.evidenceAllowBypassLogin",
  proxies: "health.evidenceProxies",
  url: "health.evidenceUrl",
  lines: "health.evidenceLines",
  key: "health.evidenceKey",
  host: "health.evidenceHost",
  advisories: "health.evidenceAdvisories",
  fixed_in: "health.evidenceFixedIn",
  breaking_changes: "health.evidenceBreakingChanges",
  general_changes: "health.evidenceGeneralChanges",
  unverified_releases: "health.evidenceUnverifiedReleases",
  location: "health.evidenceLocation",
  locations: "health.evidenceLocations",
  unusual: "health.evidenceUnusual",
  proxy_addresses: "health.evidenceProxyAddresses",
  repository: "health.evidenceRepository",
  app_state: "health.evidenceAppState",
  rating: "health.evidenceRating",
  powers: "health.evidencePowers",
  ports: "health.evidencePorts",
  version: "health.evidenceVersion",
  codeowners: "health.evidenceCodeowners",
  documentation: "health.evidenceDocumentation",
  built_in_codeowners: "health.evidenceBuiltInCodeowners",
  built_in_quality: "health.evidenceBuiltInQuality",
  config_entries: "health.evidenceConfigEntries",
  commands: "health.evidenceCommands",
  middlewares: "health.evidenceMiddlewares",
  providers: "health.evidenceProviders",
  patched: "health.evidencePatched",
  description: "health.evidenceDescription",
  behind_it: "health.evidenceBehindIt",
  routed_through_it: "health.evidenceRoutedThroughIt",
  lost_share: "health.evidenceLostShare",
  route_failed: "health.evidenceRouteFailed",
  stage: "health.evidenceStage",
  messages_sent: "health.evidenceMessagesSent",
  dropped: "health.evidenceDropped",
  nak: "health.evidenceNak",
  can: "health.evidenceCan",
  ack_timeouts: "health.evidenceAckTimeouts",
  last_seen: "health.evidenceLastSeen",
};

/** What an app may do once its protection mode is off. */
const POWER_KEYS: Record<string, string> = {
  full_access: "health.powerFullAccess",
  docker_api: "health.powerDockerApi",
  host_pid: "health.powerHostPid",
};

/** An app's state as the Supervisor reports it. */
const APP_STATE_KEYS: Record<string, string> = {
  started: "health.appStarted",
  startup: "health.appStarting",
  stopped: "health.appStopped",
  error: "health.appError",
};

/** Why a sign-in place ranks High. */
const UNUSUAL_KEYS: Record<string, string> = {
  new_country: "health.unusualNewCountry",
  data_centre: "health.unusualDataCentre",
};

/** A country code in the reader's language, from the browser's own region names. */
function countryName(code: unknown): string {
  return typeof code === "string" && code ? regionName(code, displayedLanguage()) : "";
}

/** "United Kingdom, Andrews & Arnold Ltd": where an address is, as DB-IP's databases say. */
function placeText(value: unknown): string {
  const place = (value ?? {}) as { country?: unknown; network?: unknown };
  return [countryName(place.country), typeof place.network === "string" ? place.network : ""]
    .filter(Boolean).join(t("common.listSeparator"));
}

function evidenceValue(key: string, value: unknown) {
  if (key === "release_url") {
    return typeof value === "string" && /^https?:\/\//.test(value)
      ? <a href={value} target="_blank" rel="noopener noreferrer" data-help="help.healthReleaseNotes">{value}</a>
      : null;
  }
  if ((key === "last_automatic_backup" || key === "last_attempt" || key === "map_taken" || key === "last_backup" || key === "last_triggered"
    || key === "last_used" || key === "signed_in" || key === "created" || key === "added" || key === "last_seen")
    && typeof value === "string") return formatDateTime(value);
  if (key === "drivers" && Array.isArray(value)) {
    // Each automation, what it does to the device, through what, and when it runs.
    return <ul>{value.map((row, i) => {
      const item = (row ?? {}) as { by?: unknown; action?: unknown; via?: unknown; when?: unknown };
      const when = Array.isArray(item.when) ? item.when.map(String).join(t("common.listSeparator")) : "";
      return <li key={i}>{t("common.labelValue", { label: String(item.by ?? ""), value: String(item.action ?? "") })}
        {item.via ? ` (${String(item.via)})` : ""}{when ? `${t("common.listSeparator")}${when}` : ""}</li>;
    })}</ul>;
  }
  if (key === "spells" && Array.isArray(value)) {
    return <ul>{value.map((spell, i) => Array.isArray(spell) && (
      <li key={i}>{t("health.evidenceSpell", { from: formatDateTime(String(spell[0])), to: formatDateTime(String(spell[1])) })}</li>
    ))}</ul>;
  }
  if (key === "lines" && Array.isArray(value)) {
    // "12 password": the line, and the key written on it; a URL login gives the line alone.
    return <ul>{value.map((item, i) => {
      const [line, name] = String(item).split(" ", 2);
      return <li key={i}>{name ? t("health.evidenceLine", { line, key: name }) : t("health.evidenceLineOnly", { line })}</li>;
    })}</ul>;
  }
  if (key === "location" && value && typeof value === "object") return placeText(value) || null;
  if (key === "unusual" && Array.isArray(value)) {
    const reasons = value.filter((item): item is string => typeof item === "string" && !!UNUSUAL_KEYS[item]);
    return reasons.length ? <ul>{reasons.map((item) => <li key={item}>{t(UNUSUAL_KEYS[item])}</li>)}</ul> : null;
  }
  if (key === "locations" && Array.isArray(value)) {
    return <ul>{value.map((item, i) => {
      const address = String((item as { address?: unknown })?.address ?? "");
      return <li key={i}>{t("common.labelValue", { label: address, value: placeText(item) })}</li>;
    })}</ul>;
  }
  if (key === "powers" && Array.isArray(value)) {
    return <ul>{value.map((item) => <li key={String(item)}>{POWER_KEYS[String(item)] ? t(POWER_KEYS[String(item)]) : String(item)}</li>)}</ul>;
  }
  if (key === "app_state" && typeof value === "string") return APP_STATE_KEYS[value] ? t(APP_STATE_KEYS[value]) : value;
  if (key === "rating" && typeof value === "number") return t("health.ratingOutOf", { rating: value });
  if (key === "lost_share" && typeof value === "number") return t("health.percentValue", { percent: Math.round(value * 100) });
  if ((key === "restarts" || key === "crashed") && Array.isArray(value)) {
    return <ul>{value.map((item, i) => <li key={i}>{formatDateTime(String(item))}</li>)}</ul>;
  }
  if (Array.isArray(value)) {
    return key === "samples"
      ? <>{value.map((line, i) => <pre key={i} className="phx-health-sample">{String(line)}</pre>)}</>
      : <ul>{value.map((item, i) => <li key={i}>{String(item)}</li>)}</ul>;
  }
  if (typeof value === "boolean") return t(value ? "mesa.yes" : "mesa.no");
  return typeof value === "object" ? null : String(value);
}

function Evidence({ finding }: { finding: HealthFinding }) {
  const entries = Object.entries(finding.evidence ?? {})
    .filter(([key, value]) => EVIDENCE_KEYS[key] && !(finding.section === "batteries" && key === "reason")
      && value !== null && value !== undefined && value !== "" && !(Array.isArray(value) && !value.length))
    .map(([key, value]) => [key, evidenceValue(key, value)] as const)
    .filter(([, shown]) => shown !== null);
  if (!entries.length) return null;
  return (
    <>
      <dl className="phx-health-evidence">
        {entries.map(([key, shown]) => (
          <div key={key}>
            <dt>{t(EVIDENCE_KEYS[key])}</dt>
            <dd>{shown}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

function IgnoreMenu({ h, finding }: { h: HealthState; finding: HealthFinding }) {
  const items: MenuEntry[] = (Object.keys(IGNORE_KEYS) as (keyof typeof IGNORE_KEYS)[]).map((mode) => ({
    id: mode, label: t(IGNORE_KEYS[mode]), help: t(IGNORE_HELP[mode]),
    onSelect: () => void h.ignore(finding.ref, mode),
  }));
  const iconsOnly = useContext(DisplayModeContext) === "icons";
  return (
    <MenuButton label={t("health.ignore")} help="help.healthIgnore" icon={<Icon name="ignore" size={16} />} items={items}
      className={`btn btn-outline btn-sm phx-action${iconsOnly ? " is-icon-only" : ""}`}>
      {!iconsOnly && <span>{t("health.ignore")}</span>}
    </MenuButton>
  );
}

function BatteryChart({ finding }: { finding: HealthFinding }) {
  const [series, setSeries] = useState<HealthSeries | null>(null);
  useEffect(() => {
    let active = true;
    setSeries(null);
    api.getHealthSeries(finding.ref).then((next) => { if (active) setSeries(next); }).catch(() => undefined);
    return () => { active = false; };
  }, [finding.ref]);
  return series ? <HealthChart series={series} /> : null;
}

/** Fixes the panel queues for a whole group at once, in as few approvals as the server allows. */
const GROUP_FIXES: Record<string, { label: string; help: string; icon: IconName; eligible?: (f: HealthFinding) => boolean }> = {
  entity_remove: { label: "health.removeAll", help: "help.healthRemoveAll", icon: "delete" },
  // Only devices with one clear suggested area; the rest wait for a choice.
  device_area: { label: "health.setSuggestedAreas", help: "help.healthSetSuggestedAreas", icon: "check",
    eligible: (f) => typeof f.fix?.suggested === "string" && !!f.fix.suggested },
};

function GroupFix({ h, members }: { h: HealthState; members: HealthFinding[] }) {
  const kind = members[0]?.fix?.kind;
  const config = kind && members.every((f) => f.fix?.kind === kind) ? GROUP_FIXES[kind] : undefined;
  const open = members.filter((f) => f.status !== "fixed" && (config?.eligible?.(f) ?? true));
  const group = open.length > 0 ? config : undefined;
  if (!group) return null;
  const waiting = open.filter((f) => f.ref in h.queued);
  const approvals = [...new Set(waiting.map((f) => h.queued[f.ref]).filter(Boolean))];
  return (
    <>
      <ActionButton icon={group.icon} label={t(group.label, { count: localeNumber(open.length) })} help={group.help}
        busy={h.busy === `group:${open[0].ref}`} disabled={!!h.scanning || waiting.length === open.length}
        onClick={() => void h.queueGroupFix(open.map((f) => f.ref))} />
      {waiting.length > 0 && (
        <div className="phx-health-queued" role="status">
          <p>{t("health.fixQueued")}</p>
          {approvals.map((id) => (
            <ActionButton key={id} icon="approvals" label={t("health.reviewApproval")} help="help.healthReviewApproval"
              onClick={() => h.reviewApproval(id)} />
          ))}
        </div>
      )}
    </>
  );
}

/** Fixes the panel queues for approval itself: nothing to choose, so no agent is needed. */
const DIRECT_FIXES: Record<string, { label: string; help: string; explain: string }> = {
  zigbee_map: { label: "health.mapMesh", help: "help.healthMapMesh", explain: "health.mapMeshExplain" },
  matter_map: { label: "health.mapMatter", help: "help.healthMapMatter", explain: "health.mapMatterExplain" },
  zwave_routes: { label: "health.rebuildRoutes", help: "help.healthRebuildRoutes", explain: "health.rebuildRoutesExplain" },
  zwave_reinterview: { label: "health.reinterviewZwave", help: "help.healthReinterviewZwave", explain: "health.reinterviewZwaveExplain" },
  zwave_remove_failed: { label: "health.removeFailed", help: "help.healthRemoveFailed", explain: "health.removeFailedExplain" },
  entity_remove: { label: "health.removeOne", help: "help.healthRemoveOne", explain: "health.removeExplain" },
  unused_helper: { label: "health.removeOne", help: "help.healthRemoveUnused", explain: "health.removeUnusedExplain" },
  unused_script: { label: "health.removeOne", help: "help.healthRemoveUnused", explain: "health.removeUnusedExplain" },
  zigbee_availability: { label: "health.turnOnAvailability", help: "help.healthTurnOnAvailability", explain: "health.turnOnAvailabilityExplain" },
  thread_preferred: { label: "health.makePreferred", help: "help.healthMakePreferred", explain: "health.makePreferredExplain" },
  security_revoke_key: { label: "health.revokeKey", help: "help.healthRevokeKey", explain: "health.revokeKeyExplain" },
  security_revoke_oauth: { label: "health.removeSignIn", help: "help.healthRemoveSignIn", explain: "health.removeSignInExplain" },
  security_delete_token: { label: "health.deleteToken", help: "help.healthDeleteToken", explain: "health.deleteTokenExplain" },
  security_mesa_on: { label: "health.turnOnMesa", help: "help.healthTurnOnMesa", explain: "health.turnOnMesaExplain" },
  security_app_protect: { label: "health.protectApp", help: "help.healthProtectApp", explain: "health.protectAppExplain" },
  webhook_local_only: { label: "health.makeLocalOnly", help: "help.healthMakeLocalOnly", explain: "health.makeLocalOnlyExplain" },
};

/** A fix the panel queues itself: one with nothing to choose, such as a single stored Thread network. */
function directFix(finding: HealthFinding) {
  if (!finding.fix || finding.agent_hidden) return undefined;
  const choices = (finding.fix as { choices?: unknown }).choices;
  if (finding.fix.kind === "thread_preferred" && !(Array.isArray(choices) && choices.length === 1)) return undefined;
  return DIRECT_FIXES[finding.fix.kind];
}

/** A new sign-in place: forgetting it keeps it unusual, so the next checkup reports it again. */
function ForgetPlace({ finding }: { finding: HealthFinding }) {
  const [state, setState] = useState<"idle" | "asking" | "busy" | "done" | "failed">("idle");
  const askBox = useRef<HTMLSpanElement | null>(null);
  useClickAway(askBox, () => setState("idle"), state === "asking");
  const address = finding.evidence?.address;
  const userId = finding.object_id.split(":", 1)[0];
  if (finding.problem !== "signin_new_place" || typeof address !== "string" || !userId) return null;
  const forget = async () => {
    setState("busy");
    try {
      await api.forgetHealthPlaces({ user_id: userId, address });
      setState("done");
    } catch {
      setState("failed");
    }
  };
  return (
    <>
      {/* Forgetting asks once more in place; a click anywhere else cancels. */}
      {state === "asking" || state === "busy" ? (
        <span className="row-actions" ref={askBox}>
          <ActionButton icon="delete" label={t("health.placesForgetPlace")} help="help.healthForgetPlace" className="btn btn-danger btn-sm"
            busy={state === "busy"} onClick={() => void forget()} />
          <ActionButton icon="undo" label={t("settings.cancel")} help="help.cancelAction" className="btn btn-outline btn-sm"
            busy={state === "busy"} onClick={() => setState("idle")} />
        </span>
      ) : (
        <ActionButton icon="delete" label={t("health.placesForgetPlace")} help="help.healthForgetPlace"
          disabled={state === "done"} onClick={() => setState("asking")} />
      )}
      {state === "done" && <p className="conversation-secondary" role="status">{t("health.placesForgotten")}</p>}
      {state === "failed" && <ErrorMsg msg={t("health.actionFailed")} />}
    </>
  );
}

function FindingActions({ h, finding }: { h: HealthState; finding: HealthFinding }) {
  const path = haPath(finding);
  const direct = directFix(finding);
  return (
    <div className="phx-health-actions">
      <ForgetPlace finding={finding} />
      {direct && (
        <ActionButton icon="scan" label={t(direct.label)} help={direct.help} busy={h.busy === `fix:${finding.ref}`}
          disabled={!!h.scanning || finding.ref in h.queued} onClick={() => void h.queueFix(finding.ref)} />
      )}
      {!finding.agent_hidden && !direct && (
        <ActionButton icon="askAgent" label={t(finding.fixable ? "health.askAgent" : "health.askExplain")}
          help={finding.fixable ? "help.healthAskAgent" : "help.healthAskExplain"} disabled={!!h.scanning} onClick={() => h.askAgent([finding])} />
      )}
      {path && <ActionButton icon="openExternal" label={t("health.openInHa")} help="help.healthOpenInHa" onClick={() => { window.history.pushState(null, "", path); window.dispatchEvent(new CustomEvent("location-changed")); }} />}
      {h.grant?.active && <ActionButton icon="refresh" label={t("health.checkAgain")} help="help.healthCheckAgain" busy={h.busy === `check:${finding.ref}`} onClick={() => void h.check(finding.ref)} />}
      <IgnoreMenu h={h} finding={finding} />
    </div>
  );
}

/** The reviewer's verdict with its reason, the rules' severity when it differs, and the controls to overrule it. */
function Judgement({ h, finding }: { h: HealthState; finding: HealthFinding }) {
  if (finding.agent_hidden) return null;
  const triage = h.report?.scan?.triage;
  const cause = finding.triage?.cause !== undefined ? triage?.causes?.[finding.triage.cause] : undefined;
  const busy = h.busy === `verdict:${finding.ref}`;
  const by = finding.verdict_by === "admin" ? t("health.judgedAdmin")
    : finding.verdict ? t(finding.verdict_by === "decision" ? "health.judgedDecision" : "health.judgedModel", { model: triage?.model ?? "" }) : "";
  return (
    <div className="phx-health-judgement" data-guide="window.healthDetails#judgement">
      {finding.verdict && (
        <p><strong>{t(VERDICT_KEYS[finding.verdict] ?? "health.verdictUnsure")}</strong>{finding.triage?.reason && finding.verdict_by !== "admin" ? ` ${finding.triage.reason}` : ""}</p>
      )}
      {by && <p className="conversation-secondary">{by}</p>}
      {finding.rule_severity && <p className="conversation-secondary">{t("health.ruleSeverity", { severity: t(SEVERITY_KEYS[finding.rule_severity]) })}</p>}
      {cause && <p className="conversation-secondary">{t("health.sharedCause", { cause: cause.cause })}</p>}
      <div className="phx-health-actions">
        {finding.verdict !== "expected" && <ActionButton icon="success" label={t("health.markFine")} help="help.healthMarkFine" busy={busy} onClick={() => void h.setVerdict(finding.ref, "expected")} />}
        {finding.verdict === "expected" && <ActionButton icon="warning" label={t("health.markReal")} help="help.healthMarkReal" busy={busy} onClick={() => void h.setVerdict(finding.ref, "real")} />}
        {finding.verdict_by === "admin" && <ActionButton icon="undo" label={t("health.useReviewerVerdict")} help="help.healthUseReviewerVerdict" busy={busy} onClick={() => void h.setVerdict(finding.ref, null)} />}
      </div>
    </div>
  );
}

function FindingBody({ h, finding }: { h: HealthState; finding: HealthFinding }) {
  return (
    <div className="phx-health-finding">
      <p className="phx-health-finding-head"><SeverityChip severity={finding.severity} /> {sectionLabel(finding.section)}</p>
      <h3 className="phx-health-finding-name">{finding.name}</h3>
      <p>{problemText(finding)}</p>
      {finding.since && <p className="conversation-secondary">{t("health.since", { time: formatDateTime(finding.since) })}</p>}
      {finding.area && <p className="conversation-secondary">{t("health.area", { area: finding.area })}</p>}
      {finding.affects.length > 0 && (
        <div>
          <p>{tn("health.affects", finding.affects.length)}</p>
          <ul className="phx-health-affects">{finding.affects.map((name) => <li key={name}>{name}</li>)}</ul>
        </div>
      )}
      {finding.fix ? <p>{t(directFix(finding)?.explain ?? "health.fixAvailable")}</p> : finding.manual && <p>{t(MANUAL_KEYS[finding.manual] ?? "health.manualNoFix")}</p>}
      {finding.agent_hidden && <p className="conversation-secondary">{t("health.agentHidden")}</p>}
      {statusText(finding) && <p className="conversation-secondary">{statusText(finding)}</p>}
      {finding.ref in h.queued && finding.status !== "fixed" && (
        <div className="phx-health-queued" role="status">
          <p>{t("health.fixQueued")}</p>
          {h.queued[finding.ref] && (
            <ActionButton icon="approvals" label={t("health.reviewApproval")} help="help.healthReviewApproval"
              onClick={() => h.reviewApproval(h.queued[finding.ref])} />
          )}
        </div>
      )}
      <Judgement h={h} finding={finding} />
      {finding.section === "updates" && typeof finding.params.review === "string" && REVIEW_KEYS[finding.params.review] && (
        <p>{t(REVIEW_KEYS[finding.params.review])}</p>
      )}
      {finding.section === "batteries" && !finding.agent_hidden && <BatteryChart finding={finding} />}
      <Evidence finding={finding} />
      <FindingActions h={h} finding={finding} />
    </div>
  );
}

export function HealthDetailsWindow() {
  const h = useHealth();
  if (!h) return null;
  if (!h.enabled) return <p className="audit-empty">{t("health.turnedOff")}</p>;
  if (h.scanning) return <p className="audit-empty">{t("health.whileScanning")}</p>;
  const ref = h.selectedRef;
  if (!ref) return <p className="audit-empty">{t("health.chooseFinding")}</p>;
  if (ref === FINE_KEY) {
    const members = (h.report?.findings ?? []).filter((f) => !f.ignored && f.verdict === "expected");
    if (!members.length) return <p className="audit-empty">{t("health.chooseFinding")}</p>;
    return (
      <div className="phx-health-finding">
        <p className="phx-health-finding-head"><FineChip /></p>
        <h3 className="phx-health-finding-name">{tn("health.fineGroupName", members.length)}</h3>
        <p>{t("health.fineGroupProblem")}</p>
        <ul className="phx-health-members">
          {members.map((f) => (
            <li key={f.ref}>
              <button type="button" className="btn btn-link" data-help="help.healthMember" onClick={() => h.select(f.ref)}>{f.name}</button>
              {f.triage?.reason && f.verdict_by !== "admin" && <span className="conversation-secondary"> {f.triage.reason}</span>}
            </li>
          ))}
        </ul>
      </div>
    );
  }
  if (ref.startsWith("group:")) {
    const kind = ref.slice("group:".length);
    const members = (h.report?.findings ?? []).filter((f) => !f.ignored && f.verdict !== "expected" && `${f.section}|${f.problem}` === kind);
    if (!members.length) return <p className="audit-empty">{t("health.chooseFinding")}</p>;
    const fixable = members.filter((f) => !f.agent_hidden);
    return (
      <div className="phx-health-finding">
        <p className="phx-health-finding-head"><SeverityChip severity={members[0].severity} /> {sectionLabel(members[0].section)}</p>
        <h3 className="phx-health-finding-name">{tn("health.groupName", members.length)}</h3>
        <p>{problemText(members[0])}</p>
        {fixable.length > 0 && <ActionButton icon="askAgent" label={t("health.askAll", { count: localeNumber(fixable.length) })} help="help.healthAskAll" disabled={!!h.scanning} onClick={() => h.askAgent(fixable)} />}
        <GroupFix h={h} members={fixable} />
        <ul className="phx-health-members">
          {members.map((f) => (
            <li key={f.ref}>
              <button type="button" className="btn btn-link" data-help="help.healthMember" onClick={() => h.select(f.ref)}>{f.name}</button>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  const finding = h.report?.findings.find((f) => f.ref === ref);
  if (!finding) return <p className="audit-empty">{t("health.chooseFinding")}</p>;
  return <FindingBody h={h} finding={finding} />;
}

// ---- Ignored Findings ---------------------------------------------------------------------

export function HealthIgnoredWindow() {
  const h = useHealth();
  if (!h) return null;
  const ignored = (h.report?.findings ?? []).filter((f) => f.ignore);
  return (
    <div className="phx-window-pad phx-settings phx-health-ignored" data-guide="window.healthIgnored">
      {!ignored.length ? <p className="audit-empty">{t("health.noIgnored")}</p> : ignored.map((f) => (
        // The finding on the left, how long it stays hidden under it, and Show Again on the right.
        <div key={f.ref} className="toggle-row">
          <div className="toggle-label">
            <span>{f.name}</span>
            <small>{problemText(f)}{t("common.listSeparator")}{t(IGNORE_KEYS[(f.ignore?.mode ?? "always") as keyof typeof IGNORE_KEYS] ?? "health.ignoreAlways")}</small>
          </div>
          <ActionButton icon="undo" label={t("health.unignore")} help="help.healthUnignore" busy={h.busy === `unignore:${f.ref}`} onClick={() => void h.unignore(f.ref)} />
        </div>
      ))}
    </div>
  );
}

// ---- Health Settings ----------------------------------------------------------------------

interface NumberSetting { key: keyof HealthSettings; label: string; help: string; min: number; max: number; step: number }
const BATTERY_SETTINGS: NumberSetting[] = [
  { key: "battery_high_days", label: "health.setBatteryHigh", help: "help.healthSetBatteryHigh", min: 1, max: 365, step: 1 },
  { key: "battery_medium_days", label: "health.setBatteryMedium", help: "help.healthSetBatteryMedium", min: 1, max: 730, step: 1 },
  { key: "battery_empty_level", label: "health.setBatteryEmpty", help: "help.healthSetBatteryEmpty", min: 0, max: 50, step: 1 },
];
const CHECK_SETTINGS: NumberSetting[] = [
  { key: "offline_grace_minutes", label: "health.setOfflineGrace", help: "help.healthSetOfflineGrace", min: 5, max: 10080, step: 5 },
  { key: "automation_idle_days", label: "health.setAutomationIdle", help: "help.healthSetAutomationIdle", min: 0, max: 3650, step: 1 },
];

type Save = (patch: Partial<HealthSettings>) => Promise<void>;

/** One threshold on its name's line, saved shortly after the last change, on leaving it, or on Enter. */
function HealthNumberRow({ item, value, saving, save }: { item: NumberSetting; value: number; saving: boolean; save: Save }) {
  const [input, setInput] = useState(String(value));
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => { setInput(String(value)); }, [value]);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const commit = (raw: string) => {
    window.clearTimeout(timer.current);
    const n = parseInt(raw, 10);
    if (Number.isNaN(n)) { setInput(String(value)); return; }
    const clamped = Math.max(item.min, Math.min(item.max, n));
    setInput(String(clamped));
    if (clamped !== value) void save({ [item.key]: clamped });
  };
  const help = t(item.help);
  return (
    <div className="toggle-row" {...helpRow(help)}>
      <SettingLabel help={help}><span>{t(item.label)}</span></SettingLabel>
      <NumberField className="input input-auto" min={item.min} max={item.max} step={item.step} aria-label={t(item.label)}
        data-help={item.help} value={input} busy={saving}
        onChange={(e) => { setInput(e.target.value); window.clearTimeout(timer.current); const raw = e.target.value; timer.current = window.setTimeout(() => commit(raw), 600); }}
        onBlur={() => commit(input)}
        onKeyDown={(e) => { if (e.key === "Enter" && !isImeKey(e)) commit(input); }} />
    </div>
  );
}

/** The account and model the Health agent, the scan summary and model judgement use. */
function HealthModelChoice({ settings, saving, save }: { settings: HealthSettings; saving: boolean; save: Save }) {
  const [accounts, setAccounts] = useState<AgentCliInstance[] | null>(null);
  const [models, setModels] = useState<string[]>([]);
  useEffect(() => { api.getAgentCliProviders().then((r) => setAccounts(r.instances)).catch(() => setAccounts([])); }, []);
  useEffect(() => {
    setModels([]);
    if (!settings.instance_id) return;
    api.getAgentCliModels(settings.instance_id).then((r) => setModels(r.models)).catch(() => setModels([]));
  }, [settings.instance_id]);
  const account = accounts?.find((item) => item.id === settings.instance_id);
  return (
    <>
      <div className="toggle-row toggle-row-stacked-control" {...helpRow(t("help.healthSetAccount"))}>
        <SettingLabel help={t("help.healthSetAccount")}><span>{t("health.setAccount")}</span></SettingLabel>
        <BusySelect className="input input-auto" data-help="help.healthSetAccount" aria-label={t("health.setAccount")}
          value={settings.instance_id} busy={saving} disabled={!accounts}
          onChange={(e) => void save({ instance_id: e.target.value, model: "" })}>
          <option value="">{t("health.setAccountChat")}</option>
          {accounts?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </BusySelect>
      </div>
      {settings.instance_id && (
        <div className="toggle-row toggle-row-stacked-control" {...helpRow(t("help.healthSetModel"))}>
          <SettingLabel help={t("help.healthSetModel")}><span>{t("health.setModel")}</span></SettingLabel>
          <BusySelect className="input input-auto" data-help="help.healthSetModel" aria-label={t("health.setModel")}
            value={settings.model} busy={saving} onChange={(e) => void save({ model: e.target.value })}>
            <option value="">{t("health.setModelDefault")}</option>
            {settings.model && !models.includes(settings.model) && <option value={settings.model}>{settings.model}</option>}
            {models.map((model) => <option key={model} value={model}>{account ? modelLabel(account.kind, model) : model}</option>)}
          </BusySelect>
        </div>
      )}
    </>
  );
}

/** Health Checkup settings below the switch, in Settings, laid out as every Settings window is: the model,
 * then the thresholds by what they rank, then a switch for each section, folded until opened. */
export function HealthSettingsBody() {
  const [settings, setSettings] = useState<HealthSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const savingRef = useRef(false);
  savingRef.current = saving;
  // The settings are shared: another Health Settings window, another administrator or the API may
  // change them while this one is open. A save here tells the other windows; any window reads them
  // again when the page comes back into focus, so a choice never shows what is no longer saved.
  useEffect(() => {
    let live = true;
    const load = () => api.getHealthSettings().then((next) => { if (live && !savingRef.current) setSettings(next); })
      .catch((e) => { if (live) setError(e instanceof Error ? e.message : t("health.loadFailed")); });
    const saved = (e: Event) => { const next = (e as CustomEvent<HealthSettings>).detail; if (live && next) setSettings(next); };
    const visible = () => { if (document.visibilityState === "visible") void load(); };
    void load();
    window.addEventListener(HEALTH_SETTINGS_EVENT, saved);
    window.addEventListener("focus", visible);
    document.addEventListener("visibilitychange", visible);
    return () => {
      live = false;
      window.removeEventListener(HEALTH_SETTINGS_EVENT, saved);
      window.removeEventListener("focus", visible);
      document.removeEventListener("visibilitychange", visible);
    };
  }, []);
  if (error && !settings) return <ErrorMsg msg={error} />;
  if (!settings) return <Loading />;
  const save = async (patch: Partial<HealthSettings>) => {
    setSaving(true);
    setError(null);
    try {
      const next = await api.putHealthSettings(patch);
      setSettings(next);
      window.dispatchEvent(new CustomEvent(HEALTH_SETTINGS_EVENT, { detail: next }));
    } catch (e) {
      setError(e instanceof Error ? e.message : t("health.actionFailed"));
    } finally {
      setSaving(false);
    }
  };
  // Outside lookups say what leaves the home; every other section shares one line.
  const sectionHelpKey = (name: string) => name === "outside" ? "help.healthSetOutside" : "help.healthSetSection";
  const sectionRow = (name: string) => (
    <div key={name} className="toggle-row" {...helpRow(t(sectionHelpKey(name)))}>
      <SettingLabel help={t(sectionHelpKey(name))}><span>{sectionLabel(name)}</span></SettingLabel>
      <label className={`toggle-switch${saving ? " disabled" : ""}`}>
        <input type="checkbox" aria-label={sectionLabel(name)} data-help={sectionHelpKey(name)} checked={settings.sections[name] === true || (settings.sections[name] !== false && name !== "outside")}
          disabled={saving} onChange={(e) => void save({ sections: { ...settings.sections, [name]: e.target.checked } })} />
        <span className="toggle-switch-track" />
      </label>
    </div>
  );
  return (
    <div className="phx-health-settings-body" data-guide="window.settingsHealth#thresholds">
      {error && <ErrorMsg msg={error} />}
      <div className="toggle-row" {...helpRow(t("help.healthSecurityEnable"))}>
        <SettingLabel help={t("help.healthSecurityEnable")}><span>{t("health.securityEnableLabel")}</span></SettingLabel>
        <label className={`toggle-switch${saving ? " disabled" : ""}`}>
          <input type="checkbox" aria-label={t("health.securityEnableLabel")} data-help="help.healthSecurityEnable"
            checked={settings.security_enabled !== false} disabled={saving}
            onChange={(e) => void save({ security_enabled: e.target.checked })} />
          <span className="toggle-switch-track" />
        </label>
      </div>
      <HealthModelChoice settings={settings} saving={saving} save={save} />
      <section className="phx-settings-section" aria-labelledby="phx-health-set-batteries">
        <h3 id="phx-health-set-batteries" className="phx-section-title">{t("health.sectionBatteries")}</h3>
        {BATTERY_SETTINGS.map((item) => <HealthNumberRow key={item.key} item={item} value={settings[item.key] as number} saving={saving} save={save} />)}
      </section>
      <section className="phx-settings-section" aria-labelledby="phx-health-set-checks">
        <h3 id="phx-health-set-checks" className="phx-section-title">{t("health.setChecksTitle")}</h3>
        {CHECK_SETTINGS.map((item) => <HealthNumberRow key={item.key} item={item} value={settings[item.key] as number} saving={saving} save={save} />)}
        <div className="toggle-row toggle-row-stacked-control" {...helpRow(t("help.healthSetDatabaseWindow"))}>
          <SettingLabel help={t("help.healthSetDatabaseWindow")}><span>{t("health.setDatabaseWindow")}</span></SettingLabel>
          <BusySelect className="input input-auto" data-help="help.healthSetDatabaseWindow" aria-label={t("health.setDatabaseWindow")}
            value={settings.database_window_days} busy={saving} onChange={(e) => void save({ database_window_days: Number(e.target.value) })}>
            <option value={1}>{t("health.setDatabaseWindowDay")}</option>
            <option value={7}>{t("health.setDatabaseWindowWeek")}</option>
          </BusySelect>
        </div>
      </section>
      <Disclosure title={t("health.setSections")} guide="window.settingsHealth#sections" help="settings.healthSectionsHelp">
        <div className="phx-setting-checks">
          {Object.keys(SECTION_KEYS).filter((name) => !SECURITY_SECTIONS.has(name)).map(sectionRow)}
          {settings.security_enabled !== false && <>
            <h4 className="phx-section-title">{t("health.securityTitle")}</h4>
            {Object.keys(SECTION_KEYS).filter((name) => SECURITY_SECTIONS.has(name)).map(sectionRow)}
          </>}
        </div>
      </Disclosure>
      {settings.security_enabled !== false && (
        <Disclosure title={t("health.placesTitle")} guide="window.settingsHealth#places" help="help.healthPlaces">
          <SigninPlaces />
        </Disclosure>
      )}
    </div>
  );
}

/** The usual sign-in places per user, each forgettable, and Forget all. Only Phoenix's own record changes. */
/**
 * Usual sign-in places, one line each: the address, where it is (while the outside lookups are on) and
 * when it was last seen, cut short with the whole line on hover, and its Forget button at the right.
 * Every Forget asks once more in place, as Remove does elsewhere; a click anywhere else cancels.
 */
function SigninPlaces() {
  const [places, setPlaces] = useState<HealthPlaces | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const askBox = useRef<HTMLSpanElement | null>(null);
  useClickAway(askBox, () => setAsking(null), asking !== null && busy === null);
  useEffect(() => { api.getHealthPlaces().then(setPlaces).catch((e) => setError(e instanceof Error ? e.message : t("health.loadFailed"))); }, []);
  if (error && !places) return <ErrorMsg msg={error} />;
  if (!places) return <Loading />;
  const forget = async (id: string, body: { user_id?: string; address?: string }) => {
    setBusy(id);
    setError(null);
    try {
      setPlaces(await api.forgetHealthPlaces(body));
      setAsking(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("health.actionFailed"));
    } finally {
      setBusy(null);
    }
  };
  const forgetButton = (id: string, label: string, help: string, body: { user_id?: string; address?: string }, icon: IconName = "delete") => (
    asking === id ? (
      <span className="row-actions phx-health-places-ask" ref={askBox}>
        <ActionButton icon={icon} label={label} help={help} className="btn btn-danger btn-sm" busy={busy === id} onClick={() => void forget(id, body)} />
        <ActionButton icon="undo" label={t("settings.cancel")} help="help.cancelAction" className="btn btn-outline btn-sm" busy={busy === id} onClick={() => setAsking(null)} />
      </span>
    ) : (
      <ActionButton icon={icon} label={label} help={help} className="btn btn-outline btn-sm" disabled={busy !== null} onClick={() => setAsking(id)} />
    )
  );
  return (
    <div className="phx-health-places">
      {error && <ErrorMsg msg={error} />}
      <p className="conversation-secondary">{t("health.placesIntro")}</p>
      {places.users.length === 0 && <p>{t("health.placesNone")}</p>}
      {places.users.map((user) => (
        <section key={user.user_id} className="phx-health-places-user" aria-label={user.name}>
          <div className="phx-health-places-row phx-health-places-head">
            <h4 className="phx-section-title phx-health-places-text" title={user.name}>{user.name}</h4>
            {forgetButton(user.user_id, t("health.placesForgetUser"), "help.healthPlacesForgetUser", { user_id: user.user_id })}
          </div>
          <ul>
            {user.places.map((place) => {
              const where = place.location ? placeText(place.location) : "";
              const seen = t("health.placesSeen", { when: formatDateTime(place.seen) });
              const id = `${user.user_id}:${place.address}`;
              return (
                <li key={place.address} className="phx-health-places-row">
                  <span className="phx-health-places-text" title={`${place.address}${where ? ` (${where})` : ""} ${seen}`}>
                    <code>{place.address}</code>{where && ` (${where})`} <span className="conversation-secondary">{seen}</span>
                  </span>
                  {forgetButton(id, t("health.placesForget"), "help.healthPlacesForget", { user_id: user.user_id, address: place.address })}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {places.users.length > 0 && (
        <div className="phx-health-places-all">
          {forgetButton("all", t("health.placesForgetAll"), "help.healthPlacesForgetAll", {}, "clearList")}
        </div>
      )}
    </div>
  );
}

// ---- Health Exclusions --------------------------------------------------------------------

type ExclusionKind = keyof HealthExclusions;
const EXCLUSION_KINDS: { kind: ExclusionKind; label: string; one: string }[] = [
  { kind: "areas", label: "health.excludeAreas", one: "health.excludeKindArea" },
  { kind: "labels", label: "health.excludeLabels", one: "health.excludeKindLabel" },
  { kind: "integrations", label: "health.excludeIntegrations", one: "health.excludeKindIntegration" },
  { kind: "devices", label: "health.excludeDevices", one: "health.excludeKindDevice" },
  { kind: "entities", label: "health.excludeEntities", one: "health.excludeKindEntity" },
];

interface Option { id: string; name: string }

function useExclusionOptions(): Record<ExclusionKind, Option[]> | null {
  const [tree, setTree] = useState<EntityTree | null>(null);
  const [entries, setEntries] = useState<Option[]>([]);
  useEffect(() => {
    api.getEntityTree().then(setTree).catch(() => setTree({}));
    const hass = currentHass() as { callWS?: (msg: object) => Promise<{ domain: string; title: string }[]> } | null;
    hass?.callWS?.({ type: "config_entries/get" }).then((rows) => {
      const domains = new Map<string, string>();
      for (const row of rows) if (!domains.has(row.domain)) domains.set(row.domain, row.domain);
      setEntries([...domains.keys()].sort().map((id) => ({ id, name: id })));
    }).catch(() => undefined);
  }, []);
  return useMemo(() => {
    if (!tree) return null;
    const areas = new Map<string, string>();
    const labels = new Map<string, string>();
    const devices = new Map<string, string>();
    const entities = new Map<string, string>();
    for (const domain of Object.values(tree)) {
      for (const device of Object.values(domain.devices)) {
        devices.set(device.device_id, device.name);
        if (device.area_id && device.area_name) areas.set(device.area_id, device.area_name);
      }
      for (const detail of Object.values(domain.entity_details)) {
        entities.set(detail.entity_id, detail.friendly_name ? `${detail.friendly_name} (${detail.entity_id})` : detail.entity_id);
        if (detail.area_id && detail.area_name) areas.set(detail.area_id, detail.area_name);
        for (const label of detail.labels) labels.set(label.id, label.name);
      }
    }
    const sorted = (map: Map<string, string>) => [...map].map(([id, name]) => ({ id, name })).sort((a, b) => compareStrings(a.name, b.name));
    return { areas: sorted(areas), labels: sorted(labels), integrations: entries, devices: sorted(devices), entities: sorted(entities) };
  }, [tree, entries]);
}

export function HealthExclusionsWindow() {
  const options = useExclusionOptions();
  const [rules, setRules] = useState<HealthExclusions | null>(null);
  // All lists every kind together, so one search finds an area, an integration or an entity alike.
  const [kind, setKind] = useState<ExclusionKind | "all">("all");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => { api.getHealthExclusions().then(setRules).catch((e) => setError(e instanceof Error ? e.message : t("health.loadFailed"))); }, []);
  if (error && !rules) return <ErrorMsg msg={error} />;
  if (!rules || !options) return <Loading />;
  const toggle = async (of: ExclusionKind, id: string, on: boolean) => {
    const next = { ...rules, [of]: on ? [...rules[of], id] : rules[of].filter((item) => item !== id) };
    setSaving(true);
    setError(null);
    try {
      setRules(await api.putHealthExclusions(next));
    } catch (e) {
      setError(e instanceof Error ? e.message : t("health.actionFailed"));
    } finally {
      setSaving(false);
    }
  };
  const kinds = kind === "all" ? EXCLUSION_KINDS : EXCLUSION_KINDS.filter((item) => item.kind === kind);
  const list = kinds.flatMap((item) => options[item.kind]
    .filter((o) => rules[item.kind].includes(o.id) || matchesListSearch(`${o.name} ${o.id}`, search))
    .map((o) => ({ ...o, of: item.kind, one: item.one })));
  const totalExcluded = EXCLUSION_KINDS.reduce((sum, item) => sum + rules[item.kind].length, 0);
  const itemHelp = t("help.healthExcludeItem");
  const shown: ReactNode = list.length ? (
    <div className="phx-setting-checks phx-health-exclusion-list">
      {list.slice(0, 200).map((o) => (
        <div key={`${o.of}:${o.id}`} className="toggle-row" {...helpRow(itemHelp)}>
          <SettingLabel help={itemHelp}>
            <span>{o.name}</span>
            {kind === "all" && <span className="conversation-secondary phx-health-exclusion-kind">{t(o.one)}</span>}
          </SettingLabel>
          <label className={`toggle-switch${saving ? " disabled" : ""}`}>
            <input type="checkbox" aria-label={o.name} data-help="help.healthExcludeItem" checked={rules[o.of].includes(o.id)} disabled={saving}
              onChange={(e) => void toggle(o.of, o.id, e.target.checked)} />
            <span className="toggle-switch-track" />
          </label>
        </div>
      ))}
    </div>
  ) : <p className="audit-empty">{t("health.excludeNone")}</p>;
  return (
    <div className="phx-window-pad phx-settings phx-health-exclusions" data-guide="window.healthExclusions">
      <div className="filter-row">
        <select className="input input-auto" data-help="help.healthExcludeKind" value={kind} onChange={(e) => setKind(e.target.value as ExclusionKind | "all")} aria-label={t("health.excludeBy")}>
          <option value="all">{t("health.excludeAll")} ({localeNumber(totalExcluded)})</option>
          {EXCLUSION_KINDS.map((item) => <option key={item.kind} value={item.kind}>{t(item.label)} ({localeNumber(rules[item.kind].length)})</option>)}
        </select>
        <input type="search" className="input" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("health.search")}
          aria-label={t("health.search")} data-help="help.healthExcludeSearch" />
      </div>
      {shown}
      {error && <ErrorMsg msg={error} />}
    </div>
  );
}
