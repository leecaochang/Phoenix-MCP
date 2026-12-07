import type { EditionCapName } from "./edition/active";

export type NodeState = "GREY" | "YELLOW" | "GREEN" | "RED";
export type Permission = "WRITE" | "READ" | "DENY" | "NO_ACCESS" | "NOT_FOUND";
export type Outcome =
  | "allowed"
  | "denied"
  | "not_found"
  | "rate_limited"
  | "not_implemented"
  | "invalid_request"
  | "pending_approval"
  | "cancelled"
  | "unknown";

export type CapMode = "deny" | "allow" | "confirm";
export type Persona =
  | "home_companion"
  | "new_user"
  | "read_only"
  | "voice_assistant"
  | "dashboard_designer"
  | "maintenance"
  | "automation_builder"
  | "power_user"
  | "home_admin"
  | "esphome"
  | "custom";

export type CapTier = "read" | "everyday" | "config_write" | "system" | "irreversible";

export interface CapabilityFlagsMap {
  cap_config_read: CapMode;
  cap_camera_read: CapMode;
  cap_template_render: CapMode;
  cap_log_read: CapMode;
  cap_log_control: CapMode;
  cap_search: CapMode;
  cap_registry_read: CapMode;
  cap_traces: CapMode;
  cap_diagnostics: CapMode;
  cap_broadcast: CapMode;
  cap_notify: CapMode;
  cap_service_response: CapMode;
  cap_automation_write: CapMode;
  cap_script_write: CapMode;
  cap_blueprint_write: CapMode;
  cap_scene_write: CapMode;
  cap_helper_write: CapMode;
  cap_calendar_write: CapMode;
  cap_physical_control: CapMode;
  cap_restart: CapMode;
  cap_integration_write: CapMode;
  cap_integration_reconfigure: CapMode;
  cap_lovelace_write: CapMode;
  cap_registry_write: CapMode;
  cap_radio_write: CapMode;
  cap_energy_write: CapMode;
  cap_statistics_write: CapMode;
  cap_dashboard_resources: CapMode;
  cap_backup: CapMode;
  cap_filesystem: CapMode;
  cap_yaml_edit: CapMode;
  cap_esphome_yaml: CapMode;
  cap_esphome_flash: CapMode;
}

// Core capabilities plus the active edition's (edition/active.ts).
export type CapName = keyof CapabilityFlagsMap | EditionCapName;

export interface PermissionNode {
  state: NodeState;
  hint: string | null;
}

export interface PermissionTree {
  domains: Record<string, PermissionNode>;
  devices: Record<string, PermissionNode>;
  entities: Record<string, PermissionNode>;
}

// A named snapshot of an access key's full settings (workspace model): the active
// preset absorbs live edits when the admin switches to another preset.
export interface AccessKeyPreset {
  id: string;
  name: string;
  created_at: string | null;
  caps: Record<CapName, CapMode>;
  persona: Persona;
  permissions: PermissionTree;
  pass_through: boolean;
  use_assist_exposure: boolean;
  announce_all_tools: boolean;
  confirm_inline_wait_seconds: number;
  rate_limit_requests: number;
  rate_limit_burst: number;
}

export interface AccessKeyRecord extends CapabilityFlagsMap, Partial<Record<EditionCapName, CapMode>> {
  id: string;
  name: string;
  created_at: string;
  created_by: string;
  expires_at: string | null;
  revoked: boolean;
  last_used_at: string | null;
  updated_at: string | null;
  pass_through: boolean;
  use_assist_exposure?: boolean;
  announce_all_tools?: boolean;
  confirm_inline_wait_seconds: number;
  persona: Persona;
  // Administrator notes for the agents using this access key; null when none.
  notes: string | null;
  // Whether apps may sign in with OAuth to present this access key.
  oauth_enabled?: boolean;
  rate_limit_requests: number;
  rate_limit_burst: number;
  permissions: PermissionTree;
  presets: AccessKeyPreset[];
  active_preset_id: string | null;
}

export interface AccessKeyCreateResponse extends AccessKeyRecord {
  access_key: string;
}

export interface ArchivedAccessKeyRecord {
  id: string;
  name: string;
  created_at: string;
  created_by: string;
  revoked_at: string;
  revoked: boolean;
  expires_at: string | null;
  last_used_at: string | null;
}

export type ConversationStyle =
  | "direct" | "warm" | "calm_guide" | "lively" | "technical" | "explanatory"
  | "sarcastic" | "caveman" | "pirate" | "butler" | "shakespearean" | "drama_queen"
  | "grumpy_teenager" | "nature_documentary" | "starship_computer" | "noir_detective";
export type DetailLevel = "concise" | "balanced" | "detailed";

export type ToolRoutingMode = "off" | "observe" | "advise";

