---
{ "id": "topic.adminApiChat", "title": "Agent Chat 端點", "parent": "topic.adminApi", "order": 40, "keywords": ["聊天", "智慧體輪次", "SSE", "串流"], "sectionKeywords": { "chat": ["agentcli/chat", "輪次", "access_key_id"], "chat-options": ["思考", "努力", "溫度", "max_tokens", "show_thinking"], "chat-images": ["附件", "影像", "JPEG", "PNG", "GIF", "base64"], "events": ["保活", "text/event-stream", "Server-Sent Events", "ready", "status", "thinking_delta", "assistant_delta", "focus_declined", "tool_call", "tool_progress", "approval_required", "approval_resolved", "tool_image", "tool_result", "usage", "notice", "continue_required", "error", "messages", "done", "事件串流", "SSE"] } }
---
從您自己的程式碼執行 {{label:agentchat.title}} 輪次。每個端點都遵循[管理 API](guide:topic.adminApi)總覽中的規則。

相關：[{{label:agentchat.title}}](guide:window.agentChat)、[AI 提供者帳戶端點](guide:topic.adminApiProviders)、[錯誤](guide:topic.adminApi#errors)

## 執行聊天輪次 {#chat}

```
POST   /api/phoenix-mcp/agentcli/chat
```

此端點執行一個 Agent Chat 輪次，並以 Server-Sent Events 串流傳回。路徑位於 `/admin` 之外，但仍需要管理員。

緊急停止開關開啟時，此路由傳回 `503`。如果 Phoenix 啟動時緊急停止開關已開啟，Home Assistant 會在您關閉它之前傳回 `404`。

相關：[緊急停止開關](guide:topic.killSwitch)

### 請求主體 {#chat-body}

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
| `health_mode` | boolean | `true` 表示在您自己的健康存取下執行此輪次。此時 `access_key_id` 必須是它的 ID。 |
| `instance_id` | string | 必填。要使用的[提供者帳戶](guide:topic.adminApiProviders#providers)。 |
| `model` | string | 選填。覆蓋此輪次中帳戶的模型。 |
| `user` | string | 新訊息。除非傳送 `attachments` 或 `continue: true`，否則必填。 |
| `attachments` | list | 此訊息的影像。參見[影像](guide:#chat-images)。 |
| `messages` | list | 之前的輪次，由您保留並傳回。 |
| `options` | object | 模型選項。參見[選項](guide:#chat-options)。 |
| `continue` | boolean | `true` 會恢復在輪次上限處暫停的輪次，不新增訊息。 |
| `turn_started_at` | string | 與 `continue: true` 一起傳送 `continue_required` 中的 `turn_started_at`，讓模型看到與暫停前相同的日期和時間。如果它不是帶時區的過去 ISO 8601 時間，則會被忽略。 |
| `language` | string | 命令路由使用的語言。面板一律傳送它。 |
| `log_conversation_id` | string | 在{{label:conversations.title}}中把輪次歸入同一個對話串。 |

Phoenix 不保留 `messages` 清單，因此請儲存 `messages` 事件中的清單，並在下一輪次中透過 `messages` 傳回。每個提供者以自己的格式儲存工具呼叫，因此變更 `instance_id` 時請像 {{label:agentchat.title}} 一樣從空清單開始。

對於 Phoenix 為路由命令寫的回覆，請保留其 `"phoenix_routed": true` 標記，這樣 AI 模型會把該回覆當作引述的資料接收。

輪次上限是 `agentcli_max_iterations` 設定。回覆風格、詳細程度和{{label:settings.homeFocused}}模式在請求開始時取自 {{label:settings.agentcliCard}} 設定。在您的健康存取下執行的輪次，一律使用固定的風格和詳細程度。

相關：[{{label:settings.agentcliCard}}](guide:window.settingsChat)、[命令如何路由](guide:topic.commandRouting)

### 選項 {#chat-options}

Phoenix 只在提供者支援的地方使用每個選項。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `thinking` | boolean | 啟用模型的推理。Claude 和 MiniMax 預設為 `true`。其他類型使用提供者自己的預設值。如果 Claude 模型宣告了關閉設定，`false` 會傳送該設定，並把 `effort` 限制為最高 `high`。MiniMax-M4、MiniMax-M4-Highspeed 和 MiniMax-M3.1-Flash 一律會思考。對它們來說，`false` 只會從請求中移除 `effort`。對於 MiniMax 上的 DeepSeek-Flash，`false` 會關閉思考。 |
| `effort` | string | `none`、`minimal`、`low`、`medium`、`high`、`xhigh` 或 `max`，視模型而定。Claude 接受 `low` 到 `max`，預設為 `high`。對於 Claude，遇到任何其他值（包括空字串）時，Phoenix 都不傳送 effort。其他類型使用提供者自己的預設值。在 MiniMax 上，只有 MiniMax-M4、MiniMax-M4-Highspeed、MiniMax-M3.1-Flash 和 DeepSeek-Flash 接受 `low` 到 `max`。 |
| `show_thinking` | boolean | 是否顯示模型的推理。 |
| `temperature` | number | 提供者的取樣溫度。 |
| `max_tokens` | integer | 模型最多可以寫入的 Token 數。僅限 Claude 和 MiniMax。Claude 預設 32,000，MiniMax 預設 131,072。 |

### 影像 {#chat-images}

每個附件為 `{"mime_type": "image/jpeg", "data": "<base64>"}`。

- 最多傳送四張影像，每張為 JPEG、PNG 或 GIF。
- 每張影像解碼後最多 2 MiB，每邊最多 8,000 像素，所有附加影像合計最多 4 MiB。
- 影像自身的標頭必須與其 `mime_type` 符合。
- `messages` 中已有的影像有單獨的 4 MiB 限制。超出會傳回 `413`。

此路由接受最大 6,706,518 位元組的本文。影像以外的所有內容仍不得超過 1 MiB。

### 串流開始前的錯誤 {#chat-errors}

Phoenix 依序執行這些檢查，並以第一個未通過之檢查的 HTTP 狀態回應。[本文錯誤](guide:topic.adminApi#bodies)也適用。Phoenix 仍在啟動時，會在讀取本文之前回應 `setupIncomplete`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 413 | `request_too_large` | `adminError.bodyTooLarge` | 本文超出其限制，或 `messages` 中已有的影像超出其限制。 |
| 404 | `not_found` | `adminError.setupMissing` | Phoenix 尚未設定。 |
| 503 | `service_unavailable` | `adminError.serviceStopping` | Home Assistant 正在關閉。 |
| 503 | `service_unavailable` | `adminError.setupIncomplete` | Phoenix 仍在啟動。 |
| 503 | `service_unavailable` | `adminError.serviceDisabled` | 緊急停止開關已開啟。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有存取金鑰具有此 ID、它是另一位管理員的健康存取，或 `health_mode` 為 `true` 而此 ID 不是健康存取。 |
| 409 | `conflict` | `adminError.healthDisabled` | 該金鑰是您的健康存取，且{{label:settings.healthLabel}}已停用。 |
| 400 | `invalid_request` | `adminError.accessKeyInactive` | 存取金鑰無效。 |
| 404 | `not_found` | `adminError.providerNotConfigured` | 沒有提供者帳戶具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerModelMissing` | 帳戶沒有選擇模型。 |
| 400 | `invalid_request` | `adminError.attachmentsInvalid`、`adminError.attachmentsTooMany`、`adminError.attachmentTooLarge`、`adminError.attachmentUnsupported`、`adminError.attachmentDimensions`、`adminError.attachmentsTooLarge` | 影像無法讀取，或違反某條[影像限制](guide:#chat-images)。 |
| 400 | `invalid_request` | `adminError.attachmentsContinue` | 影像與 `continue: true` 一起傳送。影像只能隨新訊息傳送。 |
| 400 | `invalid_request` | `adminError.attachmentsCompanion` | 影像與 {{label:personas.home_companion.label}} 金鑰一起傳送，而它只接受文字。 |
| 400 | `invalid_request` | `adminError.attachmentsVisionUnsupported` | 模型不接受影像。 |
| 400 | `invalid_request` | `adminError.nothingToContinue` | 傳送了 `continue: true`，但沒有可繼續的對話。 |
| 400 | `invalid_request` | `adminError.emptyMessage` | 訊息為空，且沒有影像。 |
| 400 | `invalid_request` | `adminError.invalidHostHeader` | 請求的 `Host` 標頭無法構成 URL。 |

## 事件串流 {#events}

輪次開始時，Phoenix 傳回 `200`，並帶有 `text/event-stream` 和 `X-Phoenix-Request-ID` 標頭。每個事件訊息包含一個事件名稱和一個 JSON 物件：

```
event: assistant_delta
data: {"text": "Turning off the kitchen lights."}
```

Phoenix 每 15 秒傳送一條 `: keepalive` 註解。串流開始後，問題會以 `error` 事件到達，絕不以 HTTP 狀態到達。標記為選填的欄位僅在它們有值時出現。

| 事件 | 資料欄位 | 說明 |
|---|---|---|
| `ready` | `provider`（類型）、`model`、`access_key_id` | 一律是第一個事件。 |
| `status` | `provider`（標籤）、`step`、`tools`、`phase`、`seconds`；重試期間還有 `attempt`、`detail`、`detail_code` | `phase` 為 `waiting`、`thinking` 或 `retrying`。在模型呼叫開始時和每次變化時傳送。在回覆文字或工具呼叫到達之前，還會每 30 秒傳送一次。 |
| `thinking_delta` | `text` | 推理文字，僅在提供者串流傳送時。 |
| `assistant_delta` | `text` | 回覆文字。 |
| `focus_declined` | 無 | 在{{label:settings.homeFocused}}模式下，模型拒絕了關於家之外的請求。Phoenix 會從回覆中移除模型的標記。 |
| `tool_call` | `id`、`name`、`arguments` | 在工具執行前傳送。 |
| `tool_progress` | `id`、`message`；選填 `message_key`、`message_params` | 長時間執行工具的即時狀態，最多每 2 秒一次。 |
| `approval_required` | `approval_id`、`tool_name`、`review_url`、`expires_at`、`diff`；選用 `plan_id`、`follows` | 對於模型發起的工具呼叫，輪次最多等待 900 秒以取得決定。在路由命令或 {{label:personas.home_companion.label}} 請求之後，輪次會直接結束。健康檢查計畫中的修復帶有 `plan_id`，輪次不等待，繼續進行。如果您要求修改，智慧體讀到該要求後，該輪次的第一個 `approval_required` 事件會帶有 `follows`，即您要求修改的請求的 `approval_id`。 |
| `approval_resolved` | `approval_id`、`status`、`reason`；選填 `reason_kind` | 當已核准的操作失敗時，`reason_kind` 為 `execution`。 |
| `tool_image` | `id`、`name`、`index`、`mime_type`、`data` | 來自工具結果的 base64 影像。 |
| `tool_result` | `id`、`name`、`is_error`、`summary` | `summary` 會縮短以供顯示。 |
| `usage` | `input_tokens`、`output_tokens`、`context_tokens`、`cache_read_tokens`、`cache_write_tokens` | 提供者到此輪次為止的總量，僅在回報用量時。 |
| `notice` | `code`、`message` | `code` 為 `bad_tool_call_retry`、`max_tokens_stop` 或 `empty_turn`。 |
| `continue_required` | `iterations`、`turn_started_at` | 輪次在輪次上限處暫停。使用 `continue: true` 和這個 `turn_started_at` 傳送下一個請求。 |
| `error` | `code`、`message`；選填 `retryable`、`outcome`、`diagnostic`、`message_params`、`provider_detail`、`provider_code`、`rate_limit`、`refused` | `code` 包括 `cancelled`、`internal`、`kill_switch`、`unauthorized`、`provider_account_changed`、`too_many_tool_calls`、`review_changed`、`outcome_unknown`、`output_limit`、`invalid_request` 以及提供者自己的代碼。 |
| `messages` | `messages` | 完整更新後的逐字稿。保留它用於下一輪次。 |
| `done` | `stop_reason` | 最後一個事件，除非輪次以 `internal` 錯誤結束。輪次失敗或取消後，`stop_reason` 為 `error`。 |

當一次模型回應中的所有工具呼叫都只是讀取時，Phoenix 可能會同時執行它們。此時多個 `tool_call` 事件可能先於各自的 `tool_result` 事件到達。請依 `id` 將每個結果與其呼叫對應起來。

相關：[核准與變更端點](guide:topic.adminApiApprovals)、[{{label:agentchat.title}}](guide:window.agentChat#approvals)
