/**
 * What a Health finding shows in another language: the names and setup reasons Phoenix itself writes
 * follow the panel's language, in reports stored before too, while names someone chose stay; the agent
 * still gets the stored name. A reading kept as text takes the reader's decimal separator, a version
 * does not, and the exported times are those of the time zone Home Assistant is set to show.
 */
import { afterEach, describe, expect, it } from "vitest";
import { primeTranslations, setFormatLocale } from "../i18n";
import { findingNameForAgent } from "../shell/health";
import { withPanelNames } from "../utils/health_names";
import { findingsCsv, problemText } from "../views/HealthView";
import type { HealthFinding, HealthReport } from "../types";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import de from "../../custom_components/phoenix_mcp/catalogs/de.json";

/** German, with the names under test given here so the test does not depend on the shipped wording. */
const GERMAN = { ...de.panel, health: { ...de.panel.health, nameDiskWear: "Verschleiß", nameZwaveController: "Z-Wave-Steuerung",
  reasonFilesMissing: "Dateien fehlen." } };

function use(language: string, catalog: unknown, zone = "UTC") {
  primeTranslations(catalog, language);
  setFormatLocale({ language, locale: { language, time_format: "24", number_format: "language", date_format: "language", time_zone: "server" },
    config: { time_zone: zone } }, language, language);
}

function finding(over: Partial<HealthFinding> = {}): HealthFinding {
  return { ref: "r1", section: "system", problem: "disk_worn", severity: "medium", object_kind: "system", object_id: "disk_wear",
    name: "Disk wear", params: {}, area: null, since: null, evidence: {}, fix: null, manual: null, agent_hidden: false, affects: [],
    ignored: false, new: false, fixable: false, ...over };
}

const named = (over: Partial<HealthFinding>) => withPanelNames({ findings: [finding(over)] } as unknown as HealthReport).findings[0];

afterEach(() => { primeTranslations(en.panel, "en"); setFormatLocale({}, "en"); });

describe("Phoenix's own names", () => {
  it("follow the panel's language, while the agent keeps the stored one", () => {
    use("de", GERMAN);
    const worn = named({});
    expect(worn.name).toBe("Verschleiß");
    expect(findingNameForAgent(worn)).toBe("Disk wear");
    expect(named({ section: "radio", object_id: "zwave_controller", name: "Z-Wave controller" }).name).toBe("Z-Wave-Steuerung");
    expect(findingsCsv([worn])).toContain("Verschleiß");
  });

  it("never replace a product's name or one someone chose", () => {
    use("de", GERMAN);
    expect(named({ object_id: "zha", name: "ZHA" }).name).toBe("ZHA");
    expect(named({ object_kind: "entity", object_id: "memory", name: "Memory" }).name).toBe("Memory");
  });

  it("translate the setup reason Phoenix writes and no other", () => {
    use("de", GERMAN);
    expect(named({ evidence: { reason: "Home Assistant can't find or read this integration's files." } }).evidence.reason).toBe("Dateien fehlen.");
    expect(named({ evidence: { reason: "Timeout" } }).evidence.reason).toBe("Timeout");
    // A word every JavaScript object knows is only text here.
    expect(named({ object_id: "constructor", name: "Constructor" }).name).toBe("Constructor");
    expect(named({ evidence: { reason: "constructor" } }).evidence.reason).toBe("constructor");
  });
});

describe("a reading stored as text", () => {
  it("takes the reader's decimal separator, as one stored as a number does", () => {
    use("de", GERMAN);
    for (const value of ["1.234", 1.234]) {
      expect(problemText({ problem: "reading_impossible", params: { value, unit: "bar", hours: 3 } })).toContain("1,234 bar");
    }
    expect(problemText({ problem: "reading_stuck", params: { value: "offen", hours: 3 } })).toContain("offen");
  });

  it("leaves a version as it is", () => {
    use("de", GERMAN);
    expect(problemText({ problem: "update_pending", params: { installed: "1.10", latest: "1.20", hours: 2 } })).not.toMatch(/1,[12]/);
  });
});

describe("how often a silent device usually reports", () => {
  it.each([[0, "one minute"], [45, "45 minutes"], [90, "90 minutes"], [180, "three hours"]])("%d minutes reads as %s", (usual_minutes, text) => {
    expect(problemText({ problem: "device_silent", params: { hours: 30, usual_minutes } }))
      .toBe(`Silent for 30 hours, though it usually goes ${text} between reports`);
  });
});

describe("exported times", () => {
  it("use the time zone Home Assistant is set to show", () => {
    use("en", en.panel, "Pacific/Kiritimati"); // UTC+14, no test machine's zone.
    expect(findingsCsv([finding({ since: "2026-12-10T22:30:00+00:00" })])).toContain('"2026-12-11 12:30"');
    expect(findingsCsv([finding({ since: "nonsense" })])).not.toContain("nonsense");
  });
});

describe("a count of days", () => {
  it("says at least when it is the window checked, and gives a real date's count as it is", () => {
    primeTranslations(en.panel, "en");
    expect(problemText({ problem: "helper_unused", params: { days: 10, at_least: true } })).toContain("at least 10 days");
    expect(problemText({ problem: "script_unused", params: { days: 10, at_least: true } })).toContain("at least 10 days");
    expect(problemText({ problem: "script_unused", params: { days: 200 } })).toBe("Nothing runs this script, and it hasn't run in 200 days");
  });

  it("says at least for a run older than the history the scan reads", () => {
    primeTranslations(en.panel, "en");
    expect(problemText({ problem: "device_offline", params: { hours: 336, at_least: true } })).toBe("Has been offline for at least 14 days");
    expect(problemText({ problem: "integration_devices_offline", params: { count: 2, hours: 336, at_least: true } }))
      .toBe("All 2 devices have been offline for at least 14 days");
    expect(problemText({ problem: "device_offline", params: { hours: 72 } })).toBe("Has been offline for three days");
  });

  it("names an example blueprint as one, and counts files only an integration uses", () => {
    primeTranslations(en.panel, "en");
    expect(problemText({ problem: "blueprint_unused", params: { example: true, unchanged_days: 40 } }))
      .toBe("An example that came with Home Assistant, and no automation or script uses it");
    expect(problemText({ problem: "blueprint_unused", params: { unchanged_days: 40 } })).toBe("No automation or script uses it");
    expect(problemText({ problem: "exposure_www_not_shown", params: { file_count: 3 } }))
      .toBe("Holds three files that an integration or automation uses and that anyone can download without signing in");
  });

  it("leaves out an age the registry never recorded", () => {
    primeTranslations(en.panel, "en");
    expect(problemText({ problem: "automation_never_triggered", params: {} })).toBe("Never triggered since it was created");
    expect(problemText({ problem: "automation_never_triggered", params: { days: 100 } })).toBe("Never triggered in 100 days");
  });
});