export interface GlobalSettings {
  conversation_log_enabled?: boolean;
  conversation_log_max_entries?: number;
  conversation_log_max_days?: number;
  conversation_log_max_mb?: number;
  agentcli_tool_routing_mode?: ToolRoutingMode;
  voice_agent_tool_routing_mode?: ToolRoutingMode;
  ai_task_tool_routing_mode?: ToolRoutingMode;
  tool_routing_qualified_languages?: string[];
  kill_switch: boolean;
  disable_all_logging: boolean;
  log_allowed: boolean;
  log_denied: boolean;
  log_rate_limited: boolean;
  log_entity_names: boolean;
  log_client_ip: boolean;
  notify_on_rate_limit: boolean;
  notify_on_approval: boolean;
  audit_flush_interval: number;
  audit_log_maxlen: number;
  mesa_mode: MesaMode;
  mesa_inject_enabled: boolean;
  access_key_presets_enabled: boolean;
  agentcli_memory_chars: number;
  agentcli_max_iterations: number;
  agentcli_global: boolean;
  /** Health Checkup: its workspace, /health and Health access. Off ends every Health access. */
  health_enabled?: boolean;
  /** Keep every integration's INFO and DEBUG records; present only in an edition that offers it. */
  debug_capture_all?: boolean;
  agentcli_conversation_style: ConversationStyle;
  agentcli_detail_level: DetailLevel;
  agentcli_home_focused: boolean;
  // Assist bridge: the access key id whose scoped tools HA's native Assist/voice
  // pipeline resolves against (null = unbound). Writable.
  assist_bound_access_key_id?: string | null;
  // Read-only: whether the running HA exposes the llm.API seam (server-computed,
  // not persisted). The Assist bind toggle is disabled when false.
  assist_api_supported?: boolean;
  // Phoenix MCP voice agent: Phoenix MCP registered as HA's own conversation agent, running its
  // own model on the chosen access key's scope. Independent of the Assist bridge above.
  voice_agent_routing_mode?: "off" | "auto" | "local_shadow" | "local" | "hybrid";
  agentcli_routing_shadow_enabled?: boolean;
  agentcli_routing_mode?: "off" | "auto" | "local" | "hybrid";
  command_routing_languages?: string[];
  command_routing_timeout_ms?: number;
  decision_provider_id?: string | null;
  /** The decision account selected as the default; kept when the provider is switched off. */
  decision_provider_default_id?: string | null;
  provider_catalog_refresh_enabled?: boolean;
  provider_catalog_refresh_hours?: number;
  decision_shadow_enabled?: boolean;
  decision_timeout_ms?: number;
  decision_request_budget?: number;
  voice_agent_enabled?: boolean;
  voice_agent_access_key_id?: string | null;
  voice_agent_provider_id?: string | null;
  voice_agent_model?: string | null;
  voice_agent_conversation_style?: ConversationStyle;
  voice_agent_detail_level?: DetailLevel;
  voice_agent_home_focused?: boolean;
  // Id of the Assist pipeline Phoenix MCP created via the one-click setup (null when set up
  // manually or not run). Read-only from the panel's perspective (set by the helper).
  voice_agent_pipeline_id?: string | null;
  // Read-only: whether the running HA exposes the Assist pipeline seam (one-click).
  voice_agent_pipeline_supported?: boolean;
  /** Computed: the Phoenix-created pipeline is Home Assistant's preferred assistant. */
  voice_agent_pipeline_preferred?: boolean;
  /** Only on the save that tore the assistant down: Home Assistant kept it as its only assistant. */
  voice_agent_pipeline_kept?: boolean;
  // Phoenix MCP Data Generation entity: Phoenix MCP registered as an HA AITaskEntity running its
  // own model on the chosen access key's scope. Independent of the voice agent and the bridge.
  ai_task_enabled?: boolean;
  /** The opt-in Decisions entity, answered by the decision provider. */
  ai_task_decisions_enabled?: boolean;
  ai_task_decisions_access_key_id?: string | null;
  ai_task_access_key_id?: string | null;
  ai_task_provider_id?: string | null;
  ai_task_model?: string | null;
  ai_task_conversation_style?: ConversationStyle;
  ai_task_detail_level?: DetailLevel;
  // Read-only: whether the running HA exposes the AI Task entity platform.
  ai_task_supported?: boolean;
  // Phoenix MCP Image Generation entity: the account's image API under its own bound access key.
  ai_image_enabled?: boolean;
  ai_image_access_key_id?: string | null;
  ai_image_provider_id?: string | null;
  ai_image_model?: string | null;
  // Read-only: which ESPHome surfaces exist on this system (server-computed).
  // The panel marks the ESPHome capability and persona as inapplicable when they
  // are absent; the tools themselves are hidden from tools/list server-side.
  esphome_integration?: boolean;
  esphome_builder?: boolean;
  esphome_builder_live?: boolean;
}

// Status of HA's "Image generation tasks" default entity vs Phoenix MCP Image Generation.
export interface AiImagePreferredStatus {
  entity_id: string | null;          // Phoenix MCP's Image Generation entity (null until configured)
  gen_image_entity_id: string | null; // the current default image generation entity
  gen_image_name: string | null;     // its friendly name (for the overwrite warning)
  is_preferred: boolean;             // Phoenix MCP is the current default
}

