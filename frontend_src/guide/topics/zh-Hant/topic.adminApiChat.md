---
{ "id": "topic.adminApiChat", "title": "Agent Chat 端點", "parent": "topic.adminApi", "order": 40, "keywords": ["提供者", "AI 提供者", "帳戶", "模型", "聊天", "智慧體輪次", "SSE", "串流"], "sectionKeywords": { "providers": ["提供者帳戶", "執行個體", "instance_id"], "provider-kinds": ["Anthropic", "OpenAI", "Claude", "ChatGPT", "Gemini", "Ollama", "OpenRouter", "Infron", "Microsoft Azure", "Qwen", "TypeSafe", "JEV", "決策提供者", "endpoint_id", "區域"], "setup-fields": ["api_key", "base_url", "endpoint_id", "API 金鑰"], "list-providers": ["provider_types", "purpose", "capabilities"], "change-provider": ["自動模型", "auto", "model_mode"], "refresh-models": ["重新整理", "能力"], "probe-model": ["探測", "選項", "努力", "視覺"], "check-setup": ["探測", "測試連線"], "chat": ["agentcli/chat", "輪次", "access_key_id"], "chat-options": ["思考", "努力", "溫度", "max_tokens", "show_thinking"], "chat-images": ["附件", "影像", "JPEG", "PNG", "GIF", "base64"], "events": ["保活", "text/event-stream", "Server-Sent Events", "ready", "status", "thinking_delta", "assistant_delta", "focus_declined", "tool_call", "tool_progress", "approval_required", "approval_resolved", "tool_image", "tool_result", "usage", "notice", "continue_required", "error", "messages", "done", "事件串流", "SSE"] } }
---
使用這些端點管理 Phoenix 使用的 AI 提供者帳戶，並從你自己的程式碼執行 Agent Chat 輪次。每個端點都遵循[管理 API](guide:topic.adminApi)概述中的規則。

相關：[{{label:agentchat.title}}](guide:window.agentChat)、[AI 提供者設定](guide:window.settingsProviders)、[錯誤](guide:topic.adminApi#errors)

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

新增、檢查和移除 Phoenix 用來存取 AI 提供者的帳戶。對話帳戶服務 Agent Chat、語音智慧體、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}。決策帳戶服務決策提供者。

### 提供者類型 {#provider-kinds}

每個帳戶都有一個 `kind`。帶端點的類型接受 `endpoint_id`；列出的第一個值是預設值。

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
| `opencode_decision`（OpenCode） | 決策 | `api_key`、`model`：`jev-1.13`、`gemini-decision-1`、`gpt-6-luna-decision` |
| `gemini_decision`（Google） | 決策 | `api_key`、`model`：`gemini-decision-1` |
| `cloudflare_decision`（Cloudflare） | 決策 | `account_id`、`api_key`、`model`：`clef-flash`、`clef` |
| `openai_decision`（OpenAI） | 決策 | `api_key`、`model`：`gpt-6-luna` |
| `local_decision`（本機） | 決策 | `base_url`、`api_key`（選填）、`model`：伺服器列出的決策模型 |
| `azure_decision`（Microsoft） | 決策 | `base_url`、`api_key`、`model`：Microsoft Decision 模型的部署 |

### 設定欄位 {#setup-fields}

