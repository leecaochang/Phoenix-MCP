/**
 * The review of a system action in the Change window: why it needs approval, what happens,
 * what uses the item and which Phoenix settings name it, with the guardrails' verdict and the whole
 * preview as YAML each in a fold. The previews below follow the backend's real shapes.
 */
import { afterEach, describe, it, expect } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { ApprovalChange } from "../components/ApprovalChange";
import { primeTranslations } from "../i18n";
import { storedText, storedTexts } from "../utils/stored_text";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import type { ApprovalDiff, ApprovalRecord } from "../types";

function record(diff: ApprovalDiff, tool = "delete_entity"): ApprovalRecord {
  return {
    id: "a", access_key_id: "k", access_key_name: "key", tool_name: tool, cap_name: "cap_registry_write", args: {},
    diff, status: "pending", created_at: "", expires_at: "",
    resolved_at: null, approved_by_user_id: null, closure_reason: null, result: null, request_id: "r", client_ip: null,
  };
}

const automation = (n: number) => ({
  kind: "automation", id: `auto_${n}`, name: `Automation ${n}`, roles: ["action", "condition"],
  entities: [{ entity_id: "light.living_room_light", roles: ["action", "condition"] }],
});

/** A delete_entity preview as `_build_diff_delete_entity` builds it. */
function deleteEntityPreview(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    approval_reason: "This access key's Manage entity registry capability is set to Confirm.",
    name: "Living Room Light",
    area_id: "living_room",
    warning: "Removes the entity's registry entry. A live entity's integration may re-create it; an orphan stays gone.",
    relationships: {
      consumers: [
        automation(1), automation(2),
        { kind: "script", id: "movie_time", name: "Movie time", roles: ["sequence"], entities: [] },
        { kind: "scene", id: "evening", name: "Evening living room", roles: ["member"], entities: [] },
        { kind: "person", id: "pat", entity_id: "person.pat", name: null, roles: ["reference"], entities: [] },
        { kind: "dashboard", id: "lovelace", name: "Home", roles: ["card"], entities: [],
          paths: [["views", 0, "cards", 2, "entity"], ["views", 1, "sections", 0, "cards", 1, "entities", 0]] },
        { kind: "config_entry", id: "entry1", name: "Living room template", roles: ["template"], entities: [] },
      ],
      consumer_count: 7,
      searched: ["automation", "script", "scene", "group", "person", "dashboard", "config_entry"],
      not_searched: [
        { kind: "consumer_identity", reason: "YAML consumers without a verified Home Assistant identity are omitted." },
      ],
    },
    phoenix_configuration: [
      { kind: "access_key_permission", access_key_id: "k1", access_key_name: "kitchen_key" },
      { kind: "preset_permission", access_key_id: "k2", access_key_name: "hall_key", preset_id: "p1", preset_name: "Night" },
      { kind: "global_hint", entity_id: "light.living_room_light" },
      { kind: "pending_approval", approval_id: "ap_123", tool_name: "set_entity" },
    ],
    rules: {
      decision: "confirm", rule: "areas", reason: "Lights here need a person to agree.",
      effective_rule: { mode: "confirm", level: "areas", key: "living_room" }, warnings: ["The rule is inherited from the area."],
    },
    ...extra,
  };
}

function renderSystemAction(preview: Record<string, unknown>, summary = "Delete Living Room Light (light.living_room_light)") {
  return render(<ApprovalChange record={record({ kind: "system_action", summary, preview })} />);
}