// Status of HA's "Decisions" default entity vs Phoenix MCP Decisions.
export interface AiEvaluatePreferredStatus {
  entity_id: string | null;          // Phoenix MCP's Decisions entity (null until configured)
  evaluate_entity_id: string | null; // the current default Decisions entity
  evaluate_name: string | null;      // its friendly name (for the overwrite warning)
  is_preferred: boolean;             // Phoenix MCP is the current default
}

export interface AiTaskPreferredStatus {
  supported: boolean;
  entity_id: string | null;          // Phoenix MCP Data Generation (null until configured)
  gen_data_entity_id: string | null; // the current default data-gen entity
  gen_data_name: string | null;      // its friendly name (for the overwrite warning)
  is_preferred: boolean;             // Phoenix MCP is the current default
}

export type AgentCliProviderKind =
  "claude" | "deepseek" | "chatgpt" | "gemini" | "grok" | "kimi" | "meta"
  | "minimax" | "mistral" | "openrouter" | "nvidia" | "ollama" | "ollama_cloud"
  | "zai" | "groq" | "together" | "cerebras" | "fireworks" | "qwen" | "opencode" | "mimo" | "tencent" | "infron" | "azure" | "bedrock"
  | "cloudflare" | "local_openai" | "typesafe" | "opencode_decision" | "cloudflare_decision" | "gemini_decision" | "openai_decision" | "local_decision"
  | "azure_decision";

export interface AgentCliProviderChoice {
  value: string;
  label: string;
  label_key?: string;
  /** A caveat to show while this choice is selected, such as plan terms. */
  note_key?: string;
}

export interface AgentCliProviderField {
  id: "api_key" | "base_url" | "endpoint_id" | "account_id";
  type: "secret" | "url" | "text" | "choice";
  label_key: string;
  required: boolean;
  placeholder?: string;
  choices?: AgentCliProviderChoice[];
}

export interface AgentCliProviderType {
  kind: AgentCliProviderKind;
  label: string;
  label_key?: string;
  fields: AgentCliProviderField[];
}

export interface AgentCliProvidersResponse {
  instances: AgentCliInstance[];
  provider_types: AgentCliProviderType[];
}

/** What one model's provider DECLARED it accepts.
 *
 *  A field is present only when the provider reports it (Mistral, OpenRouter and
 *  Ollama publish some; Ollama omits `temperature` because it takes one for every
 *  model), so `undefined` means "not declared" and must never be read as false.
 *  Treating absence as a limit would strip a working model's controls. */
export interface DeclaredModelCaps {
  tools?: boolean;
  thinking?: boolean;
  temperature?: boolean;
  /** Explicit provider/model visual-input support. Absent means unknown. */
  vision?: boolean;
  /** Effort levels the API accepted when probed. Present only when the field was
   *  proved to be validated first, so an empty or absent value means "unknown",
   *  never "none". */
  effort_levels?: string[];
  /** How the model turns thinking off ("" when it cannot); absent when not declared. */
  thinking_off?: string;
  /** The level the model runs at when none is sent, when the provider declared one. */
  thinking_default?: string;
  /** False when the provider declared that the model takes no effort level. */
  effort?: boolean;
  /** The model the provider now answers this id with, while still listing it (Gemini). */
  routed_to?: string;
  /** Announced for retirement or routed elsewhere; automatic mode leaves it. */
  deprecated?: boolean;
  /** Effort levels a real turn had refused for this model; only these are removed. */
  refused_levels?: string[];
}

// One configured provider account. Multiple of the same kind are allowed (e.g.
// two Claude keys, two Ollama servers); `name` disambiguates duplicates.
export interface AgentCliInstance {
  id: string;
  kind: AgentCliProviderKind;
  name: string;
  /** The model a request would use now. In automatic mode this is the newest
   *  model of the provider's own catalogue, not something the operator typed. */
  model: string;
  /** "auto" follows the provider's newest model; "fixed" is the operator's choice. */
  model_mode?: "auto" | "fixed";
  /** A chosen model the provider has since retired, when `model` replaced it. */
  model_replaced_from?: string | null;
  /** When the provider's model list was last read, ISO. */
  models_checked_at?: string | null;
  base_url?: string;
  endpoint_id?: string | null;
  /** Per-model declared capabilities, keyed by model id. Empty when the
   *  provider publishes none, which is most of them. */
  capabilities?: Record<string, DeclaredModelCaps>;
  /** When the capability refresh last ran, ISO. Null if it never has. */
  capabilities_checked_at?: string | null;
  /** Whether turns receive every tool at once or load them as needed; conversation accounts only. */
  tool_loading?: ToolLoadingMode;
  /** How sure a decision account's answer must be before it acts; decision accounts only. */
  decision_threshold?: number;
}

/** An account's tool loading: automatic by catalog size, always, or never (unless the provider's cap forces it). */
export type ToolLoadingMode = "auto" | "always" | "never";

export type MesaMode = "off" | "advisory" | "enforced";

// The inheritance levels a profile can be authored at, most specific first.
// ONE definition: the editor, its label maps, the list table and the in-context
// injector all derive from this, so a missing scope fails at compile time, not
// silently. A contract fixture pins it against the backend's own list.
// Deployment defaults are not a keyed level and are handled separately.
export type MesaProfileScope = "entity" | "device" | "area" | "integration" | "domain";