新增帳戶和檢查設定接受相同的本文。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `kind` | string | 必填。[提供者類型](guide:#provider-kinds)中的類型之一。 |
| `api_key` | string | 除 `ollama`、`local_openai` 和 `local_decision` 外每種類型都必填。最多 4096 個字元，不能包含控制字元。Phoenix 絕不傳回它。 |
| `base_url` | string | `ollama`、`local_openai`、`local_decision`、`qwen`、`azure` 和 `azure_decision` 必填。只有 `ollama`、`local_openai` 和 `local_decision` 可以使用私有位址。對於 `local_openai` 和 `local_decision`，位址沒有路徑時 Phoenix 會加上 `/v1`。對於 `azure` 和 `azure_decision`，Phoenix 只保留主機名稱，它必須是以 `.services.ai.azure.com`、`.openai.azure.com` 或 `.cognitiveservices.azure.com` 結尾的 HTTPS 位址。其他每種類型都使用固定端點，並忽略此欄位。 |
| `endpoint_id` | string | 僅用於帶端點的類型。省略它表示預設值。 |
| `account_id` | string | `cloudflare` 和 `cloudflare_decision` 必填：32 個字元的 Cloudflare 帳戶 ID。Phoenix 用它建構端點。 |
| `model` | string | 對話類型選填；留空表示自動跟隨提供者。決策類型必填：最多 200 個字元，且必須在提供者目前清單中。 |

### 列出帳戶 {#list-providers}

`GET /api/phoenix-mcp/admin/agentcli/providers`

| 欄位 | 類型 | 說明 |
|---|---|---|
| `purpose` | query string | `conversation`（預設）或 `decision`。其他任何值傳回空清單，而不是錯誤。 |

回應包含 `instances`（帳戶）和 `provider_types`（設定表單）。兩者都依標籤排序。

`provider_types` 中的每個條目有 `kind`、`label`、`label_key` 和 `fields`。每個欄位有 `id`、`type`（`secret`、`url`、`text` 或 `choice`）、`label_key` 和 `required`。它還可能包含 `placeholder` 和 `choices`，每個選擇有 `value`、`label` 和 `label_key`。

`instances` 中的每個帳戶有這些欄位。API 金鑰絕不在其中。

| 欄位 | 說明 |
|---|---|
| `id` | 帳戶的 ID，用作 `{instance_id}`。 |
| `kind` | 提供者類型。 |
| `name` | 由 Phoenix 產生。僅當一種類型有多個帳戶時，它才會新增區分部分。 |
| `model` | 請求現在使用的模型。 |
| `model_mode` | `fixed` 或 `auto`。決策帳戶一律為 `fixed`。 |
| `model_replaced_from` | 提供者已停用的所選模型，或 `null`。 |
| `models_checked_at` | Phoenix 上次讀取模型清單的時間。 |
| `base_url` | 按設定時的值。 |
| `endpoint_id` | 按設定時的值。 |
| `tool_loading` | `auto`（預設）、`always` 或 `never`。 |
| `decision_threshold` | 僅限決策帳戶。帳戶執行前回答必須達到的確定程度。 |
| `capabilities` | 依模型：提供者宣告的、探測發現的，以及提供者在過去 30 天拒絕的選項。 |
| `capabilities_checked_at` | Phoenix 上次檢查能力的時間。 |

### 新增帳戶 {#add-provider}

`POST /api/phoenix-mcp/admin/agentcli/providers` 接受[設定欄位](guide:#setup-fields)。

對於對話類型，Phoenix 會執行提供者的憑據檢查。決策類型的 `model` 必須在提供者的清單中。對於 `typesafe` 和 `azure_decision`，讀取該清單也會檢查金鑰。對於其他所有決策類型，Phoenix 還會傳送一個小型決策請求，這會花費少量 token。

如果通過，Phoenix 會儲存帳戶，並嘗試讀取其模型清單和宣告的能力。

回應為 `201`，包含 `{"instance": {...}}`，帶有[列出帳戶](guide:#list-providers)下列出的帳戶欄位。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.providerUnknown` | `kind` 不是已知類型。 |
| 400 | `invalid_request` | `adminError.providerApiKeyRequired` | `api_key` 缺少、不是字串、超過 4,096 個字元，或含有控制字元。 |
| 400 | `invalid_request` | `adminError.providerEndpointInvalid` | `endpoint_id` 不是該類型的值之一。 |
| 400 | `invalid_request` | `adminError.providerAccountIdInvalid` | `account_id` 不是 32 個十六進位字元。 |
| 400 | `invalid_request` | `adminError.ollamaUrlRequired`、`adminError.providerServerUrlRequired`、`adminError.providerBaseUrlRequired` | 缺少必要的 `base_url`。 |
| 400 | `invalid_request` | `adminError.providerUrlInvalid`、`adminError.providerUrlScheme`、`adminError.providerRemoteUrlScheme`、`adminError.providerUrlHostRequired`、`adminError.providerUrlCredentialsForbidden`、`adminError.providerUrlFragmentForbidden`、`adminError.providerUrlAddressForbidden`、`adminError.providerUrlResolutionForbidden`、`adminError.providerRemoteUrlAddressForbidden`、`adminError.providerRemoteUrlResolutionForbidden`、`adminError.providerRemoteUrlResolutionFailed`、`adminError.providerAzureEndpointInvalid` | `base_url` 不是可接受的 URL、帶有查詢或使用了無效的連接埠。對於決策類型，超過 200 個字元的 `model` 也會導致此錯誤。 |
| 400 | `invalid_request` | `adminError.providerConnectionFailed`，或提供者自身失敗的鍵 | 憑據檢查失敗。`adminError.providerConnectionFailed` 會帶有 `detail`。 |
| 400 | `invalid_request` | `adminError.providerModelRequired` | 決策類型沒有 `model`。 |
| 400 | `invalid_request` | `adminError.providerModelNotListed` | 模型不在提供者的清單中。 |
| 400 | `invalid_request` | `adminError.decisionProviderRateLimited`、`adminError.decisionProviderTimeout`、`adminError.decisionProviderUnreachable`、`adminError.decisionProviderUnreadable`、`adminError.providerKeyRejected`、`adminError.decisionProviderCheckFailed` | 決策提供者檢查失敗：速率受限、逾時、無法連線、無法讀取、金鑰被拒絕或其他失敗。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 已有相同設定的帳戶存在。 |

### 變更模型 {#change-provider}

`PATCH /api/phoenix-mcp/admin/agentcli/providers/{instance_id}`

| 欄位 | 類型 | 說明 |
|---|---|---|
| `model` | string | 要使用的模型。對話帳戶接受任何模型 ID。決策帳戶需要提供者目前列出的模型。 |
| `auto` | boolean | `true` 會自動跟隨提供者的模型。決策帳戶拒絕此項。 |
| `tool_loading` | string | `auto`、`always` 或 `never`：帳戶的對話輪次如何取得存取金鑰的工具。決策帳戶拒絕此項。 |
| `decision_threshold` | number | 僅限決策帳戶：帳戶執行前回答必須達到的確定程度，0.70 到 1.00，精確到百分位。請單獨傳送。 |

傳送 `model` 或 `auto: true`，不要同時傳送。`tool_loading` 可以單獨傳送，也可以與其中任一項一起傳送。使用 `auto: true` 時，Phoenix 會立即讀取模型清單，因此回應會顯示它選擇的模型。

回應為 `200`，僅包含 `{"instance": {"id": ..., "model": ..., "model_mode": ...}}`，而不是完整帳戶。只傳送 `tool_loading` 時，回應為 `{"instance": {"id": ..., "tool_loading": ...}}`；傳送 `decision_threshold` 時為 `{"instance": {"id": ..., "decision_threshold": ...}}`。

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
| 400 | `invalid_request` | `adminError.providerModelNotListed` 以及[新增帳戶](guide:#add-provider)下的決策提供者錯誤 | 決策帳戶的模型既未列出，也不是 `jev-1.13.0` 這樣已審核的固定版本，或決策提供者檢查失敗。 |
| 409 | `conflict` | `adminError.providerAccountChanged` | 決策帳戶在檢查期間發生了變化。請重新讀取並重試。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 同一伺服器上的另一個 `local_decision` 帳戶已在使用此模型。 |
| 404 | `not_found` | `adminError.providerAccountNotFound` | 沒有帳戶具有此 ID。 |

### 移除帳戶 {#remove-provider}

`DELETE /api/phoenix-mcp/admin/agentcli/providers/{instance_id}` 不接受本文。它會移除帳戶並清除所有指向它的設定：

- 語音智慧體的提供者和模型，以及 Phoenix Assist 管線
- {{label:settings.aiTaskCard}}的提供者和模型，以及其實體
- {{label:settings.aiImageCard}}的提供者和模型，以及其實體
- 目前決策帳戶的 `decision_provider_id`、`decision_shadow_enabled`、`ai_task_decisions_enabled`、三種工具審核模式，以及 `hybrid` 路由（設為 `off`）

如果你移除預設決策帳戶，另一個決策帳戶會成為預設。回應為 `200`，包含 `{"deleted": "<instance_id>"}`，即使 ID 不存在也是如此。

相關：[設定與系統端點](guide:topic.adminApiSettings#settings)

### 列出模型 {#list-models}

`GET /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/models` 向提供者請求一次其模型。回應為 `{"models": [...]}`。

加上 `?purpose=image` 時，它改為列出該帳戶的影像生成模型，以提供者回報的為準。對於 `chatgpt`，清單包括 GPT Image 模型，以及 OpenAI 文件註明支援其 Responses 影像工具的聊天模型。


只有 `chatgpt`、`gemini`、`grok`、`meta`、`minimax`、`opencode`、`openrouter` 和 `qwen` 帳戶有這份清單。其他類型的帳戶、位於沒有影像 API 的端點上的帳戶會得到空清單，請求失敗時也是如此。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured` | 沒有帳戶具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerConnectionFailedNoDetail` | 無法連線決策提供者。 |

### 重新整理模型和能力 {#refresh-models}

`POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/refresh` 不接受本文。它會重新讀取模型清單和宣告的能力並儲存它們。選項檢查得出的努力層級和溫度限制會繼續保留，除非提供者現在宣告了它們。

重新整理不傳送補全請求，因此託管提供者不會收費。對於 `ollama` 和 `ollama_cloud`，它會為每個模型傳送一個請求。對於 `local_decision`，它會向帳戶的模型提一兩個簡短的測試問題。

回應包含 `models`、`capabilities`、`declared`（提供者是否回報能力）和 `checked_at`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured`、`adminError.providerAccountNotFound` | 沒有帳戶具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerConnectionFailedNoDetail` | 無法連線決策提供者。 |

### 檢查模型選項 {#probe-model}

`POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/probe` 會詢問提供者某個模型接受哪些選項。這會消耗額度。不帶本文時檢查帳戶所選的模型。本文為 `{"model": "..."}` 時改為檢查帳戶模型清單中的另一個模型，帳戶自己的模型保持不變。

Phoenix 最多傳送 10 個非常簡短的補全，並在影像支援未知時額外傳送一次影像檢查。結果會覆蓋宣告的能力。

回應包含 `model`、`probed`、`calls`、`checked_at`、`effort_checkable`、`answered`、`vision_checked` 和 `thinking`。當提供者拒絕了每個問題時，`answered` 為 `false`。檢查了 `local_openai` 模型的思考時，`thinking` 為 `switch`、`always` 或 `none`，否則為 `null`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.providerNotConfigured`、`adminError.providerAccountNotFound` | 沒有帳戶具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerChooseModel` | 帳戶沒有選擇模型。 |
| 400 | `invalid_request` | `adminError.providerModelNotListed` | 本文指定的模型不在帳戶的模型清單中，或包含 `model` 以外的欄位。 |

### 檢查設定 {#check-setup}

`POST /api/phoenix-mcp/admin/agentcli/probe` 接受[設定欄位](guide:#setup-fields)，檢查它們並列出模型。它不儲存任何內容。

設定或連線失敗仍會傳回 `200`，失敗內容在本文中：

```json
{ "ok": false, "error": "English description.", "message_key": "adminError.providerConnectionFailed", "message_params": {}, "models": [] }
```

成功時本文為 `{"ok": true, "models": [...]}`。當文字來自提供者時，失敗會帶有 `message_passthrough: true` 而不是 `message_key`。`message_params` 僅在訊息有值時出現。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.providerUnknown` | `kind` 不是已知類型。 |
| 409 | `already_exists` | `adminError.providerAlreadyConfigured` | 已有相同設定的帳戶存在。 |

## 執行聊天輪次 {#chat}

```
POST   /api/phoenix-mcp/agentcli/chat
```

執行一個 Agent Chat 輪次，並以 Server-Sent Events 串流傳回。注意路徑：它位於 `/admin` 之外，但仍需要管理員。

該路由遵循緊急停止開關。開關開啟時，它傳回 `503`。如果 Phoenix 啟動時開關已開啟，Home Assistant 會在你關閉開關前傳回 `404`。

相關：[緊急停止開關](guide:topic.killSwitch)

### 請求體 {#chat-body}

```json
{
  "access_key_id": "...",
  "instance_id": "...",
  "user": "turn off the kitchen lights",
  "messages": [{"role": "user", "content": "..."}],
  "options": {"effort": "high"},
  "language": "en"
}
```

| 欄位 | 類型 | 說明 |
|---|---|---|
| `access_key_id` | string | 必填。智慧體工作所用的存取金鑰。它必須處於有效狀態。 |
| `health_mode` | boolean | `true` 表示本次對話在你自己的健康檢查存取權限下執行。此時 `access_key_id` 必須是它的 ID。 |
| `instance_id` | string | 必填。要使用的提供者帳戶。 |
| `model` | string | 選填。覆蓋此輪次中帳戶的模型。 |
| `user` | string | 新訊息。除非傳送 `attachments` 或 `continue: true`，否則必填。 |
| `attachments` | list | 此訊息的影像。參見[影像](guide:#chat-images)。 |
| `messages` | list | 之前的輪次。Phoenix 不保留逐字稿：從 `messages` 事件中保留清單，並在下一輪次中傳回。每個提供者以自己的格式保存工具呼叫，因此變更 `instance_id` 時請像 Agent Chat 一樣從空清單開始。Phoenix 為路由命令寫的回覆帶有 `"phoenix_routed": true`，請保留它：AI 模型會把該回覆當作引用的資料接收。 |
| `options` | object | 模型選項。參見[選項](guide:#chat-options)。 |
| `continue` | boolean | `true` 會恢復在輪次上限處暫停的輪次，不新增訊息。 |
| `turn_started_at` | string | 與 `continue: true` 一起傳送 `continue_required` 中的 `turn_started_at`，讓模型看到與暫停前相同的日期和時間。如果它不是帶時區的過去 ISO 8601 時間，則會被忽略。 |
| `language` | string | 命令路由使用的語言。面板一律傳送它。 |
| `log_conversation_id` | string | 在對話記錄中把輪次歸入一個執行緒。 |

輪次上限是 `agentcli_max_iterations` 設定。回覆風格、詳細級別和家庭專注模式在請求開始時來自 Agent Chat 設定。

相關：[Agent Chat 設定](guide:window.settingsChat)、[命令如何路由](guide:topic.commandRouting)

### 選項 {#chat-options}

Phoenix 只在提供者支援的地方使用每個選項。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `thinking` | boolean | 開啟模型的推理。Claude 和 MiniMax 預設為 `true`。其他類型使用提供者自己的預設值。對於 Claude，`false` 會傳送模型宣告的關閉設定，`effort` 最高為 `high`。MiniMax-M4 和 MiniMax-M3.1-Flash 始終思考，`false` 對它們沒有影響。 |
| `effort` | string | `none`、`minimal`、`low`、`medium`、`high`、`xhigh` 或 `max`，視模型而定。Claude 接受 `low` 到 `max`，預設為 `high`；對於 Claude，任何其他值（包括空字串）都不傳送 effort。其他類型使用提供者自己的預設值。在 MiniMax 上，只有 MiniMax-M4 和 MiniMax-M3.1-Flash 接受 `low` 到 `max`。 |
| `show_thinking` | boolean | 是否顯示模型的推理。 |
| `temperature` | number | 提供者的取樣溫度。 |
| `max_tokens` | integer | 模型最多可以寫入的 token 數。僅限 Claude 和 MiniMax。Claude 預設 32000，MiniMax 預設 131072。 |

### 影像 {#chat-images}

每個附件為 `{"mime_type": "image/jpeg", "data": "<base64>"}`。

- 最多傳送 4 張影像，每張為 JPEG、PNG 或 GIF。
- 每張影像解碼後最多 2 MiB，每邊最多 8000 像素，所有附加影像合計最多 4 MiB。
- 影像自身的標頭必須與其 `mime_type` 符合。
- `messages` 中已有的影像有單獨的 4 MiB 限制。超出會傳回 `413`。

此路由接受最大 6,706,518 位元組的本文。除影像外的一切仍必須適合 1 MiB。

### 串流開始前的錯誤 {#chat-errors}

Phoenix 從表格頂端開始依序執行這些檢查，並以第一個未通過之檢查的 HTTP 狀態回應。[本文錯誤](guide:topic.adminApi#bodies)也適用。Phoenix 仍在啟動時，會在讀取本文之前回應 `setupIncomplete`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 413 | `request_too_large` | `adminError.bodyTooLarge` | 本文或影像超出其限制。 |
| 404 | `not_found` | `adminError.setupMissing` | Phoenix 尚未設定。 |
| 503 | `service_unavailable` | `adminError.serviceStopping` | Home Assistant 正在關閉。 |
| 503 | `service_unavailable` | `adminError.setupIncomplete` | Phoenix 仍在啟動。 |
| 503 | `service_unavailable` | `adminError.serviceDisabled` | 緊急停止開關已開啟。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有存取金鑰具有此 ID、它是另一位管理員的健康檢查存取權限，或 `health_mode` 為 `true` 而此 ID 不是健康檢查存取權限。 |
| 409 | `conflict` | `adminError.healthDisabled` | 該金鑰是你的健康檢查存取權限，且{{label:settings.healthEnableLabel}}已關閉。 |
| 400 | `invalid_request` | `adminError.accessKeyInactive` | 存取金鑰無效。 |
| 404 | `not_found` | `adminError.providerNotConfigured` | 沒有提供者帳戶具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerModelMissing` | 帳戶沒有選擇模型。 |
| 400 | `invalid_request` | `adminError.attachmentsInvalid`、`adminError.attachmentsTooMany`、`adminError.attachmentTooLarge`、`adminError.attachmentUnsupported`、`adminError.attachmentDimensions`、`adminError.attachmentsTooLarge` | 影像無法讀取，或違反某條[影像限制](guide:#chat-images)。 |
| 400 | `invalid_request` | `adminError.attachmentsContinue` | 影像與 `continue: true` 一起傳送。影像只能隨新訊息傳送。 |
| 400 | `invalid_request` | `adminError.attachmentsCompanion` | 影像與 Home Companion 金鑰一起傳送，而它只接受文字。 |
| 400 | `invalid_request` | `adminError.attachmentsVisionUnsupported` | 模型不接受影像。 |
| 400 | `invalid_request` | `adminError.nothingToContinue` | 傳送了 `continue: true`，但沒有可繼續的對話。 |
| 400 | `invalid_request` | `adminError.emptyMessage` | 訊息為空，且沒有影像。 |
| 400 | `invalid_request` | `adminError.invalidHostHeader` | 請求的 `Host` 標頭無法構成 URL。 |

## 事件串流 {#events}

開始的輪次傳回 `200`，`Content-Type` 為 `text/event-stream`，並帶有 `X-Phoenix-Request-ID` 標頭。每個事件訊息包含一個事件名稱和一個 JSON 物件：

```
event: assistant_delta
data: {"text": "Turning off the kitchen lights."}
```

Phoenix 每 15 秒傳送一條 `: keepalive` 註解。串流開始後，問題會以 `error` 事件到達，絕不以 HTTP 狀態到達。標記為選填的欄位僅在它們有值時出現。

| 事件 | 資料欄位 | 說明 |
|---|---|---|
| `ready` | `provider`（類型）、`model`、`access_key_id` | 一律是第一個事件。 |
| `status` | `provider`（標籤）、`step`、`tools`、`phase`、`seconds`；重試期間還有 `attempt`、`detail`、`detail_code` | `phase` 為 `waiting`、`thinking` 或 `retrying`。在模型呼叫開始時、每次變化時，以及沒有其他內容到達時每 30 秒傳送。 |
| `thinking_delta` | `text` | 推理文字，僅在提供者串流傳送時。 |
| `assistant_delta` | `text` | 回覆文字。 |
| `focus_declined` | 無 | 在家庭專注模式下，模型拒絕了關於家之外的請求。Phoenix 會從回覆中移除模型的標記。 |
| `tool_call` | `id`、`name`、`arguments` | 在工具執行前傳送。 |
| `tool_progress` | `id`、`message`；選填 `message_key`、`message_params` | 長時間執行工具的即時狀態，最多每 2 秒一次。 |
| `approval_required` | `approval_id`、`tool_name`、`review_url`、`expires_at`、`diff`；選用 `plan_id` | 對於模型發起的工具呼叫，輪次最多等待 900 秒以取得決定。在路由命令或 Home Companion 請求之後，輪次會直接結束。健康檢查計畫中的修復帶有 `plan_id`，輪次不等待，繼續進行。 |
| `approval_resolved` | `approval_id`、`status`、`reason`；選填 `reason_kind` | 當已核准的操作失敗時，`reason_kind` 為 `execution`。 |
| `tool_image` | `id`、`name`、`index`、`mime_type`、`data` | 來自工具結果的 base64 影像。 |
| `tool_result` | `id`、`name`、`is_error`、`summary` | `summary` 會縮短以供顯示。 |
| `usage` | `input_tokens`、`output_tokens`、`context_tokens`、`cache_read_tokens`、`cache_write_tokens` | 提供者到此輪次為止的總量，僅在回報用量時。 |
| `notice` | `code`、`message` | `code` 為 `bad_tool_call_retry`、`max_tokens_stop` 或 `empty_turn`。 |
| `continue_required` | `iterations`、`turn_started_at` | 輪次在限制處暫停。使用 `continue: true` 和這個 `turn_started_at` 傳送下一個請求。 |
| `error` | `code`、`message`；選填 `retryable`、`outcome`、`diagnostic`、`message_params`、`provider_detail`、`provider_code`、`rate_limit`、`refused` | `code` 包括 `cancelled`、`internal`、`kill_switch`、`unauthorized`、`provider_account_changed`、`too_many_tool_calls`、`review_changed`、`outcome_unknown`、`output_limit`、`invalid_request` 以及提供者自己的代碼。 |
| `messages` | `messages` | 完整更新後的逐字稿。保留它用於下一輪次。 |
| `done` | `stop_reason` | 最後一個事件，除非輪次以 `internal` 錯誤結束。失敗的輪次後，`stop_reason` 為 `error`。 |

當一次模型回應中的所有工具呼叫都只是讀取時，Phoenix 可能會同時執行它們。此時多個 `tool_call` 事件可能先於各自的 `tool_result` 事件到達。請依 `id` 將每個結果與其呼叫對應起來。

相關：[核准與變更端點](guide:topic.adminApiApprovals)、[{{label:agentchat.title}}](guide:window.agentChat#approvals)
