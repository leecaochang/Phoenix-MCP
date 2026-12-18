---
{ "id": "topic.adminApiProviders", "title": "AI 提供商账户端点", "parent": "topic.adminApi", "order": 35, "keywords": ["提供商", "AI 提供商", "账户", "模型"], "sectionKeywords": { "providers": ["提供商账户", "实例", "instance_id"], "provider-kinds": ["Anthropic", "OpenAI", "Claude", "ChatGPT", "Gemini", "Ollama", "OpenRouter", "Infron", "Microsoft Azure", "Qwen", "TypeSafe", "JEV", "决策提供商", "endpoint_id", "区域"], "setup-fields": ["api_key", "base_url", "endpoint_id", "API 密钥"], "list-providers": ["provider_types", "purpose", "capabilities"], "change-provider": ["自动模型", "auto", "model_mode"], "refresh-models": ["刷新", "能力"], "probe-model": ["探测", "选项", "努力", "视觉"], "check-setup": ["探测", "测试连接"] } }
---
从您自己的代码管理 Phoenix 用来访问 AI 提供商的账户。每个端点都遵循[管理 API](guide:topic.adminApi)概述中的规则。

相关：[AI 提供商设置](guide:window.settingsProviders)、[{{label:agentchat.title}} 端点](guide:topic.adminApiChat)、[错误](guide:topic.adminApi#errors)

## 提供商账户 {#providers}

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

对话账户服务{{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}。决策账户服务决策提供商。

### 提供商类型 {#provider-kinds}

每个账户都有一个 `kind`。如果某种类型带端点，它还接受 `endpoint_id`，列出的第一个 `endpoint_id` 值是默认值。

| 类型 | 用途 | 设置字段 |
|---|---|---|
| `claude`（Anthropic） | 对话 | `api_key` |
| `deepseek` | 对话 | `api_key` |
| `chatgpt`（OpenAI） | 对话 | `api_key`、`endpoint_id`：`global`、`us`、`eu`、`ae`、`au`、`ca`、`jp`、`in`、`sg`、`kr`、`gb` |
| `gemini` | 对话 | `api_key` |
| `grok` | 对话 | `api_key`、`endpoint_id`：`global`、`us` |
| `groq` | 对话 | `api_key` |
| `kimi` | 对话 | `api_key`、`endpoint_id`：`global`、`china` |
| `meta` | 对话 | `api_key` |
| `minimax` | 对话 | `api_key`、`endpoint_id`：`global`、`china` |
| `mistral` | 对话 | `api_key`、`endpoint_id`：`global`、`eu`、`us` |
| `nvidia` | 对话 | `api_key` |
| `mimo`（Xiaomi MiMo） | 对话 | `api_key`、`endpoint_id`：`payg`、`token_plan`、`token_plan_sgp`、`token_plan_ams` |
| `tencent`（Tencent Cloud TokenHub） | 对话 | `api_key`、`endpoint_id`：`singapore`、`guangzhou`、`silicon_valley` |
| `opencode` | 对话 | `api_key`、`endpoint_id`：`console`、`zen` |
| `ollama_cloud` | 对话 | `api_key` |
| `ollama`（本地） | 对话 | `base_url` |
| `local_openai`（本地 OpenAI 兼容服务器） | 对话 | `base_url`、可选的 `api_key` |
| `openrouter` | 对话 | `api_key` |
| `infron` | 对话 | `api_key` |
| `together` | 对话 | `api_key` |
| `cerebras` | 对话 | `api_key` |
| `cloudflare`（Cloudflare Workers AI） | 对话 | `account_id`、`api_key` |
| `azure`（Microsoft Azure） | 对话 | `base_url`、`api_key` |
| `bedrock`（Amazon Bedrock） | 对话 | `api_key`、`endpoint_id`：账户表单列出的 AWS 区域代码，例如 `us-east-1`（默认）、`us-west-2` 或 `eu-central-1` |
| `fireworks` | 对话 | `api_key` |
| `qwen` | 对话 | `api_key`、`base_url` |
| `zai` | 对话 | `api_key`、`endpoint_id`：`standard`、`coding`、`china` |
| `typesafe`（TypeSafe） | 决策 | `api_key`、`model` |
| `opencode_decision`（OpenCode） | 决策 | `api_key`、`model`：`jev-1.13`、`jev-1.14`、`gemini-decision-1`、`gemini-decision-2`、`gpt-6-luna-decision` |
| `gemini_decision`（Google） | 决策 | `api_key`、`model`：`gemini-decision-1`、`gemini-decision-2` |
| `cloudflare_decision`（Cloudflare） | 决策 | `account_id`、`api_key`、`model`：`clef-flash`、`clef`、`clef-2`、`clef-omni` |
| `openai_decision`（OpenAI） | 决策 | `api_key`、`model`：`gpt-6-luna` |
| `local_decision`（本地） | 决策 | `base_url`、`api_key`（可选）、`model`：服务器列出的决策模型 |
| `azure_decision`（Microsoft） | 决策 | `base_url`、`api_key`、`model`：Microsoft Decision 模型的部署 |
| `perplexity_decision`（Perplexity） | 决策 | `api_key`、`model`：`pplx-decider-v1.3`、`pplx-decider-flash-v1.3` |
| `liquid_decision`（Liquid） | 决策 | `api_key`、`model`：Liquid 列出的决策模型，例如 `d1.3` |
| `nvidia_decision`（NVIDIA） | 决策 | `api_key`、`model`：NVIDIA 列出的决策模型，例如 `nvidia/nemotron-3.5-decision-8b` |
| `openrouter_decision`（OpenRouter） | 决策 | `api_key`、`model`：OpenRouter 列出的决策模型，例如 `google/gemini-decision-2` |

### 设置字段 {#setup-fields}

添加账户和检查设置接受相同的正文。

| 字段 | 类型 | 说明 |
|---|---|---|
| `kind` | string | 必填。[提供商类型](guide:#provider-kinds)中的类型之一。 |
| `api_key` | string | 除 `ollama`、`local_openai` 和 `local_decision` 外每种类型都必填。最多 4096 个字符，不能包含控制字符。Phoenix 绝不返回它。 |
| `base_url` | string | `ollama`、`local_openai`、`local_decision`、`qwen`、`azure` 和 `azure_decision` 必填。其他每种类型都使用固定端点，并忽略此字段。 |
| `endpoint_id` | string | 仅用于带端点的类型。省略它表示默认值。 |
| `account_id` | string | `cloudflare` 和 `cloudflare_decision` 必填：32 个字符的 Cloudflare 账户 ID。Phoenix 用它构建端点。 |
| `model` | string | 对话类型可选；留空表示自动跟随提供商。决策类型必填：最多 200 个字符，且必须在提供商当前列表中。对于 `typesafe`，`jev-1.16.0` 这样的固定版本也可以。 |

有些类型对 `base_url` 的处理不同：

- 只有 `ollama`、`local_openai` 和 `local_decision` 可以使用私有地址。
- 对于 `local_openai` 和 `local_decision`，地址没有路径时 Phoenix 会加上 `/v1`。
- 对于 `azure` 和 `azure_decision`，Phoenix 只保留主机名，它必须是以 `.services.ai.azure.com`、`.openai.azure.com` 或 `.cognitiveservices.azure.com` 结尾的 HTTPS 地址。

### 列出账户 {#list-providers}

`GET /api/phoenix-mcp/admin/agentcli/providers`

| 字段 | 类型 | 说明 |
|---|---|---|
| `purpose` | query string | `conversation`（默认）或 `decision`。其他任何值返回空列表，而不是错误。 |

响应包含 `instances`（账户）和 `provider_types`（设置表单）。`instances` 按 `name` 排序，`provider_types` 按 `label` 排序。

`provider_types` 中的每个条目有 `kind`、`label` 和 `fields`，还可能有 `label_key`。每个字段有 `id`、`type`（`secret`、`url`、`text` 或 `choice`）、`label_key` 和 `required`。字段还可能包含 `placeholder` 和 `choices`。每个选择有 `value` 和 `label`，还可能有 `label_key` 和 `note_key`。

`instances` 中的每个账户有这些字段。API 密钥绝不在其中。

| 字段 | 说明 |
|---|---|
| `id` | 账户的 ID，用作 `{instance_id}`。 |
| `kind` | 提供商类型。 |
| `name` | 由 Phoenix 设置。当一种类型有多个账户时，每个名称都包含用于区分它们的部分。如果 Phoenix 识别出 `local_openai` 账户的服务器软件，其名称还会包含该软件。 |
| `model` | 请求现在使用的模型。 |
| `model_mode` | `fixed` 或 `auto`。决策账户始终为 `fixed`。 |
| `model_replaced_from` | 提供商已停用的所选模型，或 `null`。 |
| `models_checked_at` | Phoenix 上次读取模型列表的时间。 |
| `base_url` | 按设置时的值。 |
| `endpoint_id` | 按设置时的值。 |
| `tool_loading` | `auto`（默认）、`always` 或 `never`。 |
| `decision_threshold` | 仅限决策账户。账户执行前回答必须达到的确定程度。 |
| `decision_threshold_source` | 仅限决策账户。`set` 表示阈值由您设置，`tested` 表示它是 Phoenix 为该模型测得的值，`untested` 表示它是通用默认值 0.90。 |
| `capabilities` | 按模型：提供商声明的、探测发现的，以及提供商在过去 30 天拒绝的选项。 |
| `capabilities_checked_at` | Phoenix 上次检查能力的时间。 |

### 添加账户 {#add-provider}

`POST /api/phoenix-mcp/admin/agentcli/providers` 接受[设置字段](guide:#setup-fields)。

对于对话类型，Phoenix 会运行提供商的凭据检查。决策类型的 `model` 必须在提供商的列表中，但 `typesafe` 也接受 `jev-1.16.0` 这样的固定版本。对于 `typesafe`、`azure_decision` 和 `liquid_decision`，Phoenix 在读取该列表时会检查密钥。

对于 `local_decision`，Phoenix 还会向模型提一两个简短的测试问题。对于这些类型，Phoenix 会发送一个小的决策请求，这会花费少量 Token：

- `opencode_decision`
- `gemini_decision`
- `cloudflare_decision`
- `openai_decision`
- `perplexity_decision`
- `nvidia_decision`

对于 `openrouter_decision`，Phoenix 改为读取 OpenRouter 的密钥端点，这不产生任何费用。

如果通过，Phoenix 会存储账户，并尝试读取其模型列表和声明的能力。

响应为 `201`，包含 `{"instance": {...}}`，保存[列出账户](guide:#list-providers)下列出的账户字段。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.providerUnknown` | `kind` 不是已知类型。 |
| 400 | `invalid_request` | `adminError.providerApiKeyRequired` | 缺少 `api_key`。 |
| 400 | `invalid_request` | `adminError.providerApiKeyInvalid` | `api_key` 不是字符串、超过 4,096 个字符，或含有控制字符。 |
| 400 | `invalid_request` | `adminError.providerEndpointInvalid` | `endpoint_id` 不是该类型的值之一。 |
| 400 | `invalid_request` | `adminError.providerAccountIdInvalid` | `account_id` 不是 32 个十六进制字符。 |
| 400 | `invalid_request` | `adminError.ollamaUrlRequired`、`adminError.providerServerUrlRequired`、`adminError.providerBaseUrlRequired` | 缺少必需的 `base_url`。 |
| 400 | `invalid_request` | `adminError.providerUrlInvalid`、`adminError.providerUrlScheme`、`adminError.providerRemoteUrlScheme`、`adminError.providerUrlHostRequired`、`adminError.providerUrlCredentialsForbidden`、`adminError.providerUrlFragmentForbidden`、`adminError.providerUrlAddressForbidden`、`adminError.providerUrlResolutionForbidden`、`adminError.providerRemoteUrlAddressForbidden`、`adminError.providerRemoteUrlResolutionForbidden`、`adminError.providerRemoteUrlResolutionFailed`、`adminError.providerAzureEndpointInvalid` | `base_url` 不是可接受的 URL、带有查询或使用了无效端口。 |
| 400 | `invalid_request` | `adminError.providerKeyRejected`、`adminError.providerHttpStatus`、`adminError.providerNamedHttpStatus`、`adminError.providerUnreachable`、`adminError.providerOllamaUnreachable`、`adminError.providerOllamaCloudUnreachable`、`adminError.providerLocalServerUnreachable`、`adminError.providerMimoKeyRouteMismatch`、`adminError.providerQwenWrongEndpoint`、`adminError.providerFireworksInactive`、`adminError.providerSettingsInvalid`、`adminError.providerConnectionFailed` | 凭据检查失败：提供商拒绝了密钥、返回了 HTTP 错误或无法访问，或设置不适合该提供商。`adminError.providerConnectionFailed` 涵盖其他任何失败，并带有 `detail`。 |
| 400 | `invalid_request` | `adminError.providerModelRequired` | 决策类型没有 `model`。 |
| 400 | `invalid_request` | `adminError.providerModelNotListed` | 模型不在提供商的列表中，也不是 TypeSafe 文档列出的固定版本。 |
| 400 | `invalid_request` | `adminError.decisionProviderRateLimited`、`adminError.decisionProviderTimeout`、`adminError.decisionProviderUnreachable`、`adminError.decisionProviderUnreadable`、`adminError.providerKeyRejected`、`adminError.decisionProviderCheckFailed` | 决策提供商检查失败：速率受限、超时、无法访问、无法读取、密钥被拒绝或其他失败。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 已有相同设置的账户存在。 |

### 更改模型 {#change-provider}

`PATCH /api/phoenix-mcp/admin/agentcli/providers/{instance_id}`

| 字段 | 类型 | 说明 |
|---|---|---|
| `model` | string | 要使用的模型。对话账户接受任何模型 ID。决策账户需要提供商当前列出的模型。对于 `typesafe`，`jev-1.16.0` 这样的固定版本也可以。 |
| `auto` | boolean | `true` 会自动跟随提供商的模型。决策账户拒绝此项。 |
| `tool_loading` | string | `auto`、`always` 或 `never`：账户的对话轮次如何获得访问密钥的工具。决策账户拒绝此项。 |
| `decision_threshold` | number | 仅限决策账户：账户执行前回答必须达到的确定程度，0.70 到 1.00，精确到百分位。请单独发送。发送 `null` 可清除它，让账户回到默认值。 |

发送 `model` 或 `auto: true`，不要同时发送。`tool_loading` 可以单独发送，也可以与其中任一项一起发送。使用 `auto: true` 时，Phoenix 会立即读取模型列表，因此响应会显示它选择的模型。

响应为 `200`，仅包含 `{"instance": {"id": ..., "model": ..., "model_mode": ...}}`，而不是完整账户。只发送 `tool_loading` 时，响应为 `{"instance": {"id": ..., "tool_loading": ...}}`；发送 `decision_threshold` 时为 `{"instance": {"id": ..., "decision_threshold": ...}}`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.unknownFields` | 正文包含 `model`、`auto`、`tool_loading` 和 `decision_threshold` 以外的字段。 |
| 400 | `invalid_request` | `adminError.toolLoadingInvalid` | `tool_loading` 不是 `auto`、`always` 或 `never`。 |
| 400 | `invalid_request` | `adminError.toolLoadingDecision` | `tool_loading` 发送给了决策账户，而决策账户不使用工具。 |
| 400 | `invalid_request` | `adminError.decisionThresholdInvalid` | `decision_threshold` 不是 0.70 到 1.00 之间精确到百分位的数字。 |
| 400 | `invalid_request` | `adminError.decisionThresholdAlone` | `decision_threshold` 与其他字段一起发送。 |
| 400 | `invalid_request` | `adminError.decisionThresholdConversation` | `decision_threshold` 发送给了对话账户。 |
| 400 | `invalid_request` | `adminError.booleanRequired` | `auto` 不是布尔值。 |
| 400 | `invalid_request` | `adminError.providerModelOrAuto` | `model` 和 `auto: true` 同时发送。 |
| 400 | `invalid_request` | `adminError.providerModelRequired` | 两者都没有发送。 |
| 400 | `invalid_request` | `adminError.decisionModelRequired` | `auto: true` 发给了决策账户，而决策账户需要具体模型。 |
| 400 | `invalid_request` | `adminError.providerModelNotListed` 以及[添加账户](guide:#add-provider)下的决策提供商错误 | 决策账户的模型既未列出，也不是 TypeSafe 文档列出的固定版本。或者决策提供商检查失败。 |
| 409 | `conflict` | `adminError.providerAccountChanged` | 决策账户在检查期间发生了变化。请重新读取并重试。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 同一服务器上的另一个 `local_decision` 账户已在使用此模型。 |
| 404 | `not_found` | `adminError.providerAccountNotFound` | 没有账户具有此 ID。 |

### 移除账户 {#remove-provider}

`DELETE /api/phoenix-mcp/admin/agentcli/providers/{instance_id}` 不接受正文。它会移除账户。以下设置如果指向该账户，也会被清除：

- {{label:settings.voiceCard}}的提供商和模型，以及 Phoenix 的语音助手管道
- {{label:settings.aiTaskCard}}的提供商和模型，以及其实体
- {{label:settings.aiImageCard}}的提供商和模型，以及其实体
- 当前决策账户的 `decision_provider_id`、`decision_shadow_enabled`、`ai_task_decisions_enabled`
- 同样针对该账户：工具审核模式 `agentcli_tool_routing_mode`、`voice_agent_tool_routing_mode` 和 `ai_task_tool_routing_mode`
- 同样针对该账户：任何 `hybrid` 路由模式（设为 `off`），以及随之禁用的 `agentcli_routing_shadow_enabled`

{{label:settings.healthLabel}}设置会保留已移除账户的 ID，但扫描会忽略不再存在的账户。

如果您移除默认决策账户，另一个决策账户会成为默认。响应为 `200`，包含 `{"deleted": "<instance_id>"}`，即使 ID 不存在也是如此。

相关：[设置与系统端点](guide:topic.adminApiSettings#settings)

### 列出模型 {#list-models}

`GET /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/models` 向提供商请求一次其模型。响应为 `{"models": [...]}`。

使用 `?purpose=image` 时，它改为列出账户的图像生成模型。对于 `chatgpt`，它返回 GPT Image 模型，以及 OpenAI 文档注明支持其 Responses 图像工具的聊天模型。

对于 `minimax`，它返回 Phoenix 自己的 MiniMax 图像模型列表。对于 `qwen`，如果 Qwen 的列表中没有图像模型，也是如此。对于 `opencode`，它返回 Console 在 Phoenix 支持的路由上的图像模型。


只有 `chatgpt`、`gemini`、`grok`、`meta`、`minimax`、`opencode`、`openrouter` 和 `qwen` 账户可以列出图像模型。其他类型的账户、位于没有图像 API 的端点上的账户返回空列表，请求失败时也是如此。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured` | 没有账户具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerConnectionFailedNoDetail` | 无法访问决策提供商。 |

### 刷新模型和能力 {#refresh-models}

`POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/refresh` 不接受正文。它会重新读取模型列表和声明的能力并存储它们。选项检查得出的努力级别和温度限制会继续保留，除非提供商现在声明了它们。

刷新不发送补全请求，因此托管提供商不会收费。对于 `ollama` 和 `ollama_cloud`，它会为每个模型发送一个请求。对于 `local_decision`，它会向账户的模型提一两个简短的测试问题。

响应包含 `models`、`capabilities`、`declared`（提供商是否报告能力）和 `checked_at`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured`、`adminError.providerAccountNotFound` | 没有账户具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerConnectionFailedNoDetail` | 无法访问决策提供商。 |

### 检查模型选项 {#probe-model}

`POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/probe` 会询问提供商某个模型接受哪些选项。这会消耗额度。不带正文时检查账户所选的模型。正文为 `{"model": "..."}` 时改为检查账户模型列表中的另一个模型，账户自己的模型保持不变。

Phoenix 最多发送 17 个非常简短的补全，并在图像支持未知时额外发送一次图像检查。结果会覆盖声明的能力。

响应包含 `model`、`probed`、`calls`、`checked_at`、`effort_checkable`、`answered`、`vision_checked` 和 `thinking`。当提供商拒绝了每个问题时，`answered` 为 `false`。检查了 `local_openai` 模型的思考时，`thinking` 为 `switch`、`always` 或 `none`，否则为 `null`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured`、`adminError.providerAccountNotFound` | 没有账户具有此 ID，或它是决策账户。 |
| 400 | `invalid_request` | `adminError.providerChooseModel` | 账户没有选择模型。 |
| 400 | `invalid_request` | `adminError.unknownFields` | 正文包含 `model` 以外的字段。 |
| 400 | `invalid_request` | `adminError.providerModelNotListed` | 正文指定的模型不在账户的模型列表中。 |

### 检查设置 {#check-setup}

`POST /api/phoenix-mcp/admin/agentcli/probe` 接受[设置字段](guide:#setup-fields)，检查它们并列出模型。它不存储任何内容。

设置或连接失败仍会返回 `200`，失败内容在正文中：

```json
{ "ok": false, "error": "English description.", "message_key": "adminError.providerConnectionFailedNoDetail", "models": [] }
```

成功时正文为 `{"ok": true, "models": [...]}`。当文本来自提供商时，失败会携带 `message_passthrough: true` 而不是 `message_key`。`message_params` 仅在消息有值时出现。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.providerUnknown` | `kind` 不是已知类型。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 已有相同设置的账户存在。 |
