---
{"id": "topic.adminApiProviders", "title": "AI Provider Account Endpoints", "parent": "topic.adminApi", "order": 35, "keywords": ["provider", "AI provider", "account", "model"], "sectionKeywords": {"providers": ["provider account", "instance", "instance_id"], "provider-kinds": ["Anthropic", "OpenAI", "Claude", "ChatGPT", "Gemini", "Ollama", "OpenRouter", "Infron", "Microsoft Azure", "Qwen", "TypeSafe", "JEV", "decision provider", "endpoint_id", "region"], "setup-fields": ["api_key", "base_url", "endpoint_id", "API key"], "list-providers": ["provider_types", "purpose", "capabilities"], "change-provider": ["automatic model", "auto", "model_mode", "tool_loading"], "refresh-models": ["refresh", "capabilities"], "probe-model": ["probe", "options", "effort", "vision"], "check-setup": ["probe", "test connection"]}}
---
Manage the accounts Phoenix uses to reach AI providers, from your own code. Every endpoint follows the rules in the [Admin API](guide:topic.adminApi) overview.

Related: [AI provider settings](guide:window.settingsProviders), [Agent Chat Endpoints](guide:topic.adminApiChat), [Errors](guide:topic.adminApi#errors)

## Provider accounts {#providers}

```
GET    /api/phoenix-mcp/admin/agentcli/providers
POST   /api/phoenix-mcp/admin/agentcli/providers
PATCH  /api/phoenix-mcp/admin/agentcli/providers/{instance_id}
DELETE /api/phoenix-mcp/admin/agentcli/providers/{instance_id}
GET    /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/models
POST   /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/refresh
POST   /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/probe
POST   /api/phoenix-mcp/admin/agentcli/probe
```

Conversation accounts serve {{label:agentchat.title}}, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, and {{label:settings.aiImageCard}}. Decision accounts serve the decision provider.

### Provider kinds {#provider-kinds}

Every account has a `kind`. If a kind has endpoints, it also takes an `endpoint_id`, and the first `endpoint_id` value listed is the default.

| Kind | Purpose | Setup fields |
|---|---|---|
| `claude` (Anthropic) | conversation | `api_key` |
| `deepseek` | conversation | `api_key` |
| `chatgpt` (OpenAI) | conversation | `api_key`, `endpoint_id`: `global`, `us`, `eu`, `ae`, `au`, `ca`, `jp`, `in`, `sg`, `kr`, `gb` |
| `gemini` | conversation | `api_key` |
| `grok` | conversation | `api_key`, `endpoint_id`: `global`, `us` |
| `groq` | conversation | `api_key` |
| `kimi` | conversation | `api_key`, `endpoint_id`: `global`, `china` |
| `meta` | conversation | `api_key` |
| `minimax` | conversation | `api_key`, `endpoint_id`: `global`, `china` |
| `mistral` | conversation | `api_key`, `endpoint_id`: `global`, `eu`, `us` |
| `nvidia` | conversation | `api_key` |
| `mimo` (Xiaomi MiMo) | conversation | `api_key`, `endpoint_id`: `payg`, `token_plan`, `token_plan_sgp`, `token_plan_ams` |
| `tencent` (Tencent Cloud TokenHub) | conversation | `api_key`, `endpoint_id`: `singapore`, `guangzhou`, `silicon_valley` |
| `opencode` | conversation | `api_key`, `endpoint_id`: `console`, `zen` |
| `ollama_cloud` | conversation | `api_key` |
| `ollama` (local) | conversation | `base_url` |
| `local_openai` (local OpenAI-compatible server) | conversation | `base_url`, optional `api_key` |
| `openrouter` | conversation | `api_key` |
| `infron` | conversation | `api_key` |
| `together` | conversation | `api_key` |
| `cerebras` | conversation | `api_key` |
| `cloudflare` (Cloudflare Workers AI) | conversation | `account_id`, `api_key` |
| `azure` (Microsoft Azure) | conversation | `base_url`, `api_key` |
| `bedrock` (Amazon Bedrock) | conversation | `api_key`, `endpoint_id`: an AWS Region code the account form lists, such as `us-east-1` (the default), `us-west-2`, or `eu-central-1` |
| `fireworks` | conversation | `api_key` |
| `qwen` | conversation | `api_key`, `base_url` |
| `zai` | conversation | `api_key`, `endpoint_id`: `standard`, `coding`, `china` |
| `typesafe` (TypeSafe) | decision | `api_key`, `model` |
| `opencode_decision` (OpenCode) | decision | `api_key`, `model`: `jev-1.13`, `jev-1.14`, `gemini-decision-1`, `gemini-decision-2`, `gpt-6-luna-decision` |
| `gemini_decision` (Google) | decision | `api_key`, `model`: `gemini-decision-1`, `gemini-decision-2` |
| `cloudflare_decision` (Cloudflare) | decision | `account_id`, `api_key`, `model`: `clef-flash`, `clef`, `clef-2`, `clef-omni` |
| `openai_decision` (OpenAI) | decision | `api_key`, `model`: `gpt-6-luna` |
| `local_decision` (Local) | decision | `base_url`, `api_key` (optional), `model`: a decision model the server lists |
| `azure_decision` (Microsoft) | decision | `base_url`, `api_key`, `model`: a deployment of a Microsoft Decision model |
| `perplexity_decision` (Perplexity) | decision | `api_key`, `model`: `pplx-decider-v1.3`, `pplx-decider-flash-v1.3` |
| `liquid_decision` (Liquid) | decision | `api_key`, `model`: a decision model Liquid lists, such as `d1.3` |
| `nvidia_decision` (NVIDIA) | decision | `api_key`, `model`: a decision model NVIDIA lists, such as `nvidia/nemotron-3.5-decision-8b` |
| `openrouter_decision` (OpenRouter) | decision | `api_key`, `model`: a decision model OpenRouter lists, such as `google/gemini-decision-2` |

### Setup fields {#setup-fields}

Adding an account and checking a setup take the same body.

| Field | Type | Notes |
|---|---|---|
| `kind` | string | Required. One of the kinds in [Provider kinds](guide:#provider-kinds). |
| `api_key` | string | Required for every kind except `ollama`, `local_openai`, and `local_decision`. At most 4,096 characters, with no control characters. Phoenix never returns it. |
| `base_url` | string | Required for `ollama`, `local_openai`, `local_decision`, `qwen`, `azure`, and `azure_decision`. Every other kind uses a fixed endpoint and ignores this field. |
| `endpoint_id` | string | Only for kinds with endpoints. Leave it out for the default. |
| `account_id` | string | Required for `cloudflare` and `cloudflare_decision`: the 32-character Cloudflare account ID. Phoenix builds the endpoint from it. |
| `model` | string | Optional for conversation kinds. Leave it empty to follow the provider automatically. Required for decision kinds: at most 200 characters, and in the provider's current list. For `typesafe`, a fixed version such as `jev-1.16.0` also works. |

Some kinds treat `base_url` differently:

- Only `ollama`, `local_openai`, and `local_decision` can use a private address.
- For `local_openai` and `local_decision`, Phoenix adds `/v1` to an address without a path.
- For `azure` and `azure_decision`, Phoenix keeps only the host, which must be an HTTPS address ending in `.services.ai.azure.com`, `.openai.azure.com`, or `.cognitiveservices.azure.com`.

### List accounts {#list-providers}

`GET /api/phoenix-mcp/admin/agentcli/providers`

| Field | Type | Notes |
|---|---|---|
| `purpose` | query string | `conversation` (default) or `decision`. Any other value returns empty lists, not an error. |

The response has `instances`, the accounts, and `provider_types`, the setup forms. `instances` is sorted by `name`, and `provider_types` by `label`.

Each entry in `provider_types` has `kind`, `label`, and `fields`, and might have `label_key`. Each field has `id`, `type` (`secret`, `url`, `text`, or `choice`), `label_key`, and `required`.

A field might also have `placeholder` and `choices`. Each choice has `value` and `label`, and might have `label_key` and `note_key`.

Each account in `instances` has these fields. The API key is never among them.

| Field | Notes |
|---|---|
| `id` | The account's ID, used as `{instance_id}`. |
| `kind` | The provider kind. |
| `name` | Set by Phoenix. When one kind has several accounts, each name includes a part that tells them apart. A `local_openai` account's name also includes its server software when Phoenix recognizes it. |
| `model` | The model a request uses now. |
| `model_mode` | `fixed` or `auto`. Decision accounts are always `fixed`. |
| `model_replaced_from` | A chosen model the provider has retired, or `null`. |
| `models_checked_at` | When Phoenix last read the model list. |
| `base_url` | As set up. |
| `endpoint_id` | As set up. |
| `tool_loading` | `auto` (default), `always`, or `never`. |
| `decision_threshold` | Decision accounts only. How sure an answer must be before the account acts. |
| `decision_threshold_source` | Decision accounts only. `set` when you chose the threshold, `tested` when it's the value Phoenix measured for the model, or `untested` when it's the general default of 0.90. |
| `capabilities` | Per model: what the provider declares, what a probe found, and options the provider refused in the last 30 days. |
| `capabilities_checked_at` | When Phoenix last checked capabilities. |

### Add an account {#add-provider}

`POST /api/phoenix-mcp/admin/agentcli/providers` takes the [setup fields](guide:#setup-fields).

For a conversation kind, Phoenix runs the provider's credential check. A decision kind's `model` must be in the provider's list, except that `typesafe` also accepts a fixed version such as `jev-1.16.0`. For `typesafe`, `azure_decision`, and `liquid_decision`, Phoenix checks the key while it reads that list.

For `local_decision`, Phoenix also asks the model one or two short test questions. For these kinds, Phoenix sends one small decision request, which costs a few tokens:

- `opencode_decision`
- `gemini_decision`
- `cloudflare_decision`
- `openai_decision`
- `perplexity_decision`
- `nvidia_decision`

For `openrouter_decision`, Phoenix reads OpenRouter's key endpoint instead, which costs nothing.

If the check passes, Phoenix stores the account and tries to read its model list and declared capabilities.

The response is `201` with `{"instance": {...}}`, holding the account fields listed under [List accounts](guide:#list-providers).

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.providerUnknown` | `kind` isn't a known kind. |
| 400 | `invalid_request` | `adminError.providerApiKeyRequired` | `api_key` is missing. |
| 400 | `invalid_request` | `adminError.providerApiKeyInvalid` | `api_key` isn't a string, is over 4,096 characters, or has a control character. |
| 400 | `invalid_request` | `adminError.providerEndpointInvalid` | `endpoint_id` isn't one of the kind's values. |
| 400 | `invalid_request` | `adminError.providerAccountIdInvalid` | `account_id` isn't 32 hexadecimal characters. |
| 400 | `invalid_request` | `adminError.ollamaUrlRequired`, `adminError.providerServerUrlRequired`, `adminError.providerBaseUrlRequired` | A required `base_url` is missing. |
| 400 | `invalid_request` | `adminError.providerUrlInvalid`, `adminError.providerUrlScheme`, `adminError.providerRemoteUrlScheme`, `adminError.providerUrlHostRequired`, `adminError.providerUrlCredentialsForbidden`, `adminError.providerUrlFragmentForbidden`, `adminError.providerUrlAddressForbidden`, `adminError.providerUrlResolutionForbidden`, `adminError.providerRemoteUrlAddressForbidden`, `adminError.providerRemoteUrlResolutionForbidden`, `adminError.providerRemoteUrlResolutionFailed`, `adminError.providerAzureEndpointInvalid` | `base_url` isn't an acceptable URL, has a query, or uses an invalid port. |
| 400 | `invalid_request` | `adminError.providerKeyRejected`, `adminError.providerHttpStatus`, `adminError.providerNamedHttpStatus`, `adminError.providerUnreachable`, `adminError.providerOllamaUnreachable`, `adminError.providerOllamaCloudUnreachable`, `adminError.providerLocalServerUnreachable`, `adminError.providerMimoKeyRouteMismatch`, `adminError.providerQwenWrongEndpoint`, `adminError.providerFireworksInactive`, `adminError.providerSettingsInvalid`, `adminError.providerConnectionFailed` | The credential check failed: the provider rejected the key, answered with an HTTP error, or couldn't be reached, or the setup doesn't fit the provider. `adminError.providerConnectionFailed` covers any other failure and comes with a `detail`. |
| 400 | `invalid_request` | `adminError.providerModelRequired` | A decision kind has no `model`. |
| 400 | `invalid_request` | `adminError.providerModelNotListed` | The model isn't in the provider's list and isn't a fixed version that TypeSafe documents. |
| 400 | `invalid_request` | `adminError.decisionProviderRateLimited`, `adminError.decisionProviderTimeout`, `adminError.decisionProviderUnreachable`, `adminError.decisionProviderUnreadable`, `adminError.providerKeyRejected`, `adminError.decisionProviderCheckFailed` | The decision provider check failed: rate limited, timed out, unreachable, unreadable, key rejected, or another failure. |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | An account with this setup already exists. |

### Change the model {#change-provider}

`PATCH /api/phoenix-mcp/admin/agentcli/providers/{instance_id}`

| Field | Type | Notes |
|---|---|---|
| `model` | string | The model to use. Conversation accounts accept any model ID. Decision accounts need a model the provider lists now. For `typesafe`, a fixed version such as `jev-1.16.0` also works. |
| `auto` | boolean | `true` follows the provider's model automatically. Decision accounts refuse it. |
| `tool_loading` | string | `auto`, `always`, or `never`: how the account's turns get the access key's tools. Decision accounts refuse it. |
| `decision_threshold` | number | Decision accounts only: how sure an answer must be before the account acts, from 0.70 to 1.00 in hundredths. Send it alone. Send `null` to clear it and return the account to its default. |

Send `model` or `auto: true`, not both. `tool_loading` can come alone or with either. With `auto: true`, Phoenix reads the model list straight away, so the response shows the model it picked.

The response is `200` with `{"instance": {"id": ..., "model": ..., "model_mode": ...}}`, not the full account. If you send only `tool_loading`, `instance` holds `id` and `tool_loading`. If you send `decision_threshold`, it holds `id` and `decision_threshold`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.unknownFields` | The body has fields other than `model`, `auto`, `tool_loading`, and `decision_threshold`. |
| 400 | `invalid_request` | `adminError.toolLoadingInvalid` | `tool_loading` isn't `auto`, `always`, or `never`. |
| 400 | `invalid_request` | `adminError.toolLoadingDecision` | `tool_loading` went to a decision account, which uses no tools. |
| 400 | `invalid_request` | `adminError.decisionThresholdInvalid` | `decision_threshold` isn't a number from 0.70 to 1.00 in hundredths. |
| 400 | `invalid_request` | `adminError.decisionThresholdAlone` | `decision_threshold` came with other fields. |
| 400 | `invalid_request` | `adminError.decisionThresholdConversation` | `decision_threshold` went to a conversation account. |
| 400 | `invalid_request` | `adminError.booleanRequired` | `auto` isn't a boolean. |
| 400 | `invalid_request` | `adminError.providerModelOrAuto` | Both `model` and `auto: true` were sent. |
| 400 | `invalid_request` | `adminError.providerModelRequired` | Neither was sent. |
| 400 | `invalid_request` | `adminError.decisionModelRequired` | `auto: true` went to a decision account, which needs a specific model. |
| 400 | `invalid_request` | `adminError.providerModelNotListed` and the decision provider errors under [Add an account](guide:#add-provider) | A decision account's model isn't listed and isn't a fixed version that TypeSafe documents. Or the decision provider check failed. |
| 409 | `conflict` | `adminError.providerAccountChanged` | The decision account changed during the check. Read it again and retry. |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | Another `local_decision` account on the same server already uses this model. |
| 404 | `not_found` | `adminError.providerAccountNotFound` | No account has this ID. |

### Remove an account {#remove-provider}

`DELETE /api/phoenix-mcp/admin/agentcli/providers/{instance_id}` takes no body. It removes the account and clears these settings if they point at it:

- The {{label:settings.voiceCard}}'s provider and model, with the Phoenix Assist pipeline
- {{label:settings.aiTaskCard}}'s provider and model, with its entity
- {{label:settings.aiImageCard}}'s provider and model, with its entity
- For the active decision account: `decision_provider_id`, `decision_shadow_enabled`, and `ai_task_decisions_enabled`
- Also for that account, the tool review modes: `agentcli_tool_routing_mode`, `voice_agent_tool_routing_mode`, and `ai_task_tool_routing_mode`
- Also for that account: any `hybrid` routing mode (set to `off`), and `agentcli_routing_shadow_enabled` with it

The {{label:settings.healthLabel}} settings keep the ID of a removed account, but scans ignore an account that no longer exists.

If you remove the default decision account, another decision account becomes the default. The response is `200` with `{"deleted": "<instance_id>"}`, even for an ID that doesn't exist.

Related: [Settings and System Endpoints](guide:topic.adminApiSettings#settings)

### List models {#list-models}

`GET /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/models` asks the provider for its models once. The response is `{"models": [...]}`.

With `?purpose=image`, it lists the account's image generation models instead. For `chatgpt`, it returns the GPT Image models plus the chat models OpenAI documents for its Responses image tool.

For `minimax`, it returns Phoenix's own list of MiniMax image models. For `qwen`, it does the same if Qwen's list has no image models. For `opencode`, it returns the Console's image models on the routes Phoenix supports.

Only `chatgpt`, `gemini`, `grok`, `meta`, `minimax`, `opencode`, `openrouter`, and `qwen` accounts can list image models. Any other kind returns an empty list. So does an account on an endpoint with no image API, or a request that fails.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured` | No account has this ID. |
| 400 | `invalid_request` | `adminError.providerConnectionFailedNoDetail` | A decision provider can't be reached. |

### Refresh models and capabilities {#refresh-models}

`POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/refresh` takes no body. It reads the model list and the declared capabilities again and stores them. Phoenix keeps the effort levels and temperature limits an options check found, unless the provider now declares them.

A refresh sends no completion requests, so a hosted provider charges nothing. For `ollama` and `ollama_cloud`, it sends one request per model. For `local_decision`, it asks the account's model one or two short test questions.

The response has `models`, `capabilities`, `declared` (whether the provider reports capabilities at all), and `checked_at`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured`, `adminError.providerAccountNotFound` | No account has this ID. |
| 400 | `invalid_request` | `adminError.providerConnectionFailedNoDetail` | A decision provider can't be reached. |

### Check the model's options {#probe-model}

`POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/probe` asks the provider which options a model accepts. This spends credit. With no body it checks the account's selected model. A body of `{"model": "..."}` checks another model from the account's list instead, and leaves the account's model as it is.

Phoenix sends up to 17 short completions, plus one image check if image support is unknown. The result overrides the declared capabilities.

The response has `model`, `probed`, `calls`, `checked_at`, `effort_checkable`, `answered`, `vision_checked`, and `thinking`. `answered` is `false` when the provider declined every question. `thinking` is `switch`, `always`, or `none` when a `local_openai` model's thinking was checked, and `null` otherwise.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured`, `adminError.providerAccountNotFound` | No account has this ID, or it's a decision account. |
| 400 | `invalid_request` | `adminError.providerChooseModel` | The account has no model selected. |
| 400 | `invalid_request` | `adminError.unknownFields` | The body has fields other than `model`. |
| 400 | `invalid_request` | `adminError.providerModelNotListed` | The body names a model that isn't in the account's list. |

### Check a setup {#check-setup}

`POST /api/phoenix-mcp/admin/agentcli/probe` takes the [setup fields](guide:#setup-fields), checks them, and lists the models. It stores nothing.

A setup or connection failure still answers `200`, with the failure in the body:

```json
{ "ok": false, "error": "English description.", "message_key": "adminError.providerConnectionFailedNoDetail", "models": [] }
```

On success the body is `{"ok": true, "models": [...]}`. When the text came from the provider, a failure carries `message_passthrough: true` instead of `message_key`. `message_params` appears only when the message has values.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.providerUnknown` | `kind` isn't a known kind. |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | An account with this setup already exists. |