// A MESA profile document (root form): the shape mesa-core serialises and
// accepts. Kept loose because the kernel is a small fixed subset of a larger
// optional schema that Phoenix MCP does not re-specify on the frontend.
export interface MesaProfileDocument {
  semantic_profile?: Record<string, unknown>;
  privacy_classification?: Record<string, unknown>;
  // Provenance. "developer" marks a vendor-supplied profile imported from an
  // integration's mesa_profile.json sidecar; "user" is panel-authored.
  metadata_origin?: { source?: string };
}

export interface MesaProfileListItem {
  entity_id: string;
  document: MesaProfileDocument;
}

export interface MesaProfilesResponse {
  profiles: MesaProfileListItem[];
  total_matched: number;
  has_more: boolean;
  next_cursor: string | null;
}

export interface MesaProfileDetail {
  entity_id: string;
  stored: MesaProfileDocument | null;
  effective: MesaProfileDocument;
  explanation: {
    entity_id: string;
    explanation: Array<{
      field_path: string;
      effective_value: unknown;
      provided_by_level: string;
      provided_by_origin: string;
      conflict: boolean;
    }>;
    conflicts_detected: boolean;
    warnings: string[];
  };
}

export interface MesaValidationIssue {
  entity_id: string;
  declared_value: string;
  automation_id: string;
  role: string;
  severity: string;
  recommendation: string;
}

// One suggested MESA profile from the admin-side scanner (never auto-applied).
export interface MesaSuggestion {
  key: string;
  signal: "blast_radius" | "naked_risky";
  scope: "entity" | "domain";
  subject_id: string;
  suggested_mode: string;
  reason: string;
  reason_key?: string;
  reason_params?: Record<string, string | number>;
  evidence: Record<string, unknown>;
}

export interface CardCatalogEntry {
  type: string;
  name: string | null;
  description: string | null;
  documentation_url: string | null;
  preview: boolean;
  available: boolean;
  has_visual_editor: boolean;
  stub_config: unknown;
  source: "picker" | "element";
}

export interface CardCatalogResponse {
  // False means no browser has reported yet, which is NOT the same as an
  // instance with no custom cards. Never render it as an empty catalog.
  harvested: boolean;
  harvested_at: string | null;
  entries: CardCatalogEntry[];
  resource_count: number;
  failed_imports: { url: string; error: string }[];
}

export interface MesaSuggestionActionResponse {
  suggestions: MesaSuggestion[];
  dismissed_suggestions: string[];
  dismissed?: string;
  restored?: string | number;
}

export interface MesaIssuesResponse {
  issues: MesaValidationIssue[];
  orphans: string[];
  orphan_devices: string[];
  orphan_areas: string[];
  orphan_integrations: string[];
  suggestions: MesaSuggestion[];
  dismissed_suggestions: string[];
}

export interface MesaPutResponse {
  entity_id: string;
  stored: MesaProfileDocument;
  warnings: MesaValidationIssue[];
}

// mesa-core portability archive (raw profile documents; shape owned by
// mesa-core, so the inner sections stay loosely typed).
export interface MesaExportArchive {
  mesa_export: {
    format_version: string;
    exported_at?: string;
    mesa_core_version?: string;
    entities?: Record<string, unknown>;
    devices?: Record<string, unknown>;
    domains?: Record<string, unknown>;
    integrations?: Record<string, unknown>;
    areas?: Record<string, unknown>;
    deployment_defaults?: Record<string, unknown>;
  };
}

export interface MesaImportResult {
  imported: number;
  overwritten: number;
  skipped_existing: string[];
  invalid: Record<string, string>;
}

export interface AuditEntry {
  request_id: string;
  timestamp: string;
  access_key_id: string;
  access_key_name: string;
  method: string;
  resource: string;
  outcome: Outcome;
  client_ip: string;
  pass_through: boolean;
  payload?: string | null;
  mesa_advisory?: boolean;
  preset?: string | null;
  stale_tools_advisory?: boolean;
  /** The OAuth sign-in's app when one made the request: its claimed name and checked host. */
  oauth_app?: { name: string; host: string } | null;
  /** The provider kind and model of the Phoenix AI turn that made the request; both or neither. */
  provider?: string;
  model?: string;
}

export interface EntityInfo {
  entity_id: string;
  friendly_name: string | null;
  device_id: string | null;
  area_id: string | null;
  area_name: string | null;
  labels: { id: string; name: string }[];
}

export interface DeviceInfo {
  device_id: string;
  /** Main parent of a child device; its permission node applies to the child. */
  parent_device_id?: string | null;
  name: string;
  area_id: string | null;
  area_name: string | null;
  entities: string[];
}

export interface DomainTree {
  devices: Record<string, DeviceInfo>;
  deviceless_entities: string[];
  entity_details: Record<string, EntityInfo>;
}

export type EntityTree = Record<string, DomainTree>;

export interface IntegrationPermissionOption {
  entry_id: string;
  domain: string;
  title: string;
  device_count: number;
  deviceless_entity_count: number;
  registry_only_deviceless_count: number;
  required_domain_ids: string[];
  shared_device_count: number;
  /** The devices the entry owns. */
  device_ids: string[];
  /** The entry's live, enabled entities without a device. */
  entity_ids: string[];
}