describe("system action review", () => {
  it("leaves out the summary line Review already shows as its title, and says why the request needs approval", () => {
    renderSystemAction(deleteEntityPreview());
    expect(screen.queryByText("Delete Living Room Light (light.living_room_light)")).toBeNull();
    expect(screen.getByRole("heading", { name: "Why This Needs Your Approval" })).toBeTruthy();
    expect(screen.getByText("This access key's Manage entity registry capability is set to Confirm.")).toBeTruthy();
  });

  it("shows the warning and the plain fields under What Happens, and the guardrails' verdict folded under one line", () => {
    const { container } = renderSystemAction(deleteEntityPreview());
    expect(screen.getByRole("heading", { name: "What Happens" })).toBeTruthy();
    expect(screen.getByRole("note").textContent).toContain("Removes the entity's registry entry.");
    expect(screen.getByText("Name").nextElementSibling?.textContent).toBe("Living Room Light");
    expect(screen.getByText("Area").nextElementSibling?.textContent).toBe("living_room");
    const rules = container.querySelector("details.action-preview-rules")!;
    expect(rules.hasAttribute("open")).toBe(false);
    expect(rules.querySelector("summary")?.textContent).toBe("Guardrails: Needs Approval");
    expect(rules.querySelector("summary")?.getAttribute("data-help")).toBe("help.rulesVerdict");
    expect([...rules.querySelectorAll("p")].map((p) => p.textContent)).toEqual(["Lights here need a person to agree.", "The rule is inherited from the area."]);
    // Nested values stay in the fold rather than being flattened into rows.
    expect(container.querySelector(".action-preview-facts")?.textContent).not.toContain("effective_rule");
    expect(container.textContent).not.toContain("[object Object]");
  });

  it("groups what uses the item by kind, with translated roles and counts", () => {
    renderSystemAction(deleteEntityPreview());
    expect(screen.getByRole("heading", { name: "Used By (7)" })).toBeTruthy();
    const automations = screen.getByRole("heading", { name: "Automations (2)" }).parentElement!;
    expect(within(automations).getByText("Automation 1").nextElementSibling?.textContent).toBe("action, condition");
    expect(screen.getByRole("heading", { name: "Scripts (1)" })).toBeTruthy();
    expect(screen.getByText("Movie time").nextElementSibling?.textContent).toBe("sequence");
    expect(screen.getByText("Evening living room").nextElementSibling?.textContent).toBe("member");
    // A consumer without a name falls back to its entity ID; a graph reference reads as "mentioned".
    expect(screen.getByText("person.pat").nextElementSibling?.textContent).toBe("mentioned");
    expect(screen.getByRole("heading", { name: "People (1)" })).toBeTruthy();
    // Unknown roles, such as a config entry's integration domain, show as they are.
    expect(screen.getByText("Living room template").nextElementSibling?.textContent).toBe("template");
    expect(screen.getByRole("heading", { name: "Integrations (1)" })).toBeTruthy();
  });

  it("names the places on a dashboard instead of its card role", () => {
    renderSystemAction(deleteEntityPreview());
    expect(screen.getByRole("heading", { name: "Dashboards (1)" })).toBeTruthy();
    expect(screen.getByText("Home").nextElementSibling?.textContent).toBe("view 1 > card 3, view 2 > section 1 > card 2");
  });

  it("lists at most eight consumers of one kind and counts the rest", () => {
    const consumers = Array.from({ length: 11 }, (_, i) => automation(i + 1));
    renderSystemAction(deleteEntityPreview({ relationships: { consumers, consumer_count: 11, searched: ["automation"] } }));
    const group = screen.getByRole("heading", { name: "Automations (11)" }).parentElement!;
    expect(within(group).getAllByRole("listitem")).toHaveLength(9);
    expect(within(group).getByText("Automation 8")).toBeTruthy();
    expect(within(group).queryByText("Automation 9")).toBeNull();
    expect(within(group).getByText("and 3 more")).toBeTruthy();
  });

  it("says what was not checked, and when nothing searched uses the item", () => {
    renderSystemAction(deleteEntityPreview({
      relationships: {
        consumers: [], consumer_count: 0, searched: ["automation", "script"],
        not_searched: [{ kind: "reference_graph", reason: "Home Assistant's reference graph is unavailable." }],
      },
    }));
    expect(screen.getByRole("heading", { name: "Used By" })).toBeTruthy();
    expect(screen.getByText("Nothing uses it in the places Phoenix checked.")).toBeTruthy();
    expect(screen.getByText("Not checked: Home Assistant's reference graph is unavailable.")).toBeTruthy();
  });

  it("lists the Phoenix settings that name the item, one line each", () => {
    renderSystemAction(deleteEntityPreview());
    const section = screen.getByRole("heading", { name: "Phoenix Settings That Name It" }).parentElement!;
    const lines = within(section).getAllByRole("listitem").map((li) => li.textContent);
    expect(lines).toEqual([
      "Entity permission in access key kitchen_key",
      "Entity permission in preset Night of access key hall_key",
      "Entity hint for all access keys",
      "Pending request for set_entity (ap_123)",
    ]);
  });

  it("leaves out the Phoenix settings section when nothing names the item", () => {
    renderSystemAction(deleteEntityPreview({ phoenix_configuration: [] }));
    expect(screen.queryByRole("heading", { name: "Phoenix Settings That Name It" })).toBeNull();
  });

  it("keeps the whole preview as YAML in a fold at the bottom", () => {
    const { container } = renderSystemAction(deleteEntityPreview());
    const fold = container.querySelector("details.action-preview-details")!;
    expect(fold).toBeTruthy();
    expect(fold.hasAttribute("open")).toBe(false);
    expect(fold.querySelector("summary")?.textContent).toBe("All Details (YAML)");
    expect(fold.querySelector("summary")?.getAttribute("data-help")).toBe("help.previewAllDetails");
    const yaml = fold.textContent ?? "";
    for (const key of ["approval_reason:", "relationships:", "phoenix_configuration:", "rules:", "effective_rule:", "not_searched:"]) {
      expect(yaml).toContain(key);
    }
    expect(fold).toBe(container.querySelector(".action-preview")?.lastElementChild);
  });

  it("folds a service-shaped verdict, naming the entities the guardrails hold and allow", () => {
    const { container } = renderSystemAction({ rules: { confirm_entities: ["light.a"], allowed_entities: [], blocked: [] } });
    expect(container.querySelector("details.action-preview-rules > summary")?.textContent).toBe("Guardrails: Needs Approval");
    expect(screen.getByText("Needs Approval").nextElementSibling?.textContent).toBe("light.a");
    expect(screen.getByText("Permitted").nextElementSibling?.textContent).toBe("(none)");
  });

  it("calls a service a guardrail blocks refused, with the rule beside each entity", () => {
    const { container } = renderSystemAction({ rules: { confirm_entities: ["light.a"], allowed_entities: ["light.b"], blocked: [{ entity_id: "lock.door", rule: "domains" }] } });
    expect(container.querySelector("details.action-preview-rules > summary")?.textContent).toBe("Guardrails: Refused");
    expect(screen.getByText("Refused").nextElementSibling?.textContent).toBe("lock.door (domains)");
  });

  it("shows each entity's verdict for a list of guardrail decisions", () => {
    const { container } = renderSystemAction({ rules: [{ entity_id: "light.a", decision: "confirm", rule: "r", reason: "Needs a person." }] });
    expect(container.querySelector("details.action-preview-rules > summary")?.textContent).toBe("Guardrails: Needs Approval");
    expect(screen.getByText("light.a: Needs Approval: Needs a person.")).toBeTruthy();
  });

  it("says a permit as Permitted, with the warning inside and not the permit's own reason", () => {
    const { container } = renderSystemAction({
      warning: "Deletes every stored statistic under this ID.",
      rules: { decision: "allow", rule: "r", reason: "Allow: recorder clear_statistics is permitted: sensor.a",
        warnings: ["sensor.a: the statistics outlive the entity."] },
    }, "Delete the statistics of sensor.a");
    const rules = container.querySelector("details.action-preview-rules")!;
    expect(rules.querySelector("summary")?.textContent).toBe("Guardrails: Permitted");
    expect(rules.textContent).toContain("the statistics outlive the entity");
    expect(rules.textContent).not.toContain("is permitted: sensor.a");
  });

  it("reads an approval from before the guardrails, which kept its verdict under mesa, the same way", () => {
    const { container } = renderSystemAction({ mesa: { confirm_entities: ["light.a"], allowed_entities: [], warnings: [] } });
    expect(container.querySelector("details.action-preview-rules > summary")?.textContent).toBe("Guardrails: Needs Approval");
    expect(screen.getByText("Needs Approval").nextElementSibling?.textContent).toBe("light.a");
    // Its key is drawn in the fold, never repeated as a plain row.
    expect(container.querySelector(".action-preview-facts")?.textContent ?? "").not.toContain("confirm_entities");
  });

  it("names a statistic's problem and its hourly rows as Health does, never as raw keys", () => {
    renderSystemAction({ issue: "no_state", rows: 2, warning: "Deletes every stored statistic under this ID." }, "Delete the statistics of sensor.a");
    expect(screen.getByText("Problem").nextElementSibling?.textContent).toBe("Statistics exist, but the entity has no state");
    expect(screen.getByText("Hourly rows").nextElementSibling?.textContent).toBe("2");
    expect(screen.queryByText("issue")).toBeNull();
    expect(screen.queryByText("no_state")).toBeNull();
  });

  it("renders a preview of unknown keys as rows and YAML without crashing", () => {
    const { container } = renderSystemAction({
      backend: "zha", visible_device_count: 4, routes: false, mystery: null, nested: { deep: [1, 2] },
      warnings: ["First warning.", "Second warning."],
    }, "Scan Zigbee topology");
    expect(screen.getByText("backend").nextElementSibling?.textContent).toBe("zha");
    expect(screen.getByText("visible_device_count").nextElementSibling?.textContent).toBe("4");
    expect(screen.getByText("routes").nextElementSibling?.textContent).toBe("No");
    expect(screen.getByText("mystery").nextElementSibling?.textContent).toBe("(none)");
    expect(screen.queryByText("nested")).toBeNull();
    expect(screen.getByRole("note").querySelectorAll("p")).toHaveLength(2);
    expect(screen.queryByRole("heading", { name: "Why This Needs Your Approval" })).toBeNull();
    expect(container.querySelector("details.action-preview-details")?.textContent).toContain("deep:");
  });

  it("shows each changed field as from and to, not only in the fold", () => {
    const diff = {
      kind: "system_action", summary_key: "diff.set_entity", target: { type: "entity", id: "light.kitchen", label: "Kitchen" },
      preview: {
        approval_reason: "This access key's Registry write capability is set to Confirm.",
        name: { before: "Kitchen Light", after: "Lounge Lamp" },
        enabled: { before: true, after: false },
        aliases: { before: ["Kitchen"], after: ["Kitchen", "Lounge"] },
        labels: { before: [], after: ["evening"] },
      },
    } as ApprovalDiff;
    const { container } = render(<ApprovalChange record={record(diff, "set_entity")} />);
    const meta = container.querySelector(".action-preview .action-preview-facts") as HTMLElement;
    expect(within(meta).getByText("from Kitchen Light to Lounge Lamp")).toBeTruthy();
    expect(within(meta).getByText("from Yes to No")).toBeTruthy();
    expect(within(meta).getByText("from Kitchen to Kitchen, Lounge")).toBeTruthy();
    expect(within(meta).getByText(/^from .+ to evening$/)).toBeTruthy();
  });

  it("lists every entity of a batch with its own change", () => {
    const diff = {
      kind: "system_action", summary_key: "diff.set_entity.bulk", summary_params: { fields: "hidden", count: 2 },
      target: { type: "entities" },
      preview: {
        approval_reason: "This access key's Manage entity registry capability is set to Confirm.",
        entities: [
          { entity_id: "light.porch", name: "Porch Light", hidden: { before: false, after: true } },
          { entity_id: "light.shed", name: "light.shed", hidden: { before: true, after: true } },
        ],
        rules: [{ entity_id: "light.porch", decision: "confirm", rule: "r", reason: "Needs a person." }],
      },
    } as ApprovalDiff;
    const { container } = render(<ApprovalChange record={record(diff, "set_entity")} />);
    const section = screen.getByRole("heading", { name: "Entities (2)" }).parentElement as HTMLElement;
    expect(within(section).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Porch Light (light.porch): hidden: from No to Yes",
      "light.shed: hidden: from Yes to Yes",
    ]);
    expect(screen.getByText("light.porch: Needs Approval: Needs a person.")).toBeTruthy();
    expect(container.querySelector(".action-preview-facts")?.textContent ?? "").not.toContain("light.shed");
  });

  it("lists every device of a batch with its own area change, by name", () => {
    const diff = {
      kind: "system_action", summary_key: "diff.set_device.bulk", summary_params: { count: 2 },
      target: { type: "devices" },
      preview: {
        devices: [
          { device_id: "d1", name: "Kitchen Plug", area_id: { before: null, after: "Kitchen" } },
          { device_id: "d2", name: "Hall Plug", area_id: { before: null, after: "Hall" } },
        ],
        rules: [{ device_id: "d1", decision: "confirm", reason: "Needs a person." }],
      },
    } as ApprovalDiff;
    render(<ApprovalChange record={record(diff, "set_device")} />);
    const section = screen.getByRole("heading", { name: "Devices (2)" }).parentElement as HTMLElement;
    expect(within(section).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Kitchen Plug (d1): Area: from (none) to Kitchen",
      "Hall Plug (d2): Area: from (none) to Hall",
    ]);
    expect(screen.getByText("d1: Needs Approval: Needs a person.")).toBeTruthy();
  });

  it("shows nothing more for an empty preview, whose summary is Review's title", () => {
    const { container } = renderSystemAction({}, "Open the Zigbee network");
    expect(screen.queryByText("Open the Zigbee network")).toBeNull();
    expect(container.querySelector(".action-preview")).toBeNull();
  });

  it("keeps the Removing pane of a delete that carries its definition", () => {
    render(<ApprovalChange record={record({
      kind: "system_action", summary: "Delete script", before: "{\"alias\": \"Movie time\"}",
      preview: { warning: "Approving deletes this script. Changes can restore it unless its configuration uses YAML tags such as !secret or !include." },
    }, "delete_script")} />);
    expect(screen.getByText("Removing")).toBeTruthy();
    expect(screen.getByRole("note").textContent).toBe("Approving deletes this script. Changes can restore it unless its configuration uses YAML tags such as !secret or !include.");
  });
});

