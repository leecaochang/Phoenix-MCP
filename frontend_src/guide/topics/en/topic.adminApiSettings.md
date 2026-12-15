---
{ "id": "topic.adminApiSettings", "title": "Settings and System Endpoints", "parent": "topic.adminApi", "order": 50, "keywords": ["settings", "configuration", "system", "wipe", "reset", "info", "version", "catalog", "translation"], "sectionKeywords": { "settings": ["PATCH", "settings object"], "settings-read": ["computed fields", "tool_routing_qualified_languages", "esphome_builder"], "settings-change": ["validation", "side effects"], "writable-settings": ["default", "range", "clamped", "kill_switch", "rule_buttons_enabled"], "api-only": ["shadow", "tool review", "observe", "advise", "local_shadow", "hybrid", "command_routing_languages", "command_routing_timeout_ms", "decision_shadow_enabled"], "wipe": ["delete everything", "factory reset", "WIPE", "wipe_core", "wipe_providers", "wipe_rules"], "confirmations": ["confirm", "confirmation"], "info": ["version", "tool count", "home_companion_reach"], "catalog": ["language", "locale", "strings", "translation"], "audit": ["request log", "audit log", "filter"], "conversations": ["Conversation Log", "transcript", "history"], "voice-pipeline": ["Assist pipeline", "voice assistant", "preferred assistant"], "ai-task": ["AI Task", "data generation", "image generation", "default entity", "image_preferred"], "routing": ["command routing", "recognition", "preview", "statistics", "request budget", "decision provider"] }, "covers": ["custom_components/phoenix_mcp/admin/settings.py", "custom_components/phoenix_mcp/access_key_store.py", "custom_components/phoenix_mcp/const.py"] }
---
Use these endpoints to read and change Phoenix's global settings, clear its data, and read its logs, version, and routing counters. Every endpoint follows the rules in the [Admin API](guide:topic.adminApi) overview.

