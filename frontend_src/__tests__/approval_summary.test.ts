import { describe, expect, it } from "vitest";
import { friendlyApprovalSummary } from "../utils/approval_summary";

describe("friendly approval summary", () => {
  it("survives a malformed stored record, which is searched on every render of the panel", () => {
    for (const field of ["kind", "summary", "summary_key", "summary_params", "target", "before", "after", "preview"]) {
      for (const value of [null, 5, "x", [], {}, { a: 1 }, true]) {
        for (const kind of [undefined, "yaml_diff", "config_diff", "service_preview", "system_action"]) {
          expect(() => friendlyApprovalSummary({ kind, [field]: value } as never), `${field} ${JSON.stringify(value)}`).not.toThrow();
        }
      }
    }
  });

  it.each([
    ["exact", "This approval covers the entities listed below. Changed targets require a new request."],
    ["future_native_execution", "Home Assistant resolves future targets when this configuration runs. The members of a target might change. Phoenix does not check permissions or guardrails on runs that no agent starts."],
    ["dynamic_accessible_devices", "Phoenix looks up the accessible devices again when the action runs, so the list might have changed."],
  ])("explains %s target semantics on named script summaries", (semantics, explanation) => {
    const summary = friendlyApprovalSummary({
      summary_key: "diff.create_script", summary_params: { script_id: "future_room" },
      target: { type: "script", id: "future_room", label: "Future room action" },
      preview: { target_semantics: semantics },
    });
    expect(summary.title).toBe("Create script 'Future room action'");
    expect(summary.body).toContain(explanation);
  });

  it("ignores unknown target semantics without inferring them from authored text", () => {
    const ordinary = { summary_key: "diff.call_service", summary_params: { domain: "cover", service: "open_cover" } };
    expect(friendlyApprovalSummary({ ...ordinary, preview: { target_semantics: "future", warning: "exact" } }))
      .toEqual(friendlyApprovalSummary(ordinary));
  });

  it.each([
    [
      "diff.zigbee_reconfigure.device",
      { label: "Hallway PIR ZB" },
      "Reconfigure (re-interview) Zigbee device Hallway PIR ZB",
      "This will interview Hallway PIR ZB again. It might be briefly unresponsive. Battery devices must be awake.",
    ],
    [
      "diff.integration.reload",
      { label: "ping (192.0.2.10)" },
      "Reload integration ping (192.0.2.10)",
      "This will temporarily unload the ping (192.0.2.10) integration and set it up again.",
    ],
    [
      "diff.restart_ha",
      {},
      "Restart Home Assistant",
      "Home Assistant will be briefly unavailable while it restarts.",
    ],
    [
      "diff.dashboard_card.edit.section",
      { card_index: 4, label: "dashboard-steve", view_index: 0, section_index: 5 },
      "Update a card on dashboard 'dashboard-steve'",
      "This will update the Home Assistant dashboard configuration.",
    ],
  ])("renders %s without parsing YAML", (summaryKey, summaryParams, title, body) => {
    expect(friendlyApprovalSummary({ summary_key: summaryKey, summary_params: summaryParams })).toEqual({ title, body });
  });

  it.each([
    [{ target: { type: "file", id: "/config/templates.yaml" } }, "Update templates.yaml"],
    [{ target: { type: "integration", label: "ping" } }, "Update integration ping"],
    [{ target: { type: "device", label: "Hallway PIR ZB" } }, "Update Hallway PIR ZB"],
    [{ target: { type: "service", label: "light.turn_on" } }, "Run light.turn_on"],
    [{ summary_key: "diff.from_a_newer_backend" }, "Review proposed action"],
    [{}, "Review proposed action"],
  ])("uses a deterministic fallback for old and unknown records", (diff, title) => {
    expect(friendlyApprovalSummary(diff).title).toBe(title);
  });

  it("uses an automation's saved label instead of its numeric ID", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.edit_automation",
      summary_params: { automation_id: "5739529167413" },
      target: { type: "automation", id: "5739529167413", label: "Turn on Lights at Sunset" },
    }).title).toBe("Edit automation 'Turn on Lights at Sunset'");
  });

  it("uses the saved entity label for registry metadata changes", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.set_entity",
      summary_params: { fields: "aliases", entity_id: "automation.test" },
      target: { type: "entity", id: "automation.test", label: "~test" },
    }).title).toBe("Update ~test");
  });

  it("recovers the friendly name from an older alias-change preview", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.set_entity",
      summary_params: { fields: "aliases", entity_id: "automation.test" },
      target: { type: "entity", id: "automation.test", label: "automation.test" },
      preview: { aliases: { before: ["~test"], after: ["~test", "Smoke test"] } },
    }).title).toBe("Update ~test");
  });

  it("names a removed device and its integration instead of exposing registry IDs", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.remove_device",
      summary_params: {
        device_id: "aec2db8398267dfd1100a3816e6eea8e",
        config_entry_id: "01JDVFKNKF1SYGTFFWTFVC6NZC",
      },
      target: {
        type: "device",
        id: "aec2db8398267dfd1100a3816e6eea8e",
        label: "Kitchen motion sensor",
      },
      preview: {
        selected_owner: { title: "Zigbee2MQTT", domain: "mqtt" },
      },
    })).toEqual({
      title: "Remove Kitchen motion sensor from Zigbee2MQTT",
      body: "This will ask the Zigbee2MQTT integration to remove Kitchen motion sensor. You might need to add the device again. Phoenix MCP cannot undo this action.",
    });
  });

  it("hides opaque device IDs when an old removal record has no saved name", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.remove_device",
      target: {
        type: "device",
        id: "aec2db8398267dfd1100a3816e6eea8e",
        label: "aec2db8398267dfd1100a3816e6eea8e",
      },
      preview: { selected_owner: { domain: "mqtt" } },
    }).title).toBe("Remove device from mqtt");
  });

  it("uses an automation name for deletion", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.delete_automation",
      summary_params: { automation_id: "1734362394008" },
      target: { type: "automation", id: "1734362394008", label: "~test" },
    })).toEqual({
      title: "Delete automation '~test'",
      body: "This will delete automation '~test'. You can usually restore it from Changes.",
    });
  });

  it("uses a script alias instead of its storage slug", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.create_script",
      summary_params: { script_id: "approval_summary_smoke_test" },
      target: { type: "script", id: "approval_summary_smoke_test", label: "Approval Summary Smoke Test" },
    })).toEqual({
      title: "Create script 'Approval Summary Smoke Test'",
      body: "This will add script 'Approval Summary Smoke Test' to Home Assistant. Review its configuration below.",
    });
  });

  it("does not present a legacy script storage slug as a friendly name", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.delete_script",
      summary_params: { script_id: "approval_summary_smoke_test" },
      target: {
        type: "script",
        id: "approval_summary_smoke_test",
        label: "approval_summary_smoke_test",
      },
    })).toEqual({
      title: "Delete script",
      body: "This will delete the selected script. You can usually restore it from Changes.",
    });
  });

  it("does not present a legacy helper storage slug as a friendly name", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.delete_helper",
      summary_params: {
        helper_type: "input_boolean",
        helper_id: "approval_smoke_test_helper",
      },
      target: {
        type: "helper",
        id: "approval_smoke_test_helper",
        label: "approval_smoke_test_helper",
      },
    })).toEqual({
      title: "Delete input boolean helper",
      body: "This will delete the selected input boolean helper. You can usually restore it from Changes.",
    });
  });

  it("uses the friendly input button kind for helper approvals", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.edit_helper",
      summary_params: {
        helper_type: "input_button",
        helper_id: "doorbell_helper",
      },
      target: {
        type: "helper",
        id: "doorbell_helper",
        label: "Doorbell helper",
      },
    }).title).toBe("Edit button helper 'Doorbell helper'");
  });

  it("uses the friendly schedule kind for helper approvals", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.edit_helper",
      summary_params: {
        helper_type: "schedule",
        helper_id: "weekly_schedule",
      },
      target: {
        type: "helper",
        id: "weekly_schedule",
        label: "Weekly schedule",
      },
    }).title).toBe("Edit schedule helper 'Weekly schedule'");
  });

  it("uses the friendly tag kind for helper approvals", () => {
    expect(friendlyApprovalSummary({
      summary_key: "diff.create_helper",
      summary_params: {
        helper_type: "tag",
        name: "Front door NFC",
      },
      target: {
        type: "helper",
        id: "front-door-nfc",
        label: "Front door NFC",
      },
    }).title).toBe("Create tag helper 'Front door NFC'");
  });
});