export interface ResolutionStep {
  level: string;
  state: string;
}

export interface ResolveResult {
  entity_id: string;
  resolution_path: ResolutionStep[];
  effective: Permission;
  effective_hint: string | null;
}

export interface AccessKeyConnection {
  last_used_at: string | null;
  request_count: number;
}

export interface AccessKeyStats {
  access_key_id: string;
  access_key_name: string;
  request_count: number;
  denied_count: number;
  rate_limit_hits: number;
  last_used_at: string | null;
  status: string;
}

export interface ScopeResult {
  access_key_id: string;
  access_key_name: string;
  readable: string[];
  writable: string[];
  persona: Persona;
  capability_flags: CapabilityFlagsMap;
}

export interface CreateAccessKeyBody {
  name: string;
  expires_at?: string;
  pass_through?: boolean;
  confirm_pass_through?: boolean;
  rate_limit_requests?: number;
  rate_limit_burst?: number;
  oauth_enabled?: boolean;
}

// One app's approved OAuth sign-in to an access key.
export interface OAuthSignIn {
  id: string;
  client_id: string;
  client_name: string;
  redirect_host: string;
  created_at: string;
  created_by: string;
  last_used_at: string | null;
}

// OAuth sign-in status of one access key. window_open_until is runtime state.
export interface AccessKeyOAuthStatus {
  oauth_enabled?: boolean;
  window_open_until: string | null;
  kill_switch: boolean;
  public_url: string | null;
  max_sign_ins: number;
  sign_ins: OAuthSignIn[];
}

// Per key that allows OAuth sign-in: its signed-in apps and open window, for the key list.
export interface OAuthSummary {
  keys: Record<string, { sign_ins: number; window_open_until: string | null }>;
  kill_switch: boolean;
}

// A key an OAuth sign-in request may be approved for.
export interface OAuthEligibleKey {
  id: string;
  name: string;
  persona: Persona;
  pass_through: boolean;
  window_open_until: string;
  at_cap: boolean;
}

// An app's OAuth sign-in request waiting for an administrator.
export interface OAuthSignInRequest {
  id: string;
  client_id: string;
  client_host: string;
  client_name: string;
  verified: boolean;
  problem: string | null;
  redirect_host: string;
  loopback_only: boolean;
  created_at: string;
  expires_at: string;
  keys: OAuthEligibleKey[];
}

export interface PatchAccessKeyBody extends Partial<CapabilityFlagsMap> {
  name?: string;
  notes?: string | null;
  oauth_enabled?: boolean;
  pass_through?: boolean;
  confirm_pass_through?: boolean;
  rate_limit_requests?: number;
  rate_limit_burst?: number;
  persona?: Persona;
  use_assist_exposure?: boolean;
  announce_all_tools?: boolean;
  confirm_inline_wait_seconds?: number;
}

export interface PermissionPatchBody {
  state: NodeState;
  hint?: string | null;
}

export interface AuditQueryParams {
  limit?: number;
  offset?: number;
  access_key_id?: string;
  outcome?: string;
  ip?: string;
  method?: string;
  resource?: string;
  /** One request, exactly: Needs Attention links to its audit entry. */
  request_id?: string;
  /** ISO timestamp: only entries at or after this time. */
  since?: string;
}

export interface AuditListResponse {
  entries: AuditEntry[];
  total: number;
}

export type ApprovalStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "failed"
  | "expired"
  | "cancelled";

export interface ApprovalDiff {
  kind?: "yaml_diff" | "config_diff" | "service_preview" | "system_action";
  /** What sent this change to a person whatever its capability allows. */
  reviewed_actions?: string[];
  summary?: string;
  /** Catalog key + params for `summary`, so the panel can render it localized.
   *  Absent on older records and on any key this bundle does not know; both fall
   *  back to the stored English `summary`. Plain strings, not a key union, because
   *  they cross a version boundary. */
  summary_key?: string;
  summary_params?: Record<string, string | number>;
  /** Set when approving needs a value the administrator types (what it is for, never the value). */
  approver_input?: { name: string };
  target?: { type?: string; id?: string | null; label?: string | null };
  before?: string | null;
  after?: string | null;
  preview?: Record<string, unknown>;
}

/**
 * Result of approving several approvals in one admin action.
 *
 * Home Assistant writes are not transactional, so a batch cannot be atomic. The
 * server stops at the first failure, because the likely failures are systematic
 * (capability revoked mid-batch, kill switch, a stale hash after an earlier item
 * touched the same file) and would repeat for every remaining item. `remaining`
 * is not an error list: those approvals are untouched and still approvable.
 */
export interface BatchApproveResult {
  applied: { approval_id: string; tool_name: string | null }[];
  failed: {
    approval_id: string;
    tool_name: string | null;
    status: number;
    error: string;
    message?: string | null;
    message_key?: string;
    message_params?: Record<string, unknown>;
  } | null;
  remaining: string[];
  /** Every request that did not apply, when the batch carried on past failures (a Health plan). */
  failures?: NonNullable<BatchApproveResult["failed"]>[];
}

