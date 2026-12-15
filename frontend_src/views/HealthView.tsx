/**
 * The Health workspace's windows. Health Summary holds your Health access, the
 * scan and its coverage; Findings is the ranked list; Finding Details shows one
 * finding with its evidence and actions; Ignored Findings, Health Settings and
 * Health Exclusions are tool windows. Their shared state is `shell/health.tsx`.
 *
 * Many findings of one kind (statistics, mostly) fold into one row, so a
 * single noisy kind never buries the rest of the report. Findings a reviewing
 * model or an administrator judged normal for the home fold into one Probably
 * Fine row at the end: never hidden, and each can be judged again. A folded
 * row opens in place to show each of its findings as a row of its own.
 */

import { Fragment, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { useLatestRequest } from "../utils/latest_request";
import { useStickyState } from "../utils/stickySelection";
import { api, currentHass } from "../api";
import { BusySelect } from "../components/BusyButton";
import { ErrorMsg, Loading, ResultCount } from "../components/common";
import { HealthChart } from "../components/HealthChart";
import { HealthHistoryChart } from "../components/HealthHistoryChart";
import { usePanelDataOrNull } from "../shell/PanelData";
import { EvidenceGrid, sortedBy, type GridCell } from "../components/EvidenceGrid";
import { ItemIcon, SubjectIcons } from "../components/HealthSubjectIcon";
import { LANGUAGES, compareStrings, displayedLanguage, hasMessage, localeNumber, rawMessage, t, tn } from "../i18n";
import { decimalSeparator, localeClock, localeCount, localeDate, localePercent, regionName, sortableDateTime } from "../i18n/format";
import { tRich } from "../i18n/rich";
import { SEVERITY_ORDER, findingNameForAgent, useHealth, type HealthState } from "../shell/health";
import { useSettings } from "../shell/settings";
import { HEALTH_SETTINGS_EVENT } from "../utils/health_bridge";
import { DAYS_FROM_HOURS, healthDuration } from "../utils/health_duration";
import { renderMarkdown } from "../utils/markdown";
import { useOnToolbar, useToolbarTools, type Tool, type ToolGroup } from "../shell/tools";
import { InlineTools, WindowToolbar, useEnsureOpen, useWindowToggle, useWorkspaceReset } from "../shell/windowTools";
import type { AgentCliInstance, EntityTree, HealthExclusions, HealthFinding, HealthPlaces, HealthReport, HealthSeries, HealthSettings, HealthUpdateNotes } from "../types";
import { ActionButton, DisplayModeContext } from "../ui/ActionButton";
import { CopyBox, CopyButton } from "../ui/CopyButton";
import { Icon, type IconName } from "../ui/Icon";
import { useClickAway } from "../ui/useClickAway";
import { Disclosure } from "../ui/Disclosure";
import { NumberField } from "../ui/NumberField";
import { SettingLabel, helpRow } from "../ui/SettingLabel";
import { ConfigTable, type Column } from "../ui/table/ConfigTable";
import { useRowLimit } from "../ui/table/rowLimit";
import { ShownRows } from "../ui/table/ShownRows";
import { useSplit } from "../ui/split";
import { cannotCallTools, chatModelLabel, formatDate, formatDateTime } from "../utils";
import { isImeKey } from "../utils/ime";
import { matchesListSearch } from "../utils/list_search";
import { csvSeparator, csvText } from "../utils/csv";
import { downloadBlob } from "../utils/download";
import { Modal } from "../components/Modal";
import { FilterInput } from "../components/FilterInput";
import { DetailSection as SharedSection, StatusBlock, type StatusTone } from "../components/DetailParts";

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
  templates: "health.sectionTemplates",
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
  notices: "health.sectionNotices",
  outside: "health.sectionOutside",
};

/** The Security Checkup's sections, run only while it is switched on. */
export const SECURITY_SECTIONS = new Set(["signin", "access", "exposure", "secrets", "phoenix", "apps", "core_changes", "notices"]);

const PROBLEM_KEYS: Record<string, string> = {
  references_broken: "health.problemReferencesBroken",
  references_missing_ids: "health.problemReferencesMissingIds",
  references_split_device: "health.problemReferencesSplitDevice",
  action_unknown: "health.problemActionUnknown",
  target_wrong_domain: "health.problemTargetWrongDomain",
  trigger_id_unknown: "health.problemTriggerIdUnknown",
  always_on_power: "health.problemAlwaysOnPower",
  energy_devices_untracked: "health.problemEnergyDevicesUntracked",
  event_trigger_split_device: "health.problemEventTriggerSplitDevice",
  references_missing_users: "health.problemReferencesMissingUsers",
  dashboard_view_missing: "health.problemDashboardViewMissing",
  dashboard_theme_missing: "health.problemDashboardThemeMissing",
  references_wrong_case: "health.problemReferencesWrongCase",
  icon_missing: "health.problemIconMissing",
  alert_reference_missing: "health.problemAlertReferenceMissing",
  notify_group_member_missing: "health.problemNotifyGroupMemberMissing",
  area_sensor_missing: "health.problemAreaSensorMissing",
  customize_entity_missing: "health.problemCustomizeEntityMissing",
  helper_source_missing: "health.problemHelperSourceMissing",
  template_unknown_function: "health.problemTemplateUnknownFunction",
  template_unknown_variable: "health.problemTemplateUnknownVariable",
  state_value_impossible: "health.problemStateValueImpossible",
  attribute_unknown: "health.problemAttributeUnknown",
  assist_pipeline_broken: "health.problemAssistPipelineBroken",
  energy_reference_missing: "health.problemEnergyReferenceMissing",
  resource_missing: "health.problemResourceMissing",
  resource_duplicate: "health.problemResourceDuplicate",
  person_tracker_missing: "health.problemPersonTrackerMissing",
  integration_open_view: "health.problemIntegrationOpenView",
  phoenix_open_view: "health.problemPhoenixOpenView",
  integration_open_webhook: "health.problemIntegrationOpenWebhook",
  integration_hidden_code: "health.problemIntegrationHiddenCode",
  integration_requirement_url: "health.problemIntegrationRequirementUrl",
  integration_unused: "health.problemIntegrationUnused",
  blueprint_unused: "health.problemBlueprintUnused",
  core_behind: "health.problemCoreBehind",
  area_unused: "health.problemAreaUnused",
  floor_unused: "health.problemFloorUnused",
  label_unused: "health.problemLabelUnused",
  template_state_number: "health.problemTemplateStateNumber",
  template_never_true: "health.problemTemplateNeverTrue",
  template_limited_call: "health.problemTemplateLimitedCall",
  references_possibly_broken: "health.problemReferencesPossiblyBroken",
  backup_failed: "health.problemBackupFailed",
  backup_on_server: "health.problemBackupOnServer",
  backup_unreachable: "health.problemBackupUnreachable",
  control_conflict: "health.problemControlConflict",
  control_redundant: "health.problemControlRedundant",
  device_no_area: "health.problemDeviceNoArea",
  device_no_entities: "health.problemDeviceNoEntities",
  sensor_no_device_class: "health.problemSensorNoDeviceClass",
  integration_sign_in: "health.problemIntegrationSignIn",
  integration_glitch: "health.problemIntegrationGlitch",
  integration_broken: "health.problemIntegrationBrokenGroup",
  integration_slow_start: "health.problemIntegrationSlowStart",
  device_offline: "health.problemDeviceOffline",
  integration_devices_offline: "health.problemIntegrationDevicesOffline",
  entity_left_over: "health.problemEntityLeftOver",
  entity_unavailable: "health.problemEntityUnavailable",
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
  smoke_detected: "health.problemSmokeDetected",
  co_detected: "health.problemCoDetected",
  gas_detected: "health.problemGasDetected",
  water_detected: "health.problemWaterDetected",
  unsafe_reported: "health.problemUnsafeReported",
  tamper_detected: "health.problemTamperDetected",
  lock_jammed: "health.problemLockJammed",
  alarm_triggered: "health.problemAlarmTriggered",
  siren_on: "health.problemSirenOn",
  device_error: "health.problemDeviceError",
  state_stuck: "health.problemStateStuck",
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
  automation_trigger_down: "health.problemAutomationTriggerDown",
  log_errors: "health.problemLogErrors",
  log_warnings: "health.problemLogWarnings",
  crash_recorded: "health.problemCrashRecorded",
  entity_chatty: "health.problemEntityChatty",
  entity_heavy: "health.problemEntityHeavy",
  disk_low: "health.problemDiskLow",
  memory_low: "health.problemMemoryLow",
  memory_low_now: "health.problemMemoryLowNow",
  cpu_busy: "health.problemCpuBusy",
  host_hot: "health.problemHostHot",
  disk_worn: "health.problemDiskWorn",
  disk_slow: "health.problemDiskSlow",
  disk_other_full: "health.problemDiskOtherFull",
  files_rising: "health.problemFilesRising",
  ups_on_battery: "health.problemUpsOnBattery",
  ups_battery_replace: "health.problemUpsBatteryReplace",
  database_large: "health.problemDatabaseLarge",
  theme_missing: "health.problemThemeMissing",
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
  zigbee_lopsided_link: "health.problemZigbeeLopsidedLink",
  zigbee_router_lost: "health.problemZigbeeRouterLost",
  zigbee_routers_lost_unnamed: "health.problemZigbeeRoutersLostUnnamed",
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
  signin_screen_admin: "health.problemSigninScreenAdmin",
  signin_screen_remote: "health.problemSigninScreenRemote",
  signin_mqtt_admin: "health.problemSigninMqttAdmin",
  signin_mqtt_remote: "health.problemSigninMqttRemote",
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
  exposure_www_files: "health.problemExposureWwwFiles",
  exposure_www_unused: "health.problemExposureWwwUnused",
  exposure_www_not_shown: "health.problemExposureWwwNotShown",
  exposure_no_monitor: "health.problemExposureNoMonitor",
  secret_in_yaml: "health.problemSecretInYaml",
  secret_in_url: "health.problemSecretInUrl",
  secret_in_comment: "health.problemSecretInComment",
  phoenix_key_unused: "health.problemPhoenixKeyUnused",
  phoenix_passthrough_forever: "health.problemPhoenixPassthroughForever",
  phoenix_oauth_unused: "health.problemPhoenixOauthUnused",
  package_vulnerable: "health.problemPackageVulnerable",
  package_malicious: "health.problemPackageMalicious",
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
  frontend_code_remote: "health.problemFrontendCodeRemote",
  store_removed: "health.problemStoreRemoved",
  store_removed_critical: "health.problemStoreRemovedCritical",
  integration_alert: "health.problemIntegrationAlert",
  integration_on_removed_list: "health.problemIntegrationOnRemovedList",
  helper_unused: "health.problemHelperUnused",
  script_unused: "health.problemScriptUnused",
  thread_no_credentials: "health.problemThreadNoCredentials",
  thread_no_preferred: "health.problemThreadNoPreferred",
  thread_preferred_unseen: "health.problemThreadPreferredUnseen",
  thread_single_router: "health.problemThreadSingleRouter",
  thread_networks_split: "health.problemThreadNetworksSplit",
  thread_router_unconfigured: "health.problemThreadRouterUnconfigured",
};

/** A whole group's problem in general, for kinds whose one-finding text carries its own numbers or names. */
const PROBLEM_GROUP_KEYS: Record<string, string> = {
  exposure_www_unused: "health.problemExposureWwwUnusedGroup",
  exposure_www_not_shown: "health.problemExposureWwwNotShownGroup",
  references_broken: "health.problemReferencesBrokenGroup",
  references_possibly_broken: "health.problemReferencesPossiblyBrokenGroup",
  sensor_no_device_class: "health.problemSensorNoDeviceClassGroup",
  integration_broken: "health.problemIntegrationBrokenGroup",
  integration_slow_start: "health.problemIntegrationSlowStartGroup",
  device_offline: "health.problemDeviceOfflineGroup",
  integration_devices_offline: "health.problemIntegrationDevicesOfflineGroup",
  protected_offline: "health.problemProtectedOfflineGroup",
  entity_unavailable: "health.problemEntityUnavailableGroup",
  device_silent: "health.problemDeviceSilentGroup",
  device_drop_outs: "health.problemDeviceDropOutsGroup",
  reading_stuck: "health.problemReadingStuckGroup",
  reading_impossible: "health.problemReadingImpossibleGroup",
  battery_empty_soon: "health.problemBatteryEmptySoonGroup",
  battery_low: "health.problemBatteryLowGroup",
  battery_low_steady: "health.problemBatteryLowSteadyGroup",
  problem_reported: "health.problemReportedGroup",
  smoke_detected: "health.problemSmokeDetectedGroup",
  co_detected: "health.problemCoDetectedGroup",
  gas_detected: "health.problemGasDetectedGroup",
  water_detected: "health.problemWaterDetectedGroup",
  unsafe_reported: "health.problemUnsafeReportedGroup",
  tamper_detected: "health.problemTamperDetectedGroup",
  lock_jammed: "health.problemLockJammedGroup",
  alarm_triggered: "health.problemAlarmTriggeredGroup",
  siren_on: "health.problemSirenOnGroup",
  device_error: "health.problemDeviceErrorGroup",
  state_stuck: "health.problemStateStuckGroup",
  update_pending: "health.problemUpdatePendingGroup",
  firmware_pending: "health.problemFirmwarePendingGroup",
  automation_failing: "health.problemAutomationFailingGroup",
  automation_never_triggered: "health.problemAutomationNeverTriggeredGroup",
  automation_idle: "health.problemAutomationIdleGroup",
  automation_trigger_down: "health.problemAutomationTriggerDownGroup",
  log_errors: "health.problemLogErrorsGroup",
  log_warnings: "health.problemLogWarningsGroup",
  entity_chatty: "health.problemEntityChattyGroup",
  entity_heavy: "health.problemEntityHeavyGroup",
  disk_low: "health.problemDiskLowGroup",
  database_large: "health.problemDatabaseLargeGroup",
  theme_missing: "health.problemThemeMissingGroup",
  backup_old: "health.problemBackupOldGroup",
  zigbee_no_routers: "health.problemZigbeeNoRoutersGroup",
  zigbee_rejoins: "health.problemZigbeeRejoinsGroup",
  zigbee_chatty: "health.problemZigbeeChattyGroup",
  zigbee_single_point: "health.problemZigbeeSinglePointGroup",
  zigbee_weak_link: "health.problemZigbeeWeakLinkGroup",
  zigbee_lopsided_link: "health.problemZigbeeLopsidedLinkGroup",
  zigbee_routers_lost_unnamed: "health.problemZigbeeRoutersLostUnnamedGroup",
  zigbee_backup_old: "health.problemZigbeeBackupOldGroup",
  zigbee_mqtt_backlog: "health.problemZigbeeMqttBacklogGroup",
  matter_single_point: "health.problemMatterSinglePointGroup",
  zwave_dead_long: "health.problemZwaveDeadLongGroup",
  zwave_single_point: "health.problemZwaveSinglePointGroup",
  signin_failed: "health.problemSigninFailedGroup",
  signin_many_admins: "health.problemSigninManyAdminsGroup",
  signin_addresses_hidden: "health.problemSigninAddressesHiddenGroup",
  token_unused: "health.problemTokenUnusedGroup",
  integrations_added: "health.problemIntegrationsAddedGroup",
  restarts: "health.problemRestartsGroup",
  secret_in_yaml: "health.problemSecretInYamlGroup",
  secret_in_url: "health.problemSecretInUrlGroup",
  secret_in_comment: "health.problemSecretInCommentGroup",
  phoenix_key_unused: "health.problemPhoenixKeyUnusedGroup",
  phoenix_oauth_unused: "health.problemPhoenixOauthUnusedGroup",
  package_vulnerable: "health.problemPackageVulnerableGroup",
  package_malicious: "health.problemPackageMaliciousGroup",
  frontend_code_remote: "health.problemFrontendCodeRemoteGroup",
  helper_unused: "health.problemHelperUnusedGroup",
  script_unused: "health.problemScriptUnusedGroup",
  thread_preferred_unseen: "health.problemThreadPreferredUnseenGroup",
  thread_single_router: "health.problemThreadSingleRouterGroup",
  thread_networks_split: "health.problemThreadNetworksSplitGroup",
};

/**
 * Steps a probably fine finding can say as the end of one sentence ("If it keeps happening, charge the device.").
 * In a language with letter case each starts with a verb, which takes a lower-case first letter there. Any other
 * step follows the lead-in as it is written.
 */
const INLINE_STEPS = new Set(["device_visit", "replace_battery", "charge_battery", "charge_or_replace_battery", "sign_in",
  "remove_in_ha", "free_space", "check_backups", "backup_see_failure", "backup_location_offline", "zigbee_repair_router",
  "check_mqtt_broker", "thread_settings", "thread_border_router", "thread_add_router", "thread_one_network",
  "thread_credentials", "zwave_ping", "read_alert", "check_for_alarm", "check_for_smoke", "check_for_gas", "check_tamper", "clear_jam", "check_alarm_panel",
  "turn_off_siren", "clear_device_error", "check_reported_parts"]);

/** Panel languages without letter case: a step there keeps its first letter, which opens a name such as MQTT. */
const UNCASED_LANGUAGES = /^(ja|ko|zh)/;

/** A battery's steps: the rule's three, and the two the review may settle "charge or replace" with. */
const BATTERY_STEPS = new Set(["replace_battery", "charge_battery", "charge_or_replace_battery"]);
const BATTERY_ANSWERS = new Set(["replace_battery", "charge_battery"]);

/**
 * Background for a problem whose cause, or whose risk, a reader can't tell from its text: why it
 * usually happens, or why it matters. Problems that explain themselves have none.
 */
const BACKGROUND_KEYS: Record<string, string> = {
  references_broken: "health.whyReferencesBroken",
  references_possibly_broken: "health.whyReferencesPossiblyBroken",
  sensor_no_device_class: "health.whySensorNoDeviceClass",
  integration_sign_in: "health.whyIntegrationSignIn",
  integration_glitch: "health.whyIntegrationGlitch",
  integration_broken: "health.whyIntegrationBroken",
  integration_slow_start: "health.whyIntegrationSlowStart",
  device_offline: "health.whyDeviceOffline",
  entity_unavailable: "health.whyEntityUnavailable",
  integration_devices_offline: "health.whyIntegrationDevicesOffline",
  device_silent: "health.whyDeviceSilent",
  device_drop_outs: "health.whyDeviceDropOuts",
  reading_stuck: "health.whyReadingStuck",
  reading_impossible: "health.whyReadingImpossible",
  battery_low_steady: "health.whyBatteryLowSteady",
  problem_reported: "health.whyProblemReported",
  smoke_detected: "health.whySmokeDetected",
  water_detected: "health.whyWaterDetected",
  tamper_detected: "health.whyTamperDetected",
  lock_jammed: "health.whyLockJammed",
  state_stuck: "health.whyStateStuck",
  statistic_entity_not_recorded: "health.whyStatisticEntityNotRecorded",
  statistic_entity_no_longer_recorded: "health.whyStatisticEntityNoLongerRecorded",
  statistic_no_state: "health.whyStatisticNoState",
  statistic_state_class_removed: "health.whyStatisticStateClassRemoved",
  statistic_units_changed: "health.whyStatisticUnitsChanged",
  statistic_mean_type_changed: "health.whyStatisticMeanTypeChanged",
  automation_failing: "health.whyAutomationFailing",
  automation_never_triggered: "health.whyAutomationNeverTriggered",
  crash_recorded: "health.whyCrashRecorded",
  entity_chatty: "health.whyEntityChatty",
  entity_heavy: "health.whyEntityHeavy",
  database_large: "health.whyDatabaseLarge",
  theme_missing: "health.whyThemeMissing",
  references_missing_ids: "health.whyReferencesMissingIds",
  references_split_device: "health.whyReferencesSplitDevice",
  action_unknown: "health.whyActionUnknown",
  target_wrong_domain: "health.whyTargetWrongDomain",
  trigger_id_unknown: "health.whyTriggerIdUnknown",
  always_on_power: "health.whyAlwaysOnPower",
  energy_devices_untracked: "health.whyEnergyDevicesUntracked",
  event_trigger_split_device: "health.whyEventTriggerSplitDevice",
  references_missing_users: "health.whyReferencesMissingUsers",
  dashboard_view_missing: "health.whyDashboardViewMissing",
  dashboard_theme_missing: "health.whyDashboardThemeMissing",
  references_wrong_case: "health.whyReferencesWrongCase",
  icon_missing: "health.whyIconMissing",
  alert_reference_missing: "health.whyAlertReferenceMissing",
  notify_group_member_missing: "health.whyNotifyGroupMemberMissing",
  area_sensor_missing: "health.whyAreaSensorMissing",
  customize_entity_missing: "health.whyCustomizeEntityMissing",
  helper_source_missing: "health.whyHelperSourceMissing",
  template_unknown_function: "health.whyTemplateUnknownFunction",
  template_unknown_variable: "health.whyTemplateUnknownVariable",
  state_value_impossible: "health.whyStateValueImpossible",
  attribute_unknown: "health.whyAttributeUnknown",
  assist_pipeline_broken: "health.whyAssistPipelineBroken",
  energy_reference_missing: "health.whyEnergyReferenceMissing",
  resource_missing: "health.whyResourceMissing",
  resource_duplicate: "health.whyResourceDuplicate",
  person_tracker_missing: "health.whyPersonTrackerMissing",
  integration_open_view: "health.whyIntegrationOpenView",
  phoenix_open_view: "health.whyPhoenixOpenView",
  integration_open_webhook: "health.whyIntegrationOpenWebhook",
  integration_hidden_code: "health.whyIntegrationHiddenCode",
  integration_requirement_url: "health.whyIntegrationRequirementUrl",
  integration_unused: "health.whyIntegrationUnused",
  blueprint_unused: "health.whyBlueprintUnused",
  core_behind: "health.whyCoreBehind",
  area_unused: "health.whyAreaUnused",
  floor_unused: "health.whyFloorUnused",
  label_unused: "health.whyLabelUnused",
  host_pressure_now: "health.whyHostPressureNow",
  template_state_number: "health.whyTemplateStateNumber",
  template_never_true: "health.whyTemplateNeverTrue",
  template_limited_call: "health.whyTemplateLimitedCall",
  device_no_entities: "health.whyDeviceNoEntities",
  disk_low: "health.whyDiskLow",
  under_voltage: "health.whyUnderVoltage",
  backup_on_server: "health.whyBackupOnServer",
  backup_none: "health.whyBackupNone",
  backup_old: "health.whyBackupOld",
  zigbee_availability_off: "health.whyZigbeeAvailabilityOff",
  zigbee_no_routers: "health.whyZigbeeNoRouters",
  zigbee_interview_failed: "health.whyZigbeeInterviewFailed",
  zigbee_rejoins: "health.whyZigbeeRejoins",
  zigbee_chatty: "health.whyZigbeeChatty",
  zigbee_single_point: "health.whyZigbeeSinglePoint",
  zigbee_weak_link: "health.whyZigbeeWeakLink",
  zigbee_lopsided_link: "health.whyZigbeeLopsidedLink",
  zigbee_router_lost: "health.whyZigbeeRouterLost",
  zigbee_mqtt_backlog: "health.whyZigbeeMqttBacklog",
  matter_unreachable: "health.whyMatterUnreachable",
  thread_no_preferred: "health.whyThreadNoPreferred",
  thread_networks_split: "health.whyThreadNetworksSplit",
  thread_preferred_unseen: "health.whyThreadPreferredUnseen",
  zwave_dead: "health.whyZwaveDead",
  zwave_interview_unfinished: "health.whyZwaveInterviewUnfinished",
  zwave_controller_drops: "health.whyZwaveControllerDrops",
  signin_bans_off: "health.whySigninBansOff",
  signin_admin_no_mfa: "health.whySigninAdminNoMfa",
  signin_screen_admin: "health.whySigninScreenAdmin",
  signin_screen_remote: "health.whySigninScreenRemote",
  signin_mqtt_admin: "health.whySigninMqttAdmin",
  signin_mqtt_remote: "health.whySigninMqttRemote",
  signin_many_admins: "health.whySigninManyAdmins",
  exposure_trusted_networks: "health.whyExposureTrustedNetworks",
  exposure_wide_proxies: "health.whyExposureWideProxies",
  exposure_webhook_open: "health.whyExposureWebhookOpen",
  exposure_plain_http: "health.whyExposurePlainHttp",
  exposure_www_files: "health.whyExposureWwwFiles",
  exposure_www_unused: "health.whyExposureWwwUnused",
  exposure_www_not_shown: "health.whyExposureWwwNotShown",
  secret_in_yaml: "health.whySecretInFiles",
  secret_in_url: "health.whySecretInFiles",
  secret_in_comment: "health.whySecretInComment",
  app_unprotected: "health.whyProtectionMode",
  app_unprotected_powers: "health.whyProtectionMode",
  app_open_port: "health.whyAppOpenPort",
  app_apparmor_off: "health.whyAppApparmorOff",
  integration_overrides_core: "health.whyIntegrationOverridesCore",
  integration_http_middleware: "health.whyIntegrationHttpMiddleware",
  store_removed: "health.whyStoreRemoved",
  integration_on_removed_list: "health.whyStoreRemoved",
  control_conflict: "health.whyControlConflict",
  helper_unused: "health.whyLeftOver",
  script_unused: "health.whyLeftOver",
  restarts: "health.whyRestarts",
};

