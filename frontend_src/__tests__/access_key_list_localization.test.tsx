/** Localized access key status filtering and sorting. */

import { fireEvent, render, screen } from "@testing-library/react";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import de from "../../custom_components/phoenix_mcp/catalogs/de.json";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import { flattenCatalog, primeTranslations, setFormatLocale } from "../i18n";
import type { AccessKeyRecord } from "../types";
import { AccessKeyListView } from "../views/AccessKeyList";

beforeAll(() => {
  primeTranslations({ ...flattenCatalog(en.panel), ...flattenCatalog(de.panel) });
  setFormatLocale({ language: "de" }, "de");
});

afterAll(() => {
  primeTranslations(en.panel);
  setFormatLocale({ language: "en" }, "en");
});

function accessKey(overrides: Partial<AccessKeyRecord>): AccessKeyRecord {
  return {
    id: "active",
    name: "Active access key",
    created_at: "2026-01-01T00:00:00Z",
    created_by: "admin",
    expires_at: null,
    revoked: false,
    last_used_at: null,
    updated_at: null,
    pass_through: false,
    persona: "custom",
    notes: null,
    confirm_inline_wait_seconds: 0,
    rate_limit_requests: 60,
    rate_limit_burst: 10,
    cap_automation_write: "deny",
    cap_script_write: "deny",
    cap_blueprint_write: "deny",
    cap_log_read: "deny",
    cap_log_control: "deny",
    cap_config_read: "deny",
    cap_template_render: "deny",
    cap_restart: "deny",
    cap_physical_control: "deny",
    cap_service_response: "deny",
    cap_broadcast: "deny",
    cap_notify: "deny",
    cap_search: "deny",
    cap_registry_read: "deny",
    cap_traces: "deny",
    cap_diagnostics: "deny",
    cap_scene_write: "deny",
    cap_helper_write: "deny",
    cap_calendar_write: "deny",
    cap_integration_write: "deny",
    cap_integration_reconfigure: "deny",
    cap_lovelace_write: "deny",
    cap_registry_write: "deny",
    cap_radio_write: "deny",
    cap_energy_write: "deny",
    cap_dashboard_resources: "deny",
    cap_statistics_write: "deny",
    cap_backup: "deny",
    cap_filesystem: "deny",
    cap_yaml_edit: "deny",
    cap_esphome_yaml: "deny",
    cap_esphome_flash: "deny",
    cap_camera_read: "deny",
    permissions: { domains: {}, devices: {}, entities: {} },
    presets: [],
    active_preset_id: null,
    ...overrides,
  };
}

const callbacks = {
  onRefresh: vi.fn(),
  onOpenDetail: vi.fn(),
  onLaunchWizard: vi.fn(),
  onOpenCreate: vi.fn(),
  onCloseCreate: vi.fn(),
  onOpenSettings: vi.fn(),
};

function renderList(accessKeys: AccessKeyRecord[]) {
  return render(
    <AccessKeyListView
      accessKeys={accessKeys}
      loading={false}
      error={null}
      showCreate={false}
      {...callbacks}
    />,
  );
}

describe("localized access key statuses", () => {
  it("filters by the same localized label the table displays", () => {
    renderList([
      accessKey({ id: "active", name: "Daily agent" }),
      accessKey({ id: "expired", name: "Old agent", expires_at: "2020-01-01T00:00:00Z" }),
    ]);

    fireEvent.change(screen.getByRole("searchbox", { name: de.panel.accessKeys.filterAria }), {
      target: { value: de.panel.accessKeys.statusActive },
    });

    expect(screen.getByText("Daily agent")).toBeInTheDocument();
    expect(screen.queryByText("Old agent")).not.toBeInTheDocument();
  });

  it("finds a key name with accents from a search typed without them", () => {
    renderList([
      accessKey({ id: "kitchen", name: "Küche agent" }),
      accessKey({ id: "hall", name: "Hall agent" }),
    ]);
    fireEvent.change(screen.getByRole("searchbox", { name: de.panel.accessKeys.filterAria }), {
      target: { value: "KUCHE" },
    });
    expect(screen.getByText("Küche agent")).toBeInTheDocument();
    expect(screen.queryByText("Hall agent")).not.toBeInTheDocument();
  });

  it("sorts status rows by their localized display labels", () => {
    renderList([
      accessKey({ id: "active", name: "Active row" }),
      accessKey({ id: "expired", name: "Expired row", expires_at: "2020-01-01T00:00:00Z" }),
      accessKey({ id: "revoked", name: "Revoked row", revoked: true }),
    ]);

    fireEvent.click(screen.getByRole("button", { name: de.panel.accessKeys.colStatus }));
    const names = screen.getAllByRole("row").slice(1).map(
      (row) => row.querySelector(".access-key-name")?.textContent,
    );
    expect(names).toEqual(["Expired row", "Active row", "Revoked row"]);
  });
});


describe("access key dates", () => {
  it("shows the selected calendar order and server zone in cells and tooltips", () => {
    setFormatLocale({
      locale: { date_format: "YMD", time_format: "24", time_zone: "server" },
      config: { time_zone: "Asia/Tokyo" },
    }, "en-US");
    renderList([accessKey({ created_at: "2026-03-04T22:05:06Z" })]);
    expect(screen.getByText("2026/3/5")).toHaveAttribute("title", "2026/3/5, 07:05:06");
  });
});

it("says how long ago a key was used in the singular where the language has one", () => {
  primeTranslations({ ...flattenCatalog(en.panel), "accessKeys.hoursAgo.one": "vor {count} Stunde", "accessKeys.hoursAgo.other": "vor {count} Stunden" }, "de");
  const used = (hours: number) => new Date(Date.now() - hours * 3_600_000 - 1000).toISOString();
  renderList([accessKey({ last_used_at: used(1) }), accessKey({ id: "b", name: "Other", last_used_at: used(2) })]);
  expect(screen.getAllByText("vor 1 Stunde").length).toBeGreaterThan(0);
  expect(screen.getAllByText("vor 2 Stunden").length).toBeGreaterThan(0);
});
