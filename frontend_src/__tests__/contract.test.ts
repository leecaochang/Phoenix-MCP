import { describe, it, expect } from "vitest";
import type { AgentCliProviderKind, AccessKeyRecord, RuleLevel, RuleMode, VersionResourceType } from "../types";
import type { EditionCapName } from "../edition/active";
import { EMPTY_RULES, RULE_LABEL_KEYS, RULE_MODES, RULE_SOURCE_KEYS } from "../utils/guardrails";
import { BUTTON_LEVELS } from "../inject/RulePopover";
import { SCOPE_LEVELS, SUBPAGE_SURFACES } from "../inject/dom";
import { RESOURCE_TYPE_LABEL_KEYS } from "../views/ChangesView";
import contract from "../../tests/contract/access_key_record_keys.json";
import versionContract from "../../tests/contract/version_resource_types.json";
import providerContract from "../../tests/contract/agentcli_provider_kinds.json";
import ruleContract from "../../tests/contract/rule_levels.json";

// Contract drift guard between the frontend AccessKeyRecord type and the Python
// serializer. The shared fixture is generated from AccessKeyRecord.to_dict by a
// backend contract test. This map is typed `satisfies
// Record<keyof AccessKeyRecord, true>`, so tsc fails if an AccessKeyRecord field is added
// or removed without updating it; the runtime assertion then checks those keys
// equal the Python-generated fixture, catching drift on either side.
const ACCESS_KEY_RECORD_KEYS = {
  id: true,
  name: true,
  created_at: true,
  created_by: true,
  expires_at: true,
  revoked: true,
  last_used_at: true,
  updated_at: true,
  pass_through: true,
  use_assist_exposure: true,
  announce_all_tools: true,
  confirm_inline_wait_seconds: true,
  persona: true,
  notes: true,
  oauth_enabled: true,
  rate_limit_requests: true,
  rate_limit_burst: true,
  permissions: true,
  presets: true,
  active_preset_id: true,
  cap_config_read: true,
  cap_camera_read: true,
  cap_template_render: true,
  cap_log_read: true,
  cap_log_control: true,
  cap_search: true,
  cap_registry_read: true,
  cap_traces: true,
  cap_diagnostics: true,
  cap_broadcast: true,
  cap_notify: true,
  cap_service_response: true,
  cap_automation_write: true,
  cap_script_write: true,
  cap_blueprint_write: true,
  cap_scene_write: true,
  cap_helper_write: true,
  cap_calendar_write: true,
  cap_physical_control: true,
  cap_restart: true,
  cap_integration_write: true,
  cap_integration_reconfigure: true,
  cap_lovelace_write: true,
  cap_registry_write: true,
  cap_radio_write: true,
  cap_energy_write: true,
  cap_dashboard_resources: true,
  cap_statistics_write: true,
  cap_backup: true,
  cap_filesystem: true,
  cap_yaml_edit: true,
  cap_esphome_yaml: true,
  cap_esphome_flash: true,
} satisfies Record<Exclude<keyof AccessKeyRecord, EditionCapName>, true>;

describe("frontend/backend AccessKeyRecord contract", () => {
  it("the TS type's keys match the Python serializer fixture", () => {
    expect(Object.keys(ACCESS_KEY_RECORD_KEYS).sort()).toEqual(
      [...contract.access_key_record_keys].sort(),
    );
  });
});

// Same guard for version records: a resource type the backend records but this
// union lacks is mistyped everywhere it is used.
// `satisfies Record<VersionResourceType, true>` makes tsc fail if the
// union changes without this map; the runtime check then pins both against the
// types the Python side actually records.
const VERSION_RESOURCE_TYPES = {
  automation: true,
  script: true,
  scene: true,
  helper: true,
  dashboard: true,
  blueprint: true,
  entity: true,
  device: true,
  yaml_config: true,
  esphome_yaml: true,
  energy: true,
  file: true,
  config_entry: true,
  area: true,
  floor: true,
  label: true,
  category: true,
  statistic: true,
} satisfies Record<VersionResourceType, true>;

describe("frontend/backend version resource type contract", () => {
  it("the TS union covers exactly what _record_version records, plus history-only types", () => {
    expect(Object.keys(VERSION_RESOURCE_TYPES).sort()).toEqual(
      [...versionContract.version_resource_types, ...versionContract.history_only_version_resource_types].sort(),
    );
  });

  // The union above is a TYPE. It says nothing about whether Changes can RENDER
  // the value, and resourceTypeLabel falls through to the raw slug rather than
  // failing, so a missing entry ships as a row labelled `energy` that an operator
  // scanning for "Energy dashboard" does not recognise.
  it("every resource type has a label key, so no row renders as a raw slug", () => {
    const missing = Object.keys(VERSION_RESOURCE_TYPES).filter(
      (rt) => !(rt in RESOURCE_TYPE_LABEL_KEYS),
    );
    expect(missing).toEqual([]);
  });
});