describe("other change kinds", () => {
  it("leaves a configuration diff without the action layout", () => {
    const { container } = render(<ApprovalChange record={record({
      kind: "config_diff", before: "a: 1", after: "a: 2", preview: { alias: "x" },
    }, "edit_script")} />);
    expect(container.querySelector(".action-preview")).toBeNull();
    expect(screen.queryByText("All Details (YAML)")).toBeNull();
  });

  it("leaves a service preview as its raw rows", () => {
    const { container } = render(<ApprovalChange record={record({
      kind: "service_preview", preview: { domain: "light", service: "turn_on", approval_reason: "Because." },
    }, "call_service")} />);
    expect(container.querySelector(".action-preview")).toBeNull();
    expect(screen.getByText("domain")).toBeTruthy();
    // Why it came to a person reads as a sentence, never as a raw row.
    expect(screen.queryByText("approval_reason")).toBeNull();
    expect(screen.getByText("Because.")).toBeTruthy();
  });

  it("says in the reader's language why a service call waits for a web address outside the home", () => {
    render(<ApprovalChange record={record({
      kind: "service_preview", preview: {
        domain: "media_player", service: "play_media", approval_reason: "English.",
        approval_reason_key: "reviewText.webAddress.outside", approval_reason_params: { hosts: ["a.example.org", "b.example.org"] },
      },
    }, "call_service")} />);
    expect(screen.getByText(/a\.example\.org, b\.example\.org/)).toBeTruthy();
    expect(screen.queryByText("English.")).toBeNull();
    expect(screen.queryByText("approval_reason_params")).toBeNull();
  });
});