const MANUAL_KEYS: Record<string, string> = {
  device_visit: "health.manualDeviceVisit",
  check_entity_source: "health.manualCheckEntitySource",
  replace_battery: "health.manualReplaceBattery",
  charge_battery: "health.manualChargeBattery",
  charge_or_replace_battery: "health.manualChargeOrReplaceBattery",
  yaml_edit: "health.manualYamlEdit",
  sign_in: "health.manualSignIn",
  remove_in_ha: "health.manualRemoveInHa",
  reinstall_integration: "health.manualReinstallIntegration",
  free_space: "health.manualFreeSpace",
  reduce_memory: "health.manualReduceMemory",
  reduce_cpu: "health.manualReduceCpu",
  cool_host: "health.manualCoolHost",
  replace_disk: "health.manualReplaceDisk",
  check_disk: "health.manualCheckDisk",
  restart_and_watch: "health.manualRestartAndWatch",
  check_power: "health.manualCheckPower",
  replace_ups_battery: "health.manualReplaceUpsBattery",
  battery_too_low_for_firmware: "health.manualBatteryTooLow",
  no_fix: "health.manualNoFix",
  delete_crash_log: "health.manualDeleteCrashLog",
  check_backups: "health.manualCheckBackups",
  zha_backup: "health.manualZhaBackup",
  backup_set_up: "health.manualBackupSetUp",
  backup_turn_on: "health.manualBackupTurnOn",
  backup_check_schedule: "health.manualBackupCheckSchedule",
  backup_see_failure: "health.manualBackupSeeFailure",
  backup_location_offline: "health.manualBackupLocationOffline",
  backup_store_elsewhere: "health.manualBackupStoreElsewhere",
  zigbee2mqtt_setting: "health.manualZigbee2mqttSetting",
  check_zigbee2mqtt: "health.manualCheckZigbee2mqtt",
  zigbee_repair_router: "health.manualZigbeeRepairRouter",
  check_mqtt_broker: "health.manualCheckMqttBroker",
  check_signins: "health.manualCheckSignins",
  network_settings: "health.manualNetworkSettings",
  limit_proxies: "health.manualLimitProxies",
  use_https: "health.manualUseHttps",
  set_up_mfa: "health.manualSetUpMfa",
  screen_own_user: "health.manualScreenOwnUser",
  mqtt_own_user: "health.manualMqttOwnUser",
  move_www_files: "health.manualMoveWwwFiles",
  move_unused_www_files: "health.manualMoveUnusedWwwFiles",
  move_used_www_files: "health.manualMoveUsedWwwFiles",
  check_for_alarm: "health.manualCheckForAlarm",
  check_for_smoke: "health.manualCheckForSmoke",
  check_for_gas: "health.manualCheckForGas",
  check_tamper: "health.manualCheckTamper",
  clear_jam: "health.manualClearJam",
  check_alarm_panel: "health.manualCheckAlarmPanel",
  turn_off_siren: "health.manualTurnOffSiren",
  clear_device_error: "health.manualClearDeviceError",
  check_reported_parts: "health.manualCheckReportedParts",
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
  remove_secret_comment: "health.manualRemoveSecretComment",
  phoenix_key_revoke: "health.manualPhoenixKeyRevoke",
  phoenix_key_expiry: "health.manualPhoenixKeyExpiry",
  phoenix_oauth_revoke: "health.manualPhoenixOauthRevoke",
  update_custom_integration: "health.manualUpdateCustomIntegration",
  remove_malicious_package: "health.manualRemoveMaliciousPackage",
  remote_code_resource: "health.manualRemoteCodeResource",
  remove_resource: "health.manualRemoveResource",
  update_core: "health.manualUpdateCore",
  remote_code_yaml: "health.manualRemoteCodeYaml",
  forwarded_headers: "health.manualForwardedHeaders",
  review_app: "health.manualReviewApp",
  app_port: "health.manualAppPort",
  review_integration_change: "health.manualReviewIntegrationChange",
  phoenix_doors: "health.manualPhoenixDoors",
  review_integration_update: "health.manualReviewIntegrationUpdate",
  uninstall_from_marketplace: "health.manualUninstallFromMarketplace",
  uninstall_from_hacs: "health.manualUninstallFromHacs",
  confirm_critical_removal: "health.manualConfirmCriticalRemoval",
  read_alert: "health.manualReadAlert",
  remove_custom_integration: "health.manualRemoveCustomIntegration",
  remove_unused_integration: "health.manualRemoveUnusedIntegration",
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

/** A reading stored as text ("1.234") with the reader's separators; any other text as it is. */
function readingText(value: string): string {
  return /^[+-]?\d+(\.\d+)?(e[+-]?\d+)?$/i.test(value) ? localeNumber(Number(value)) : value;
}

function textParams(params: Record<string, unknown>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(params)) {
    if (typeof value === "number") out[key] = localeNumber(value);
    // Only a reading: a version such as 1.10 is text too, and stays so.
    else if (typeof value === "string") out[key] = key === "value" ? readingText(value) : value;
  }
  return out;
}

/** A row name inside a sentence: a spelled-out count that opens it goes back to lower case ("Expand nine findings"). */
function midSentence(name: string): string {
  return /^(Zero|One|Two|Three|Four|Five|Six|Seven|Eight|Nine) /.test(name) ? name.charAt(0).toLowerCase() + name.slice(1) : name;
}

/** A counted sentence with its count spelled out where the Guide would ("Nine findings", "Logged one error"). */
function counted(key: string, value: number, params: Record<string, string> = {}): string {
  const word = localeCount(value);
  const text = tn(key, value, { ...params, count: word });
  return word !== localeNumber(value) && text.startsWith(word) ? word.charAt(0).toUpperCase() + text.slice(1) : text;
}

/** The parameter a problem's plural text counts by, where it is not "count". */
/** Problems that once said "{days} days" and now say how long in words. */
const DAY_DURATIONS = new Set(["update_pending", "firmware_pending", "battery_empty_soon"]);

const PLURAL_PARAMS: Record<string, string> = { log_errors: "errors", log_warnings: "warnings", exposure_www_unused: "file_count",
  exposure_www_not_shown: "file_count" };

/** A failed integration's text by how it failed, with how long it has been so. */
const BROKEN_KEYS: Record<string, string> = {
  setup_retry: "health.problemIntegrationRetrying",
  setup_error: "health.problemIntegrationSetupError",
  migration_error: "health.problemIntegrationMigrationError",
  failed_unload: "health.problemIntegrationFailedUnload",
  not_set_up: "health.problemIntegrationNotSetUp",
  yaml_setup_error: "health.problemIntegrationYamlSetupError",
};

/** A change stuck partway, by the state it stopped in: "Stuck opening for 3 hours". */
const STUCK_KEYS: Record<string, string> = {
  opening: "health.problemStuckOpening",
  closing: "health.problemStuckClosing",
  locking: "health.problemStuckLocking",
  unlocking: "health.problemStuckUnlocking",
  arming: "health.problemStuckArming",
  disarming: "health.problemStuckDisarming",
  pending: "health.problemStuckPending",
  returning: "health.problemStuckReturning",
};

/** How long a problem has lasted, from its whole hours: under an hour, then hours up to two days, then days. */

/** The text key for a finding: some problems read differently by their state or by what the scan knows. */
/** A stall the kernel counted over the last five minutes, by what stalled. */
const PRESSURE_KEYS: Record<string, string> = {
  memory: "health.problemPressureNowMemory", io: "health.problemPressureNowDisk",
};

function problemKey(finding: Pick<HealthFinding, "problem" | "params">): string | undefined {
  const params = finding.params ?? {};
  if (finding.problem === "host_pressure_now" && typeof params.kind === "string" && PRESSURE_KEYS[params.kind]) {
    return PRESSURE_KEYS[params.kind];
  }
  if (finding.problem === "integration_broken" && typeof params.state === "string" && BROKEN_KEYS[params.state]) {
    return BROKEN_KEYS[params.state];
  }
  // An update offered less than a day ago says only that it is there: its age counts from when Phoenix
  // first saw it, which says nothing that soon.
  if ((finding.problem === "update_pending" || finding.problem === "firmware_pending")
      && typeof params.hours === "number" && params.hours < 24) {
    return finding.problem === "update_pending" ? "health.problemUpdateAvailable" : "health.problemFirmwareAvailable";
  }
  if (finding.problem === "state_stuck" && typeof params.state === "string" && STUCK_KEYS[params.state]) {
    return STUCK_KEYS[params.state];
  }
  // A scan from before these carried no age or crash time; it keeps the plain text.
  if (finding.problem === "repair_open" && typeof params.hours === "number") return "health.problemRepairOpenFor";
  if (finding.problem === "reading_impossible" && typeof params.hours === "number") return "health.problemReadingImpossibleFor";
  if (finding.problem === "ups_on_battery" && params.low === true) return "health.problemUpsLowBattery";
  if (finding.problem === "blueprint_unused" && params.example === true) return "health.problemBlueprintExampleUnused";
  // Days counted over the window checked, which history caps, are a least; a real last run is exact.
  if (finding.problem === "script_unused" && params.at_least === true) return "health.problemScriptUnusedAtLeast";
  // An automation whose registry entry predates creation dates has no known age.
  if (finding.problem === "automation_never_triggered" && typeof params.days !== "number") return "health.problemAutomationNeverTriggeredGroup";
  if (finding.problem === "crash_recorded" && typeof params.written === "string") {
    const several = typeof params.count === "number" && params.count > 1;
    const error = typeof params.error === "string" && !!params.error;
    if (several) return error ? "health.problemCrashesOn" : "health.problemCrashesOnPlain";
    return error ? "health.problemCrashOn" : "health.problemCrashOnPlain";
  }
  return PROBLEM_KEYS[finding.problem];
}

/** The finding's problem in one line, from its code and parameters. */
export function problemText(finding: Pick<HealthFinding, "problem" | "params">): string {
  const key = problemKey(finding);
  if (!key) return finding.problem;
  const params = textParams(finding.params ?? {});
  // How long, in words: never "0 hours". A run older than the history the scan reads is only the least it can be.
  if (typeof finding.params?.hours === "number") {
    const duration = healthDuration(finding.params.hours);
    params.duration = finding.params.at_least === true ? t("health.durationAtLeast", { duration }) : duration;
  }
  // A scan from before exact ages were kept has whole days only.
  else if (DAY_DURATIONS.has(finding.problem) && typeof finding.params?.days === "number") params.duration = healthDuration(finding.params.days * 24);
  // How often it usually reports; in minutes up to two hours, where whole hours would say too little.
  const usual = finding.params?.usual_minutes;
  if (typeof usual === "number") {
    const minutes = Math.max(usual, 1);
    params.usual = minutes < 120 ? tn("health.durationMinutes", minutes, { count: localeCount(minutes) }) : healthDuration(minutes / 60);
  }
  if (typeof finding.params?.written === "string") params.time = formatDateTime(finding.params.written);
  // A crash count reads as the Guide writes counts ("Crashed two times").
  if (finding.problem === "crash_recorded" && typeof finding.params?.count === "number") params.count = localeCount(finding.params.count);
  // A text with plural forms counts its own noun ("References 4 missing entities", "Logged 1 error").
  const count = finding.params?.[PLURAL_PARAMS[finding.problem] ?? "count"];
  return typeof count === "number" && hasMessage(`${key}.other`)
    ? counted(key, count, params)
    : t(key, params);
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
  /** Judged probably fine: the Probably Fine row and each finding in it. */
  fine?: boolean;
}

/** One finding as a row of its own, alone or under the folded row that holds it. */
function findingRow(f: HealthFinding): Row {
  return { key: f.ref, severity: f.severity, section: f.section, problem: f.problem, name: f.name, area: f.area, since: f.since,
    members: [f], fine: f.verdict === "expected" };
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
        name: counted("health.groupName", members.length), area: null, since: null, members });
    } else {
      rows.push(...members.map(findingRow));
    }
  }
  // One finding judged probably fine is a row of its own: a fold around a single row only hides it.
  if (fine.length === 1) rows.push(findingRow(fine[0]));
  else if (fine.length) {
    rows.push({ key: FINE_KEY, severity: "low", section: "", problem: "", name: counted("health.fineGroupName", fine.length),
      area: null, since: null, members: fine, fine: true });
  }
  return rows;
}

/**
 * What several findings of one kind have in common: their text when every one says the same, else the
 * kind's general text (one finding's numbers would misstate the rest), else what the row holds.
 */
function groupProblemText(members: HealthFinding[]): string {
  const texts = new Set(members.map(problemText));
  if (texts.size === 1) return [...texts][0];
  const general = PROBLEM_GROUP_KEYS[members[0].problem];
  return general ? t(general) : t("health.groupProblem");
}

