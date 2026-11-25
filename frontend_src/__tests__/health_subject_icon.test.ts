/** Which icon a Health finding gets: its integration's brand where Home Assistant knows it, else a Phoenix icon. */
import { describe, expect, it, vi } from "vitest";
import { subjectOf } from "../components/HealthSubjectIcon";
import type { HealthFinding } from "../types";
import { brandIconUrl, brandsToken, resetBrandsToken } from "../utils/brands";

const hass: { callWS?: (msg: object) => Promise<unknown> } = {};
vi.mock("../api", () => ({ currentHass: () => hass }));

const finding = (object_kind: string, object_id: string, params: Record<string, unknown> = {}) =>
  ({ object_kind, object_id, params, name: object_id }) as unknown as HealthFinding;

const registry = {
  "sensor.inverter_power": { platform: "solarman", device_id: "inv1" },
  "switch.plug": { platform: "zha", device_id: "plug1" },
};

describe("a finding's subject", () => {
  it("is the integration's brand for entities, statistics, devices, integrations, entries and repairs", () => {
    expect(subjectOf(finding("entity", "sensor.inverter_power"), registry)).toEqual({ brand: "solarman", icon: "entity" });
    expect(subjectOf(finding("statistic", "sensor.inverter_power"), registry)).toEqual({ brand: "solarman", icon: "statistics" });
    expect(subjectOf(finding("device", "plug1"), registry)).toEqual({ brand: "zha", icon: "device" });
    expect(subjectOf(finding("integration", "synology_dsm"), null)).toEqual({ brand: "synology_dsm", icon: "integration" });
    expect(subjectOf(finding("entry", "01ABC", { domain: "tuya" }), null)).toEqual({ brand: "tuya", icon: "integration" });
    expect(subjectOf(finding("repair", "backup.failed", { domain: "backup" }), null)).toEqual({ brand: "backup", icon: "repair" });
    // A left-over entity is gone from the registry; the integration the scan recorded stands in.
    expect(subjectOf(finding("entity", "update.gone", { integration: "esphome" }), registry)).toEqual({ brand: "esphome", icon: "entity" });
  });

  it("is a Phoenix icon for automations, scripts, backups and other kinds without a brand", () => {
    expect(subjectOf(finding("automation", "automation.ac"), registry)).toEqual({ brand: null, icon: "automation" });
    expect(subjectOf(finding("entity", "script.goodnight", { integration: "script" }), registry)).toEqual({ brand: null, icon: "script" });
    expect(subjectOf(finding("system", "backup"), null)).toEqual({ brand: null, icon: "backup" });
    expect(subjectOf(finding("system", "restarts"), null)).toEqual({ brand: "homeassistant", icon: "health" });
    expect(subjectOf(finding("logger", "homeassistant.components.zha.core"), null)).toEqual({ brand: "zha", icon: "logs" });
    expect(subjectOf(finding("logger", "custom_components.solarman"), null)).toEqual({ brand: "solarman", icon: "logs" });
    expect(subjectOf(finding("logger", "aiohttp.access"), null)).toEqual({ brand: "homeassistant", icon: "logs" });
    expect(subjectOf(finding("dashboard", "dashboard-home"), null)).toEqual({ brand: null, icon: "dashboard" });
    expect(subjectOf(finding("device", "unknown"), registry)).toEqual({ brand: null, icon: "device" });
  });
});

describe("brand images", () => {
  it("come from Home Assistant itself with its token, and are not asked for without one", async () => {
    resetBrandsToken();
    delete hass.callWS;
    expect(await brandsToken()).toBeNull();
    hass.callWS = vi.fn(async () => ({ token: "t1" }));
    expect(await brandsToken()).toBe("t1");
    expect(await brandsToken()).toBe("t1");
    expect(hass.callWS).toHaveBeenCalledTimes(1);
    expect(hass.callWS).toHaveBeenCalledWith({ type: "brands/access_token" });
    expect(brandIconUrl("synology_dsm", "t1", true)).toBe("/api/brands/integration/synology_dsm/dark_icon.png?placeholder=no&token=t1");
  });
});