// Contract drift guard for the Agent Chat provider allowlist, which is
// mirrored between the backend allowlist and the frontend's transport union.
// The dropdown itself is supplied by the backend registry at runtime and is
// pinned by the backend catalog tests.
const PROVIDER_KINDS = {
  claude: true,
  deepseek: true,
  chatgpt: true,
  gemini: true,
  grok: true,
  groq: true,
  kimi: true,
  meta: true,
  minimax: true,
  mistral: true,
  openrouter: true,
  infron: true,
  azure: true,
  bedrock: true,
  nvidia: true,
  opencode: true,
  mimo: true,
  tencent: true,
  ollama: true,
  ollama_cloud: true,
  together: true,
  cerebras: true,
  fireworks: true,
  qwen: true,
  zai: true,
  typesafe: true,
  opencode_decision: true,
  cloudflare_decision: true,
  gemini_decision: true,
  openai_decision: true,
  cloudflare: true,
  local_openai: true,
  local_decision: true,
  azure_decision: true,
  perplexity_decision: true,
  liquid_decision: true,
  nvidia_decision: true,
  openrouter_decision: true,
} satisfies Record<AgentCliProviderKind, true>;

describe("frontend/backend agentCLI provider contract", () => {
  it("the TS union covers exactly the backend allowlist", () => {
    expect(Object.keys(PROVIDER_KINDS).sort()).toEqual(
      [...providerContract.agentcli_provider_kinds].sort(),
    );
  });
});

// Contract drift guard for the guardrail levels and modes, which are hand-mirrored
// into the backend const (RULE_LEVELS, RULE_MODES), the panel's label maps, the
// empty rule table, and the in-context injector. Most of those are SILENT when one
// is missing: a level absent from EMPTY_RULES reads as undefined in every lookup,
// and a mode without a label key renders a raw catalog key. tsc covers the Records
// keyed by the unions; this pins the unions themselves and the runtime tables built
// from them against the list the Python side generates.
const RULE_LEVELS = {
  entities: true,
  devices: true,
  areas: true,
  integrations: true,
  domains: true,
} satisfies Record<RuleLevel, true>;

const RULE_MODE_SET = {
  allow: true,
  confirm: true,
  read_only: true,
  hide: true,
} satisfies Record<RuleMode, true>;

describe("frontend/backend guardrail level and mode contract", () => {
  it("the TS unions cover exactly the backend levels and modes", () => {
    expect(Object.keys(RULE_LEVELS).sort()).toEqual([...ruleContract.rule_levels].sort());
    expect(Object.keys(RULE_MODE_SET).sort()).toEqual([...ruleContract.rule_modes].sort());
  });

  it("the selector offers the modes in the backend's order", () => {
    expect([...RULE_MODES]).toEqual(ruleContract.rule_modes);
  });

  it("every mode has a label key and every level a source key", () => {
    expect(Object.keys(RULE_LABEL_KEYS).sort()).toEqual([...ruleContract.rule_modes].sort());
    expect(Object.keys(RULE_SOURCE_KEYS).sort()).toEqual([...ruleContract.rule_levels].sort());
  });

  it("the empty rule table has every level, so no lookup reads undefined", () => {
    expect(Object.keys(EMPTY_RULES).sort()).toEqual([...ruleContract.rule_levels].sort());
    for (const level of ruleContract.rule_levels) expect(EMPTY_RULES[level as RuleLevel]).toEqual({});
  });

  it("the injector sets a real level for every scope, and every level but domains has a button", () => {
    // Home Assistant has no page for a domain, so that level is set in the panel only.
    const levels = Object.values(SCOPE_LEVELS);
    for (const level of levels) expect(ruleContract.rule_levels).toContain(level);
    expect([...levels].sort()).toEqual(ruleContract.rule_levels.filter((l) => l !== "domains").sort());
    expect([...BUTTON_LEVELS].sort()).toEqual([...levels].sort());
  });

  it("the injector's subpage surfaces cover every scope but entity", () => {
    // Entity scope rides the data tables instead, so it has no subpage surface.
    const expected = Object.keys(SCOPE_LEVELS).filter((s) => s !== "entity");
    expect(SUBPAGE_SURFACES.map((s) => s.scope).sort()).toEqual(expected.sort());
  });
});