export interface ApprovalRecord {
  id: string;
  /** Once decided, what the agent that asked hears, word for word (single-approval reads only). */
  agent_outcome?: string;
  access_key_id: string;
  access_key_name: string;
  tool_name: string;
  cap_name: string;
  args: Record<string, unknown>;
  diff: ApprovalDiff;
  status: ApprovalStatus;
  created_at: string;
  expires_at: string;
  resolved_at: string | null;
  approved_by_user_id: string | null;
  /** The durable approval decision time, written before execution starts. */
  approved_at?: string | null;
  closure_reason: string | null;
  result: unknown | null;
  request_id: string;
  client_ip: string | null;
  /** The app whose OAuth sign-in queued the request; absent for a raw key and older records. */
  oauth_app?: { name: string; host: string } | null;
  /** Set on the fixes a Health checkup proposed in one agent turn: they are reviewed together. */
  plan_id?: string | null;
  /** Its saved action is executing right now (server-side claim). Sent on the
   *  pending list so a panel loaded mid-execution also renders it non-actionable,
   *  not only one that received the claim event. */
  in_progress?: boolean;
}

export interface ApprovalListResponse {
  approvals: ApprovalRecord[];
  total: number;
  /** Of those, approved and still running: nothing waits on an administrator. */
  in_progress?: number;
  limit: number;
  offset: number;
}

export interface ApprovalListParams {
  status?: ApprovalStatus;
  access_key_id?: string;
  limit?: number;
  offset?: number;
}

export type VersionAction = "create" | "edit" | "delete" | "rollback";
// Mirrors VERSIONED_RESOURCE_TYPES in const.py; both must change together, and a
// contract test pins the two against one fixture. A type missing here is
// mistyped at every use and can route its approvals to the wrong renderer
// (see ApprovalDiff.kind).
export type VersionResourceType =
  | "automation"
  | "script"
  | "scene"
  | "helper"
  | "dashboard"
  | "blueprint"
  | "entity"
  | "device"
  | "yaml_config"
  | "esphome_yaml"
  | "energy"
  | "file"
  | "config_entry"
  | "area"
  | "floor"
  | "label"
  | "category"
  | "statistic";

export interface VersionSummary {
  id: string;
  resource_type: VersionResourceType;
  resource_id: string;
  alias: string | null;
  action: VersionAction;
  access_key_id: string | null;
  access_key_name: string | null;
  approved_by_user_id: string | null;
  timestamp: string;
  // One-line what-changed description (older records have none), plus the
  // catalog key + params that produced it so the Changes tab can localize it.
  summary?: string | null;
  summary_key?: string | null;
  summary_params?: Record<string, string | number> | null;
  has_before: boolean;
  has_after: boolean;
}

export interface VersionRecord {
  id: string;
  resource_type: VersionResourceType;
  resource_id: string;
  alias: string | null;
  action: VersionAction;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  access_key_id: string | null;
  access_key_name: string | null;
  request_id: string | null;
  approved_by_user_id: string | null;
  timestamp: string;
  summary?: string | null;
  summary_key?: string | null;
  summary_params?: Record<string, string | number> | null;
  /** Per side, why Restore would be refused whatever the item holds now (a reason slug), or null. */
  restore_refusals?: { before?: string | null; after?: string | null };
  /** Dashboards only: per side, the active content (templates, code cards, external URLs) Restore would add back. */
  restore_active_content?: { before?: string[]; after?: string[] };
}

export interface VersionListResponse {
  resource_type: string | null;
  resource_id: string | null;
  versions: VersionSummary[];
  total: number;
}

export interface VersionRestoreResponse {
  restored: boolean;
  version_id: string;
  resource_type: string;
  resource_id: string;
}

declare global {
  namespace React.JSX {
    interface IntrinsicElements {
      "ha-card": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & {
        header?: string;
        outlined?: boolean;
      };
      "ha-switch": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & {
        checked?: boolean;
        disabled?: boolean;
      };
      "ha-icon": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & {
        icon?: string;
      };
      "ha-icon-button": React.DetailedHTMLProps<React.ButtonHTMLAttributes<HTMLElement>, HTMLElement> & {
        label?: string;
        disabled?: boolean;
      };
      "ha-circular-progress": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & {
        active?: boolean;
        size?: string;
      };
      "ha-menu-button": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement>;
      "ha-code-editor": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement>;
      "hui-card": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement>;
    }
  }
}

export interface DecisionObservation {
  reason: string;
  executed: false;
  elapsed_ms: number;
  decision: { choice: string; confidence: number; probabilities: Record<string, number>; model: string } | null;
  target_selection?: {
    proposal?: CommandRoutePreview["proposal"];
    reason: string;
    entity_id: string | null;
    decision: DecisionObservation["decision"];
    elapsed_ms: number;
  };
}
export interface DecisionSummary {
  chat_hybrid?: { evaluations: number; reasons: Record<string, number> };
  observations: number;
  reasons: Record<string, number>;
  choices: Record<string, number>;
  busy: boolean;
  mean_elapsed_ms: number | null;
  agent_chat?: { observations: number; reasons: Record<string, number>; choices: Record<string, number> };
}
export interface CommandRoutePreview {
  decision_shadow?: DecisionObservation;
  decision_observations?: DecisionSummary;
  route: "local_candidate" | "provider";
  reason: string;
  executed: false;
  elapsed_ms: number;
  proposal: { intent: string; entity_ids: string[]; brightness_pct?: number } | null;
  voice_observations: { observations: number; candidates: number; mean_elapsed_ms: number | null;
    agent_chat?: { observations: number; candidates: number; reasons: Record<string, number> } };
}

