/**
 * The names Phoenix itself gives what a Health finding is about (Disk wear, Backups), and the two
 * setup reasons it writes, in the reader's language. The scan stores both in English, for the agent;
 * names someone chose and names of products (ZHA, Home Assistant) stay as stored. Working from the
 * stored kind, id and text, it reads reports from before as well.
 */

import { t } from "../i18n";
import type { HealthReport } from "../types";

/** Phoenix's own names for parts of the system, by the finding's object id. */
const SYSTEM_NAMES = new Map(Object.entries({
  disk: "health.nameDisk",
  disk_io: "health.nameDisk",
  disk_wear: "health.nameDiskWear",
  database: "health.nameDatabase",
  energy: "health.nameEnergy",
  energy_devices: "health.nameEnergy",
  always_on_power: "health.nameAlwaysOnPower",
  icons: "health.nameIcons",
  pressure_memory: "health.nameMemory",
  pressure_io: "health.nameDisk",
  backup: "health.nameBackups",
  backup_storage: "health.nameBackupStorage",
  memory: "health.nameMemory",
  processor: "health.nameProcessor",
  temperature: "health.nameTemperature",
  zwave_controller: "health.nameZwaveController",
}));

/** The setup reasons Phoenix writes where Home Assistant gives none (health/sections.py). */
const SETUP_REASONS = new Map(Object.entries({
  "Home Assistant can't find or read this integration's files.": "health.reasonFilesMissing",
  "Home Assistant didn't set up this integration. Its log may say why.": "health.reasonNotSetUp",
}));

/** The report with those names and reasons in the panel's language; the agent keeps the stored name. */
export function withPanelNames(report: HealthReport): HealthReport {
  return {
    ...report,
    findings: report.findings.map((finding) => {
      const name = finding.object_kind === "system" ? SYSTEM_NAMES.get(finding.object_id) : undefined;
      const reason = typeof finding.evidence?.reason === "string" ? SETUP_REASONS.get(finding.evidence.reason) : undefined;
      return !name && !reason ? finding : {
        ...finding,
        ...(name ? { name: t(name), agent_name: finding.agent_name ?? finding.name } : {}),
        ...(reason ? { evidence: { ...finding.evidence, reason: t(reason) } } : {}),
      };
    }),
  };
}
