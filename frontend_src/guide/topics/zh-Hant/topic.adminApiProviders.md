---
{ "id": "topic.adminApiProviders", "title": "AI 提供者帳戶端點", "parent": "topic.adminApi", "order": 35, "keywords": ["提供者", "AI 提供者", "帳戶", "模型"], "sectionKeywords": { "providers": ["提供者帳戶", "執行個體", "instance_id"], "provider-kinds": ["Anthropic", "OpenAI", "Claude", "ChatGPT", "Gemini", "Ollama", "OpenRouter", "Infron", "Microsoft Azure", "Qwen", "TypeSafe", "JEV", "決策提供者", "endpoint_id", "區域"], "setup-fields": ["api_key", "base_url", "endpoint_id", "API 金鑰"], "list-providers": ["provider_types", "purpose", "capabilities"], "change-provider": ["自動模型", "auto", "model_mode"], "refresh-models": ["重新整理", "能力"], "probe-model": ["探測", "選項", "努力", "視覺"], "check-setup": ["探測", "測試連線"] } }
---
從您自己的程式碼管理 Phoenix 用來存取 AI 提供者的帳戶。每個端點都遵循[管理 API](guide:topic.adminApi)總覽中的規則。

相關：[AI 提供者設定](guide:window.settingsProviders)、[Agent Chat 端點](guide:topic.adminApiChat)、[錯誤](guide:topic.adminApi#errors)

## 提供者帳戶 {#providers}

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

對話帳戶供 {{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}使用。決策帳戶供決策提供者使用。

### 提供者類型 {#provider-kinds}

每個帳戶都有一個 `kind`。如果某種類型帶端點，它還接受 `endpoint_id`，列出的第一個 `endpoint_id` 值是預設值。

| 類型 | 用途 | 設定欄位 |
|---|---|---|
| `claude`（Anthropic） | 對話 | `api_key` |
| `deepseek` | 對話 | `api_key` |
| `chatgpt`（OpenAI） | 對話 | `api_key`、`endpoint_id`：`global`、`us`、`eu`、`ae`、`au`、`ca`、`jp`、`in`、`sg`、`kr`、`gb` |
| `gemini` | 對話 | `api_key` |
| `grok` | 對話 | `api_key`、`endpoint_id`：`global`、`us` |
| `groq` | 對話 | `api_key` |
| `kimi` | 對話 | `api_key`、`endpoint_id`：`global`、`china` |
| `meta` | 對話 | `api_key` |
| `minimax` | 對話 | `api_key`、`endpoint_id`：`global`、`china` |
| `mistral` | 對話 | `api_key`、`endpoint_id`：`global`、`eu`、`us` |
| `nvidia` | 對話 | `api_key` |
| `mimo`（Xiaomi MiMo） | 對話 | `api_key`、`endpoint_id`：`payg`、`token_plan`、`token_plan_sgp`、`token_plan_ams` |
| `tencent`（Tencent Cloud TokenHub） | 對話 | `api_key`、`endpoint_id`：`singapore`、`guangzhou`、`silicon_valley` |
| `opencode` | 對話 | `api_key`、`endpoint_id`：`console`、`zen` |
| `ollama_cloud` | 對話 | `api_key` |
| `ollama`（本機） | 對話 | `base_url` |
| `local_openai`（本機 OpenAI 相容伺服器） | 對話 | `base_url`、選填的 `api_key` |
| `openrouter` | 對話 | `api_key` |
| `infron` | 對話 | `api_key` |
| `together` | 對話 | `api_key` |
| `cerebras` | 對話 | `api_key` |
| `cloudflare`（Cloudflare Workers AI） | 對話 | `account_id`、`api_key` |
| `azure`（Microsoft Azure） | 對話 | `base_url`、`api_key` |
| `bedrock`（Amazon Bedrock） | 對話 | `api_key`、`endpoint_id`：帳戶表單列出的 AWS 區域代碼，例如 `us-east-1`（預設）、`us-west-2` 或 `eu-central-1` |
| `fireworks` | 對話 | `api_key` |
| `qwen` | 對話 | `api_key`、`base_url` |
| `zai` | 對話 | `api_key`、`endpoint_id`：`standard`、`coding`、`china` |
| `typesafe`（TypeSafe） | 決策 | `api_key`、`model` |
| `opencode_decision`（OpenCode） | 決策 | `api_key`、`model`：`jev-1.13`、`jev-1.14`、`gemini-decision-1`、`gemini-decision-2`、`gpt-6-luna-decision` |
| `gemini_decision`（Google） | 決策 | `api_key`、`model`：`gemini-decision-1`、`gemini-decision-2` |
| `cloudflare_decision`（Cloudflare） | 決策 | `account_id`、`api_key`、`model`：`clef-flash`、`clef`、`clef-2`、`clef-omni` |
| `openai_decision`（OpenAI） | 決策 | `api_key`、`model`：`gpt-6-luna` |
| `local_decision`（本機） | 決策 | `base_url`、`api_key`（選填）、`model`：伺服器列出的決策模型 |
| `azure_decision`（Microsoft） | 決策 | `base_url`、`api_key`、`model`：Microsoft Decision 模型的部署 |
| `perplexity_decision`（Perplexity） | 決策 | `api_key`、`model`：`pplx-decider-v1.3`、`pplx-decider-flash-v1.3` |
| `liquid_decision`（Liquid） | 決策 | `api_key`、`model`：Liquid 列出的決策模型，例如 `d1.3` |
| `nvidia_decision`（NVIDIA） | 決策 | `api_key`、`model`：NVIDIA 列出的決策模型，例如 `nvidia/nemotron-3.5-decision-8b` |
| `openrouter_decision`（OpenRouter） | 決策 | `api_key`、`model`：OpenRouter 列出的決策模型，例如 `google/gemini-decision-2` |

### 設定欄位 {#setup-fields}

新增帳戶和檢查設定接受相同的本文。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `kind` | string | 必填。[提供者類型](guide:#provider-kinds)中的類型之一。 |
| `api_key` | string | 除 `ollama`、`local_openai` 和 `local_decision` 外每種類型都必填。最多 4,096 個字元，不能包含控制字元。Phoenix 絕不傳回它。 |
| `base_url` | string | `ollama`、`local_openai`、`local_decision`、`qwen`、`azure` 和 `azure_decision` 必填。其他每種類型都使用固定端點，並忽略此欄位。 |
| `endpoint_id` | string | 僅用於帶端點的類型。省略它表示預設值。 |
| `account_id` | string | `cloudflare` 和 `cloudflare_decision` 必填：32 個字元的 Cloudflare 帳戶 ID。Phoenix 用它建構端點。 |
| `model` | string | 對話類型選填；留空表示自動跟隨提供者。決策類型必填：最多 200 個字元，且必須在提供者目前的清單中。對於 `typesafe`，`jev-1.16.0` 這樣的固定版本也可以。 |

有些類型對 `base_url` 的處理不同：

- 只有 `ollama`、`local_openai` 和 `local_decision` 可以使用私有位址。
- 對於 `local_openai` 和 `local_decision`，位址沒有路徑時 Phoenix 會加上 `/v1`。
- 對於 `azure` 和 `azure_decision`，Phoenix 只保留主機名稱，它必須是以 `.services.ai.azure.com`、`.openai.azure.com` 或 `.cognitiveservices.azure.com` 結尾的 HTTPS 位址。

### 列出帳戶 {#list-providers}

`GET /api/phoenix-mcp/admin/agentcli/providers`

| 欄位 | 類型 | 說明 |
|---|---|---|
| `purpose` | query string | `conversation`（預設）或 `decision`。其他任何值傳回空清單，而不是錯誤。 |

回應包含 `instances`（帳戶）和 `provider_types`（設定表單）。`instances` 依 `name` 排序，`provider_types` 依 `label` 排序。

`provider_types` 中的每個條目有 `kind`、`label` 和 `fields`，還可能有 `label_key`。每個欄位有 `id`、`type`（`secret`、`url`、`text` 或 `choice`）、`label_key` 和 `required`。

欄位還可能有 `placeholder` 和 `choices`。每個選擇有 `value` 和 `label`，還可能有 `label_key` 和 `note_key`。

`instances` 中的每個帳戶有這些欄位。API 金鑰絕不在其中。

| 欄位 | 說明 |
|---|---|
| `id` | 帳戶的 ID，用作 `{instance_id}`。 |
| `kind` | 提供者類型。 |
| `name` | 由 Phoenix 設定。當一種類型有多個帳戶時，每個名稱都包含用來區分它們的部分。如果 Phoenix 辨識出 `local_openai` 帳戶的伺服器軟體，其名稱還會包含該軟體。 |
| `model` | 請求現在使用的模型。 |
| `model_mode` | `fixed` 或 `auto`。決策帳戶一律為 `fixed`。 |
| `model_replaced_from` | 提供者已停用的所選模型，或 `null`。 |
| `models_checked_at` | Phoenix 上次讀取模型清單的時間。 |
| `base_url` | 與設定時相同。 |
| `endpoint_id` | 與設定時相同。 |
| `tool_loading` | `auto`（預設）、`always` 或 `never`。 |
| `decision_threshold` | 僅限決策帳戶。帳戶執行前回答必須達到的確定程度。 |
| `decision_threshold_source` | 僅限決策帳戶。`set` 表示臨界值由您設定，`tested` 表示它是 Phoenix 為該模型測得的值，`untested` 表示它是通用預設值 0.90。 |
| `capabilities` | 依模型：提供者宣告的、探測發現的，以及提供者在過去 30 天拒絕的選項。 |
| `capabilities_checked_at` | Phoenix 上次檢查能力的時間。 |

### 新增帳戶 {#add-provider}

`POST /api/phoenix-mcp/admin/agentcli/providers` 接受[設定欄位](guide:#setup-fields)。

對於對話類型，Phoenix 會執行提供者的憑證檢查。決策類型的 `model` 必須在提供者的清單中，但 `typesafe` 也接受 `jev-1.16.0` 這樣的固定版本。對於 `typesafe`、`azure_decision` 和 `liquid_decision`，Phoenix 在讀取該清單時會檢查金鑰。

對於 `local_decision`，Phoenix 還會向模型提一兩個簡短的測試問題。對於這些類型，Phoenix 會傳送一個小型決策請求，這會花費少量 Token：

- `opencode_decision`
- `gemini_decision`
- `cloudflare_decision`
- `openai_decision`
- `perplexity_decision`
- `nvidia_decision`

對於 `openrouter_decision`，Phoenix 改為讀取 OpenRouter 的金鑰端點，這不會產生任何費用。

如果檢查通過，Phoenix 會儲存帳戶，並嘗試讀取其模型清單和宣告的能力。

回應為 `201`，包含 `{"instance": {...}}`，帶有[列出帳戶](guide:#list-providers)下列出的帳戶欄位。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.providerUnknown` | `kind` 不是已知類型。 |
| 400 | `invalid_request` | `adminError.providerApiKeyRequired` | 缺少 `api_key`。 |
| 400 | `invalid_request` | `adminError.providerApiKeyInvalid` | `api_key` 不是字串、超過 4,096 個字元，或含有控制字元。 |
| 400 | `invalid_request` | `adminError.providerEndpointInvalid` | `endpoint_id` 不是該類型的值之一。 |
| 400 | `invalid_request` | `adminError.providerAccountIdInvalid` | `account_id` 不是 32 個十六進位字元。 |
| 400 | `invalid_request` | `adminError.ollamaUrlRequired`、`adminError.providerServerUrlRequired`、`adminError.providerBaseUrlRequired` | 缺少必要的 `base_url`。 |
| 400 | `invalid_request` | `adminError.providerUrlInvalid`、`adminError.providerUrlScheme`、`adminError.providerRemoteUrlScheme`、`adminError.providerUrlHostRequired`、`adminError.providerUrlCredentialsForbidden`、`adminError.providerUrlFragmentForbidden`、`adminError.providerUrlAddressForbidden`、`adminError.providerUrlResolutionForbidden`、`adminError.providerRemoteUrlAddressForbidden`、`adminError.providerRemoteUrlResolutionForbidden`、`adminError.providerRemoteUrlResolutionFailed`、`adminError.providerAzureEndpointInvalid` | `base_url` 不是可接受的 URL、帶有查詢或使用了無效的連接埠。 |
| 400 | `invalid_request` | `adminError.providerKeyRejected`、`adminError.providerHttpStatus`、`adminError.providerNamedHttpStatus`、`adminError.providerUnreachable`、`adminError.providerOllamaUnreachable`、`adminError.providerOllamaCloudUnreachable`、`adminError.providerLocalServerUnreachable`、`adminError.providerMimoKeyRouteMismatch`、`adminError.providerQwenWrongEndpoint`、`adminError.providerFireworksInactive`、`adminError.providerSettingsInvalid`、`adminError.providerConnectionFailed` | 憑證檢查失敗：提供者拒絕了金鑰、傳回 HTTP 錯誤或無法連線，或者設定不適合該提供者。`adminError.providerConnectionFailed` 涵蓋其他任何失敗，並帶有 `detail`。 |
| 400 | `invalid_request` | `adminError.providerModelRequired` | 決策類型沒有 `model`。 |
| 400 | `invalid_request` | `adminError.providerModelNotListed` | 模型不在提供者的清單中，也不是 TypeSafe 文件列出的固定版本。 |
| 400 | `invalid_request` | `adminError.decisionProviderRateLimited`、`adminError.decisionProviderTimeout`、`adminError.decisionProviderUnreachable`、`adminError.decisionProviderUnreadable`、`adminError.providerKeyRejected`、`adminError.decisionProviderCheckFailed` | 決策提供者檢查失敗：速率受限、逾時、無法連線、無法讀取、金鑰被拒絕或其他失敗。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 已有相同設定的帳戶存在。 |

### 變更模型 {#change-provider}

`PATCH /api/phoenix-mcp/admin/agentcli/providers/{instance_id}`

| 欄位 | 類型 | 說明 |
|---|---|---|
| `model` | string | 要使用的模型。對話帳戶接受任何模型 ID。決策帳戶需要提供者目前列出的模型。對於 `typesafe`，`jev-1.16.0` 這樣的固定版本也可以。 |
| `auto` | boolean | `true` 會自動跟隨提供者的模型。決策帳戶拒絕此項。 |
| `tool_loading` | string | `auto`、`always` 或 `never`：帳戶的對話輪次如何取得存取金鑰的工具。決策帳戶拒絕此項。 |
| `decision_threshold` | number | 僅限決策帳戶：帳戶執行前回答必須達到的確定程度，0.70 到 1.00，精確到百分位。請單獨傳送。傳送 `null` 可清除它，讓帳戶回到預設值。 |

傳送 `model` 或 `auto: true`，不要同時傳送。`tool_loading` 可以單獨傳送，也可以與其中任一項一起傳送。使用 `auto: true` 時，Phoenix 會立即讀取模型清單，因此回應會顯示它選擇的模型。

回應為 `200`，僅包含 `{"instance": {"id": ..., "model": ..., "model_mode": ...}}`，而不是完整帳戶。如果只傳送 `tool_loading`，`instance` 會包含 `id` 和 `tool_loading`。如果傳送 `decision_threshold`，它會包含 `id` 和 `decision_threshold`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.unknownFields` | 本文包含 `model`、`auto`、`tool_loading` 和 `decision_threshold` 以外的欄位。 |
| 400 | `invalid_request` | `adminError.toolLoadingInvalid` | `tool_loading` 不是 `auto`、`always` 或 `never`。 |
| 400 | `invalid_request` | `adminError.toolLoadingDecision` | `tool_loading` 傳送給了決策帳戶，而決策帳戶不使用工具。 |
| 400 | `invalid_request` | `adminError.decisionThresholdInvalid` | `decision_threshold` 不是 0.70 到 1.00 之間精確到百分位的數字。 |
| 400 | `invalid_request` | `adminError.decisionThresholdAlone` | `decision_threshold` 與其他欄位一起傳送。 |
| 400 | `invalid_request` | `adminError.decisionThresholdConversation` | `decision_threshold` 傳送給了對話帳戶。 |
| 400 | `invalid_request` | `adminError.booleanRequired` | `auto` 不是布林值。 |
| 400 | `invalid_request` | `adminError.providerModelOrAuto` | `model` 和 `auto: true` 同時傳送。 |
| 400 | `invalid_request` | `adminError.providerModelRequired` | 兩者都沒有傳送。 |
| 400 | `invalid_request` | `adminError.decisionModelRequired` | `auto: true` 傳給了決策帳戶，而決策帳戶需要具體模型。 |
| 400 | `invalid_request` | `adminError.providerModelNotListed` 以及[新增帳戶](guide:#add-provider)下的決策提供者錯誤 | 決策帳戶的模型既未列出，也不是 TypeSafe 文件列出的固定版本。或者決策提供者檢查失敗。 |
| 409 | `conflict` | `adminError.providerAccountChanged` | 決策帳戶在檢查期間發生了變化。請重新讀取並重試。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 同一伺服器上的另一個 `local_decision` 帳戶已在使用此模型。 |
| 404 | `not_found` | `adminError.providerAccountNotFound` | 沒有帳戶具有此 ID。 |

### 移除帳戶 {#remove-provider}

`DELETE /api/phoenix-mcp/admin/agentcli/providers/{instance_id}` 不接受本文。它會移除帳戶，並清除以下指向該帳戶的設定：

- {{label:settings.voiceCard}}的提供者和模型，以及 Phoenix 的助理設定
- {{label:settings.aiTaskCard}}的提供者和模型，以及其實體
- {{label:settings.aiImageCard}}的提供者和模型，以及其實體
- 對於目前使用的決策帳戶：`decision_provider_id`、`decision_shadow_enabled` 和 `ai_task_decisions_enabled`
- 同樣針對該帳戶的工具審核模式：`agentcli_tool_routing_mode`、`voice_agent_tool_routing_mode` 和 `ai_task_tool_routing_mode`
- 同樣針對該帳戶：任何 `hybrid` 路由模式（設為 `off`），以及隨之停用的 `agentcli_routing_shadow_enabled`

{{label:settings.healthLabel}}設定會保留已移除帳戶的 ID，但掃描會忽略不再存在的帳戶。

如果您移除預設決策帳戶，另一個決策帳戶會成為預設。回應為 `200`，包含 `{"deleted": "<instance_id>"}`，即使 ID 不存在也是如此。

相關：[設定與系統端點](guide:topic.adminApiSettings#settings)

### 列出模型 {#list-models}

`GET /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/models` 向提供者請求一次其模型。回應為 `{"models": [...]}`。

加上 `?purpose=image` 時，它改為列出該帳戶的影像生成模型。對於 `chatgpt`，它傳回 GPT Image 模型，以及 OpenAI 文件註明支援其 Responses 影像工具的聊天模型。

對於 `minimax`，它傳回 Phoenix 自己的 MiniMax 影像模型清單。對於 `qwen`，如果 Qwen 的清單中沒有影像模型，也是如此。對於 `opencode`，它傳回 Console 在 Phoenix 支援的路由上的影像模型。


只有 `chatgpt`、`gemini`、`grok`、`meta`、`minimax`、`opencode`、`openrouter` 和 `qwen` 帳戶可以列出影像模型。其他任何類型都傳回空清單。位於沒有影像 API 的端點上的帳戶，以及失敗的請求，也會傳回空清單。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured` | 沒有帳戶具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerConnectionFailedNoDetail` | 無法連線決策提供者。 |

### 重新整理模型和能力 {#refresh-models}

`POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/refresh` 不接受本文。它會重新讀取模型清單和宣告的能力並儲存它們。選項檢查得出的努力級別和溫度限制會繼續保留，除非提供者現在宣告了它們。

重新整理不傳送補全請求，因此託管提供者不會收費。對於 `ollama` 和 `ollama_cloud`，它會為每個模型傳送一個請求。對於 `local_decision`，它會向帳戶的模型提一兩個簡短的測試問題。

回應包含 `models`、`capabilities`、`declared`（提供者是否回報能力）和 `checked_at`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured`、`adminError.providerAccountNotFound` | 沒有帳戶具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerConnectionFailedNoDetail` | 無法連線決策提供者。 |

### 檢查模型選項 {#probe-model}

`POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/probe` 會詢問提供者某個模型接受哪些選項。這會消耗額度。不帶本文時檢查帳戶所選的模型。本文為 `{"model": "..."}` 時改為檢查帳戶模型清單中的另一個模型，帳戶自己的模型保持不變。

Phoenix 最多傳送 17 個非常簡短的補全，並在影像支援未知時額外傳送一次影像檢查。結果會覆蓋宣告的能力。

回應包含 `model`、`probed`、`calls`、`checked_at`、`effort_checkable`、`answered`、`vision_checked` 和 `thinking`。當提供者拒絕了每個問題時，`answered` 為 `false`。檢查了 `local_openai` 模型的思考時，`thinking` 為 `switch`、`always` 或 `none`，否則為 `null`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured`、`adminError.providerAccountNotFound` | 沒有帳戶具有此 ID，或它是決策帳戶。 |
| 400 | `invalid_request` | `adminError.providerChooseModel` | 帳戶沒有選擇模型。 |
| 400 | `invalid_request` | `adminError.unknownFields` | 本文包含 `model` 以外的欄位。 |
| 400 | `invalid_request` | `adminError.providerModelNotListed` | 本文指定的模型不在帳戶的清單中。 |

### 檢查設定 {#check-setup}

`POST /api/phoenix-mcp/admin/agentcli/probe` 接受[設定欄位](guide:#setup-fields)，檢查它們並列出模型。它不儲存任何內容。

設定或連線失敗仍會傳回 `200`，失敗內容在本文中：

```json
{ "ok": false, "error": "English description.", "message_key": "adminError.providerConnectionFailedNoDetail", "models": [] }
```

成功時本文為 `{"ok": true, "models": [...]}`。當文字來自提供者時，失敗會帶有 `message_passthrough: true` 而不是 `message_key`。`message_params` 僅在訊息有值時出現。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.providerUnknown` | `kind` 不是已知類型。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 已有相同設定的帳戶存在。 |