export interface RoutingSurfaceStatistics {
  since: string;
  outcomes: Record<"local" | "decision" | "provider" | "pending" | "failed" | "cancelled" | "refused", number>;
  provider_turns: number;
  decision_usage: { requests: number; reports: number; input_tokens: number; output_tokens: number };
  provider_usage: RoutingSurfaceStatistics["decision_usage"];
}
/** Voice Agent, Agent Chat, and the AI Task Evaluate action. */
export type RoutingSurface = "voice" | "chat" | "ai_task";
export type RoutingStatisticsResponse = Record<RoutingSurface, RoutingSurfaceStatistics>;

export type ConversationCoverage = "full_turn" | "partial_conversation" | "tool_exchange";
export type ConversationOutcome = "completed" | "failed" | "denied" | "pending_approval" | "cancelled"
  | "interrupted" | "unknown" | "running" | "allowed" | "invalid_request" | "not_found"
  | "rate_limited" | "not_implemented" | "no_tools" | "paused" | "partial" | "rejected" | "expired" | "approved";
export type ConversationResponseOutcome = "produced" | "unavailable" | "client_unavailable" | "failed"
  | "cancelled" | "interrupted" | "recording_stopped" | "size_limit";
export type ConversationOmission = "privacy" | "sanitization" | "size_limit";

export interface ConversationSummary {
  turns?: ConversationSummary[];
  history_missing?: boolean;
  latest_at?: string;
  id: string;
  source: string;
  started_at: string;
  updated_at: string;
  coverage: ConversationCoverage;
  status: ConversationOutcome;
  execution_status: ConversationOutcome;
  response_status: ConversationResponseOutcome;
  excerpt: string;
  prompt_attachments?: number;
  /** For a Health Checkup entry, the checkup step its model call made. */
  health_step?: string | null;
  first_tool?: string;
  finished_at?: string;
  omitted_events?: number;
  tool_count: number;
  change_count: number;
  omissions: ConversationOmission[];
}

export interface ConversationEvent {
  parent_tool_id?: string | null;
  kind: string;
  timestamp: string;
  tool_id: string | null;
  payload: unknown;
  /** A tool result as the tool read it before masking it for the model; only the administrator sees it. */
  operator_payload?: unknown;
  outcome?: ConversationOutcome;
  omission?: ConversationOmission;
}

export interface ConversationEntry extends ConversationSummary {
  prompt: unknown;
  response: unknown;
  metadata: Record<string, unknown>;
  events: ConversationEvent[];
  field_omissions?: Record<string, ConversationOmission>;
}

export interface ConversationListResponse {
  entries: ConversationSummary[];
  total: number;
  enabled: boolean;
  available: boolean;
  bytes: number;
  max_bytes?: number;
}

/** Administrator-visible dispatch metadata, never action payloads. */
export interface AttentionItem {
  id: string;
  kind: "agent" | "calendar" | "mesa" | "mesa_rename" | "calendar_storage" | "audit_storage";
  tool?: string;
  access_key_name?: string;
  started_at?: string;
  entity_id?: string;
  dispatch_result?: string;
}

// ---- Health checkup ----

export type HealthSeverity = "high" | "medium" | "low";

/** One finding of the shared Health report. */
export interface HealthFinding {
  ref: string;
  section: string;
  problem: string;
  severity: HealthSeverity;
  object_kind: string;
  object_id: string;
  name: string;
  /** The stored name, when the panel shows Home Assistant's fuller one; what Ask the Agent sends. */
  agent_name?: string;
  /** The actions a repair's description names, which look like entity IDs but are not. Panel only. */
  repair_actions?: string[];
  params: Record<string, unknown>;
  area: string | null;
  since: string | null;
  evidence: Record<string, unknown>;
  fix: { kind: string; tool: string; target: string; [key: string]: unknown } | null;
  manual: string | null;
  agent_hidden: boolean;
  affects: string[];
  /** Each affected device's id, in the order of `affects`; empty in a scan from before ids were kept. */
  affects_ids?: string[];
  status?: "fixed" | "remains" | "firmware_not_back";
  not_scanned?: boolean;
  ignored: boolean;
  ignore?: { mode: string; by: string | null; at: string | null; until: string | null };
  new: boolean;
  fixable: boolean;
  /** The verdict shown: an administrator's, else the reviewing model's. Absent when no one judged it. */
  verdict?: HealthVerdict;
  verdict_by?: "admin" | "model" | "decision" | null;
  /** The rules' severity, present only when the judged one differs. */
  rule_severity?: HealthSeverity;
  /** The reviewing model's own answer; cause indexes the scan's shared causes. */
  /** `group`: the verdict was given to a folded row of findings, so its reason speaks of all of them. */
  /** `step`: the battery step the review chose over the rule's (charge or replace). */
  triage?: { verdict?: HealthVerdict; severity?: HealthSeverity; reason?: string; cause?: number; group?: boolean; step?: string;
    /** A broken reference's replacement for each missing entity, picked by the review from the offered candidates; null when none fits. */
    replacements?: Record<string, string | null> };
}