function rowProblem(row: Row): string {
  if (row.key === FINE_KEY) return t("health.fineGroupProblem");
  return row.members.length === 1 ? problemText(row.members[0]) : groupProblemText(row.members);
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
  const scanHelp = h.stopped ? "adminError.serviceDisabled" : "help.healthScanStart";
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
      <button type="button" className={`phx-health-scan-button${iconsOnly ? " is-icon-only" : ""}`} data-help={scanHelp}
        title={label} aria-label={iconsOnly ? label : undefined} disabled={h.stopped} onClick={() => void h.startScan()}>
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

/** A panel language by its own name, as the language picker shows it. */
function endonym(code: string): string {
  return LANGUAGES.find((language) => language.code === code)?.endonym ?? code;
}

/**
 * The language the review wrote in, when the panel shows another, or who translated it. Translate and
 * Show Original are with the access tools (`languageTools`). Text the server could not check stays as written,
 * and says so.
 */
function ReviewLanguage() {
  const h = useHealth();
  if (!h || (!h.canTranslate && !h.translation)) return null;
  const from = endonym(h.writtenIn);
  if (!h.translation) {
    return <p className="phx-health-language" data-guide="window.healthSummary#language">{t("health.writtenIn", { language: from })}</p>;
  }
  const { kept, total, model } = h.translation;
  return (
    <p className="phx-health-language" data-guide="window.healthSummary#language">
      {h.showingOriginal ? t("health.shownAsWritten", { language: from }) : t("health.translatedBy", { language: from, model })}
      {!h.showingOriginal && kept < total ? `${t("common.sentenceSeparator")}${counted("health.translationUnchecked", total - kept)}` : ""}
    </p>
  );
}

/** Translate while the review is in another language than the panel's, else Show Original once it is translated. */
function languageTools(h: HealthState): Tool[] {
  if (h.translation) {
    return [{ id: "showOriginal", label: t("health.showOriginal"), icon: "original", help: "help.healthShowOriginal",
      pressed: h.showingOriginal, onSelect: () => h.setShowingOriginal(!h.showingOriginal) }];
  }
  if (!h.canTranslate) return [];
  return [{ id: "translate", label: t("health.translateInto", { language: endonym(displayedLanguage()) }), icon: "translate",
    help: "help.healthTranslate", busy: h.busy.has("translate"), disabled: h.stopped || h.scanning, onSelect: () => void h.translate() }];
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
  const headingId = useId();
  const summary = report.summary;
  const gone = report.resolved.length;
  const byRef = new Map(report.findings.map((f) => [f.ref, f]));
  const about = (refs: string[]) => refs.map((ref) => byRef.get(ref)).filter((f): f is HealthFinding => !!f);
  const items = summary?.items;
  const groups = items ? SUMMARY_GROUPS.filter((group) => (items[group.key]?.length ?? 0) > 0) : [];
  return (
    <section className="phx-health-summary-card" aria-labelledby={headingId} data-guide="window.healthSummary#results">
      <h3 className="phx-health-summary-title" id={headingId}>{t("health.summaryHeading")}</h3>
      <p className="phx-health-summary-total">{counted("health.findingsTotal", total)}</p>
      <ReviewLanguage />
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
            <span>{counted("health.resolvedCount", gone)}</span>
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

/**
 * Says that a scan runs, that its review began, and how it ended: the number of findings, or why it
 * stopped. Mounted all along, so each change is heard.
 */
function ScanAnnouncement({ h, total }: { h: HealthState; total: number }) {
  const [text, setText] = useState("");
  const wasScanning = useRef(false);
  // When the failure already known started; undefined before a report arrived, whose failure is no news.
  const known = useRef<string | null | undefined>(undefined);
  const analyzing = h.scan?.status === "summarizing";
  const failure = h.report?.failure;
  useEffect(() => {
    if (h.scanning) {
      wasScanning.current = true;
      setText(t(analyzing ? "health.analyzing" : "health.scanningNow"));
      return;
    }
    if (!h.report) return;
    const at = failure?.at ?? null;
    if (failure && (wasScanning.current || (known.current !== undefined && known.current !== at))) {
      setText(t("common.labelValue", { label: t("health.scanFailedLabel"), value: t(FAILURE_KEYS[failure.reason] ?? "health.failureProvider") }));
    } else if (wasScanning.current) {
      setText(counted("health.findingsTotal", total));
    }
    wasScanning.current = false;
    known.current = at;
  }, [h.scanning, h.report, analyzing, failure, total]);
  return <p className="sr-only phx-health-announcement" role="status">{text}</p>;
}

function ScanProgress({ h }: { h: HealthState }) {
  return (
    <div className="phx-health-scan">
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
  const causesId = useId();
  const triage = report?.scan?.triage;
  if (!triage) return null;
  if (!triage.by) return <p className="conversation-secondary" data-guide="window.healthSummary#review">{t("health.triageNone")}</p>;
  const byRef = new Map((report?.findings ?? []).map((f) => [f.ref, f]));
  if (!(triage.unjudged ?? 0) && !(triage.causes?.length ?? 0)) return null;
  return (
    <div className="phx-health-triage" data-guide="window.healthSummary#review">
      {(triage.unjudged ?? 0) > 0 && <p className="conversation-secondary">{counted("health.triageUnjudged", triage.unjudged ?? 0)}</p>}
      {(triage.causes?.length ?? 0) > 0 && (
        <section className="phx-health-causes" aria-labelledby={causesId}>
          <h4 className="phx-health-heading" id={causesId}>{t("health.causesTitle")}</h4>
          {triage.causes!.map((cause, i) => (
            <div key={i} className="phx-health-cause">
              <p className="phx-health-cause-text"><SubjectIcons findings={cause.refs.map((ref) => byRef.get(ref)).filter((f): f is HealthFinding => !!f)} /><strong>{cause.cause}</strong></p>
              <details className="phx-fold">
                <summary>{counted("health.causeFindings", cause.refs.length)}</summary>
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
/** From this many affected devices on, they scroll in a grid instead of a list. */
const LONG_AFFECTS = 8;
/** Evidence that only repeats the affected devices, which the finding already lists and links. */
const AFFECTS_REPEATED = new Set(["cut_off", "behind_it", "routed_through_it"]);
/** An entity ID inside a sentence: a domain, a dot and an object id. */
const ENTITY_IN_TEXT = /\b([a-z][a-z0-9_]*\.[a-z0-9_]+)\b/g;

function liveStates(): Record<string, { attributes?: Record<string, unknown> }> {
  return (currentHass() as { states?: Record<string, { attributes?: Record<string, unknown> }> } | null)?.states ?? {};
}

/**
 * An entity as a reference: a live one by its name, linked to its settings in Home Assistant; a missing
 * one by its ID. Its ID can be copied either way, since a missing one is what an editor needs to find.
 */
function EntityRef({ id, asId = false }: { id: string; asId?: boolean }) {
  const state = liveStates()[id];
  const path = `/config/entities?search=${encodeURIComponent(id)}`;
  const name = typeof state?.attributes?.friendly_name === "string" ? state.attributes.friendly_name : "";
  // A live entity by its name, linked, its ID on hover and to copy; a missing one by the ID it was.
  // Where the text wrote the ID itself (asId), the link keeps the ID, as the sentence around it expects.
  return (
    <span className="phx-health-entity-ref">
      {state
        ? <a href={path} title={asId ? name || id : id} onClick={(event) => openHaPage(event.nativeEvent, path)} data-help="help.healthEntityLink">{asId ? <code>{id}</code> : name || id}</a>
        : <code>{id}</code>}
      <CopyButton text={id} label={t("health.copyEntityId")} help="help.healthCopyEntityId" />
    </span>
  );
}

/** A sentence with each entity ID in it as a reference: an ID of a domain this home has, live or gone. */
/** Home Assistant's entity domains, so an entity ID in a sentence is told from a version or a file name. */
const ENTITY_DOMAINS = new Set([
  "ai_task", "air_quality", "alarm_control_panel", "assist_satellite", "automation", "binary_sensor", "button",
  "calendar", "camera", "climate", "conversation", "counter", "cover", "date", "datetime", "device_tracker", "event",
  "fan", "geo_location", "group", "humidifier", "image", "image_processing", "infrared", "input_boolean",
  "input_button", "input_datetime", "input_number", "input_select", "input_text", "lawn_mower", "light", "lock",
  "media_player", "notify", "number", "persistent_notification", "person", "plant", "proximity", "radio_frequency",
  "remote", "scene", "schedule", "script", "select", "sensor", "siren", "stt", "sun", "switch", "tag", "text",
  "time", "timer", "todo", "tts", "update", "vacuum", "valve", "wake_word", "water_heater", "weather", "zone",
]);

/** The domains an entity ID in text may have: Home Assistant's own and every one this home has entities of. */
function entityDomains(): Set<string> {
  return new Set([...ENTITY_DOMAINS, ...Object.keys(liveStates()).map((id) => id.split(".", 1)[0])]);
}

/** A sentence with each entity ID in it as a reference; `notEntities` are dotted names known to be something else. */
function LinkedText({ text, notEntities }: { text: string; notEntities?: ReadonlySet<string> }) {
  const domains = entityDomains();
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(ENTITY_IN_TEXT)) {
    const id = match[1];
    if (!domains.has(id.split(".", 1)[0]) || notEntities?.has(id)) continue;
    parts.push(text.slice(last, match.index), <EntityRef key={`${id}-${match.index}`} id={id} />);
    last = (match.index ?? 0) + id.length;
  }
  parts.push(text.slice(last));
  return <>{parts}</>;
}

/** Inline Markdown in Home Assistant's repair text: code spans and bold. Links arrive as their text alone. */
const REPAIR_INLINE = /`([^`\n]+)`|\*\*([^*\n]+)\*\*/g;

/** One line of repair text: a code span holding an entity ID becomes its reference by that ID, any other is code. */
function repairLine(line: string, notEntities: ReadonlySet<string>, key: string): ReactNode[] {
  const domains = entityDomains();
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of line.matchAll(REPAIR_INLINE)) {
    const at = match.index ?? 0;
    parts.push(<LinkedText key={`${key}-${last}`} text={line.slice(last, at)} notEntities={notEntities} />);
    const [, code, bold] = match;
    if (bold !== undefined) parts.push(<strong key={`${key}-${at}`}><LinkedText text={bold} notEntities={notEntities} /></strong>);
    else if (ENTITY_ID.test(code) && domains.has(code.split(".", 1)[0]) && !notEntities.has(code)) parts.push(<EntityRef key={`${key}-${at}`} id={code} asId />);
    else parts.push(<code key={`${key}-${at}`}>{code}</code>);
    last = at + match[0].length;
  }
  parts.push(<LinkedText key={`${key}-${last}`} text={line.slice(last)} notEntities={notEntities} />);
  return parts;
}

/**
 * Home Assistant's own description of a repair, as its Repairs page shows it: paragraphs, code spans and
 * bold, with entity IDs as references. The repair's action names are code, never taken for entities.
 */
function RepairText({ text, notEntities }: { text: string; notEntities: ReadonlySet<string> }) {
  return (
    <div className="phx-health-repair-text">
      {text.split(/\n\s*\n/).map((paragraph, p) => paragraph.trim() && (
        <p key={p}>{paragraph.trim().split("\n").flatMap((line, l) => [
          ...(l ? [<br key={`br-${l}`} />] : []), ...repairLine(line, notEntities, `${p}-${l}`)])}</p>
      ))}
    </div>
  );
}

/** The actions a repair names, which share an entity ID's shape but are not one. */
function repairActions(finding?: HealthFinding): Set<string> {
  return new Set((finding?.repair_actions ?? []).filter((action): action is string => typeof action === "string"));
}

/** Opens a Home Assistant page inside Home Assistant, as its own links do. */
function openHaPage(event: MouseEvent, path: string) {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  window.history.pushState(null, "", path);
  window.dispatchEvent(new CustomEvent("location-changed"));
}

/**
 * The entity a finding is about, if any: its own entity ID, or the entity of an automation, script or
 * scene found by its config id in Home Assistant's states.
 */
function entityOf(finding: HealthFinding): string | null {
  const id = finding.object_id;
  if (!id) return null;
  if (ENTITY_ID.test(id)) return id;
  if (!["automation", "script", "scene"].includes(finding.object_kind)) return null;
  const states = (currentHass() as { states?: Record<string, { attributes?: Record<string, unknown> }> } | null)?.states ?? {};
  const direct = `${finding.object_kind}.${id}`;
  return (finding.object_kind === "script" && states[direct] ? direct
    : Object.keys(states).find((entityId) => entityId.startsWith(`${finding.object_kind}.`) && states[entityId].attributes?.id === id)) ?? null;
}

/**
 * What a finding's copy button copies: an entity ID where there is one, else a device's ID, else the
 * object's own id, such as a dashboard's path. Nothing for people, sign-ins or tokens, nor for Home
 * Assistant as a whole, whose ids (restarts, fault_log) are Phoenix's own names.
 */
function copyTarget(finding: HealthFinding): { text: string; label: string } | null {
  const id = finding.object_id;
  if (!id || SECURITY_SECTIONS.has(finding.section) || finding.agent_hidden || finding.object_kind === "system") return null;
  const entity = entityOf(finding);
  if (entity) return { text: entity, label: t("health.copyEntityId") };
  if (finding.object_kind === "device") return { text: id, label: t("health.copyDeviceId") };
  return { text: id, label: t("health.copyId") };
}

/** The Phoenix access key a finding is about, for opening it in Access Keys; null for any other finding. */
function accessKeyOf(finding: HealthFinding): string | null {
  return finding.section === "phoenix" && finding.object_kind === "access_key" ? finding.object_id.split(":")[0] || null : null;
}

/** A finding's name, linked to where Home Assistant shows it (or, for a Phoenix key, to the key in Access
 * Keys), with a copy button for its ID. */
function FindingName({ finding, icon = false, onOpen }: { finding: HealthFinding; icon?: boolean; onOpen?: () => void }) {
  const path = haPath(finding);
  const copy = copyTarget(finding);
  return (
    <span className="phx-health-finding-ref">
      {icon && <ItemIcon finding={finding} entityId={entityOf(finding)} />}
      {path
        ? <a href={path} onClick={(event) => openHaPage(event.nativeEvent, path)}>{finding.name || finding.object_id}</a>
        : onOpen
          ? <a href="#" data-help="help.healthViewAccessKey" onClick={(event) => { event.preventDefault(); onOpen(); }}>{finding.name || finding.object_id}</a>
          : <span>{finding.name || finding.object_id}</span>}
      {copy && <CopyButton text={copy.text} label={copy.label} help="help.healthCopyEntityId" />}
    </span>
  );
}

/**
 * Exactly what left the home for the AI provider: the summary's payload and the review's, each whole, so
 * a field added to a payload shows here without a change.
 */
function SentToModel({ report }: { report: HealthReport }) {
  const triage = report.scan?.triage?.sent;
  const control = report.scan?.control_review?.sent;
  const review = triage || control ? { ...triage, ...(control ? { control } : {}) } : null;
  const summary = report.summary?.sent ?? null;
  if (!review && !summary) return null;
  return (
    <Disclosure title={t("health.sentTitle")} guide="window.healthSummary#results" help="help.healthSent">
      {summary && <SentPart title={t("health.sentSummary")} copy={t("health.copySentSummary")} text={JSON.stringify(summary, null, 2)} />}
      {review && <SentPart title={t("health.sentReview")} copy={t("health.copySentReview")} text={JSON.stringify(review, null, 2)} />}
    </Disclosure>
  );
}

/** One request as sent, with a copy button in its corner that stays put while the text scrolls. */
function SentPart({ title, copy, text }: { title: string; copy: string; text: string }) {
  return <>
    <h5 className="phx-health-sent-part">{title}</h5>
    <CopyBox text={text} help="help.copyText" label={copy} className="phx-health-sent-box">
      <pre className="phx-health-sent">{text}</pre>
    </CopyBox>
  </>;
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
    tools: [{ id: "rescan", label: t("health.rescan"), icon: "scan", help: h.stopped ? "adminError.serviceDisabled" : "help.healthScanStart",
      disabled: h.scanning || h.stopped, onSelect: () => void h.startScan() }],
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
      <ScanAnnouncement h={h} total={total} />
      {/* The kill switch stops every scan and access. */}
      {h.stopped && <p className="banner banner-warn" role="status">{t("shell.killSwitchTitle")}</p>}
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
                    {[t(COVERAGE_KEYS[cover.status] ?? "health.coverageScanned"),
                      cover.reason && COVERAGE_REASON_KEYS[cover.reason] ? t(COVERAGE_REASON_KEYS[cover.reason]) : "",
                      cover.checked ? t("health.coverageChecked", { count: localeNumber(cover.checked) }) : "",
                      cover.not_checked ? t("health.coverageNotChecked", { count: localeNumber(cover.not_checked) }) : "",
                    ].filter(Boolean).join(t("common.sentenceSeparator"))}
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

/**
 * Health access (re-opened after it ended, or extended and ended while it runs), clearing the results, and
 * Translate or Show Original: a group of its own, after a divider.
 */
function accessTools(h: HealthState): ToolGroup[] {
  const active = !!h.grant?.active;
  const tools: ToolGroup["tools"] = [
    // Access that ended can start again on its own, after consent, without a new scan.
    ...(!active && h.report?.scan ? [
      { id: "reopen", label: t("health.accessReopen"), icon: "timer" as IconName, help: h.stopped ? "adminError.serviceDisabled" : "help.healthAccessReopen",
        disabled: h.stopped || h.busy.has("grant"), onSelect: () => h.requestAccess() },
    ] : []),
    ...(active ? [
      { id: "extend", label: t("health.accessExtend"), short: t("health.accessExtendShort"), icon: "timer" as IconName,
        help: h.stopped ? "adminError.serviceDisabled" : "help.healthAccessExtend", disabled: h.stopped || h.busy.has("extend"), onSelect: () => void h.extend() },
      { id: "end", label: t("health.accessEnd"), icon: "timerOff" as IconName, help: "help.healthAccessEnd", disabled: h.busy.has("end"), onSelect: () => void h.end() },
    ] : []),
    ...(h.report?.scan ? [
      { id: "clear", label: t("health.clearResults"), icon: "clearList" as IconName, help: "help.healthClearResults", disabled: h.scanning || h.busy.has("clear"), onSelect: h.askClear },
    ] : []),
    ...languageTools(h),
  ];
  return tools.length ? [{ id: "healthAccess", label: t("health.accessTools"), tools }] : [];
}

/** What to do about a finding, as one sentence: the fix Phoenix makes, or the step the panel shows. */
function csvAction(finding: HealthFinding): string {
  if (finding.fix) {
    const direct = directFix(finding);
    return direct ? t(direct.explain) : t("health.exportAgentFix");
  }
  const manual = finding.manual;
  if (!manual || manual === "open_in_ha" || manual === "no_fix" || !MANUAL_KEYS[manual]) return "";
  return t(MANUAL_KEYS[manual], { ask: t("health.toolAsk") });
}

/**
 * The findings as CSV in the panel's language, one line each, without raw evidence. Columns go from the
 * key a spreadsheet looks rows up by, through what it is, how serious and since when, to what is wrong
 * and what to do, then where and where it stands. Rows go most serious first, probably fine last, then
 * by category and subject, so two exports line up.
 */
export function findingsCsv(findings: HealthFinding[]): string {
  const header = ["health.exportColId", "health.colItem", "health.colSection", "health.colSeverity", "health.exportColVerdict",
    "health.exportColSince", "health.colProblem", "health.exportColAction", "health.colArea", "health.colStatus"].map((key) => t(key));
  const rank = (f: HealthFinding) => (f.verdict === "expected" ? 4 : SEVERITY_ORDER[f.severity] ?? 3);
  const ordered = [...findings].sort((a, b) => rank(a) - rank(b)
    || compareStrings(sectionLabel(a.section), sectionLabel(b.section)) || compareStrings(a.name, b.name));
  const rows = ordered.map((f) => [
    f.object_id, f.name, sectionLabel(f.section),
    f.verdict === "expected" ? t("health.verdictExpected") : t(SEVERITY_KEYS[f.severity] ?? f.severity),
    f.verdict ? t(VERDICT_KEYS[f.verdict] ?? "health.verdictUnsure") : "",
    // A run older than the history starts where the history does, which is not when it began.
    f.since && f.params?.at_least !== true ? sortableDateTime(f.since) : "", problemText(f), csvAction(f), f.area ?? "", statusText(f),
  ]);
  return csvText(header, rows, csvSeparator(decimalSeparator()));
}

/** An entity ID as text names it: a domain, a dot and an object ID. */
const ENTITY_ID_TEXT = /\b([a-z_]+)\.([a-z0-9_]+)\b/g;
/** A Markdown table cell: one line, its backslashes and then its pipes escaped, so no text can end the cell. */
const cell = (text: string) => text.replace(/\s+/g, " ").replace(/\\/g, "\\\\").replace(/\|/g, "\\|").trim();

/**
 * The findings as a Markdown report to share, in the panel's language. Security Checkup findings are left out;
 * each subject and area becomes a numbered stand-in, and every entity ID in the text becomes its domain with a
 * numbered object ID, the same one wherever it appears. Rows go by severity, category and finding, never by
 * name, so the order says nothing about the names it hides.
 */
export function findingsReport(findings: HealthFinding[], day: string): string {
  const kept = findings.filter((f) => !SECURITY_SECTIONS.has(f.section));
  const subjects = new Map<string, string>();
  const areas = new Map<string, string>();
  const entities = new Map<string, string>();
  const subject = (f: HealthFinding) => {
    const key = `${f.object_kind}:${f.object_id}`;
    if (!subjects.has(key)) subjects.set(key, `${t("health.colItem")} ${localeNumber(subjects.size + 1)}`);
    return subjects.get(key)!;
  };
  const entity = (domain: string, objectId: string) => {
    const id = `${domain}.${objectId}`;
    if (!entities.has(id)) entities.set(id, `${domain}.entity_${String(entities.size + 1).padStart(3, "0")}`);
    return entities.get(id)!;
  };
  const rank = (f: HealthFinding) => (f.verdict === "expected" ? 4 : SEVERITY_ORDER[f.severity] ?? 3);
  const ordered = [...kept].sort((a, b) => rank(a) - rank(b)
    || compareStrings(sectionLabel(a.section), sectionLabel(b.section)) || compareStrings(a.problem, b.problem));
  const hide = (f: HealthFinding, text: string) => {
    let out = text;
    for (const name of [f.name, f.object_id].filter((value) => value && value.length > 2)) out = out.split(name).join(subject(f));
    return out.replace(ENTITY_ID_TEXT, (match, domain: string, objectId: string) =>
      /^\d+$/.test(objectId) ? match : entity(domain, objectId));
  };
  const header = ["health.colSeverity", "health.colSection", "health.colItem", "health.colArea", "health.colProblem",
    "health.exportColAction"].map((key) => t(key));
  const rows = ordered.map((f) => {
    let area = "";
    if (f.area) {
      if (!areas.has(f.area)) areas.set(f.area, `${t("health.excludeKindArea")} ${localeNumber(areas.size + 1)}`);
      area = areas.get(f.area)!;
    }
    return [f.verdict === "expected" ? t("health.verdictExpected") : t(SEVERITY_KEYS[f.severity] ?? f.severity),
      sectionLabel(f.section), subject(f), area, hide(f, problemText(f)), hide(f, csvAction(f))].map(cell);
  });
  return [
    `# ${t("health.reportTitle")}`, "",
    t("health.reportIntro", { date: day }), "",
    `| ${header.map(cell).join(" | ")} |`,
    `| ${header.map(() => "---").join(" | ")} |`,
    ...rows.map((row) => `| ${row.join(" | ")} |`), "",
  ].join("\n");
}

/** Download the findings as a shareable Markdown report, named for today. */
function downloadReport(findings: HealthFinding[]): void {
  const day = sortableDateTime(Date.now()).slice(0, 10);
  downloadBlob(new Blob([findingsReport(findings, day)], { type: "text/markdown;charset=utf-8" }), `phoenix-health-report-${day}.md`);
}

/** Download the findings as CSV, named for today. */
function downloadFindings(findings: HealthFinding[]): void {
  const day = sortableDateTime(Date.now()).slice(0, 10);
  downloadBlob(new Blob([findingsCsv(findings)], { type: "text/csv;charset=utf-8" }), `phoenix-health-findings-${day}.csv`);
}

const FINDINGS_ORDER = ["severity", "section", "name", "problem"];
const FINDINGS_SORT = { column: "severity", dir: "asc" } as const;
const rowKey = (row: { key: string }): string => row.key;
// The Probably Fine row opens on its findings even when it holds only one.
const rowsWithin = (r: Row): Row[] | null => (r.members.length > 1 || r.key === FINE_KEY ? r.members.map(findingRow) : null);

/** Findings' columns in the panel's language now. */
function findingColumns(): Column<Row>[] {
  return [
    { id: "severity", label: t("health.colSeverity"), width: 110, sortValue: (r) => (r.fine ? 4 : SEVERITY_ORDER[r.severity] ?? 3),
      cell: (r) => (r.fine ? <FineChip /> : <SeverityChip severity={r.severity} />) },
    { id: "section", label: t("health.colSection"), width: 140, sortValue: (r) => sectionLabel(r.section), cell: (r) => sectionLabel(r.section) },
    { id: "name", label: t("health.colItem"), width: 220, maxWidth: 360, sortValue: (r) => r.name, title: (r) => r.name, cell: (r) => r.name },
    { id: "problem", label: t("health.colProblem"), width: 280, maxWidth: 480, sortValue: (r) => rowProblem(r), title: (r) => rowProblem(r), cell: (r) => rowProblem(r) },
    { id: "area", label: t("health.colArea"), width: 120, sortValue: (r) => r.area ?? "", cell: (r) => r.area ?? "" },
    { id: "status", label: t("health.colStatus"), width: 120, sortValue: (r) => (r.members.length === 1 ? statusText(r.members[0]) : ""),
      cell: (r) => (r.members.length === 1 ? statusText(r.members[0]) : "") },
  ];
}

/** How many rows Findings shows at a time. */
const FINDINGS_PAGE = 100;

export function HealthFindingsWindow() {
  const h = useHealth();
  useWorkspaceReset(() => h?.select(null));
  const ensureOpen = useEnsureOpen();
  const ignoredWindow = useWindowToggle("healthIgnored", true);
  const scopeWindow = useWindowToggle("healthScope", true);
  const settingsWindow = useWindowToggle("settingsHealth", true);
  // Filters outlive a reload of the page, kept for this tab.
  const [section, setSection] = useStickyState("health:section", "");
  // Shared with Health Summary, whose tiles show one severity here.
  const severity = h?.findingsSeverity ?? "";
  const setSeverity = (value: string) => h?.setFindingsSeverity(value);
  const [search, setSearch] = useStickyState("health:search", "");
  const [kind, setKind] = useStickyState("health:kind", "");
  const filtersOpen = !!h?.findingsFiltersOpen;
  const setFiltersOpen = (open: boolean | ((was: boolean) => boolean)) => h?.setFindingsFiltersOpen(typeof open === "function" ? open(filtersOpen) : open);
  // Folded rows open to show each finding they hold.
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const filtersApply = !useOnToolbar() || filtersOpen;
  const activeFilters = filtersApply ? (section ? 1 : 0) + (severity ? 1 : 0) + (kind ? 1 : 0) + (search.trim() ? 1 : 0) : 0;
  // A tile chosen in Health Summary shows its severity alone, so the other filters clear.
  const tileChoices = h?.tileChoices ?? 0;
  const seenChoices = useRef(tileChoices);
  useEffect(() => {
    if (tileChoices === seenChoices.current) return;
    seenChoices.current = tileChoices;
    setSection("");
    setKind("");
    setSearch("");
  }, [tileChoices, setSection, setKind, setSearch]);
  const groups: ToolGroup[] = h ? [{
    id: "health",
    label: t("health.findings"),
    tools: [
      { id: "filters", label: activeFilters ? t("logs.filtersCount", { count: localeNumber(activeFilters) }) : t("logs.filters"), short: t("logs.filters"),
        icon: "filter", help: "help.filters", pressed: filtersOpen, badge: activeFilters || undefined, onSelect: () => setFiltersOpen((open) => !open) },
      // The findings shown, so the filters decide what the file holds.
      { id: "export", label: t("health.exportFindings"), icon: "export", help: "help.healthExport",
        disabled: h.scanning || !(h.report?.findings ?? []).some((f) => !f.ignored),
        menu: () => [
          { id: "csv", label: t("health.exportCsv"), help: t("help.healthExportCsv"), onSelect: () => exportShown() },
          { id: "report", label: t("health.exportReport"), help: t("help.healthExportReport"), onSelect: () => downloadReport(shown) },
        ] },
      // Ignored Findings needs one ignored, or its window open.
      ...(h.report?.findings.some((f) => f.ignored) || ignoredWindow?.open ? [{ id: "ignored", label: t("health.ignoredTitle"), icon: "ignore" as IconName,
        help: "help.healthIgnoredOpen", pressed: !!ignoredWindow?.open, onSelect: () => ignoredWindow?.toggle() }] : []),
      { id: "scope", label: t("health.scopeTitle"), icon: "checkupScope", help: "help.healthScopeOpen", pressed: !!scopeWindow?.open, onSelect: () => scopeWindow?.toggle() },
      { id: "settings", label: t("health.healthSettings"), icon: "settings", help: "help.healthSettingsOpen", pressed: !!settingsWindow?.open, onSelect: () => settingsWindow?.toggle() },
    ],
  }, ...accessTools(h)] : [];
  const onToolbar = useToolbarTools(groups);
  const language = displayedLanguage();
  const shown = useMemo(() => {
    const visible = (h?.report?.findings ?? []).filter((f) => !f.ignored);
    return !filtersApply ? visible : visible.filter((f) => (!section || f.section === section)
      // Probably fine is its own choice, as on Health Summary's tiles, and the severities leave it out.
      && (!severity || (severity === "fine" ? f.verdict === "expected" : f.severity === severity && f.verdict !== "expected"))
      && (!kind || kindOf(f) === kind)
      // The IDs a finding names as gone count too, so a removed light finds every place that still uses it.
      && matchesListSearch(`${f.name} ${f.object_id} ${sectionLabel(f.section)} ${problemText(f)} ${f.area ?? ""} ${namedIds(f)}`, search));
  }, [h?.report, filtersApply, section, severity, kind, search, language]); // eslint-disable-line react-hooks/exhaustive-deps -- the search reads translated text
  // Only the kinds this report holds, in the order KIND_KEYS gives them.
  const kinds = useMemo(() => {
    const present = new Set((h?.report?.findings ?? []).filter((f) => !f.ignored).map(kindOf));
    return Object.keys(KIND_LABELS).filter((name) => present.has(name));
  }, [h?.report]);
  const rows = useMemo(() => rowsOf(shown), [shown]);
  const columns = useMemo(findingColumns, [language]); // the columns' text follows the panel's language
  const expand = useMemo(() => ({
    children: rowsWithin,
    open: expanded,
    onToggle: (key: string) => setExpanded((prev) => { const next = new Set(prev); if (next.has(key)) next.delete(key); else next.add(key); return next; }),
    label: (r: Row, open: boolean) => t(open ? "health.collapseRow" : "health.expandRow", { name: midSentence(r.name) }),
    help: "help.healthExpandRow",
  }), [expanded]);
  // A page of rows at a time (folded rows count once), as in the other long lists; a new filter starts again.
  const rowLimit = useRowLimit(FINDINGS_PAGE);
  const resetRows = rowLimit.reset;
  useEffect(() => { resetRows(); }, [section, severity, kind, search, filtersApply, resetRows]);
  // Security Checkup findings name people, addresses and sign-ins: the file holds them only if asked.
  const [askSecurity, setAskSecurity] = useState(false);
  const exportShown = () => {
    if (shown.some((f) => SECURITY_SECTIONS.has(f.section))) setAskSecurity(true);
    else downloadFindings(shown);
  };
  if (!h) return null;
  if (!h.enabled) return <p className="audit-empty">{t("health.turnedOff")}</p>;
  // The last results stay out of sight while a scan runs, and come back if it does not finish.
  if (h.scanning) return <p className="audit-empty">{t("health.whileScanning")}</p>;
  const showFilters = !onToolbar || filtersOpen;
  return (
    <div className="phx-list-view phx-health-findings">
      {askSecurity && (
        <Modal titleId="health-export-title" onClose={() => setAskSecurity(false)} overWorkspace>
          <h3 className="modal-title" id="health-export-title">{t("health.exportSecurityTitle")}</h3>
          <p className="modal-body-text">{t("health.exportSecurityBody")}</p>
          <div className="modal-actions">
            <ActionButton icon="undo" label={t("settings.cancel")} className="btn btn-outline btn-sm" onClick={() => setAskSecurity(false)} />
            <ActionButton icon="check" label={t("health.exportInclude")} className="btn btn-outline btn-sm"
              onClick={() => { setAskSecurity(false); downloadFindings(shown); }} />
            {/* Leaving them out is the safer choice for a file that goes to someone else. */}
            <ActionButton icon="export" label={t("health.exportExclude")} className="btn btn-primary btn-sm"
              onClick={() => { setAskSecurity(false); downloadFindings(shown.filter((f) => !SECURITY_SECTIONS.has(f.section))); }} />
          </div>
        </Modal>
      )}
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
          <select className="input input-auto" data-help="help.healthKindFilter" value={kind} onChange={(e) => setKind(e.target.value)} aria-label={t("health.colKind")}>
            <option value="">{t("health.allKinds")}</option>
            {kinds.map((name) => <option key={name} value={name}>{t(KIND_LABELS[name])}</option>)}
          </select>
        </div>
        <div className="filter-row">
          <FilterInput onClear={() => setSearch("")} type="search" className="input" value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder={t("health.search")} aria-label={t("health.search")} data-help="help.healthSearch" />
        </div>
      </div>
      {h.loading && !h.report && <Loading />}
      <div className="changes-table" data-guide="window.healthFindings#list">
        <ConfigTable
          id="healthFindings"
          label={t("health.findings")}
          defaultSort={FINDINGS_SORT}
          thenBy={FINDINGS_ORDER}
          columns={columns}
          rows={rows}
          maxRows={rowLimit.limit}
          rowKey={rowKey}
          selectedKey={h.selectedRef}
          onSelect={(r) => { h.select(r.key); ensureOpen("healthDetails"); }}
          onOrder={(shown) => {
            h.setOrder(shown.map((r) => r.key));
            // A read report the filters leave no row of has nothing chosen, so Finding Details clears.
            if (!shown.length && h.report && h.selectedRef) h.select(null);
          }}
          rowLabel={(r) => (r.key === FINE_KEY ? [t("health.verdictExpected"), r.name]
            : [r.fine ? t("health.verdictExpected") : t(SEVERITY_KEYS[r.severity]), sectionLabel(r.section), r.name, rowProblem(r)]).join(t("common.listSeparator"))}
          rowHelp="help.healthRow"
          expand={expand}
          empty={h.loading ? null : <p className="audit-empty">{t(!h.report?.scan ? "health.neverScanned" : activeFilters ? "health.noFindingsMatch" : "health.noFindings")}</p>}
        />
      </div>
      <ResultCount count={rows.length} query={`${section}|${severity}|${kind}|${search}`} loading={h.loading} />
      <ShownRows count={rows.length} rowLimit={rowLimit} guide="window.healthFindings#load-more" />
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

/** A page of Home Assistant's own: one leading slash, so it can name no other host. */
function isHaPath(value: unknown): value is string {
  return typeof value === "string" && /^\/(?![/\\])[^\t\n\r]*$/.test(value);
}

/** A web address to link: of these schemes, and with no sign-in name that could pass for its host. */
function webLink(value: unknown, schemes: string[] = ["https:"]): string | null {
  if (typeof value !== "string" || !/^https?:\/\/[^\\\t\n\r]*$/.test(value)) return null;
  try {
    const url = new URL(value);
    return schemes.includes(url.protocol) && !url.username && !url.password ? value : null;
  } catch {
    return null;
  }
}

/** System findings about the machine Home Assistant runs on. */
const HOST_OBJECTS = new Set(["memory", "processor", "temperature", "disk_wear", "disk_io"]);

/** Where Home Assistant shows this finding's object, by the kind of object it is. */
function haPath(finding: HealthFinding): string | null {
  const id = encodeURIComponent(finding.object_id);
  if (finding.section === "references" || finding.section === "templates") {
    // A reference holder's id is its config id, or a dashboard's url path; a Template helper is found by its entity.
    switch (finding.object_kind) {
      case "automation": case "script": case "scene": return `/config/${finding.object_kind}/edit/${id}`;
      case "helper": return `/config/helpers?search=${id}`;
      case "pipeline": return "/config/voice-assistants/assistants";
      case "resource": return "/config/lovelace/resources";
      case "system": return finding.object_id === "energy" ? "/config/energy" : null;
      case "entity": return finding.object_id.startsWith("person.") ? "/config/person" : null;
      case "dashboard": return `/${id}`;
      case "group": return `/config/entities?search=${encodeURIComponent(`group.${finding.object_id}`)}`;
      case "config_entry": return "/config/helpers";
      default: return null;
    }
  }
  if (finding.section === "apps") {
    // The app's own page, as the running Home Assistant routes it (it moved between versions).
    const page = finding.evidence?.page;
    return isHaPath(page) ? page : null;
  }
  if (finding.section === "core_changes" && finding.object_kind === "frontend_code") {
    // A stored dashboard resource is changed in Settings; a module or panel only in configuration.yaml.
    return finding.manual === "remote_code_resource" ? "/config/lovelace/resources" : null;
  }
  if (finding.section === "core_changes") return `/config/integrations/integration/${id}`;
  if (finding.section === "notices") {
    // A removed repository's page in the store that installed it; an alert, and a critical removal the
    // store already made, wait in Repairs.
    const page = finding.evidence?.page;
    return isHaPath(page) ? page : "/config/repairs";
  }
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
  if (finding.object_kind === "blueprint") return "/config/blueprint/dashboard";
  if (finding.object_kind === "area") return `/config/areas/area/${id}`;
  if (finding.object_kind === "floor") return "/config/areas/dashboard";
  if (finding.object_kind === "label") return "/config/labels";
  if (finding.section === "outside" && finding.object_kind === "integration") return `/config/integrations/integration/${id}`;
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
    case "integration": return `/config/integrations/integration/${id}`;
    case "automation": case "script": case "scene": return editorPath(finding.object_kind, finding.object_id);
    case "repair": return "/config/repairs";
    case "statistic": return "/developer-tools/statistics";
    case "logger": case "system":
      if (finding.object_id === "backup" || finding.object_id === "backup_storage") return "/config/backup";
      // The machine itself: Home Assistant's hardware page charts its processor and memory.
      return HOST_OBJECTS.has(finding.object_id) || finding.object_id.startsWith("files:") ? "/config/hardware" : "/config/logs";
    case "entity": return `/config/entities?search=${id}`;
    default: return null;
  }
}

/** The kinds of thing a finding is about, as the Kind filter offers them, each with the object kinds it holds. */
const KIND_GROUPS: Record<string, string[]> = {
  automation: ["automation"], script: ["script"], scene: ["scene"], dashboard: ["dashboard", "resource"],
  device: ["device"], entity: ["entity"], statistic: ["statistic"],
  helper: ["group", "template", "yaml_helper", "helper"],
  integration: ["integration", "entry", "config_entry", "package", "logger"],
  area: ["area", "floor", "label"], blueprint: ["blueprint"], voice: ["pipeline"], action: ["service"],
  app: ["app"], account: ["user", "token", "access_key"], other: [],
};
const KIND_LABELS: Record<string, string> = {
  automation: "health.kindAutomation", script: "health.kindScript", scene: "health.kindScene", dashboard: "health.kindDashboard",
  device: "health.kindDevice", entity: "health.kindEntity", statistic: "health.kindStatistic", helper: "health.kindHelper",
  integration: "health.kindIntegration", area: "health.kindArea", blueprint: "health.kindBlueprint", voice: "health.kindVoice",
  action: "health.kindAction", app: "health.kindApp", account: "health.kindAccount", other: "health.kindOther",
};
const KIND_OF: Record<string, string> = Object.fromEntries(
  Object.entries(KIND_GROUPS).flatMap(([name, kinds]) => kinds.map((objectKind) => [objectKind, name])));

/** The Kind filter's group for a finding: what it is about, whichever check found it. */
function kindOf(finding: HealthFinding): string {
  return KIND_OF[finding.object_kind] ?? "other";
}

/** The IDs a finding names in its evidence (gone entities, the IDs at a spot, missing values), for the search. */
function namedIds(finding: HealthFinding): string {
  const evidence = finding.evidence ?? {};
  const ids: string[] = [];
  if (Array.isArray(evidence.missing_entities)) ids.push(...evidence.missing_entities.map(String));
  for (const key of ["refs", "missing_parts"]) {
    const list = evidence[key];
    if (!Array.isArray(list)) continue;
    for (const item of list) {
      const value = (item ?? {}) as { id?: unknown; value?: unknown };
      if (typeof value.id === "string") ids.push(value.id);
      if (typeof value.value === "string") ids.push(value.value);
    }
  }
  return ids.join(" ");
}

/** The evidence fields an operator can act on, by key, with their labels. The battery estimate's
 * internals, entity and device ids, and raw issue data stay out: the problem text, the chart and
 * the item's name already say them. */
const EVIDENCE_KEYS: Record<string, string> = {
  reason: "health.evidenceReason",
  failed: "health.evidenceFailed",
  webhook_ids: "health.evidenceWebhookIds",
  peak_percent: "health.evidencePeakPercent",
  swap_peak_percent: "health.evidenceSwapPeakPercent",
  cores: "health.evidenceCores",
  peak_celsius: "health.evidencePeakCelsius",
  stalled_hours: "health.evidenceStalledHours",
  heaviest_apps: "health.evidenceHeaviestApps",
  entry: "health.evidenceIntegrationEntry",
  screens: "health.evidenceScreens",
  files: "health.evidenceWwwFiles",
  // A YAML-mode dashboard's file, which the fix is to change by hand.
  file: "health.evidenceFile",
  entities: "health.evidenceEntities",
  value: "health.evidenceState",
  spells: "health.evidenceSpells",
  battery_type: "health.evidenceBatteryType",
  release_url: "health.evidenceReleaseNotes",
  last_error: "health.evidenceLastError",
  failed_in: "health.evidenceFailedIn",
  samples: "health.evidenceSamples",
  frames: "health.evidenceCrashFrames",
  readings: "health.evidenceReadings",
  failing_parts: "health.evidenceFailingParts",
  drivers: "health.evidenceDrivers",
  last_automatic_backup: "health.evidenceLastAutomaticBackup",
  last_attempt: "health.evidenceLastAttempt",
  area_hints: "health.evidenceAreaHints",
  unit: "health.evidenceUnit",
  history_days: "health.evidenceHistoryDays",
  device_classes: "health.evidenceDeviceClasses",
  missing_entities: "health.evidenceMissingEntities",
  similar_entities: "health.evidenceSimilarEntities",
  card_paths: "health.evidenceCardPaths",
  card_locations: "health.evidenceCardLocations",
  spots: "health.evidenceTemplateSpots",
  refs: "health.evidenceRefs",
  missing_parts: "health.evidenceMissingParts",
  devices: "health.evidenceEnergyDevices",
  always_on: "health.evidenceAlwaysOn",
  urls: "health.evidenceUrls",
  trackers: "health.evidenceTrackers",
  backup_name: "health.evidenceBackupName",
  backup_locations: "health.evidenceBackupLocations",
  backup_destinations: "health.evidenceBackupDestinations",
  unreadable_locations: "health.evidenceUnreadableLocations",
  lqi: "health.evidenceLqi",
  neighbor: "health.evidenceNeighbor",
  hears_lqi: "health.evidenceHearsLqi",
  heard_lqi: "health.evidenceHeardLqi",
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
  triggers_down: "health.evidenceTriggersDown",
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
  runs: "health.evidenceRuns",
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
  removal_record: "health.evidenceRemovalRecord",
  alert: "health.evidenceAlert",
  app_state: "health.evidenceAppState",
  rating: "health.evidenceRating",
  powers: "health.evidencePowers",
  ports: "health.evidencePorts",
  version: "health.evidenceVersion",
  codeowners: "health.evidenceCodeowners",
  documentation: "health.evidenceDocumentation",
  built_in: "health.evidenceBuiltIn",
  shares_code_owner: "health.evidenceSharesCodeOwner",
  built_in_codeowners: "health.evidenceBuiltInCodeowners",
  built_in_quality: "health.evidenceBuiltInQuality",
  config_entries: "health.evidenceConfigEntries",
  commands: "health.evidenceCommands",
  middlewares: "health.evidenceMiddlewares",
  providers: "health.evidenceProviders",
  patched: "health.evidencePatched",
  no_sign_in: "health.evidenceNoSignIn",
  cors: "health.evidenceCors",
  access_key: "health.evidenceAccessKey",
  app_sign_in: "health.evidenceAppSignIn",
  public_info: "health.evidencePublicInfo",
  sourceless: "health.evidenceSourceless",
  unchecked: "health.evidenceUnchecked",
  native: "health.evidenceNative",
  requirements: "health.evidenceRequirements",
  months_behind: "health.evidenceMonthsBehind",
  required_by: "health.evidenceRequiredBy",
  exposure: "health.evidenceExposure",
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
/** Why a vulnerability is not ranked High: the home is not reachable from outside, or an attacker needs local access. */
const EXPOSURE_KEYS: Record<string, string> = {
  home_only: "health.exposureHomeOnly", local_attack: "health.exposureLocalAttack",
};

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

/** More items than this, and a plain list becomes a scrolling grid. */
const LONG_LIST = 8;
/** Evidence lists drawn their own way, never as a plain list. */
const SHAPED_LISTS = new Set(["drivers", "spells", "lines", "unusual", "locations", "powers", "samples", "frames"]);

/** A plain list too long to show whole: it scrolls in a grid that takes the room the window has left. */
function isLongList(key: string, value: unknown): value is unknown[] {
  return Array.isArray(value) && value.length > LONG_LIST && !SHAPED_LISTS.has(key);
}

/**
 * A log excerpt with each device of the integration that logged it named by a link to that device's page.
 * Home Assistant's log page has no address for one entry, so the device is the closest page to open.
 */
function LogSample({ text, integration }: { text: string; integration?: string }) {
  const hass = currentHass() as { devices?: Record<string, { name?: string | null; name_by_user?: string | null }>;
    entities?: Record<string, { platform?: string; device_id?: string | null }> } | null;
  const names = new Map<string, string>();
  if (integration && hass?.devices && hass.entities) {
    const ids = new Set(Object.values(hass.entities).filter((e) => e.platform === integration && e.device_id).map((e) => e.device_id as string));
    for (const id of ids) {
      const device = hass.devices[id];
      for (const name of [device?.name_by_user, device?.name]) if (name && name.length >= 3) names.set(name, id);
    }
  }
  if (!names.size) return <pre className="phx-health-sample">{text}</pre>;
  // Longest names first, so "Lock (690D)" wins over "Lock".
  const pattern = new RegExp([...names.keys()].sort((a, b) => b.length - a.length).map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "g");
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    const path = `/config/devices/device/${encodeURIComponent(names.get(match[0])!)}`;
    parts.push(text.slice(last, match.index),
      <a key={match.index} href={path} onClick={(event) => openHaPage(event.nativeEvent, path)}>{match[0]}</a>);
    last = (match.index ?? 0) + match[0].length;
  }
  parts.push(text.slice(last));
  return <pre className="phx-health-sample">{parts}</pre>;
}

function evidenceValue(key: string, value: unknown, finding?: HealthFinding) {
  if (key === "missing_entities" && Array.isArray(value)) {
    return <ul className="phx-health-entity-list">{value.map((id) => <li key={String(id)}><EntityRef id={String(id)} /></li>)}</ul>;
  }
  if (key === "release_url") {
    if (typeof value !== "string" || !/^https?:\/\//.test(value)) return null;
    const link = webLink(value, ["https:", "http:"]);
    // One that is not safe to follow is still shown, as text.
    return link ? <a href={link} target="_blank" rel="noopener noreferrer" data-help="help.healthReleaseNotes">{link}</a> : value;
  }
  // A manifest's documentation and the built-in's page are links; a scan from before kept the host alone.
  if ((key === "documentation" || key === "built_in") && webLink(value)) {
    const link = value as string;
    return <a href={link} target="_blank" rel="noopener noreferrer">{link.replace(/^https:\/\//, "").replace(/\/$/, "")}</a>;
  }
  // A code owner is a GitHub user or team, linked to its page there.
  if ((key === "codeowners" || key === "built_in_codeowners") && Array.isArray(value)) {
    return <ul>{value.map((owner) => {
      const name = String(owner).replace(/^@/, "");
      const [org, team] = name.split("/");
      const href = team ? `https://github.com/orgs/${encodeURIComponent(org)}/teams/${encodeURIComponent(team)}` : `https://github.com/${encodeURIComponent(name)}`;
      return <li key={name}><a href={href} target="_blank" rel="noopener noreferrer">{String(owner)}</a></li>;
    })}</ul>;
  }
  if (key === "removal_record") {
    const link = webLink(value);
    return link ? <a href={link} target="_blank" rel="noopener noreferrer" data-help="help.healthRemovalRecord">{link}</a> : null;
  }
  if ((key === "last_automatic_backup" || key === "last_attempt" || key === "map_taken" || key === "last_backup" || key === "last_triggered"
    || key === "last_used" || key === "signed_in" || key === "created" || key === "added" || key === "last_seen")
    && typeof value === "string") return formatDateTime(value);
  if (key === "drivers" && Array.isArray(value)) return <DriverList rows={value} />;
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
  if (key === "exposure" && typeof value === "string") return EXPOSURE_KEYS[value] ? t(EXPOSURE_KEYS[value]) : null;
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
  // A Zigbee link's other end: a device by name, or the coordinator, which has no device of its own.
  if (key === "neighbor" && value === "coordinator") return t("health.zigbeeCoordinator");
  // The device at a link's other end, linked to its page with its ID to copy.
  if (key === "neighbor" && typeof value === "string" && typeof finding?.evidence?.neighbor_id === "string") {
    return <DeviceRef id={finding.evidence.neighbor_id} name={value} />;
  }
  if (key === "app_state" && typeof value === "string") return APP_STATE_KEYS[value] ? t(APP_STATE_KEYS[value]) : value;
  if (key === "rating" && typeof value === "number") return t("health.ratingOutOf", { rating: value });
  if (key === "lost_share" && typeof value === "number") return localePercent(Math.round(value * 100));
  if (Array.isArray(value)) {
    // The crashing thread's frames, most recent first, as the crash report printed them.
    if (key === "frames") return <pre className="phx-health-sample">{value.map(String).join("\n")}</pre>;
    if (key === "samples") {
      const integration = finding?.object_kind === "logger" ? finding.object_id : undefined;
      return <>{value.map((line, i) => <LogSample key={i} text={String(line)} integration={integration} />)}</>;
    }
    if (key === "area_hints") return <ul className="phx-health-entity-list">{value.map((name, i) => <li key={i}><AreaRef name={String(name)} /></li>)}</ul>;
    // Any entity ID in a list item is a reference to open and copy.
    return <ul className="phx-health-entity-list">{value.map((item, i) => <li key={i}><LinkedText text={String(item)} /></li>)}</ul>;
  }
  if (typeof value === "boolean") return t(value ? "common.yes" : "common.no");
  if (key === "description" && typeof value === "string") return <RepairText text={value} notEntities={repairActions(finding)} />;
  if (key === "value" && typeof value === "string") return <LinkedText text={readingText(value)} />;
  if (typeof value === "string") return <LinkedText text={value} />;
  if (typeof value === "number") return localeNumber(value);
  return typeof value === "object" ? null : String(value);
}

type GridRow = GridCell[];

/** Home Assistant's runs, newest first, each with how it ended; a scan from before runs were records gives its starts and crashed starts. */
function runRows(evidence: Record<string, unknown>): GridRow[] | null {
  const ended = (crashed: boolean, running: boolean) => t(crashed ? "health.runCrashed" : running ? "health.runRunning" : "health.runEnded");
  if (Array.isArray(evidence.runs)) {
    return evidence.runs.map((run) => {
      const item = (run ?? {}) as { start?: unknown; end?: unknown; crashed?: unknown; host_restart?: unknown };
      // A crash the machine's own restart brought: a power cut or a reset rather than Home Assistant alone.
      const status = item.crashed && item.host_restart ? t("health.runHostRestarted") : ended(!!item.crashed, !item.end);
      return [status, sortedBy(formatDateTime(String(item.start ?? "")), String(item.start ?? ""))];
    });
  }
  if (!Array.isArray(evidence.restarts)) return null;
  const crashed = new Set(Array.isArray(evidence.crashed) ? evidence.crashed.map(String) : []);
  return [...evidence.restarts].map(String).reverse()
    .map((start, i): GridRow => [ended(crashed.has(start), i === 0 && !crashed.has(start)), sortedBy(formatDateTime(start), start)]);
}

/** The apps using the most memory, or processor for a busy one, at scan time, as the Supervisor reports them. */
function heaviestRows(evidence: Record<string, unknown>): GridRow[] | null {
  if (!Array.isArray(evidence.heaviest_apps)) return null;
  return evidence.heaviest_apps.map((entry): GridRow => {
    const item = (entry ?? {}) as { name?: unknown; memory_percent?: unknown; cpu_percent?: unknown };
    const number = (value: unknown) => (typeof value === "number" ? sortedBy(localeNumber(value), value) : "");
    return [String(item.name ?? ""), number(item.memory_percent), number(item.cpu_percent)];
  });
}

/** Integrations added lately, newest first: the integration (marked when custom) and the day it was added. */
function integrationRows(evidence: Record<string, unknown>): GridRow[] | null {
  if (!Array.isArray(evidence.integrations)) return null;
  return evidence.integrations.map((entry): GridRow => {
    // A scan from before these were records: "Title (domain), YYYY-MM-DD".
    if (typeof entry === "string") {
      const at = entry.lastIndexOf(", ");
      return at > 0 ? [entry.slice(0, at), entry.slice(at + 2)] : [entry, ""];
    }
    const item = (entry ?? {}) as { name?: unknown; domain?: unknown; custom?: unknown; added?: unknown };
    const domain = String(item.domain ?? "");
    const path = `/config/integrations/integration/${encodeURIComponent(domain)}`;
    // Each integration opens its own page in Home Assistant.
    return [
      sortedBy(<>{domain ? <a href={path} onClick={(event) => openHaPage(event.nativeEvent, path)}>{`${String(item.name ?? "")} (${domain})`}</a>
        : String(item.name ?? "")}{item.custom ? <span className="phx-health-tag">{t("health.integrationCustom")}</span> : null}</>, String(item.name ?? "")),
      typeof item.added === "string" ? sortedBy(formatDate(item.added), item.added) : "",
    ];
  });
}

/** A reading as the scan saw it: a problem report as Problem or OK, a time as a time, a number with its unit. */
function readingValue(item: { state?: unknown; unit?: unknown; domain?: unknown; device_class?: unknown }): string {
  const state = String(item.state ?? "");
  if (item.domain === "binary_sensor") return t(state === "on" ? "health.readingProblem" : "health.readingOk");
  if (item.device_class === "timestamp" && !Number.isNaN(Date.parse(state))) return formatDateTime(state);
  const shown = readingText(state);
  return typeof item.unit === "string" && item.unit ? `${shown} ${item.unit}` : shown;
}

/** The other readings of a device whose problem sensor reports a problem, each entity linked. */
function readingRows(evidence: Record<string, unknown>): GridRow[] | null {
  if (!Array.isArray(evidence.readings)) return null;
  return evidence.readings.map((entry): GridRow => {
    const item = (entry ?? {}) as { entity_id?: unknown; state?: unknown; unit?: unknown; domain?: unknown; device_class?: unknown };
    const number = Number(item.state);
    return [sortedBy(<EntityRef id={String(item.entity_id ?? "")} />, String(item.entity_id ?? "")),
      sortedBy(readingValue(item), item.state !== "" && Number.isFinite(number) ? number : String(item.state ?? ""))];
  });
}

/** Energy rows: the device (linked to its page), the sensor that measures it, and the amount. */
function energyRows(key: "devices" | "always_on", amount: "kwh" | "watts") {
  return (evidence: Record<string, unknown>): GridRow[] | null => {
    const rows = evidence[key];
    if (!Array.isArray(rows)) return null;
    return rows.map((entry): GridRow => {
      const item = (entry ?? {}) as { device?: unknown; entity?: unknown; kwh?: unknown; watts?: unknown };
      const value = item[amount];
      return [String(item.device ?? ""), sortedBy(<EntityRef id={String(item.entity ?? "")} />, String(item.entity ?? "")),
        typeof value === "number" ? sortedBy(localeNumber(value), value) : ""];
    });
  };
}

/** Evidence that is a list of two-part rows, drawn as a grid instead of under a label. Runs lead with how each ended, a label greyed beside its time. */
/** A device's drop-outs, newest first: when it went offline and when it came back. */
function spellRows(evidence: Record<string, unknown>): GridRow[] | null {
  if (!Array.isArray(evidence.spells)) return null;
  return evidence.spells.filter((spell): spell is unknown[] => Array.isArray(spell)).reverse()
    .map((spell): GridRow => [sortedBy(formatDateTime(String(spell[0] ?? "")), String(spell[0] ?? "")),
      sortedBy(formatDateTime(String(spell[1] ?? "")), String(spell[1] ?? ""))]);
}

/** A card's type as a reader knows it: a custom card without its "custom:" prefix. */
function cardType(value: unknown): string {
  return String(value ?? "").replace(/^custom:/, "");
}

/** Where on a dashboard each broken reference sits: the view (linked to it), the section, the card and its entry. */
function locationRows(evidence: Record<string, unknown>): GridRow[] | null {
  if (!Array.isArray(evidence.card_locations)) return null;
  return evidence.card_locations.map((entry) => {
    const item = (entry ?? {}) as { view?: unknown; view_index?: unknown; view_url?: unknown; section?: unknown; section_index?: unknown;
      card?: unknown; card_type?: unknown; row?: unknown };
    const view = typeof item.view === "string" && item.view ? item.view
      : typeof item.view_index === "number" ? t("health.viewNumber", { n: localeNumber(item.view_index + 1) }) : "";
    const url = isHaPath(item.view_url) ? item.view_url : null;
    const section = typeof item.section === "string" && item.section ? item.section
      : typeof item.section_index === "number" ? t("health.sectionNumber", { n: localeNumber(item.section_index + 1) }) : "";
    const type = cardType(item.card_type);
    const card = typeof item.card === "string" && item.card ? (type ? `${item.card} (${type})` : item.card) : type;
    return [
      url ? sortedBy(<a href={url} onClick={(event) => openHaPage(event.nativeEvent, url)}>{view}</a>, view) : view,
      section, card, typeof item.row === "number" ? sortedBy(localeNumber(item.row), item.row) : "",
    ];
  });
}

/** How a template treats a state as a number: never equal, an error when compared by size, an error in a sum. */
const TEMPLATE_HOW_KEYS: Record<string, string> = {
  compare: "health.templateHowCompare", order: "health.templateHowOrder", math: "health.templateHowMath",
  no_function: "health.templateNoFunction", no_name: "health.templateNoName",
};

/** Each template mistake: where it is in the config, the entity it reads, what is wrong, and the template
 * itself, which only the administrator's copy of the finding holds. */
function templateSpotRows(evidence: Record<string, unknown>): GridRow[] | null {
  if (!Array.isArray(evidence.spots)) return null;
  const texts = Array.isArray(evidence.templates) ? evidence.templates : [];
  return evidence.spots.map((entry, i): GridRow => {
    const item = (entry ?? {}) as { path?: unknown; how?: unknown; entity?: unknown; functions?: unknown; names?: unknown };
    const names = Array.isArray(item.names) ? item.names.map(String).join(", ") : "";
    const how = typeof item.how === "string" && TEMPLATE_HOW_KEYS[item.how] ? t(TEMPLATE_HOW_KEYS[item.how], { names })
      : Array.isArray(item.functions) ? t("health.templateNotAllowed", { functions: item.functions.map(String).join(", ") })
      : t("health.templateNeverTrue");
    const entity = item.entity === "trigger" ? t("health.templateTriggerState") : String(item.entity ?? "");
    return [sortedBy(<code>{String(item.path ?? "")}</code>, String(item.path ?? "")), entity, how,
      typeof texts[i] === "string" ? sortedBy(<code>{texts[i] as string}</code>, texts[i] as string) : ""];
  });
}

/** What is wrong with each reference, by the kind of id that names nothing. */
const REF_MISSING_KEYS: Record<string, string> = {
  device: "health.refNoDevice", area: "health.refNoArea", floor: "health.refNoFloor", label: "health.refNoLabel",
  user: "health.refNoUser", view: "health.refNoView", theme: "health.refNoTheme", icon: "health.refNoIcon",
  case: "health.refWrongCase",
};
/** What is wrong with a state or an attribute an entity never has; the reference column names the entity. */
const REF_VALUE_KEYS: Record<string, string> = { state: "health.refNoState", attribute: "health.refNoAttribute" };

/** Each broken reference in an automation or script: where it is, what it names, and what is wrong. */
function refRows(evidence: Record<string, unknown>): GridRow[] | null {
  if (!Array.isArray(evidence.refs)) return null;
  return evidence.refs.map((entry): GridRow => {
    const item = (entry ?? {}) as { path?: unknown; kind?: unknown; id?: unknown; action?: unknown; entity?: unknown; devices?: unknown;
      unsupported?: unknown };
    const valued = typeof item.kind === "string" && REF_VALUE_KEYS[item.kind];
    // A wrongly cased id is named as written, so the reader sees the capitals.
    const named = String((item.kind === "case" ? item.id : item.entity) ?? item.id ?? item.action ?? "");
    const mistake = valued ? t(REF_VALUE_KEYS[item.kind as string], { value: String(item.id ?? "") })
      : typeof item.kind === "string" && REF_MISSING_KEYS[item.kind] ? t(REF_MISSING_KEYS[item.kind])
      : Array.isArray(item.devices) ? t("health.refSplit")
      // The right kind of entity, whose device lacks the feature the action needs.
      : item.entity !== undefined && item.unsupported === true ? t("health.refUnsupported", { action: String(item.action ?? "") })
      : item.entity !== undefined ? t("health.refWrongTarget", { action: String(item.action ?? "") })
      : item.action !== undefined ? t("health.refNoAction")
      : t("health.refNoTrigger");
    return [sortedBy(<code>{String(item.path ?? "")}</code>, String(item.path ?? "")), sortedBy(<code>{named}</code>, named), mistake];
  });
}

/** A setting of the home that names something gone: which setting, and what it names. */
function missingPartRows(evidence: Record<string, unknown>): GridRow[] | null {
  if (!Array.isArray(evidence.missing_parts)) return null;
  return evidence.missing_parts.map((entry): GridRow => {
    const item = (entry ?? {}) as { field?: unknown; value?: unknown };
    return [sortedBy(<code>{String(item.field ?? "")}</code>, String(item.field ?? "")),
      sortedBy(<code>{String(item.value ?? "")}</code>, String(item.value ?? ""))];
  });
}

const GRID_EVIDENCE: Record<string, (evidence: Record<string, unknown>) => GridRow[] | null> = {
  runs: runRows, restarts: runRows, integrations: integrationRows, spells: spellRows, card_locations: locationRows,
  readings: readingRows, heaviest_apps: heaviestRows, spots: templateSpotRows, refs: refRows, missing_parts: missingPartRows,
  devices: energyRows("devices", "kwh"), always_on: energyRows("always_on", "watts"),
};
/** Each grid's column headers, which also name its columns in their menus. */
const GRID_HEADERS: Record<string, string[]> = {
  runs: ["health.colStatus", "health.chartTime"],
  restarts: ["health.colStatus", "health.chartTime"],
  integrations: ["health.evidenceIntegrationEntry", "health.evidenceAdded"],
  readings: ["health.excludeKindEntity", "health.chartReading"],
  heaviest_apps: ["health.colApp", "health.colMemory", "health.colProcessor"],
  spells: ["health.spellOffline", "health.spellBack"],
  card_locations: ["health.locationView", "health.locationSection", "health.locationCard", "health.locationRow"],
  spots: ["health.colTemplateWhere", "health.excludeKindEntity", "health.colTemplateMistake", "health.colTemplate"],
  refs: ["health.colTemplateWhere", "health.colReference", "health.colTemplateMistake"],
  missing_parts: ["health.colSetting", "health.colMissing"],
  devices: ["health.excludeKindDevice", "health.excludeKindEntity", "health.colEnergyUsed"],
  always_on: ["health.excludeKindDevice", "health.excludeKindEntity", "health.colAlwaysOn"],
};

/** Text longer than this, and any list, reads as a block under its own heading rather than beside its label. */
const LONG_TEXT = 48;

function isBlockValue(value: unknown): boolean {
  return Array.isArray(value) || (typeof value === "string" && value.length > LONG_TEXT);
}

/** An area by its name, linked to its page in Home Assistant when this home has one by that name, with its ID to copy. */
function AreaRef({ name }: { name: string }) {
  const areas = (currentHass() as { areas?: Record<string, { area_id: string; name?: string }> } | null)?.areas ?? {};
  const area = Object.values(areas).find((item) => item.name === name);
  if (!area) return <>{name}</>;
  const path = `/config/areas/area/${encodeURIComponent(area.area_id)}`;
  return (
    <span className="phx-health-entity-ref">
      <a href={path} onClick={(event) => openHaPage(event.nativeEvent, path)}>{name}</a>
      <CopyButton text={area.area_id} label={t("health.copyId")} help="help.healthCopyEntityId" />
    </span>
  );
}

/** A device by its name, linked to its page in Home Assistant, with a button to copy its ID. */
function DeviceRef({ id, name }: { id: string; name: string }) {
  const path = `/config/devices/device/${encodeURIComponent(id)}`;
  return (
    <span className="phx-health-entity-ref">
      <a href={path} onClick={(event) => openHaPage(event.nativeEvent, path)}>{name}</a>
      <CopyButton text={id} label={t("health.copyDeviceId")} help="help.healthCopyEntityId" />
    </span>
  );
}

/**
 * The devices a finding also affects: each linked with its ID to copy when the scan named its device, as
 * bullets, or as a grid that scrolls once there are eight or more. A scan from before ids were kept lists
 * the names alone.
 */
function AffectedDevices({ finding }: { finding: HealthFinding }) {
  const ids = finding.affects_ids?.length === finding.affects.length ? finding.affects_ids : null;
  const item = (name: string, i: number) => (ids ? <DeviceRef id={ids[i]} name={name} /> : name);
  if (finding.affects.length >= LONG_AFFECTS) {
    return <EvidenceGrid id="affects" rows={finding.affects.map((name, i) => [sortedBy(item(name, i), name)])}
      label={counted("health.affects", finding.affects.length)} headers={[t("health.excludeKindDevice")]} />;
  }
  return <ul className="phx-health-entity-list">{finding.affects.map((name, i) => <li key={`${name}-${i}`}>{item(name, i)}</li>)}</ul>;
}

/** A sentence with an element where its {entity} placeholder stands, in the reader's language's order. */
function withEntity(key: string, entity: ReactNode): ReactNode {
  const [before, after = ""] = rawMessage(key).split("{entity}");
  return <>{before}{entity}{after}</>;
}

interface ReplacementItem { missing: string; likely?: string[]; less_likely?: string[] }

/**
 * When Home Assistant removed a missing entity, where it kept a record: how long ago for three days, then
 * the date. Nothing when it kept none, as for one that was never in the entity registry.
 */
function removedWhen(evidence: Record<string, unknown>, entityId: string): string | null {
  const removed = evidence.removed as Record<string, unknown> | undefined;
  const when = removed && typeof removed[entityId] === "string" ? Date.parse(removed[entityId] as string) : NaN;
  if (Number.isNaN(when)) return null;
  const hours = Math.max(0, (Date.now() - when) / 3_600_000);
  return hours < DAYS_FROM_HOURS ? t("health.removedAgo", { duration: healthDuration(hours) }) : localeDate(when);
}

/**
 * Each missing entity with what may stand in for it. The review's pick leads as the likely replacement,
 * with any other likely ones beside it; when the review found none fits, or made no pick, the likely and
 * the less likely candidates are listed as found. A missing entity with no candidate says so. With several
 * missing entities each heads its own group; with one, it is the group's first row.
 */
function Replacements({ finding }: { finding: HealthFinding }) {
  const evidence = finding.evidence ?? {};
  const items = new Map<string, ReplacementItem>();
  for (const id of Array.isArray(evidence.missing_entities) ? evidence.missing_entities : []) items.set(String(id), { missing: String(id) });
  for (const item of (Array.isArray(evidence.replacements) ? evidence.replacements : []) as ReplacementItem[]) items.set(item.missing, item);
  if (!items.size) return null;
  const picks = finding.triage?.replacements ?? {};
  const list = (ids: string[]) => <ul className="phx-health-entity-list">{ids.map((id) => <li key={id}><EntityRef id={id} /></li>)}</ul>;
  const many = items.size > 1;
  return (
    <>
      {[...items.values()].map((item) => {
        const likely = item.likely ?? [];
        const pick = item.missing in picks ? picks[item.missing] : undefined;
        const rows: [string, ReactNode][] = [];
        if (!many) rows.push(["health.evidenceMissingEntity", <EntityRef id={item.missing} />]);
        const removed = removedWhen(evidence, item.missing);
        if (removed) rows.push(["health.evidenceRemoved", removed]);
        // The review decides: its pick, with any other close match beside it, or that none fits. Without a
        // review, only a close match (the same words and domain) is offered. The looser candidates are what
        // the review chooses among, never a suggestion of their own.
        if (typeof pick === "string") {
          rows.push(["health.replacementPick", <EntityRef id={pick} />]);
          if (likely.some((id) => id !== pick)) rows.push(["health.replacementsOther", list(likely.filter((id) => id !== pick))]);
        } else if (pick === undefined && likely.length) {
          rows.push(["health.replacementsLikely", list(likely)]);
        } else {
          rows.push(["health.replacementPick", t("health.replacementUnknown")]);
        }
        return (
          <div key={item.missing} className={many ? "phx-health-replacement-group" : undefined}>
            {many && <p className="phx-health-grid-label">{withEntity("health.replacementFor", <EntityRef id={item.missing} />)}</p>}
            <dl className="phx-health-evidence">
              {rows.map(([key, value]) => <div key={key}><dt>{t(key)}</dt><dd>{value}</dd></div>)}
            </dl>
          </div>
        );
      })}
    </>
  );
}

/**
 * The automations, scripts and scenes behind a control path finding, each once, linked to its editor
 * with a copy button; what each does and when is left to the reviewer's reason. A scan from before
 * drivers named their holder lists the names alone.
 */
function DriverList({ rows }: { rows: unknown[] }) {
  const seen = new Map<string, { by: string; holder: string }>();
  for (const row of rows) {
    const item = (row ?? {}) as { by?: unknown; holder?: unknown };
    const holder = typeof item.holder === "string" ? item.holder : "";
    const key = holder || String(item.by ?? "");
    if (key && !seen.has(key)) seen.set(key, { by: String(item.by ?? ""), holder });
  }
  return (
    <ul className="phx-health-drivers">
      {[...seen.values()].map(({ by, holder }) => {
        const [kind, id] = holder.split(/:(.*)/s);
        // Said as a reference holder is: its editor in Home Assistant, its entity ID to copy.
        const linked = id && ["automation", "script", "scene"].includes(kind)
          ? { section: "references", object_kind: kind, object_id: id, name: by } as unknown as HealthFinding : null;
        return <li key={holder || by}>{linked ? <FindingName finding={linked} /> : by}</li>;
      })}
    </ul>
  );
}

function Evidence({ finding }: { finding: HealthFinding }) {
  const evidence = finding.evidence ?? {};
  // A charted finding's drop-outs are in the chart and its table, all of them; the scan keeps only the first ten.
  const charted = (key: string) => key === "spells" && hasChart(finding);
  const gridKey = Object.keys(GRID_EVIDENCE).find((key) => key in evidence && !charted(key));
  const grid = gridKey ? GRID_EVIDENCE[gridKey](evidence) : null;
  const entries = Object.entries(evidence)
    // A grid stands for every key it draws (runs, or starts with their crashed ones).
    .filter(([key]) => !(grid && (key in GRID_EVIDENCE || key === "crashed")) && !charted(key))
    // Readable card locations stand for the raw paths; the agent still reads the paths to patch them.
    .filter(([key]) => !(key === "card_paths" && grid && gridKey === "card_locations"))
    // Replacements are drawn on their own with each missing entity and the review's pick.
    .filter(([key]) => key !== "replacements" && !(finding.section === "references" && key === "missing_entities"))
    // The affected devices are listed and linked above.
    .filter(([key]) => !(AFFECTS_REPEATED.has(key) && finding.affects.length))
    // The version and a waiting update sit under the name; a reason the callout already says is not repeated.
    .filter(([key]) => key !== "version" && key !== "update_available")
    .filter(([key, value]) => EVIDENCE_KEYS[key] && !(finding.section === "batteries" && key === "reason")
      && !(key === "reason" && value === finding.triage?.reason)
      && value !== null && value !== undefined && value !== "" && !(Array.isArray(value) && !value.length))
  // Long lists leave the label-and-value list for a grid of their own beside it, so they can shrink to the window.
  const long = entries.filter(([key, value]) => isLongList(key, value));
  const rendered = entries.filter(([key, value]) => !isLongList(key, value))
    .map(([key, value]) => [key, evidenceValue(key, value, finding), isBlockValue(value)] as const)
    .filter(([, value]) => value !== null);
  // Short values sit beside their labels; a list, a log excerpt or a crash's frames get the full width under a heading.
  const pairs = rendered.filter(([, , block]) => !block);
  const blocks = rendered.filter(([, , block]) => block);
  if (!rendered.length && !grid?.length && !long.length && !Array.isArray(evidence.replacements)
    && !Array.isArray(evidence.missing_entities)) return null;
  return (
    <>
      <Replacements finding={finding} />
      {/* A device's other readings say nothing of where they come from, so the grid is titled. */}
      {grid && grid.length > 0 && gridKey === "readings" && <h5 className="phx-health-evidence-heading">{t(EVIDENCE_KEYS.readings)}</h5>}
      {grid && grid.length > 0 && <EvidenceGrid id={gridKey!} rows={grid} label={t(
        // The apps beside a busy processor are the ones that use it most; beside low memory, the ones that fill it.
        gridKey === "heaviest_apps" && finding.problem === "cpu_busy" ? "health.evidenceBusiestApps" : EVIDENCE_KEYS[gridKey!] ?? "health.evidenceRuns")}
        headers={GRID_HEADERS[gridKey!]?.map((key) => t(key))} labelled={gridKey === "runs" || gridKey === "restarts"} />}
      {pairs.length > 0 && <dl className="phx-health-evidence">
        {pairs.map(([key, value]) => (
          <div key={key}>
            <dt>{t(EVIDENCE_KEYS[key])}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>}
      {blocks.map(([key, value]) => (
        <section key={key} className="phx-health-evidence-block">
          <h5 className="phx-health-evidence-heading">{t(EVIDENCE_KEYS[key])}</h5>
          {value}
        </section>
      ))}
      {/* A long list is a table of its own, its column headed by the list's name. */}
      {long.map(([key, value]) => (
        <EvidenceGrid key={key} id={key} rows={(value as unknown[]).map((item) => [sortedBy(<LinkedText text={String(item)} />, String(item))])}
          label={t(EVIDENCE_KEYS[key])} headers={[t(EVIDENCE_KEYS[key])]} />
      ))}
    </>
  );
}

/** Ignoring a finding: for how long, chosen from the Ignore tool's menu. */
function ignoreTool(h: HealthState, finding: HealthFinding): Tool {
  return {
    id: "ignore", label: t("health.ignore"), icon: "ignore", help: "help.healthIgnore",
    menu: () => (Object.keys(IGNORE_KEYS) as (keyof typeof IGNORE_KEYS)[]).map((mode) => ({
      id: mode, label: t(IGNORE_KEYS[mode]), help: t(IGNORE_HELP[mode]), onSelect: () => void h.ignore(finding.ref, mode),
    })),
  };
}

/** The problems whose history has a chart: a battery's level, a sensor's readings, a device's offline
 * spells, and an entity's state rows per hour. A battery-low switch is only on or off. */
const HISTORY_PROBLEMS = new Set(["reading_stuck", "reading_impossible", "device_drop_outs", "device_offline", "entity_chatty"]);

function hasChart(finding: HealthFinding): boolean {
  if (finding.agent_hidden) return false;
  return (finding.section === "batteries" && finding.object_id.startsWith("sensor.")) || HISTORY_PROBLEMS.has(finding.problem);
}

/** Every Health chart's plot, in its own units: the empty frame shown while readings load has the same shape. */
const CHART_VIEW = "0 0 560 200";

/**
 * A finding's chart. While its readings load, an empty frame of the chart's own shape holds its place, so
 * stepping through findings never lifts the text below into an empty place and drops it again.
 */
function FindingChart({ finding, wide, onToggleWide }: { finding: HealthFinding; wide: boolean; onToggleWide: () => void }) {
  const [series, setSeries] = useState<HealthSeries | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setSeries(null);
    setFailed(false);
    api.getHealthSeries(finding.ref).then((next) => { if (active) setSeries(next); }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [finding.ref]);
  if (failed) return null;
  if (!series) {
    return (
      <figure className="phx-health-chart is-loading" aria-busy="true" aria-label={t("common.loading")}>
        <figcaption className="phx-health-chart-title">&nbsp;</figcaption>
        <p className="phx-health-chart-summary">&nbsp;</p>
        <div className="phx-health-chart-plot"><svg viewBox={CHART_VIEW} aria-hidden="true" /></div>
        <div className="phx-health-chart-table"><span className="phx-health-chart-toggle">&nbsp;</span></div>
      </figure>
    );
  }
  return series.kind && series.kind !== "battery"
    ? <HealthHistoryChart series={series} wide={wide} onToggleWide={onToggleWide} />
    : <HealthChart series={series} wide={wide} onToggleWide={onToggleWide} />;
}

/**
 * A pending update's release notes and its integration's steps, read live when the finding opens, as
 * Home Assistant's update dialog shows them. The release link is already among the evidence.
 */
function UpdateNotes({ finding, stopped }: { finding: HealthFinding; stopped: boolean }) {
  const [notes, setNotes] = useState<HealthUpdateNotes | null>(null);
  useEffect(() => {
    let active = true;
    setNotes(null);
    // The kill switch refuses the notes, which an integration may fetch from the internet.
    if (stopped) return undefined;
    api.getHealthNotes(finding.ref).then((next) => { if (active) setNotes(next); }).catch(() => undefined);
    return () => { active = false; };
  }, [finding.ref, stopped]);
  if (stopped) return <p className="conversation-secondary">{t("shell.killSwitchTitle")}</p>;
  const messages = (notes?.messages ?? []).filter((item) => item.message);
  if (!notes?.notes && !messages.length) return null;
  return (
    <div className="approval-update-notes">
      {messages.length > 0 && (
        <ul className="preview-warnings approval-update-messages">
          {messages.map((item, i) => <li key={i} style={{ whiteSpace: "pre-line" }}>{item.message}</li>)}
        </ul>
      )}
      {notes?.notes && (
        <details className="phx-fold">
          <summary>{t("approvals.releaseNotes")}</summary>
          {/* renderMarkdown escapes every character of the notes before it adds its own tags. */}
          <div className="phx-markdown" dangerouslySetInnerHTML={{ __html: renderMarkdown(notes.notes) }} />
        </details>
      )}
    </div>
  );
}

/** Previous and Next Record: the row before or after the chosen one, in the order Findings shows them. */
function RecordNav({ h }: { h: HealthState }) {
  return (
    <div className="phx-log-details-nav" data-guide="window.healthDetails#step">
      <ActionButton icon="previous" label={t("workspace.previousRecord")} help="help.previousRecord" inactive={!h.neighbour(-1)}
        onClick={() => h.step(-1)} className="btn btn-outline btn-sm" />
      <ActionButton icon="next" label={t("workspace.nextRecord")} help="help.nextRecord" inactive={!h.neighbour(1)}
        onClick={() => h.step(1)} className="btn btn-outline btn-sm" />
    </div>
  );
}

/** Fixes the panel queues for a whole group at once, in as few approvals as the server allows. */
const GROUP_FIXES: Record<string, { label: string; help: string; icon: IconName; eligible?: (f: HealthFinding) => boolean }> = {
  entity_remove: { label: "health.removeAll", help: "help.healthRemoveAll", icon: "delete" },
  // Only devices with one clear suggested area; the rest wait for a choice.
  device_area: { label: "health.setSuggestedAreas", help: "help.healthSetSuggestedAreas", icon: "check",
    eligible: (f) => typeof f.fix?.suggested === "string" && !!f.fix.suggested },
};

/** A group's one fix for all its findings, if it has one: the tool, and the approvals it already waits on. */
function groupFix(h: HealthState, members: HealthFinding[]): { tool: Tool; waiting: number; approvals: string[] } | null {
  const kind = members[0]?.fix?.kind;
  const config = kind && members.every((f) => f.fix?.kind === kind) ? GROUP_FIXES[kind] : undefined;
  const open = members.filter((f) => f.status !== "fixed" && (config?.eligible?.(f) ?? true));
  if (!config || !open.length) return null;
  const waiting = open.filter((f) => f.ref in h.queued);
  return {
    tool: { id: "groupFix", label: t(config.label, { count: localeNumber(open.length) }), icon: config.icon,
      help: h.stopped ? "adminError.serviceDisabled" : config.help,
      busy: h.busy.has(`group:${open[0].ref}`), disabled: h.scanning || h.stopped || waiting.length === open.length,
      onSelect: () => void h.queueGroupFix(open.map((f) => f.ref), {
        request: t("common.labelValue", { label: t(config.label, { count: localeNumber(open.length) }),
          value: counted("health.groupName", open.length) }),
        reply: t("health.fixChatDecide"),
      }) },
    waiting: waiting.length,
    approvals: [...new Set(waiting.map((f) => h.queued[f.ref]).filter(Boolean))],
  };
}

/** Fix requests waiting for a decision, each with a way to its review in Approvals. */
function Queued({ h, approvals }: { h: HealthState; approvals: string[] }) {
  return (
    <div className="phx-health-queued" role="status">
      <p>{t("health.fixQueued")}</p>
      {approvals.map((id) => (
        <ActionButton key={id} icon="approvals" label={t("health.reviewApproval")} help="help.healthReviewApproval" onClick={() => h.reviewApproval(id)} />
      ))}
    </div>
  );
}

/** Fixes the panel queues for approval itself: nothing to choose, so no agent is needed. */
/** A fix's explanation, said in the attention callout right after the problem when it finishes that thought. */
const DIRECT_FIXES: Record<string, { label: string; help: string; explain: string; icon?: IconName; inCallout?: boolean }> = {
  zigbee_map: { label: "health.mapMesh", help: "help.healthMapMesh", explain: "health.mapMeshExplain" },
  matter_map: { label: "health.mapMatter", help: "help.healthMapMatter", explain: "health.mapMatterExplain" },
  zwave_routes: { label: "health.rebuildRoutes", help: "help.healthRebuildRoutes", explain: "health.rebuildRoutesExplain" },
  zwave_reinterview: { label: "health.reinterviewZwave", help: "help.healthReinterviewZwave", explain: "health.reinterviewZwaveExplain" },
  zwave_remove_failed: { label: "health.removeFailed", help: "help.healthRemoveFailed", explain: "health.removeFailedExplain", icon: "delete" },
  entity_remove: { label: "health.removeOne", help: "help.healthRemoveOne", explain: "health.removeExplain", icon: "delete", inCallout: true },
  device_remove: { label: "health.removeOne", help: "help.healthRemoveDevice", explain: "health.removeDeviceExplain", icon: "delete" },
  unused_helper: { label: "health.removeOne", help: "help.healthRemoveUnused", explain: "health.removeUnusedExplain", icon: "delete" },
  unused_script: { label: "health.removeOne", help: "help.healthRemoveUnused", explain: "health.removeUnusedExplain", icon: "delete" },
  zigbee_availability: { label: "health.turnOnAvailability", help: "help.healthTurnOnAvailability", explain: "health.turnOnAvailabilityExplain" },
  thread_preferred: { label: "health.makePreferred", help: "help.healthMakePreferred", explain: "health.makePreferredExplain" },
  security_revoke_key: { label: "health.revokeKey", help: "help.healthRevokeKey", explain: "health.revokeKeyExplain" },
  security_revoke_oauth: { label: "health.removeSignIn", help: "help.healthRemoveSignIn", explain: "health.removeSignInExplain" },
  security_delete_token: { label: "health.deleteToken", help: "help.healthDeleteToken", explain: "health.deleteTokenExplain" },
  security_theme_reset: { label: "health.useDefaultTheme", help: "help.healthUseDefaultTheme", explain: "health.useDefaultThemeExplain" },
  entity_icon: { label: "health.clearIcon", help: "help.healthClearIcon", explain: "health.clearIconExplain" },
  security_area_remove: { label: "health.removeOne", help: "help.healthRemoveArea", explain: "health.removeEmptyExplain", icon: "delete" },
  security_floor_remove: { label: "health.removeOne", help: "help.healthRemoveFloor", explain: "health.removeEmptyExplain", icon: "delete" },
  security_label_remove: { label: "health.removeOne", help: "help.healthRemoveLabel", explain: "health.removeEmptyExplain", icon: "delete" },
  unused_blueprint: { label: "health.removeOne", help: "help.healthRemoveBlueprint", explain: "health.removeBlueprintExplain", icon: "delete" },
  energy_add_device: { label: "health.addToEnergy", help: "help.healthAddToEnergy", explain: "health.addToEnergyExplain" },
  security_app_protect: { label: "health.protectApp", help: "help.healthProtectApp", explain: "health.protectAppExplain" },
  webhook_local_only: { label: "health.makeLocalOnly", help: "help.healthMakeLocalOnly", explain: "health.makeLocalOnlyExplain" },
  backup_create: { label: "health.backUpNow", help: "help.healthBackUpNow", explain: "health.backUpNowExplain" },
  // Phoenix MCP Pro's repairs: only its scans give a finding one of these fixes.
  security_recorder_exclude: { label: "health.stopRecording", help: "help.healthStopRecording", explain: "health.stopRecordingExplain" },
  security_recorder_keep_days: { label: "health.shortenHistory", help: "help.healthShortenHistory", explain: "health.shortenHistoryExplain" },
  security_group_prune: { label: "health.removeMissingMembers", help: "help.healthRemoveMissingMembers", explain: "health.removeMissingMembersExplain", icon: "delete" },
  security_notify_group_prune: { label: "health.removeMissingMembers", help: "help.healthRemoveMissingNotifyMembers", explain: "health.removeMissingMembersExplain", icon: "delete" },
  security_alert_prune: { label: "health.removeMissingNotifiers", help: "help.healthRemoveMissingNotifiers", explain: "health.removeMissingNotifiersExplain", icon: "delete" },
  security_helper_source_prune: { label: "health.removeMissingSources", help: "help.healthRemoveMissingSources", explain: "health.removeMissingSourcesExplain", icon: "delete" },
  security_customize_prune: { label: "health.removeEntries", help: "help.healthRemoveEntries", explain: "health.removeEntriesExplain", icon: "delete" },
  security_trusted_networks_remove: { label: "health.removeTrustedNetworks", help: "help.healthRemoveTrustedNetworks", explain: "health.removeTrustedNetworksExplain", icon: "delete" },
  security_secret_move: { label: "health.moveToSecrets", help: "help.healthMoveToSecrets", explain: "health.moveToSecretsExplain" },
  security_resource_remove: { label: "health.removeResource", help: "help.healthRemoveResource", explain: "health.removeResourceExplain", icon: "delete" },
  security_remote_code_remove: { label: "health.removeAddress", help: "help.healthRemoveAddress", explain: "health.removeAddressExplain", icon: "delete" },
  security_core_country: { label: "health.setCountry", help: "help.healthSetCountry", explain: "health.setCountryExplain" },
  security_core_currency: { label: "health.setCurrency", help: "help.healthSetCurrency", explain: "health.setCurrencyExplain" },
  security_core_unit_system: { label: "health.useUsCustomary", help: "help.healthUseUsCustomary", explain: "health.useUsCustomaryExplain" },
  security_integration_remove: { label: "health.removeOne", help: "help.healthRemoveIntegration", explain: "health.removeIntegrationExplain", icon: "delete" },
  security_reinstall_integration: { label: "health.reinstallIntegration", help: "help.healthReinstallIntegration", explain: "health.reinstallIntegrationExplain" },
};

/** Fixes that write a replacement the administrator picks here from the fix's choices; never the agent. */
const CHOOSE_FIXES: Record<string, { help: string; explain: string; restart?: string }> = {
  security_alert_entity_replace: { help: "help.healthChooseAlertEntity", explain: "health.chooseAlertEntityExplain" },
  security_helper_source_replace: { help: "help.healthChooseHelperSource", explain: "health.chooseHelperSourceExplain", restart: "health.chooseHelperSourceRestartExplain" },
  security_template_reference_replace: { help: "help.healthChooseTemplateReference", explain: "health.chooseTemplateReferenceExplain" },
};

/** The choices of a fix that takes the administrator's pick, or undefined for any other. */
function pickChoices(finding: HealthFinding): string[] | undefined {
  const fix = finding.fix as { kind?: string; choose?: unknown; choices?: unknown } | null | undefined;
  if (!fix || finding.agent_hidden || fix.choose !== true || !CHOOSE_FIXES[fix.kind ?? ""]) return undefined;
  return Array.isArray(fix.choices) ? fix.choices.filter((item): item is string => typeof item === "string") : [];
}

/** A fix the panel queues itself: one with nothing to choose, such as a single stored Thread network. */
function directFix(finding: HealthFinding) {
  if (!finding.fix || finding.agent_hidden || pickChoices(finding)) return undefined;
  const choices = (finding.fix as { choices?: unknown }).choices;
  if (finding.fix.kind === "thread_preferred" && !(Array.isArray(choices) && choices.length === 1)) return undefined;
  return DIRECT_FIXES[finding.fix.kind];
}

/**
 * A fix that writes a replacement the administrator picks: Choose Replacement opens the list in place, and
 * Replace queues the fix with that pick for approval, as a ready fix does. The agent never picks.
 */
function useReplacementPick(h: HealthState, finding: HealthFinding): { tools: Tool[]; status: ReactNode } {
  const [open, setOpen] = useState(false);
  const choices = pickChoices(finding);
  const [choice, setChoice] = useState("");
  if (!choices || finding.status === "fixed") return { tools: [], status: null };
  const fix = finding.fix as { kind: string; replaces?: unknown; restart?: unknown; choice_names?: Record<string, string> };
  // An area, floor, label or device is chosen by name; an entity by its ID.
  const nameOf = (item: string) => fix.choice_names?.[item] ?? item;
  const kind = CHOOSE_FIXES[fix.kind];
  // Some helpers can't reload, so Home Assistant applies their change only after a restart.
  const explain = fix.restart === true && kind.restart ? kind.restart : kind.explain;
  const picked = choice && choices.includes(choice) ? choice : choices[0] ?? "";
  const busy = h.busy.has(`fix:${finding.ref}`);
  const label = t("health.chooseReplacement");
  const queue = () => {
    const request = t("common.labelValue", { label: t("health.replacement"), value: `${finding.name} > ${nameOf(picked)}` });
    void h.queueFix(finding.ref, { request, reply: [t(explain), t("health.fixChatDecide")].join(t("common.sentenceSeparator")),
      choice: picked }).then(() => setOpen(false));
  };
  const tools: Tool[] = open ? [
    { id: "replace", label: t("health.replace"), icon: "success", help: kind.help, busy,
      disabled: !picked || h.scanning || h.stopped || finding.ref in h.queued, onSelect: queue },
    { id: "replaceCancel", label: t("settings.cancel"), icon: "undo", help: "help.cancelAction", disabled: busy, onSelect: () => setOpen(false) },
  ] : [
    { id: "chooseReplacement", label, icon: "edit", help: h.stopped ? "adminError.serviceDisabled" : kind.help,
      disabled: !choices.length || h.scanning || h.stopped || finding.ref in h.queued, onSelect: () => setOpen(true) },
  ];
  const status = (
    <>
      <p key="explain">{t(choices.length ? explain : "health.chooseNoCandidates")}</p>
      {open && typeof fix.replaces === "string" && (
        <p key="replaces">{t("common.labelValue", { label: t("health.colMissing"), value: fix.replaces })}</p>
      )}
      {open && (
        <label className="phx-health-pick">
          <span>{t("health.replacement")}</span>
          <select className="input" value={picked} onChange={(e) => setChoice(e.target.value)} data-help={kind.help}>
            {choices.map((item) => <option key={item} value={item}>{nameOf(item)}</option>)}
          </select>
        </label>
      )}
    </>
  );
  return { tools, status };
}

type ForgetState = "idle" | "asking" | "busy" | "done" | "failed";

/**
 * Forgetting a new sign-in place keeps it unusual, so the next checkup reports it again. The tool asks
 * once more in place, beside a Cancel tool; nothing for any other finding.
 */
function useForgetPlace(finding: HealthFinding): { tools: Tool[]; status: ReactNode } {
  const [state, setState] = useState<ForgetState>("idle");
  const address = finding.evidence?.address;
  const userId = finding.object_id.split(":", 1)[0];
  if (finding.problem !== "signin_new_place" || typeof address !== "string" || !userId) return { tools: [], status: null };
  const forget = async () => {
    setState("busy");
    try {
      await api.forgetHealthPlaces({ user_id: userId, address });
      setState("done");
    } catch {
      setState("failed");
    }
  };
  const label = t("health.placesForgetPlace");
  const tools: Tool[] = state === "asking" || state === "busy" ? [
    { id: "forgetConfirm", label, icon: "delete", tone: "danger", help: "help.healthForgetPlace", busy: state === "busy", onSelect: () => void forget() },
    { id: "forgetCancel", label: t("settings.cancel"), icon: "undo", help: "help.cancelAction", disabled: state === "busy", onSelect: () => setState("idle") },
  ] : [
    { id: "forget", label, short: t("health.toolForgetPlace"), icon: "delete", help: "help.healthForgetPlace", disabled: state === "done", onSelect: () => setState("asking") },
  ];
  const status = state === "done" ? <p className="conversation-secondary" role="status">{t("health.placesForgotten")}</p>
    : state === "failed" ? <ErrorMsg msg={t("health.actionFailed")} /> : null;
  return { tools, status };
}

/**
 * The tools for one finding, left to right as they apply: the main action (Follow Up, or the ready fix that
 * takes its place), check, open, ignore, forget, and the verdict.
 */
function findingTools(h: HealthState, finding: HealthFinding, forget: Tool[], openKey: (() => void) | null = null,
  pick: Tool[] = []): Tool[] {
  const path = haPath(finding);
  const direct = directFix(finding);
  const verdictBusy = h.busy.has(`verdict:${finding.ref}`);
  // A fix that takes the administrator's pick leads: Choose Replacement, or Replace and Cancel while it is open.
  const tools: Tool[] = [...pick];
  // The main action sits first: a ready fix takes Follow Up's place, as the agent would only propose it.
  // A finding its fix already fixed offers neither: there is nothing left to fix.
  if (direct && finding.status === "fixed") {
    // Nothing: Check Again below still reads it again.
  } else if (direct) {
    tools.push({ id: "fix", label: t(direct.label), icon: direct.icon ?? "scan", help: h.stopped ? "adminError.serviceDisabled" : direct.help,
      busy: h.busy.has(`fix:${finding.ref}`), disabled: h.scanning || h.stopped || finding.ref in h.queued,
      // Agent Chat opens on the request and the approval, as a Follow Up's fix would.
      onSelect: () => void h.queueFix(finding.ref, {
        request: t("common.labelValue", { label: t(direct.label), value: finding.name }),
        agentRequest: t("common.labelValue", { label: t(direct.label), value: findingNameForAgent(finding) }),
        reply: [t(direct.explain), t("health.fixChatDecide")].join(t("common.sentenceSeparator")),
      }) });
  } else if (!finding.agent_hidden) {
    tools.push({ id: "ask", label: t("health.toolAsk"), icon: "followUp",
      help: h.stopped ? "adminError.serviceDisabled" : finding.fixable ? "help.healthAskAgent" : "help.healthAskExplain",
      disabled: h.scanning || h.stopped, onSelect: () => void h.askAgent([finding]) });
  }
  // Always offered: without Health access it asks for access first, as Follow Up does.
  tools.push({ id: "check", label: t("health.checkAgain"), icon: "refresh", help: h.stopped ? "adminError.serviceDisabled" : "help.healthCheckAgain",
    busy: h.busy.has(`check:${finding.ref}`), disabled: h.scanning || h.stopped, onSelect: () => void h.check(finding.ref) });
  if (path) {
    tools.push({ id: "open", label: t("health.openInHa"), short: t("health.toolOpenInHa"), icon: "openExternal", help: "help.healthOpenInHa",
      onSelect: () => { window.history.pushState(null, "", path); window.dispatchEvent(new CustomEvent("location-changed")); } });
  }
  // A Phoenix key lives in this panel, not in Home Assistant: its finding opens it in Access Keys.
  if (openKey) tools.push({ id: "openKey", label: t("health.viewAccessKey"), icon: "key", help: "help.healthViewAccessKey", onSelect: openKey });
  tools.push(ignoreTool(h, finding), ...forget);
  if (!finding.agent_hidden) {
    tools.push(finding.verdict === "expected"
      ? { id: "markReal", label: t("health.markReal"), icon: "warning", help: "help.healthMarkReal", busy: verdictBusy, onSelect: () => void h.setVerdict(finding.ref, "real") }
      : { id: "markFine", label: t("health.markFine"), icon: "success", help: "help.healthMarkFine", busy: verdictBusy, onSelect: () => void h.setVerdict(finding.ref, "expected") });
    if (finding.verdict_by === "admin") {
      tools.push({ id: "reviewerVerdict", label: t("health.useReviewerVerdict"), icon: "undo", help: "help.healthUseReviewerVerdict", busy: verdictBusy,
        onSelect: () => void h.setVerdict(finding.ref, null) });
    }
  }
  return tools;
}

/**
 * Whether a finding's reason was given to its whole folded row. A scan from before the review marked
 * these says so by the reason itself: more findings of the kind than fold together share it word for word.
 */
function groupReason(finding: HealthFinding, findings: HealthFinding[]): boolean {
  if (finding.triage?.group) return true;
  const reason = finding.triage?.reason;
  if (!reason) return false;
  return findings.filter((f) => f.section === finding.section && f.problem === finding.problem && f.triage?.reason === reason).length > GROUP_AT;
}


/**
 * What the reader needs first, said once: the verdict with its icon and colour (Needs attention takes the
 * severity's colour, Probably fine green, Unsure grey), the severity beside it unless the finding is judged
 * fine, the problem under it, and notes on the finding's own state. A finding nobody reviewed leads with
 * its severity alone.
 */
function VerdictBlock({ verdict, severity, problem, notes = [] }: { verdict?: string | null; severity: string; problem: string; notes?: string[] }) {
  const tone: StatusTone = verdict === "expected" ? "success" : verdict === "unsure" ? "neutral" : VERDICT_TONES[severity] ?? "neutral";
  const level = t(SEVERITY_KEYS[severity] ?? "health.severityLow");
  // Needs attention is said in the top row, beside the category; Probably fine stands for the severity it overrules.
  const words = verdict === "expected" ? [t("health.verdictExpected")]
    : verdict && verdict !== "real" ? [t(VERDICT_KEYS[verdict] ?? "health.verdictUnsure"), level] : [level];
  // The icons of Health Summary's tiles, so a level looks the same in both windows.
  const icon: IconName = verdict === "expected" ? "success" : verdict === "unsure" ? "unsure" : SEVERITY_ICONS[severity] ?? "info";
  return <StatusBlock tone={tone} icon={icon} words={words} headline={problem || undefined} notes={notes} guide="window.healthDetails#judgement" />;
}

/** A severity's status block colour: High red, Medium amber, Low grey. */
const VERDICT_TONES: Record<string, StatusTone> = { high: "error", medium: "warning" };

/** Needs attention, as the review judged a finding, in the top row after its category, in caution amber. */
function AttentionTag() {
  return <span className="phx-health-tag is-attention">{t("health.verdictReal")}</span>;
}

/** One labelled part of a finding: What to Do, Why or Evidence, each under a small heading with its icon. */
function DetailSection({ kind, icon, label, children }: { kind: string; icon: IconName; label: string; children: ReactNode }) {
  return <SharedSection icon={icon} label={t(label)} className={`is-${kind}`}>{children}</SharedSection>;
}

/**
 * Why a finding matters, as one statement: what is specific to this finding (the reviewer's reason, an
 * update's review) first, then the problem's background, which is the same for every finding of its kind.
 * A finding judged probably fine keeps the review's reason alone: the background says why the problem is
 * usually real, which would argue against the verdict above it.
 */
function WhySection({ reason, review = "", problem, fine = false, atLeast = false }: {
  reason: string; review?: string; problem: string; fine?: boolean;
  /** Its count reaches back as far as the history does: say that it could have gone on longer. */
  atLeast?: boolean;
}) {
  const background = [BACKGROUND_KEYS[problem] && !fine ? t(BACKGROUND_KEYS[problem]) : "",
    atLeast ? t("health.atLeastNote") : ""].filter(Boolean).join(t("common.sentenceSeparator"));
  if (!reason && !review && !background) return null;
  return (
    <DetailSection kind="why" icon="hint" label="health.sectionWhy">
      <p>{[reason && <LinkedText key="reason" text={reason} />, review, background].filter(Boolean)
        .flatMap((part, i) => (i ? [t("common.sentenceSeparator"), part] : [part]))}</p>
    </DetailSection>
  );
}

/**
 * The right-hand column of Finding Details: everything that shows the problem rather than says it. It
 * hides itself when nothing in it has anything to draw, and the text then takes the whole window.
 */
function EvidenceColumn({ children }: { children: ReactNode }) {
  return (
    <aside className="phx-health-finding-evidence" aria-label={t("health.sectionEvidence")}>
      <h4 className="phx-detail-label"><Icon name="statistics" size={14} />{t("health.sectionEvidence")}</h4>
      <div className="phx-health-evidence-body">{children}</div>
    </aside>
  );
}

/** Where Finding Details keeps the split between its text and its evidence: with the workspace's table layouts, so it is
 * saved and synced with the workspace, shared by every finding, and set back to half by Reset This Workspace. */
const SPLIT_ID = "healthDetails.split";

/** The divider between a finding's text and its evidence. */
function useFindingSplit() {
  return useSplit({ id: SPLIT_ID, label: t("health.splitLabel"), help: "help.healthSplit", className: "phx-health-split" });
}

/** A link that opens another finding here, as a cell of a list of findings, in the ink of every finding's name. */
function FindingLink({ h, finding }: { h: HealthState; finding: HealthFinding }) {
  return (
    <span className="phx-health-finding-ref">
      <a href="#" data-help="help.healthFineMember" onClick={(event) => { event.preventDefault(); h.select(finding.ref); }}>
        {finding.name || finding.object_id}
      </a>
    </span>
  );
}

/** The verdict and reason every finding of a folded row shares, as the row's own; null when they differ. */
function groupVerdict(members: HealthFinding[]): { verdict: string; reason: string } | null {
  const first = members[0]?.triage;
  if (!first?.reason || !members[0].verdict || members[0].verdict_by === "admin" || !members.every((f) => f.verdict === members[0].verdict
    && f.verdict_by !== "admin" && f.triage?.reason === first.reason)) return null;
  return { verdict: members[0].verdict, reason: first.reason };
}

/**
 * The reviewer's reason for one finding: none when an administrator set the verdict. Its own reason comes first,
 * since it names this finding; a cause it shares with others (which heads their group in the Health Summary) stands
 * in only when the finding has no reason of its own, or when its reason was given to the whole folded row.
 */
function findingReason(h: HealthState, finding: HealthFinding): string {
  if (finding.agent_hidden || finding.verdict_by === "admin") return "";
  const own = finding.triage?.reason && !groupReason(finding, h.report?.findings ?? []) ? finding.triage.reason : "";
  if (own) return own;
  const cause = finding.triage?.cause !== undefined ? h.report?.scan?.triage?.causes?.[finding.triage.cause]?.cause : undefined;
  return cause ?? "";
}

/**
 * The finding's own state, said under its problem: an administrator's verdict (the rules' severity and
 * the model that judged are left out; the reader acts on the verdict), fixed, ignored or not scanned, and
 * a device hidden by a guardrail. "New" is said in the top row, beside the category.
 */
function statusNotes(finding: HealthFinding): string[] {
  const notes: string[] = [];
  if (!finding.agent_hidden && finding.verdict_by === "admin" && finding.verdict) notes.push(t("health.judgedAdmin"));
  const status = statusText(finding);
  if (status && !(finding.new && !finding.ignored && !finding.status && !finding.not_scanned)) notes.push(status);
  if (finding.agent_hidden) notes.push(t("health.agentHidden"));
  return notes;
}

/**
 * What the administrator does about a finding. A fix the panel queues says what it does; one the agent
 * proposes needs no sentence, since Follow Up is on the toolbar; "Open it in Home Assistant" would only
 * say what View in HA does. A step judged probably fine waits: nothing now, the step if it keeps happening.
 */
function todoParts(h: HealthState, finding: HealthFinding, forgetStatus: ReactNode): ReactNode[] {
  // The review knows a device the rule only judges by its history, so its battery step (charge or replace) wins.
  const manual = finding.manual && BATTERY_STEPS.has(finding.manual) && BATTERY_ANSWERS.has(finding.triage?.step ?? "")
    ? finding.triage!.step! : finding.manual;
  const direct = directFix(finding);
  const parts: ReactNode[] = [];
  const script = finding.evidence?.failed_in;
  // The last check found it gone: no fix or step is left to describe.
  if (finding.status === "fixed") {
    parts.push(<p key="fixed">{t("health.fixedNothingToDo")}</p>);
  } else if (typeof script === "string" && script) {
    // The fault is in that script: its own finding has the fix, and without one the script opens in Home Assistant.
    const cause = h.report?.findings.find((f) => f.object_id === script && f.problem === finding.problem);
    parts.push(<p key="failed-in">{tRich("health.failedInStep",
      { script: () => cause ? <FindingLink h={h} finding={cause} /> : <EntityRef id={script} /> }, { name: cause?.name || script })}</p>);
  } else if (finding.fix) {
    if (direct) parts.push(<p key="fix">{t(direct.explain)}</p>);
    // A backup made now answers today; why none were made is still the step.
    if (finding.fix.kind === "backup_create" && manual && MANUAL_KEYS[manual]) {
      parts.push(<p key="step">{t(MANUAL_KEYS[manual], { ask: t("health.toolAsk") })}</p>);
    }
  } else if (manual && manual !== "open_in_ha") {
    const step = manual !== "no_fix" && MANUAL_KEYS[manual] ? t(MANUAL_KEYS[manual], { ask: t("health.toolAsk") }) : "";
    if (!step) parts.push(<p key="none">{t("health.manualNoFix")}</p>);
    else if (finding.verdict === "expected" && !finding.agent_hidden) {
      // One sentence when the step starts with a verb in every language: "If it keeps happening, check the device."
      const language = displayedLanguage();
      const inline = UNCASED_LANGUAGES.test(language) ? step : step.charAt(0).toLocaleLowerCase(language) + step.slice(1);
      const then = INLINE_STEPS.has(manual)
        ? t("health.fineIfContinuesStep", { step: inline })
        : [t("health.fineIfContinues"), step].join(t("common.sentenceSeparator"));
      parts.push(<p key="wait"><strong>{t("health.fineNothingNow")}</strong>{t("common.sentenceSeparator")}{then}</p>);
    } else parts.push(<p key="step" className="phx-health-step">{step}</p>);
  }
  // A repair Phoenix could make, which a credential in the file it edits blocks: say where, so it can be cleared.
  const blocked = finding.evidence?.repair_blocked as { file?: unknown; line?: unknown } | undefined;
  if (!finding.fix && blocked && typeof blocked.file === "string") {
    parts.push(<p key="blocked" className="conversation-secondary">{typeof blocked.line === "number"
      ? t("health.repairBlockedCredentialLine", { file: blocked.file, line: localeNumber(blocked.line), check: t("health.checkAgain") })
      : t("health.repairBlockedCredential", { file: blocked.file, check: t("health.checkAgain") })}</p>);
  }
  // Phoenix reads only Home Assistant's own backups; one made another way may be current.
  if (finding.problem === "backup_old" || finding.problem === "backup_none") {
    parts.push(<p key="backups" className="conversation-secondary">{t("health.backupOutsideNote")}</p>);
  }
  if (finding.ref in h.queued && finding.status !== "fixed") parts.push(<Queued key="queued" h={h} approvals={h.queued[finding.ref] ? [h.queued[finding.ref]] : []} />);
  if (forgetStatus) parts.push(<Fragment key="forget">{forgetStatus}</Fragment>);
  return parts;
}

/**
 * One finding, answer first: its toolbar; the category and the steps to the record before and after;
 * then, on the left, what it is about, the verdict and the problem, What to Do and Why; on the right the
 * evidence: the chart, the devices it also affects, an update's notes and the values the scan found.
 */
function FindingDetails({ h, finding }: { h: HealthState; finding: HealthFinding }) {
  const forget = useForgetPlace(finding);
  const pick = useReplacementPick(h, finding);
  const panel = usePanelDataOrNull();
  const keyId = accessKeyOf(finding);
  const openKey = keyId && panel ? () => panel.openDetail(keyId) : null;
  const chart = hasChart(finding);
  // A click on the chart spreads it across the window below the toolbar; another puts it back.
  const [chartWide, setChartWide] = useState(false);
  const split = useFindingSplit();
  const todo = todoParts(h, finding, pick.status || forget.status ? <>{pick.status}{forget.status}</> : null);
  const review = finding.section === "updates" && typeof finding.params.review === "string" && REVIEW_KEYS[finding.params.review]
    ? t(REVIEW_KEYS[finding.params.review]) : "";
  // An integration's or app's version, and the one waiting to install, belong with its name.
  const facts = [
    finding.area ? t("health.area", { area: finding.area }) : "",
    typeof finding.evidence?.version === "string" && finding.evidence.version
      ? t("common.labelValue", { label: t("health.evidenceVersion"), value: finding.evidence.version }) : "",
    typeof finding.evidence?.update_available === "string"
      ? t("common.labelValue", { label: t("health.evidenceUpdateAvailable"), value: finding.evidence.update_available }) : "",
  ].filter(Boolean);
  return (
    <div className="phx-health-details">
      <WindowToolbar label={t("health.detailsTools")} groups={[{ id: "finding", label: t("health.detailsTools"), tools: findingTools(h, finding, forget.tools, openKey, pick.tools) }]} />
      <div className="phx-detail-bar">
        <p className="phx-detail-head">{sectionLabel(finding.section)}
          {!finding.agent_hidden && finding.verdict === "real" && <AttentionTag />}
          {finding.new && !finding.ignored && !finding.status && <span className="phx-health-tag">{t("health.newFinding")}</span>}</p>
        <RecordNav h={h} />
      </div>
      {h.findingError?.refs.includes(finding.ref) && <ErrorMsg msg={h.findingError.message} />}
      {/* The text and the evidence take half each, top aligned, so a chart is in view without
          scrolling; a narrow window stacks them, and a widened chart takes the whole window. */}
      <div ref={split.boxRef} style={split.style} className={`phx-health-finding has-evidence${chart && chartWide ? " is-chart-wide" : ""}`}>
        <div className="phx-health-finding-text">
          <div className="phx-health-identity">
            <h3 className="phx-health-finding-name"><FindingName finding={finding} icon onOpen={openKey ?? undefined} /></h3>
            {facts.length > 0 && <p className="phx-health-identity-facts">{facts.map((fact) => <span key={fact}>{fact}</span>)}</p>}
          </div>
          <VerdictBlock verdict={finding.agent_hidden ? null : finding.verdict} severity={finding.severity} problem={problemText(finding)} notes={statusNotes(finding)} />
          {todo.length > 0 && <DetailSection kind="todo" icon="actionStep" label="health.sectionTodo">{todo}</DetailSection>}
          <WhySection reason={findingReason(h, finding)} review={review} problem={finding.problem} fine={finding.verdict === "expected" && !finding.agent_hidden}
            atLeast={finding.params?.at_least === true} />
        </div>
        {split.divider}
        <EvidenceColumn>
          {chart && <div className="phx-health-finding-chart"><FindingChart finding={finding} wide={chartWide} onToggleWide={() => setChartWide((was) => !was)} /></div>}
          {finding.affects.length > 0 && (
            <div className="phx-health-affects">
              <p className="phx-health-grid-label">{counted("health.affects", finding.affects.length)}</p>
              <AffectedDevices finding={finding} />
            </div>
          )}
          {finding.section === "updates" && <UpdateNotes finding={finding} stopped={h.stopped} />}
          <Evidence finding={finding} />
        </EvidenceColumn>
      </div>
    </div>
  );
}

/**
 * A folded row, in the shape of one finding: how many, their shared verdict or worst severity and their
 * problem, what to do with all of them, the reason they share, and on the right each finding to open.
 */
function GroupDetails({ h, members }: { h: HealthState; members: HealthFinding[] }) {
  const fixable = members.filter((f) => !f.agent_hidden);
  const fix = groupFix(h, fixable);
  const shared = groupVerdict(members);
  const areas = members.some((f) => f.area);
  const split = useFindingSplit();
  const tools: Tool[] = [
    ...(fixable.length ? [{ id: "askAll", label: t("health.askAll", { count: localeNumber(fixable.length) }), short: t("health.toolAsk"), icon: "followUp" as IconName,
      help: h.stopped ? "adminError.serviceDisabled" : "help.healthAskAll", disabled: h.scanning || h.stopped,
      onSelect: () => void h.askAgent(fixable) }] : []),
    ...(fix ? [fix.tool] : []),
  ];
  return (
    <div className="phx-health-details">
      <WindowToolbar label={t("health.detailsTools")} groups={[{ id: "group", label: t("health.detailsTools"), tools }]} />
      <div className="phx-detail-bar">
        <p className="phx-detail-head">{sectionLabel(members[0].section)}{shared?.verdict === "real" && <AttentionTag />}</p>
        <RecordNav h={h} />
      </div>
      {h.findingError && members.some((f) => h.findingError!.refs.includes(f.ref)) && <ErrorMsg msg={h.findingError.message} />}
      <div ref={split.boxRef} style={split.style} className="phx-health-finding has-evidence">
        <div className="phx-health-finding-text">
          <h3 className="phx-health-finding-name">{counted("health.groupName", members.length)}</h3>
          <VerdictBlock verdict={shared?.verdict} severity={members[0].severity} problem={groupProblemText(members)} />
          <DetailSection kind="todo" icon="actionStep" label="health.sectionTodo">
            <p>{tools.length ? counted("health.groupBatchHint", members.length, {
              // The group's own button, as its toolbar names it.
              ask: fixable.length ? t("health.askAll", { count: localeNumber(fixable.length) }) : t("health.toolAsk") }) : t("health.groupExpandHint")}</p>
            {fix && fix.waiting > 0 && <Queued h={h} approvals={fix.approvals} />}
          </DetailSection>
          <WhySection reason={shared?.reason ?? ""} problem={members[0].problem} fine={shared?.verdict === "expected"}
            atLeast={members.every((member) => member.params?.at_least === true)} />
        </div>
        {split.divider}
        <EvidenceColumn>
          {/* The Area column only when some finding has an area. */}
          <EvidenceGrid id="groupMembers" label={t("health.findings")}
            headers={[t("health.colItem"), ...(areas ? [t("health.colArea")] : []), t("health.colProblem")]}
            rows={members.map((f) => [sortedBy(<FindingLink h={h} finding={f} />, f.name || f.object_id), ...(areas ? [f.area ?? ""] : []), problemText(f)])} />
        </EvidenceColumn>
      </div>
    </div>
  );
}

/** The findings judged probably fine, together: how many, and each by name, category and problem, to open here. */
function FineDetails({ h, members }: { h: HealthState; members: HealthFinding[] }) {
  return (
    <div className="phx-health-details">
      <div className="phx-detail-bar">
        {/* The verdict block below says Probably fine; the top row holds only the steps. */}
        <span />
        <RecordNav h={h} />
      </div>
      <div className="phx-health-finding">
        <div className="phx-health-finding-text">
          <VerdictBlock verdict="expected" severity="low" problem={counted("health.groupName", members.length)} />
          <p>{t("health.fineGroupDetails")}</p>
          <EvidenceGrid id="fineMembers" label={t("health.findings")} headers={[t("health.colItem"), t("health.colSection"), t("health.colProblem")]}
            rows={members.map((f) => [sortedBy(<FindingLink h={h} finding={f} />, f.name || f.object_id), sectionLabel(f.section), problemText(f)])} />
        </div>
      </div>
    </div>
  );
}

export function HealthDetailsWindow() {
  const h = useHealth();
  if (!h) return null;
  if (!h.enabled) return <p className="audit-empty phx-health-empty">{t("health.turnedOff")}</p>;
  if (h.scanning) return <p className="audit-empty phx-health-empty">{t("health.whileScanning")}</p>;
  const ref = h.selectedRef;
  if (!ref) return <p className="audit-empty phx-health-empty">{t("health.chooseFinding")}</p>;
  if (ref === FINE_KEY) {
    const members = (h.report?.findings ?? []).filter((f) => !f.ignored && f.verdict === "expected");
    if (!members.length) return <p className="audit-empty phx-health-empty">{t("health.chooseFinding")}</p>;
    return <FineDetails h={h} members={members} />;
  }
  if (ref.startsWith("group:")) {
    const kind = ref.slice("group:".length);
    const members = (h.report?.findings ?? []).filter((f) => !f.ignored && f.verdict !== "expected" && `${f.section}|${f.problem}` === kind);
    if (!members.length) return <p className="audit-empty phx-health-empty">{t("health.chooseFinding")}</p>;
    return <GroupDetails h={h} members={members} />;
  }
  const finding = h.report?.findings.find((f) => f.ref === ref);
  if (!finding) return <p className="audit-empty phx-health-empty">{t("health.chooseFinding")}</p>;
  // A new finding starts with its own tools, such as a Forget question left open on the last one.
  return <FindingDetails key={finding.ref} h={h} finding={finding} />;
}

// ---- Ignored Findings ---------------------------------------------------------------------

export function HealthIgnoredWindow() {
  const h = useHealth();
  if (!h) return null;
  // One whose ignore has ended, or that changed since, is in Findings again and not here.
  const ignored = (h.report?.findings ?? []).filter((f) => f.ignored);
  return (
    <div className="phx-window-pad phx-settings phx-health-ignored" data-guide="window.healthIgnored">
      {!ignored.length ? <p className="audit-empty">{t("health.noIgnored")}</p> : ignored.map((f) => (
        // The finding on the left, how long it stays hidden under it, and Show Again on the right.
        <div key={f.ref} className="toggle-row">
          <div className="toggle-label">
            <span>{f.name}</span>
            <small>{problemText(f)}{t("common.listSeparator")}{t(IGNORE_KEYS[(f.ignore?.mode ?? "always") as keyof typeof IGNORE_KEYS] ?? "health.ignoreAlways")}</small>
          </div>
          <ActionButton icon="undo" label={t("health.unignore")} help="help.healthUnignore" busy={h.busy.has(`unignore:${f.ref}`)} onClick={() => void h.unignore(f.ref)} />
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
  const latestAccounts = useLatestRequest();
  useEffect(() => {
    // Accounts are added and removed in another window; a failed read keeps the list there was.
    const load = () => {
      const current = latestAccounts();
      api.getAgentCliProviders().then((r) => { if (current()) setAccounts(r.instances); })
        .catch(() => { if (current()) setAccounts((now) => now ?? []); });
    };
    load();
    window.addEventListener("phx-agentcli-providers-changed", load);
    return () => window.removeEventListener("phx-agentcli-providers-changed", load);
  }, [latestAccounts]);
  useEffect(() => {
    setModels([]);
    if (!settings.instance_id) return undefined;
    let active = true;
    api.getAgentCliModels(settings.instance_id).then((r) => { if (active) setModels(r.models); }).catch(() => undefined);
    return () => { active = false; };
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
            {models.map((model) => <option key={model} value={model} disabled={cannotCallTools(account, model)}>{chatModelLabel(account, model)}</option>)}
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
  // A save, here or in another window, outdates every read sent before it; of two saves the newest answer counts.
  const latestRead = useLatestRequest();
  const latestSave = useLatestRequest();
  const batteriesId = useId();
  const checksId = useId();
  // The settings are shared: another Health Settings window, another administrator or the API may
  // change them while this one is open. A save here tells the other windows; any window reads them
  // again when the page comes back into focus, so a choice never shows what is no longer saved.
  useEffect(() => {
    let live = true;
    const load = () => {
      const current = latestRead();
      return api.getHealthSettings().then((next) => { if (live && current() && !savingRef.current) setSettings(next); })
        .catch((e) => { if (live && current()) setError(e instanceof Error ? e.message : t("health.loadFailed")); });
    };
    const saved = (e: Event) => {
      const next = (e as CustomEvent<HealthSettings>).detail;
      if (live && next) { latestRead(); setSettings(next); }
    };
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
  }, [latestRead]);
  if (error && !settings) return <ErrorMsg msg={error} />;
  if (!settings) return <Loading />;
  const save = async (patch: Partial<HealthSettings>) => {
    const current = latestSave();
    latestRead();
    setSaving(true);
    setError(null);
    try {
      const next = await api.putHealthSettings(patch);
      // Every Health Settings window takes it from the event, this one too.
      if (current()) window.dispatchEvent(new CustomEvent(HEALTH_SETTINGS_EVENT, { detail: next }));
    } catch (e) {
      setError(e instanceof Error ? e.message : t("health.actionFailed"));
    } finally {
      if (current()) setSaving(false);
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
      <section className="phx-settings-section" aria-labelledby={batteriesId}>
        <h3 id={batteriesId} className="phx-section-title">{t("health.sectionBatteries")}</h3>
        {BATTERY_SETTINGS.map((item) => <HealthNumberRow key={item.key} item={item} value={settings[item.key] as number} saving={saving} save={save} />)}
      </section>
      <section className="phx-settings-section" aria-labelledby={checksId}>
        <h3 id={checksId} className="phx-section-title">{t("health.setChecksTitle")}</h3>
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

/** One remembered sign-in place, a row of the places grid. */
interface PlaceRow { key: string; userId: string; user: string; address: string; seen: string; country: string; provider: string }

/**
 * Usual sign-in places as the panel's own grid: User, Last Seen, IP Address, Country and Provider (where the
 * outside lookups found one), then each place's Forget. Sorted by user, then newest first, until the reader picks
 * another sort. Every Forget asks once more in place, as Remove does elsewhere; a click anywhere else cancels.
 * Forget all clears every user's places. Only Phoenix's own record changes.
 */
function SigninPlaces() {
  const [places, setPlaces] = useState<HealthPlaces | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const askBox = useRef<HTMLSpanElement | null>(null);
  const box = useRef<HTMLDivElement | null>(null);
  // The question that just closed from within: focus goes back to its Forget button, or to the list once
  // the place is gone.
  const returnTo = useRef<string | null>(null);
  useClickAway(askBox, () => setAsking(null), asking !== null && busy === null);
  useEffect(() => {
    api.getHealthPlaces().then(setPlaces).catch((e) => setError(e instanceof Error ? e.message : t("health.loadFailed")));
  }, []);
  useEffect(() => {
    if (asking !== null) {
      // The action, which sits after Cancel, keeps the focus the asking button had.
      askBox.current?.querySelector<HTMLElement>("button:last-child")?.focus({ preventScroll: true });
      return;
    }
    const id = returnTo.current;
    if (id === null) return;
    returnTo.current = null;
    const again = [...(box.current?.querySelectorAll<HTMLElement>("[data-forget]") ?? [])].find((item) => item.dataset.forget === id);
    (again?.querySelector<HTMLElement>("button") ?? box.current)?.focus({ preventScroll: true });
  }, [asking, places]);
  const language = displayedLanguage();
  // Each user's places newest first, so the default sort by user keeps that order within each user.
  const rows = useMemo<PlaceRow[]>(() => (places?.users ?? []).flatMap((user) => [...user.places]
    .sort((a, b) => Date.parse(b.seen) - Date.parse(a.seen))
    .map((place) => ({
      key: `${user.user_id}:${place.address}`, userId: user.user_id, user: user.name, address: place.address, seen: place.seen,
      country: countryName(place.location?.country), provider: typeof place.location?.network === "string" ? place.location.network : "",
    }))), [places, language]); // eslint-disable-line react-hooks/exhaustive-deps -- country names follow the panel's language
  if (error && !places) return <ErrorMsg msg={error} />;
  if (!places) return <Loading />;
  const cancel = (id: string) => {
    returnTo.current = id;
    setAsking(null);
  };
  const forget = async (id: string, body: { user_id?: string; address?: string }) => {
    setBusy(id);
    setError(null);
    try {
      const next = await api.forgetHealthPlaces(body);
      returnTo.current = id;
      setPlaces(next);
      setAsking(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("health.actionFailed"));
    } finally {
      setBusy(null);
    }
  };
  const forgetButton = (id: string, label: string, help: string, body: { user_id?: string; address?: string }, icon: IconName = "delete") => (
    asking === id ? (
      <span className="row-actions phx-health-places-ask" ref={askBox} onKeyDown={(event) => {
        if (event.key !== "Escape" || busy !== null || isImeKey(event)) return;
        event.preventDefault();
        event.stopPropagation();
        cancel(id);
      }}>
        <ActionButton icon="undo" label={t("settings.cancel")} help="help.cancelAction" className="btn btn-outline btn-sm" busy={busy === id} onClick={() => cancel(id)} />
        <ActionButton icon={icon} label={label} help={help} className="btn btn-danger btn-sm" busy={busy === id} onClick={() => void forget(id, body)} />
      </span>
    ) : (
      <span data-forget={id}>
        <ActionButton icon={icon} label={label} help={help} className="btn btn-outline btn-sm" disabled={busy !== null} onClick={() => setAsking(id)} />
      </span>
    )
  );
  const columns: Column<PlaceRow>[] = [
    { id: "user", label: t("health.placesColUser"), sortValue: (row) => row.user, cell: (row) => row.user, title: (row) => row.user },
    { id: "seen", label: t("health.placesColSeen"), sortValue: (row) => Date.parse(row.seen), cell: (row) => formatDateTime(row.seen) },
    { id: "address", label: t("health.placesColAddress"), sortValue: (row) => row.address, cell: (row) => <code>{row.address}</code>, title: (row) => row.address },
    { id: "country", label: t("health.placesColCountry"), sortValue: (row) => row.country, cell: (row) => row.country, title: (row) => row.country },
    { id: "provider", label: t("health.placesColProvider"), sortValue: (row) => row.provider, cell: (row) => row.provider, title: (row) => row.provider },
    { id: "actions", label: t("health.placesColActions"), width: 190, className: "phx-td-actions",
      cell: (row) => forgetButton(row.key, t("health.placesForget"), "help.healthPlacesForget", { user_id: row.userId, address: row.address }) },
  ];
  return (
    <div className="phx-health-places" ref={box} tabIndex={-1}>
      {error && <ErrorMsg msg={error} />}
      <p className="conversation-secondary">{t("health.placesIntro")}</p>
      {rows.length === 0 ? <p>{t("health.placesNone")}</p> : (
        <ConfigTable id="healthPlaces" label={t("health.placesTitle")} columns={columns} rows={rows} rowKey={(row) => row.key}
          defaultSort={{ column: "user", dir: "asc" }} />
      )}
      {rows.length > 0 && (
        <div className="phx-health-places-all">
          {forgetButton("all", t("health.placesForgetAll"), "help.healthPlacesForgetAll", {}, "clearList")}
        </div>
      )}
    </div>
  );
}

// ---- Checkup Scope ----------------------------------------------------------------------------

/** The kinds Checkup Scope lists as items with a switch; entity ID patterns are typed in instead. */
type ExclusionKind = Exclude<keyof HealthExclusions, "patterns">;

/** An entity ID pattern the server keeps: entity ID letters, a dot, and at least one * or ? wildcard (health/store.py). */
const ENTITY_PATTERN = /^(?=[^?*]*[?*])[a-z0-9_*?]+\.[a-z0-9_*?]+$/;

/** Entity ID patterns the checkup skips, such as sensor.docker_*: each one matches the whole entity ID. */
function ScopePatterns({ patterns, saving, save }: {
  patterns: string[]; saving: boolean; save: (next: string[]) => Promise<void>;
}) {
  const [draft, setDraft] = useState("");
  const pattern = draft.trim().toLowerCase();
  const valid = pattern.length <= 100 && ENTITY_PATTERN.test(pattern) && !patterns.includes(pattern);
  const add = async () => {
    if (!valid) return;
    await save([...patterns, pattern]);
    setDraft("");
  };
  return (
    <section className="phx-health-scope-patterns" aria-label={t("health.excludePatterns")}>
      <h5 className="phx-health-evidence-heading">{t("health.excludePatterns")}</h5>
      <div className="filter-row">
        <input className="input" value={draft} placeholder="sensor.docker_*" aria-label={t("health.excludePatterns")}
          data-help="help.healthExcludePattern" disabled={saving} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !isImeKey(e)) void add(); }} />
        <ActionButton icon="add" label={t("health.addPattern")} help="help.healthAddPattern" busy={saving}
          disabled={!valid} onClick={() => void add()} />
      </div>
      {patterns.length > 0 && (
        <ul className="phx-health-entity-list">
          {patterns.map((item) => (
            <li key={item}>
              <code>{item}</code>
              <ActionButton icon="delete" label={t("health.removePattern")} name={t("health.removePatternNamed", { pattern: item })}
                help="help.healthRemovePattern" busy={saving} onClick={() => void save(patterns.filter((other) => other !== item))} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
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

/** Fired with the saved exclusions, for every open Checkup Scope. */
const EXCLUSIONS_EVENT = "phx-health-exclusions-changed";

/** Items Checkup Scope lists at a time, before Load More. */
const SCOPE_PAGE = 200;

/** What the list shows: every kind together, only the items turned on or off, or one kind. */
type ScopeView = ExclusionKind | "all" | "enabled" | "disabled";

/**
 * Checkup Scope: every area, label, integration, device and entity with a switch that is on while the checkup
 * looks at it. Turning one off adds it to the stored exclusions, so the scan skips it and everything in it.
 */
export function HealthScopeWindow() {
  const options = useExclusionOptions();
  const [rules, setRules] = useState<HealthExclusions | null>(null);
  // All lists every kind together, so one search finds an area, an integration or an entity alike.
  const [kind, setKind] = useState<ScopeView>("all");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // A long home lists its items a page at a time; a new filter or search starts again from the first page.
  const [pages, setPages] = useState(1);
  useEffect(() => { setPages(1); }, [kind, search]);
  const latest = useLatestRequest();
  useEffect(() => {
    const current = latest();
    api.getHealthExclusions().then((next) => { if (current()) setRules(next); })
      .catch((e) => { if (current()) setError(e instanceof Error ? e.message : t("health.loadFailed")); });
    // A save writes the whole list, so the window's other copy takes what this one saved before it saves its own.
    const saved = (e: Event) => { latest(); setRules((e as CustomEvent<HealthExclusions>).detail); };
    window.addEventListener(EXCLUSIONS_EVENT, saved);
    return () => window.removeEventListener(EXCLUSIONS_EVENT, saved);
  }, [latest]);
  if (error && !rules) return <ErrorMsg msg={error} />;
  if (!rules || !options) return <Loading />;
  // A switch turned off excludes its item; turned back on, the item is checked again.
  const toggle = async (of: ExclusionKind, id: string, checked: boolean) => {
    const next = { ...rules, [of]: checked ? rules[of].filter((item) => item !== id) : [...rules[of], id] };
    setSaving(true);
    setError(null);
    try {
      window.dispatchEvent(new CustomEvent(EXCLUSIONS_EVENT, { detail: await api.putHealthExclusions(next) }));
    } catch (e) {
      setError(e instanceof Error ? e.message : t("health.actionFailed"));
    } finally {
      setSaving(false);
    }
  };
  const savePatterns = async (patterns: string[]) => {
    setSaving(true);
    setError(null);
    try {
      window.dispatchEvent(new CustomEvent(EXCLUSIONS_EVENT, { detail: await api.putHealthExclusions({ ...rules, patterns }) }));
    } catch (e) {
      setError(e instanceof Error ? e.message : t("health.actionFailed"));
    } finally {
      setSaving(false);
    }
  };
  const everyKind = kind === "all" || kind === "enabled" || kind === "disabled";
  const kinds = everyKind ? EXCLUSION_KINDS : EXCLUSION_KINDS.filter((item) => item.kind === kind);
  const list = kinds.flatMap((item) => options[item.kind]
    .filter((o) => {
      const off = rules[item.kind].includes(o.id);
      if ((kind === "enabled" && off) || (kind === "disabled" && !off)) return false;
      // An item turned off stays in view whatever the search, so what the scan skips is never hidden.
      return off || matchesListSearch(`${o.name} ${o.id}`, search);
    })
    .map((o) => ({ ...o, of: item.kind, one: item.one })))
    // All, Enabled and Disabled list every kind together, so one alphabetical list reads best; each row names its kind.
    .sort((a, b) => (everyKind ? compareStrings(a.name, b.name) : 0));
  const totalExcluded = EXCLUSION_KINDS.reduce((sum, item) => sum + rules[item.kind].length, 0);
  const itemHelp = t("help.healthExcludeItem");
  const limit = pages * SCOPE_PAGE;
  const shown: ReactNode = list.length ? (
    <div className="phx-setting-checks phx-health-scope-list">
      {list.slice(0, limit).map((o) => (
        <div key={`${o.of}:${o.id}`} className="toggle-row" {...helpRow(itemHelp)}>
          <SettingLabel help={itemHelp}>
            <span>{o.name}</span>
            {everyKind && <span className="conversation-secondary phx-health-scope-kind">{t(o.one)}</span>}
          </SettingLabel>
          <label className={`toggle-switch${saving ? " disabled" : ""}`}>
            <input type="checkbox" aria-label={o.name} data-help="help.healthExcludeItem" checked={!rules[o.of].includes(o.id)} disabled={saving}
              onChange={(e) => void toggle(o.of, o.id, e.target.checked)} />
            <span className="toggle-switch-track" />
          </label>
        </div>
      ))}
      {list.length > limit && (
        <ActionButton icon="loadMore" label={t("common.loadMore")} className="btn btn-outline btn-sm phx-health-scope-more"
          helpText={t("help.healthScopeMore", { count: localeNumber(Math.min(SCOPE_PAGE, list.length - limit)) })}
          onClick={() => setPages((n) => n + 1)} />
      )}
    </div>
  ) : <p className="audit-empty">{t("health.excludeNone")}</p>;
  return (
    <div className="phx-window-pad phx-settings phx-health-scope" data-guide="window.healthScope">
      <div className="filter-row">
        <select className="input input-auto" data-help="help.healthExcludeKind" value={kind} onChange={(e) => setKind(e.target.value as ScopeView)} aria-label={t("health.excludeBy")}>
          <option value="all">{t("health.excludeAll")}</option>
          <option value="enabled">{t("health.scopeEnabled")}</option>
          {/* The count only while something is off: "Disabled (0)" says nothing "Disabled" doesn't. */}
          <option value="disabled">{totalExcluded ? `${t("health.scopeDisabled")} (${localeNumber(totalExcluded)})` : t("health.scopeDisabled")}</option>
          {EXCLUSION_KINDS.map((item) => <option key={item.kind} value={item.kind}>{t(item.label)}</option>)}
        </select>
        <FilterInput onClear={() => setSearch("")} type="search" className="input" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("health.scopeSearch")}
          aria-label={t("health.scopeSearch")} data-help="help.healthExcludeSearch" />
      </div>
      {shown}
      <ResultCount count={list.length} query={`${kind}|${search}`} />
      <ScopePatterns patterns={rules.patterns ?? []} saving={saving} save={savePatterns} />
      {error && <ErrorMsg msg={error} />}
    </div>
  );
}