describe("sentences stored with their catalog key", () => {
  const use = (strings: Record<string, string>) => primeTranslations({
    ...en.panel, x: { gate: "Freigabe, weil {capability} auf Bestätigen steht.", restart: "Home Assistant startet neu.", gap: "keine Kennung",
      held: "{entity} braucht eine Freigabe.", note: "Nur ein Hinweis.", scripts: { one: "{count} Skript nutzt es.", other: "{count} Skripte nutzen es." },
      ...strings },
    caps: { ...en.panel.caps, cap_restart: { ...en.panel.caps.cap_restart, label: "Neustart" } },
  }, "de");
  afterEach(() => primeTranslations(en.panel, "en"));

  it("read in the reader's language, beside rows that never show the key or its parameters", () => {
    use({});
    const { container } = render(<ApprovalChange record={record({ kind: "system_action", summary: "s", preview: {
      approval_reason: "English reason.", approval_reason_key: "x.gate", approval_reason_params: { capability: { key: "caps.cap_restart.label" } },
      warning: "English warning.", warning_key: "x.restart",
      warnings: ["English one.", "English two."], warnings_key: [{ key: "x.scripts", params: { count: 1 } }, null],
      note: "English note.", note_key: "x.note",
      relationships: { consumers: [], searched: [], not_searched: [{ kind: "k", reason: "English gap.", reason_key: "x.gap" }] },
      rules: { decision: "confirm", rule: "rule:confirm", reason: "English held.", reason_key: "x.held", reason_params: { entity: "lock.door" },
        warnings: ["English rule warning."], warnings_key: [{ key: "x.scripts", params: { count: 2 } }] },
    } })} />);
    const said = [...container.querySelectorAll("p.action-preview-text")].map((p) => p.textContent);
    expect(said).toEqual(expect.arrayContaining([
      "Freigabe, weil Neustart auf Bestätigen steht.", "Home Assistant startet neu.", "1 Skript nutzt es.", "English two.",
      "lock.door braucht eine Freigabe.", "2 Skripte nutzen es.",
    ]));
    expect(within(container as HTMLElement).getByText("Nur ein Hinweis.")).toBeTruthy();
    expect(within(container as HTMLElement).getByText(/keine Kennung/)).toBeTruthy();
    expect([...container.querySelectorAll(".action-preview-facts *")].filter((el) => /_(key|params)$/.test(el.textContent ?? ""))).toEqual([]);
  });

  it("translate the warning of a service call", () => {
    use({});
    render(<ApprovalChange record={record({ kind: "service_preview", preview: {
      domain: "homeassistant", service: "restart", warning: "English warning.", warning_key: "x.restart",
      rules: { confirm_entities: [], allowed_entities: [], blocked: [{ entity_id: "light.a", rule: "rule:read_only" }] },
    } }, "call_service")} />);
    expect(screen.getByText("Home Assistant startet neu.")).toBeTruthy();
    expect(screen.queryByText("warning_key")).toBeNull();
    // A blocking guardrail goes by its button's name.
    expect(screen.getByText("light.a (Read-Only)")).toBeTruthy();
  });

  it("stay English for an older record, an unknown key, a missing parameter or a list that does not match", () => {
    use({});
    expect(storedText({ warning: "English." }, "warning")).toBe("English.");
    expect(storedText({ warning: "English.", warning_key: "x.unknown" }, "warning")).toBe("English.");
    expect(storedText({ warning: "English.", warning_key: "x.held", warning_params: {} }, "warning")).toBe("English.");
    expect(storedText({ warning: "English.", warning_key: "x.gate", warning_params: { capability: { key: "caps.gone.label" } } }, "warning")).toBe("English.");
    expect(storedText({ warning: 3, warning_key: "x.restart" }, "warning")).toBe("");
    expect(storedTexts({ warnings: ["A.", "B."], warnings_key: [{ key: "x.restart" }] }, "warnings")).toEqual(["A.", "B."]);
  });

  it("join a list of parameters as the language does, numbers in its digits", () => {
    use({ many: "Betrifft {names}; {size} Byte." });
    expect(storedText({ reason: "English.", reason_key: "x.many",
      reason_params: { names: ["a", { key: "caps.cap_restart.label" }], size: 12345 } }, "reason")).toBe("Betrifft a, Neustart; 12.345 Byte.");
  });
});