export type HealthVerdict = "expected" | "real" | "unsure";

/** How the last scan was judged: by a chat model, a decision model, or by no model. */
export interface HealthTriage {
  by: "model" | "decision" | null;
  model?: string;
  causes?: { refs: string[]; cause: string }[];
  judged?: number;
  unjudged?: number;
  sent?: Record<string, unknown>;
}

export interface HealthCoverage {
  status: "scanned" | "off" | "skipped" | "timed_out" | "cancelled" | "failed";
  reason?: string;
  checked?: number;
  excluded?: number;
  not_checked?: number;
}

/** A scan's model-written text in one other language: each source text and its checked translation. */
export interface HealthTranslation {
  model: string;
  texts: Record<string, string>;
  /** Texts there were, and how many passed the check; the rest show as written. */
  total: number;
  kept: number;
}

export interface HealthReport {
  scan: {
    id: string;
    started_at: string;
    finished_at: string;
    started_by: string;
    cancelled: boolean;
    coverage: Record<string, HealthCoverage>;
    excluded: number;
    triage?: HealthTriage | null;
    /** What the model was sent about devices several automations drive. */
    control_review?: { model: string; judged: number; sent: { items: unknown[] } } | null;
    /** The panel language the review models wrote in; English for scans from before it was kept. */
    language?: string;
  } | null;
  /** The model-written text in the reader's language, when someone had it translated. */
  translation?: HealthTranslation | null;
  summary?: {
    text: string; sent: Record<string, unknown>; model: string;
    /** The notable findings by group; absent from a summary written as plain text. */
    items?: Partial<Record<"high" | "medium" | "noteworthy", { text: string; refs: string[] }[]>>;
  } | null;
  findings: HealthFinding[];
  resolved: { ref: string; section: string; name: string; problem: string }[];
  high?: number;
  /** Why the newest scan did not finish, kept until a scan finishes; the report is then the last finished one. */
  failure?: { reason: string; at: string; detail?: string } | null;
  /** How many chat provider accounts are set up; a scan needs one. */
  providers?: number;
  settings: HealthSettings;
}

export interface HealthScanProgress {
  id: string;
  grant_id: string;
  started_by: string;
  started_at: string;
  status?: "running" | "summarizing" | "done" | "cancelled" | "failed";
  /** Why a scan that did not finish stopped. */
  reason?: string;
  /** How far the model's review is by its steps, 0 to 100, while the status is summarizing. */
  review?: number;
  /** When the model's review started, and how many seconds the last one took (or a first guess). */
  review_started?: string;
  review_expected?: number;
  sections: Record<string, string>;
}

export interface HealthGrant {
  active: boolean;
  id: string | null;
  expires_at: string | null;
  scan: HealthScanProgress | null;
}

/** The usual sign-in places the Security Checkup remembers, per user. */
export interface HealthPlaces {
  users: { user_id: string; name: string; places: { address: string; seen: string; location?: { country?: string; network?: string; asn?: number } }[] }[];
  learned: boolean;
  forgotten?: number;
}

export interface HealthSettings {
  battery_high_days: number;
  battery_medium_days: number;
  battery_empty_level: number;
  offline_grace_minutes: number;
  automation_idle_days: number;
  database_window_days: number;
  sections: Record<string, boolean>;
  /** The Security Checkup: its sections run only while this is on. */
  security_enabled: boolean;
  /** The Health agent's provider account and model; empty means Agent Chat's own. */
  instance_id: string;
  model: string;
}

export interface HealthExclusions {
  areas: string[];
  labels: string[];
  integrations: string[];
  devices: string[];
  entities: string[];
}

/** What a pending update's finding shows before it installs, read live: notes, link and the integration's steps. */
export interface HealthUpdateNotes {
  ref: string;
  notes?: string;
  url?: string;
  messages?: Array<{ severity?: string; message?: string }>;
}

export interface HealthSeries {
  ref: string;
  /** What the history is: a battery's daily levels, a sensor's readings, a device's offline spells, or state rows per hour. */
  kind?: "battery" | "reading" | "availability" | "rate";
  empty_level?: number;
  points: { t: string; mean?: number | null; min?: number | null; max?: number | null; value?: number | null; count?: number }[];
  unit?: string | null;
  /** A sensor's physical range in its own unit, for an impossible reading. */
  limits?: { low?: number; high?: number };
  start?: string;
  end?: string;
  /** Offline spells; an end of null is a spell still going. */
  spells?: { start: string; end: string | null; counted?: boolean }[];
  projection: { t: string; level: number }[];
  replacements?: string[];
  days_to_empty?: number | null;
  status?: string;
  reason?: string | null;
}