Related: [Errors](guide:topic.adminApi#errors), [AI Provider Account Endpoints](guide:topic.adminApiProviders), [Agent Chat Endpoints](guide:topic.adminApiChat)

## Settings {#settings}

```
GET    /api/phoenix-mcp/admin/settings
PATCH  /api/phoenix-mcp/admin/settings
```

Read and change the settings behind the {{label:shell.tabSettings}} workspace. To learn what each setting does, see [{{label:workspace.general}}](guide:window.settingsGeneral), [{{label:workspace.safety}}](guide:window.settingsSafety), [{{label:workspace.logs}}](guide:window.settingsLogs), [{{label:settings.agentcliCard}}](guide:window.settingsChat), [{{label:workspace.homeAssistant}}](guide:window.settingsHome), [{{label:settings.healthLabel}}](guide:window.settingsHealth), and [{{label:workspace.aiProviders}}](guide:window.settingsProviders).

### Read settings {#settings-read}

`GET /api/phoenix-mcp/admin/settings` returns every [writable setting](guide:#writable-settings) plus these read-only fields:

- `tool_routing_qualified_languages`
- `assist_api_supported`
- `voice_agent_pipeline_supported`
- `voice_agent_pipeline_preferred`
- `voice_agent_pipeline_id`, which only the [{{label:settings.voiceCard}} assistant](guide:#voice-pipeline) endpoints set
- `ai_task_supported`
- `esphome_integration`, `esphome_builder`, and `esphome_builder_live`

### Change settings {#settings-change}

`PATCH /api/phoenix-mcp/admin/settings` takes any subset of the writable settings. No setting needs a confirmation field, not even `kill_switch`.

Phoenix checks every value before writing anything. If any value fails validation, Phoenix rejects the whole request and changes nothing.

An accepted change has these effects:

- Phoenix cancels any decision work in progress and drops routing results it hasn't used yet. A routed command still waiting for approval fails if you approve it.
- Enabling `access_key_presets_enabled` gives each key without presets a Default preset.
- Turning `kill_switch` on drops open OAuth sign-in periods and sign-ins waiting for approval. Approved sign-ins stay, paused.
- Turning `kill_switch` on also cancels a running Health scan and ends all Health access.
- Turning `kill_switch` off opens the agent routes again.
- While `kill_switch` is on, the {{label:settings.voiceCard}} only replies that it's unavailable, and {{label:settings.assistCard}} offers no tools. The {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, and {{label:settings.aiDecisionsHeading}} entities are unavailable.
- A change to a `voice_agent_`, `ai_task_`, or `ai_image_` setting applies to that feature straight away. A change to `decision_provider_id` also applies to {{label:settings.aiDecisionsHeading}}.
- `rule_buttons_enabled` and `agentcli_global` take effect on the next full page load.

The audit log records the change with each changed setting's old and new value. The response is the same as for a read.

If the {{label:settings.voiceCard}} is no longer fully set up but Home Assistant kept Phoenix's assistant, the response adds `voice_agent_pipeline_kept: true`. Home Assistant keeps it when it's the only assistant or when deleting it fails.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.unknownFields` | A field isn't writable, such as `voice_agent_pipeline_id`. `message_params` has `fields`. |
| 400 | `invalid_request` | `adminError.booleanRequired` | A boolean setting has a value other than `true` or `false`. `message_params` has `field`. |
| 400 | `invalid_request` | `adminError.valueAllowed` | `audit_flush_interval`, `audit_log_maxlen`, or a style, detail level, or routing mode setting has a value that isn't allowed. `message_params` has `field` and `values`. |
| 400 | `invalid_request` | `adminError.integerRequired` | `audit_flush_interval`, `audit_log_maxlen`, `agentcli_memory_chars`, `agentcli_max_iterations`, or `provider_catalog_refresh_hours` can't be read as an integer. `message_params` has `field`. |
| 400 | `invalid_request` | `adminError.routingLanguagesInvalid` | `command_routing_languages` isn't a list, repeats a language, or names one other than an installed Assist language, `zh-Hans`, or `zh-Hant`. |
| 400 | `invalid_request` | `adminError.conversationLimitInvalid` | A Conversation Log limit, `command_routing_timeout_ms`, `decision_timeout_ms`, or `decision_request_budget` isn't a JSON integer or is out of range. `message_params` has `field`, `min`, and `max`. |
| 400 | `invalid_request` | `adminError.accessKeyIdOrNull` | `assist_bound_access_key_id` isn't a string or `null`. `message_params` has `field`. |
| 400 | `invalid_request` | `adminError.activeAccessKeyRequired` | An access key setting doesn't name an active key. |
| 400 | `invalid_request` | `adminError.stringOrNull` | Another access key setting, or a provider, decision account, or model setting, isn't a string or `null`. `message_params` has `field`. |
| 400 | `invalid_request` | `adminError.configuredProviderRequired` | A provider setting names no existing account. `message_params` has `field`. |
| 400 | `invalid_request` | `adminError.imageProviderRequired` | `ai_image_provider_id` names an account on an endpoint with no image API, or one whose kind isn't `chatgpt`, `gemini`, `grok`, `meta`, `minimax`, `opencode`, `openrouter`, or `qwen`. |
| 400 | `invalid_request` | `adminError.decisionProviderRequired` | A decision feature was enabled with no decision account. |
| 400 | `invalid_request` | `adminError.toolRoutingUnqualified` | A tool review mode was set to `advise` for a model with no qualified language. |

### Writable settings {#writable-settings}

"Rejected" means Phoenix answers `400` to a value out of range. "Clamped" means it moves the value to the nearest limit. A "decision account" is a decision provider account, and a "conversation account" is any other account. Where a setting accepts `null`, an empty string also sets it to `null`.

| Setting | Type and range | Default | Notes |
|---|---|---|---|
| `kill_switch` | boolean | `false` | Turning it off opens the agent routes. While on, the chat route answers `503`. See [Kill switch](guide:window.settingsSafety#kill-switch). |
| `disable_all_logging` | boolean | `false` | The panel inverts this setting and labels it **{{label:settings.logEnableLabel}}**. See [{{label:workspace.logs}}](guide:window.settingsLogs#log-enable). |
| `log_allowed` | boolean | `true` | See [{{label:workspace.logs}}](guide:window.settingsLogs#log-allowed). |
| `log_denied` | boolean | `true` | See [{{label:workspace.logs}}](guide:window.settingsLogs#log-denied). |
| `log_rate_limited` | boolean | `true` | See [{{label:workspace.logs}}](guide:window.settingsLogs#log-rate-limited). |
| `log_entity_names` | boolean | `true` | See [{{label:workspace.logs}}](guide:window.settingsLogs#log-entity-ids). |
| `log_client_ip` | boolean | `true` | See [{{label:workspace.logs}}](guide:window.settingsLogs#log-client-ip). |
| `notify_on_rate_limit` | boolean | `false` | See [{{label:workspace.logs}}](guide:window.settingsLogs#notify-rate-limit). |
| `notify_on_approval` | boolean | `true` | See [{{label:workspace.logs}}](guide:window.settingsLogs#notify-approval). |
| `audit_flush_interval` | integer: 0, 5, 10, 15, 30, or 60 minutes | 15 | Rejected otherwise. A numeric string also works. See [{{label:workspace.logs}}](guide:window.settingsLogs#log-flush). |
| `audit_log_maxlen` | integer: 100, 1,000, 5,000, or 10,000 | 10,000 | Rejected otherwise. A numeric string also works. See [{{label:workspace.logs}}](guide:window.settingsLogs#log-max-entries). |
| `conversation_log_enabled` | boolean | `false` | See [{{label:workspace.logs}}](guide:window.settingsLogs#conversation-log). |
| `conversation_log_max_entries` | integer, 1 to 2,000 | 100 | Rejected. Needs a JSON integer. See [{{label:workspace.logs}}](guide:window.settingsLogs#conversation-entries). |
| `conversation_log_max_days` | integer, 1 to 365 | 7 | Rejected. Needs a JSON integer. See [{{label:workspace.logs}}](guide:window.settingsLogs#conversation-days). |
| `conversation_log_max_mb` | integer, 1 to 250 (decimal MB) | 25 | Rejected. Needs a JSON integer. See [{{label:workspace.logs}}](guide:window.settingsLogs#conversation-size). |
| `debug_capture_all` | boolean | `false` | [Phoenix MCP Pro](guide:topic.pro) only. See [{{label:workspace.logs}}](guide:window.settingsLogs#debug-capture-all). |
| `rule_buttons_enabled` | boolean | `false` | Takes effect on the next full page load. See [{{label:workspace.general}}](guide:window.settingsGeneral#inject). |
| `hide_empty_my_workspace` | boolean | `false` | See [{{label:workspace.general}}](guide:window.settingsGeneral#hide-empty-my). |
| `access_key_presets_enabled` | boolean | `false` | Enabling it gives each key without presets a Default preset. See [{{label:workspace.general}}](guide:window.settingsGeneral#presets). |
| `agentcli_global` | boolean | `true` | Takes effect on the next full page load. See [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-global). |
| `health_enabled` | boolean | `true` | Disabling it ends every administrator's Health access and stops a running scan. See [Health Checkup Endpoints](guide:topic.adminApiHealth). |
| `agentcli_memory_chars` | integer, 0 to 960,000 | 200,000 | Clamped, and a numeric string also works. See [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-memory). |
| `agentcli_max_iterations` | integer, 3 to 100 | 20 | Clamped, and a numeric string also works. See [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-steps). |
| `agentcli_conversation_style` | `direct`, `warm`, `calm_guide`, `lively`, `technical`, `explanatory`, `sarcastic`, `caveman`, `pirate`, `butler`, `shakespearean`, `drama_queen`, `grumpy_teenager`, `nature_documentary`, `starship_computer`, or `noir_detective` | `direct` | See [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style). |
| `agentcli_detail_level` | `concise`, `balanced`, or `detailed` | `concise` | See [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-detail). |
| `agentcli_home_focused` | boolean | `false` | A preference, not a security control. See [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-home-focused). |
| `agentcli_routing_mode` | `off`, `auto`, `local`, or `hybrid` | `off` | The panel sets only `off` and `auto`. `hybrid` needs a decision account. See [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-commands) and [API-only settings](guide:#api-only). |
| `agentcli_routing_shadow_enabled` | boolean | `false` | API only. See [API-only settings](guide:#api-only). |
| `voice_agent_routing_mode` | `off`, `auto`, `local_shadow`, `local`, or `hybrid` | `off` | The panel sets only `off` and `auto`. See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-commands) and [API-only settings](guide:#api-only). |
| `command_routing_languages` | list of routing language tags, no duplicates | `["en"]` | API only. An empty list pauses recognition in the modes that use it. See [API-only settings](guide:#api-only). |
| `command_routing_timeout_ms` | integer, 50 to 5,000 | 500 | API only. Rejected. Needs a JSON integer. |
| `decision_provider_id` | decision account ID or `null` | `null` | The decision account in use. Setting it also sets the default. `null` disables shadow observation, all tool review, {{label:settings.aiDecisionsHeading}}, and every `hybrid` mode. See [{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-provider). |
| `decision_provider_default_id` | decision account ID or `null` | `null` | The chosen default, kept while the decision provider is off. While a decision account is in use, setting this also switches to that account. |
| `decision_shadow_enabled` | boolean | `false` | API only. Enabling it needs a decision account. See [API-only settings](guide:#api-only). |
| `decision_timeout_ms` | integer, 250 to 30,000 | 5,000 | Rejected. Needs a JSON integer. See [{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-timeout). |
| `decision_request_budget` | integer, 0 to 100,000 per hour | 0 | 0 means no limit. Rejected. Needs a JSON integer. See [{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-request-limit). |
| `agentcli_tool_routing_mode` | `off`, `observe`, or `advise` | `off` | API only. See [API-only settings](guide:#api-only). |
| `voice_agent_tool_routing_mode` | `off`, `observe`, or `advise` | `off` | API only. See [API-only settings](guide:#api-only). |
| `ai_task_tool_routing_mode` | `off`, `observe`, or `advise` | `off` | API only. See [API-only settings](guide:#api-only). |
| `provider_catalog_refresh_enabled` | boolean | `true` | See [{{label:workspace.aiProviders}}](guide:window.settingsProviders#provider-checks). |
| `provider_catalog_refresh_hours` | integer, 6 to 720 | 24 | Clamped, and a numeric string also works. See [{{label:workspace.aiProviders}}](guide:window.settingsProviders#provider-checks-hours). |
| `assist_bound_access_key_id` | active access key ID or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#assist-access-key). |
| `voice_agent_enabled` | boolean | `false` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-enable). |
| `voice_agent_access_key_id` | active access key ID or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-access-key). |
| `voice_agent_provider_id` | conversation account ID or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-provider). |
| `voice_agent_model` | string or `null` | `null` | Phoenix doesn't check it against the provider. See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-model). |
| `voice_agent_conversation_style` | as `agentcli_conversation_style` | `direct` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-style). |
| `voice_agent_detail_level` | as `agentcli_detail_level` | `concise` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-detail). |
| `voice_agent_home_focused` | boolean | `false` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-home-focused). |
| `ai_task_enabled` | boolean | `false` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-enable). |
| `ai_task_access_key_id` | active access key ID or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-access-key). |
| `ai_task_decisions_enabled` | boolean | `false` | Needs a decision account in use. See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-decisions-enable). |
| `ai_task_decisions_access_key_id` | active access key ID or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-decisions-access-key). |
| `ai_task_provider_id` | conversation account ID or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-provider). |
| `ai_task_model` | string or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-model). |
| `ai_task_conversation_style` | as `agentcli_conversation_style` | `direct` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-style). |
| `ai_task_detail_level` | as `agentcli_detail_level` | `balanced` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-detail). |
| `ai_image_enabled` | boolean | `false` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-enable). |
| `ai_image_access_key_id` | active access key ID or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-access-key). |
| `ai_image_provider_id` | ID of a `chatgpt`, `gemini`, `grok`, `meta`, `minimax`, `opencode`, `openrouter`, or `qwen` account, or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-provider). |
| `ai_image_model` | string or `null` | `null` | See [{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-model). |

## Settings without a panel control {#api-only}

The panel has no control for these settings and values. Set them only through the API.

- `agentcli_routing_mode` `local` and `hybrid`: the panel shows either as on. `hybrid` needs a decision account.
- `voice_agent_routing_mode` `local_shadow`, `local`, and `hybrid`. The panel's `auto` value works as `hybrid` while a decision account is in use, and as `local` otherwise.
- `agentcli_routing_shadow_enabled`: while chat routing is off, runs {{label:agentchat.title}} command recognition without acting on it. Any `PATCH` that sets either routing mode to `off` or `auto` disables this.
- `command_routing_languages`: the languages for `local_shadow`, `local`, `hybrid`, and background observation, from the installed Assist sentence languages plus `zh-Hans` and `zh-Hant`. `auto` uses every installed Assist language instead.
- `command_routing_timeout_ms`: how long local recognition can take, in milliseconds.
- `decision_shadow_enabled`: sends {{label:settings.voiceCard}} commands that recognition missed to the decision provider, for observation only. It applies while `voice_agent_routing_mode` is `local` or `local_shadow`. Either routing mode set to `off` or `auto` ends it.

The three tool review modes ask the decision provider to check each tool call the model proposes, before it runs. They are `agentcli_tool_routing_mode`, `voice_agent_tool_routing_mode`, and `ai_task_tool_routing_mode`.

- `observe` and `advise` need a decision account.
- `advise` also needs a qualified language from `tool_routing_qualified_languages`. While that list is empty, Phoenix refuses `advise` with `adminError.toolRoutingUnqualified`.
- {{label:personas.home_companion.label}} keys skip tool review.

Related: [How a command is routed](guide:topic.commandRouting)

## Keeping settings at removal {#keep-settings}

```
GET /api/phoenix-mcp/admin/keep_settings
POST /api/phoenix-mcp/admin/keep_settings
DELETE /api/phoenix-mcp/admin/keep_settings
```

`POST` keeps access keys, OAuth sign-ins, and settings at the next removal of Phoenix, if it happens within a day. `DELETE` cancels the choice, and `GET` returns it.

```json
{"confirm": "KEEP", "providers": true}
```

| Field | Type | Notes |
|---|---|---|
| `confirm` | string | Required. Exactly `"KEEP"`. |
| `providers` | boolean | Required. `true` keeps AI and decision provider accounts with their API keys. |

All three answer with the current choice:

```json
{"active": true, "providers": true, "expires_at": "2026-12-16T09:30:00+00:00"}
```

Without a choice, `active` is `false` and the other two fields are `null`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.keepConfirmationRequired` | `confirm` isn't exactly `"KEEP"`. |
| 400 | `invalid_request` | `adminError.keepProvidersInvalid` | `providers` is missing or isn't a boolean. |
| 500 | `internal_error` | `adminError.keepNotSaved` | Phoenix couldn't save the choice, so removal would still delete everything. |

Related: [Changing Phoenix Editions](guide:topic.pro#change-editions)

## Wiping data {#wipe}

```
DELETE /api/phoenix-mcp/admin/wipe
```

Deletes Phoenix's data, by scope. This can't be undone.

```json
{"confirm": "WIPE", "wipe_core": true, "wipe_providers": true, "wipe_rules": false}
```

| Field | Type | Notes |
|---|---|---|
| `confirm` | string | Required. Exactly `"WIPE"`. |
| `wipe_core` | boolean | Default `true`. |
| `wipe_providers` | boolean | Default `true`. |
| `wipe_rules` | boolean | Default `false`. |

A missing flag, or one that isn't a boolean, uses its default. So `{"confirm": "WIPE"}` alone wipes core data and provider accounts.

`wipe_core` clears:

- Access keys, archived keys, entity hints, and every setting, which goes back to its default.
- Every OAuth sign-in, with open sign-in periods and sign-ins waiting for approval.
- Every approval, pending or ended. Phoenix dismisses the notifications of the pending ones and reports them resolved.
- The audit log, the Conversation Log, version history, and the agent writes with an unknown outcome that {{label:attention.title}} lists.
- Routing statistics, the decision request count, the card catalog cache, and routing clarifications.
- Rate limit counts, request counters, and notification markers.
- Per-key sensors and expiry timers. Phoenix also puts back any integration log level an agent changed for a limited time.
- {{label:settings.healthLabel}} data: reports, settings, exclusions, ignored findings, verdicts, Health access, and {{label:health.placesTitle}}. A running scan stops.
- The Phoenix Assist pipeline, unless it's Home Assistant's only one.
- The choice to [keep settings](guide:#keep-settings).

Afterward, Phoenix applies the restored defaults, for example to the {{label:settings.voiceCard}}, to {{label:settings.aiTaskCard}}, and to what it adds to Home Assistant's pages. If the agent routes were off, Phoenix opens them.

`wipe_providers` clears every conversation and decision account with their API keys, along with the settings that use them. Those are the provider and model of the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, and {{label:settings.aiImageCard}}, plus the decision account in use and its default. {{label:settings.aiDecisionsHeading}}, shadow observation, tool review, and every `hybrid` mode are disabled too.

`wipe_rules` deletes every guardrail. The starter guardrails don't come back, so no guardrail applies afterward. It also repairs a guardrails file that Phoenix can't read.

No flag clears configuration recovery records, the calendar write journal, or dashboard resource records. To remove a resolved recovery record, use [Review and delete](guide:topic.adminApiApprovals#recovery-review).

The response is `204` with no body.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.wipeConfirmationRequired` | `confirm` isn't exactly `"WIPE"`. |
| 409 | `conflict` | `adminError.approvalWipeInProgress` | An approval is running. Wait for it to finish. Only with `wipe_core`. |
| 409 | `conflict` | `adminError.approvalWipeExecutionUncertain` | An approval might have applied without reporting back. Check its result first. Only with `wipe_core`. |
| 500 | `internal_error` | `adminError.wipeIncomplete` | Phoenix couldn't delete some of the selected data but deleted the rest. The Home Assistant log names what is left. |
| 503 | `service_unavailable` | `adminError.rulesSaveFailed` | Phoenix couldn't save the change. Only with `wipe_rules`. |

Related: [Safety settings](guide:window.settingsSafety#data-management)

### Confirmation fields {#confirmations}

Four routes on this page ask for a confirmation in the body. The settings PATCH asks for none.

| Route | Body |
|---|---|
| [Keep settings at removal](guide:#keep-settings) | `{"confirm": "KEEP"}` plus `providers` |
| [Wipe data](guide:#wipe) | `{"confirm": "WIPE"}` plus optional scope flags |
| [Clear the Conversation Log](guide:#clear-conversations) | Exactly `{"confirm": true}` |
| [Reset routing statistics](guide:#reset-statistics) | Exactly `{"surface": "voice", "confirm": true}`, or `"chat"` or `"ai_task"` |

## Version and tools {#info}

```
GET    /api/phoenix-mcp/admin/info
```

Returns Phoenix's version and what it offers agents.

| Field | Notes |
|---|---|
| `version` | Phoenix's version. |
| `min_ha_version` | The oldest Home Assistant version Phoenix supports. |
| `edition` | `marketplace` or `pro`: which edition is running. |
| `github_url` | The repository URL of the running edition. |
| `marketplace_url`, `pro_url` | The repository URLs of the `marketplace` and `pro` editions. |
| `tool_count` | `total`, `native`, and `additional`, counted from the full tool catalog, whatever is enabled. |
| `home_companion_reach` | `control_domains`, `read_domains`, and `sensor_classes` for {{label:personas.home_companion.label}} keys. |

## Panel strings {#catalog}

```
GET    /api/phoenix-mcp/admin/catalog/{language}
```

Returns the panel's strings for one language. It answers while Phoenix is still starting, unlike every other endpoint.

The response is `{"language": "<code>", "resources": {...}}`, with flat dotted keys. Phoenix picks the closest language it ships, then falls back to English. An unknown language answers English with `"language": "en"`. Strings that aren't translated, or whose placeholders don't match, come back in English.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.catalogNotFound` | Phoenix found neither the requested catalog nor the English one. |

## Audit log {#audit}

```
GET    /api/phoenix-mcp/admin/audit
```

Pages through the audit log, newest first. It holds agent requests, approval decisions, and administrator changes.

| Field | Type | Notes |
|---|---|---|
| `limit` | integer | Default 100, at most 500. |
| `offset` | integer | See [Request bodies](guide:topic.adminApi#bodies). |
| `access_key_id` | string | Exact match. |
| `outcome` | string | Exact match: `allowed`, `denied`, `not_found`, `rate_limited`, `not_implemented`, `invalid_request`, `pending_approval`, `cancelled`, or `unknown`. |
| `ip` | string | Part of the client address. |
| `method` | string | Part of the method, any case. |
| `resource` | string | Part of the resource, any case. |
| `request_id` | string | Exact match. |
| `since` | string | An ISO time. A time without a zone counts as local time. |

The response has `entries` and `total`. Each entry has `request_id`, `timestamp`, `access_key_id`, `access_key_name`, `method`, `resource`, `outcome`, `client_ip`, and `pass_through`.

An entry might also have `payload`, `preset`, `stale_tools_advisory`, `ha_user_id`, and `originating_access_key_id`. An entry that an earlier version of Phoenix wrote might also have `mesa_advisory`, which Phoenix no longer sets.

Entries for requests from an OAuth sign-in also have `oauth_app`, with that sign-in's `name` and `host`.

Entries for requests from one of Phoenix's AI models also have `provider` and `model`: the provider type and the model used.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badPagination`, `adminError.paginationNonNegative` | `limit` or `offset` isn't a whole number of 0 or more. |
| 400 | `invalid_request` | `adminError.sinceTimestampInvalid` | `since` isn't a valid time. |
| 400 | `invalid_request` | `adminError.outcomeFilterUnknown` | `outcome` isn't one of the `outcome` values in the field table, or is empty. `message_params` has `value`. |

Related: [{{label:shell.tabAudit}}](guide:window.auditLog), [Log records](guide:topic.logRecords)

## Conversation Log {#conversations}

```
GET    /api/phoenix-mcp/admin/conversations
DELETE /api/phoenix-mcp/admin/conversations
GET    /api/phoenix-mcp/admin/conversations/{entry_id}
```

Read and clear the recorded conversations. Enable recording with `conversation_log_enabled`.

Related: [Conversation Log](guide:window.conversationLog)

### List conversations {#list-conversations}

`GET /api/phoenix-mcp/admin/conversations`

| Field | Type | Notes |
|---|---|---|
| `limit` | integer | Default 25, at most 100. |
| `offset` | integer | See [Request bodies](guide:topic.adminApi#bodies). |
| `search` | string | Matches recorded content, ignoring case. Phoenix uses only the first 512 characters. |
| `source` | string | `mcp`, `agentcli`, `assist`, `voice`, `ai_task`, `ai_image`, `home_companion`, or `health`. Phoenix uses only the first 64 characters. |
| `outcome` | string | A status value, such as `completed`, `failed`, `denied`, `pending_approval`, `cancelled`, `interrupted`, `unknown`, or `running`. `failed` and `denied` also match turns with mixed results. Phoenix uses only the first 64 characters. |
| `since` | string | An ISO time. A time without a zone counts as local time. |
| `grouped` | string | Set to `true` for grouped rows. |
| `request_id` | string | Only the conversation that holds this audit request ID. Phoenix uses only the first 128 characters. |

The response has `entries`, `total`, `enabled`, `available`, `bytes`, and `max_bytes`. Entries are newest first.

Each entry has `id`, `source`, `started_at`, `updated_at`, `finished_at`, `coverage`, `status`, and `execution_status`. It also has `response_status`, `tool_count`, `change_count`, `omissions`, `omitted_events`, `first_tool`, `excerpt`, `prompt_attachments`, and `health_step`.

Grouped entries also have `latest_at`. {{label:agentchat.title}} threads add `turns`, oldest first, and `history_missing`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badPagination`, `adminError.paginationNonNegative` | `limit` or `offset` isn't a whole number of 0 or more. |
| 400 | `invalid_request` | `adminError.sinceTimestampInvalid` | `since` isn't a valid time. |

### Open a conversation {#open-conversation}

`GET /api/phoenix-mcp/admin/conversations/{entry_id}` returns the full stored record, with its events and the reasons anything was left out.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.conversationNotFound` | No conversation has this ID, or it has expired. |

### Clear the Conversation Log {#clear-conversations}

`DELETE /api/phoenix-mcp/admin/conversations` takes exactly `{"confirm": true}` and answers `{"cleared": true}`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.conversationClearConfirm` | The body isn't exactly `{"confirm": true}`. |
| 503 | `service_unavailable` | `adminError.conversationStorageUnavailable` | The log was cleared in memory, but saving failed. Try again. |

## {{label:settings.voiceCard}} assistant {#voice-pipeline}

```
POST   /api/phoenix-mcp/admin/voice_agent/pipeline
DELETE /api/phoenix-mcp/admin/voice_agent/pipeline
POST   /api/phoenix-mcp/admin/voice_agent/pipeline/preferred
DELETE /api/phoenix-mcp/admin/voice_agent/pipeline/preferred
```

Create and remove a Home Assistant assistant that uses the Phoenix {{label:settings.voiceCard}}, and choose whether it's the preferred one.

Related: [Home Assistant settings](guide:window.settingsHome#voice-assistant)

### Create the assistant {#create-pipeline}

`POST /api/phoenix-mcp/admin/voice_agent/pipeline`

| Field | Type | Notes |
|---|---|---|
| `preferred` | boolean | Optional. Default `true`. Makes the assistant Home Assistant's preferred one. |

First, enable the {{label:settings.voiceCard}} and set its access key, provider, and model. If Phoenix's assistant still exists, Phoenix reuses it.

The response has `pipeline_id`, `name`, and `preferred`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.booleanRequired` | `preferred` isn't a boolean. |
| 404 | `not_found` | `adminError.setupMissing` | Phoenix isn't set up. |
| 400 | `invalid_request` | `adminError.assistPipelineUnavailable` | Home Assistant has no assistant support. |
| 400 | `invalid_request` | `adminError.voiceAgentNotConfigured` | The {{label:settings.voiceCard}} isn't fully set up and enabled. |
| 400 | `invalid_request` | `adminError.assistPipelineFailed` | Creating the assistant failed. |

### Remove the assistant {#remove-pipeline}

`DELETE /api/phoenix-mcp/admin/voice_agent/pipeline` moves the preference to another assistant if needed, then deletes Phoenix's. The response has `ok: true` and `kept`.

`kept` is `true` when Home Assistant still has the assistant, because it's the only one or deleting it failed.

### Preferred assistant {#preferred-pipeline}

`POST` makes Phoenix's assistant the preferred one, and `DELETE` stops it being preferred but keeps it. Neither takes a body, and both answer with `pipeline_id` and `preferred`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.assistPipelineUnavailable` | Home Assistant has no assistant support. |
| 400 | `invalid_request` | `adminError.assistantSetupFirst` | There's no Phoenix assistant yet. |
| 400 | `invalid_request` | `adminError.assistantOnlyOneStaysPreferred` | Phoenix's is the only assistant, so it stays preferred. |
| 400 | `invalid_request` | `adminError.assistantPreferredFailed` | Saving the preference failed. |

## Default entities {#ai-task}

```
GET    /api/phoenix-mcp/admin/ai_task/preferred
POST   /api/phoenix-mcp/admin/ai_task/preferred
DELETE /api/phoenix-mcp/admin/ai_task/preferred
GET    /api/phoenix-mcp/admin/ai_task/evaluate_preferred
POST   /api/phoenix-mcp/admin/ai_task/evaluate_preferred
DELETE /api/phoenix-mcp/admin/ai_task/evaluate_preferred
GET    /api/phoenix-mcp/admin/ai_task/image_preferred
POST   /api/phoenix-mcp/admin/ai_task/image_preferred
DELETE /api/phoenix-mcp/admin/ai_task/image_preferred
```

Read and set Home Assistant's default data generation entity. `POST` makes Phoenix's {{label:settings.aiTaskCard}} entity the default, replacing any other. If the default is Phoenix's, `DELETE` clears it. Otherwise it leaves the default alone.

The `preferred` endpoints answer with these fields:

| Field | Notes |
|---|---|
| `supported` | Whether Home Assistant's AI Task integration is available. |
| `entity_id` | Phoenix's {{label:settings.aiTaskCard}} entity, or `null` until {{label:settings.aiTaskCard}} is fully set up. |
| `gen_data_entity_id` | The current default entity. |
| `gen_data_name` | The current default's name. |
| `is_preferred` | Whether Phoenix's entity is the default. |

The `evaluate_preferred` endpoints do the same for Home Assistant's default {{label:settings.aiDecisionsHeading}} entity. They answer with `entity_id`, `evaluate_entity_id`, `evaluate_name`, and `is_preferred`.

The `image_preferred` endpoints do the same for Home Assistant's default image generation entity. They answer with `entity_id`, `gen_image_entity_id`, `gen_image_name`, and `is_preferred`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.setupMissing` | Phoenix isn't set up. |
| 400 | `invalid_request` | `adminError.aiTaskNotConfigured` | `POST` to `preferred` only. Phoenix's {{label:settings.aiTaskCard}} isn't fully set up and enabled. |
| 400 | `invalid_request` | `adminError.aiDecisionsNotConfigured` | `POST` to `evaluate_preferred` only. Phoenix's {{label:settings.aiDecisionsHeading}} entity is off or has no access key. |
| 400 | `invalid_request` | `adminError.aiImageNotConfigured` | `POST` to `image_preferred` only. Phoenix's {{label:settings.aiImageCard}} isn't fully set up and enabled. |
| 400 | `invalid_request` | `adminError.aiTaskPreferencesUnavailable` | `POST` only. Home Assistant has nowhere to save the default. |
| 400 | `invalid_request` | `adminError.aiTaskPreferredFailed` | `POST` to `preferred` only. Saving the default failed. |

Related: [{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task-default), [{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image-default)

## Command routing {#routing}

```
GET    /api/phoenix-mcp/admin/command-routing/preview
POST   /api/phoenix-mcp/admin/command-routing/preview
GET    /api/phoenix-mcp/admin/command-routing/statistics
DELETE /api/phoenix-mcp/admin/command-routing/statistics
```

Test how Phoenix would route a sentence, and read the routing counters and totals.

Related: [How a command is routed](guide:topic.commandRouting), [Reading routing statistics](guide:topic.routingStatistics)

### Live counters {#routing-counters}

`GET /api/phoenix-mcp/admin/command-routing/preview` returns live counters. Except for `request_budget`, they start again from zero when Phoenix restarts.

| Field | Notes |
|---|---|
| `observations`, `candidates`, `reasons`, `mean_elapsed_ms`, `agent_chat` | Voice recognition counters. |
| `decision_shadow` | Decision counters: `observations`, `reasons`, `choices`, `busy`, `requests`, `tool_routing`, `mean_elapsed_ms`, `hybrid`, `chat_hybrid`, and `agent_chat`. |
| `request_budget` | `limit`, `used`, `remaining` (`null` when unlimited), `reset_at`, and `available`. `reset_at` is in Unix seconds, at the start of the next UTC hour. |

### Test a sentence {#routing-preview}

`POST /api/phoenix-mcp/admin/command-routing/preview` shows how Phoenix would route one sentence, without running it. It doesn't add to the observation counters.

| Field | Type | Notes |
|---|---|---|
| `access_key_id` | string | Required. An active access key. |
| `sentence` | string | Required. Not blank, at most 512 characters. |
| `language` | string | Default `en`. Any installed Assist language, including regional and Chinese script variants. |
| `decision` | boolean | Also asks the decision provider. |
| `targets` | boolean | Needs `decision`. |
| `batch` | boolean | Needs `decision` and `targets`, and no `messages`. |
| `numeric` | boolean | Needs `batch`. |
| `messages` | list | Earlier turns, for history review. Needs `decision` and no `targets`. |
| `references` | boolean | Needs `messages`. |

Phoenix refuses any other field. With `decision`, a test can send requests to the decision provider, and each one counts against `decision_request_budget`.

The response has `route` (`local_candidate` or `provider`), `reason`, `proposal`, `executed: false`, `elapsed_ms`, `voice_observations`, and `decision_observations`. Depending on the options, it also has `decision_shadow`, `batch_review`, or `context_review`.

If the key or the settings change during the test, the result is `route: provider` with `reason: authority_changed`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.routingPreviewInvalid` | A field is missing, too long, of the wrong type, not allowed, or in a combination that isn't allowed. |
| 400 | `invalid_request` | `adminError.activeAccessKeyRequired` | `access_key_id` doesn't name an active key. |

### Routing statistics {#routing-statistics}

`GET /api/phoenix-mcp/admin/command-routing/statistics` returns saved totals, kept across restarts. The response has `voice`, `chat`, and `ai_task` (the Evaluate action), each with:

- `since`
- `outcomes`: `local`, `decision`, `provider`, `pending`, `failed`, `cancelled`, and `refused`
- `provider_turns`
- `decision_usage` and `provider_usage`, each with `requests`, `reports`, `input_tokens`, and `output_tokens`

For `ai_task`, `decision` is an answer and `refused` is a refusal.

### Reset statistics {#reset-statistics}

`DELETE /api/phoenix-mcp/admin/command-routing/statistics` resets one surface's totals:

```json
{"surface": "voice", "confirm": true}
```

Set `surface` to `voice`, `chat`, or `ai_task`. The response shows every surface after the reset. Resetting doesn't change the decision request count.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.routingStatisticsResetInvalid` | The body isn't exactly a valid `surface` with `confirm: true`. |
