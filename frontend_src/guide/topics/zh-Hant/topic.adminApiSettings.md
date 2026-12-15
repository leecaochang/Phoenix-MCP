---
{ "id": "topic.adminApiSettings", "title": "設定與系統端點", "parent": "topic.adminApi", "order": 50, "keywords": ["設定", "系統", "清除", "重設", "資訊", "版本", "目錄", "翻譯"], "sectionKeywords": { "settings": ["PATCH", "設定物件"], "settings-read": ["計算欄位", "tool_routing_qualified_languages", "esphome_builder"], "settings-change": ["驗證", "副作用"], "writable-settings": ["預設", "範圍", "修正", "kill_switch", "rule_buttons_enabled"], "api-only": ["shadow", "工具審核", "observe", "advise", "local_shadow", "hybrid", "command_routing_languages", "command_routing_timeout_ms", "decision_shadow_enabled"], "wipe": ["刪除全部", "恢復出廠設定", "WIPE", "wipe_core", "wipe_providers", "wipe_rules"], "confirmations": ["確認", "確認欄位"], "info": ["版本", "工具數量", "home_companion_reach"], "catalog": ["語言", "地區設定", "字串", "翻譯"], "audit": ["請求日誌", "稽核日誌", "篩選"], "conversations": ["對話記錄", "逐字稿", "歷史"], "voice-pipeline": ["助理設定", "Assist", "語音助理", "首選助理"], "ai-task": ["AI 任務", "資料生成", "影像生成", "預設實體", "image_preferred"], "routing": ["命令路由", "辨識", "預覽", "統計", "請求預算", "決策提供者"] } }
---
使用這些端點讀取和變更 Phoenix 的全域設定、清除其資料，以及讀取其日誌、版本和路由計數。每個端點都遵循[管理 API](guide:topic.adminApi)總覽中的規則。

相關：[錯誤](guide:topic.adminApi#errors)、[AI 提供者帳戶端點](guide:topic.adminApiProviders)、[Agent Chat 端點](guide:topic.adminApiChat)

## 設定 {#settings}

```
GET    /api/phoenix-mcp/admin/settings
PATCH  /api/phoenix-mcp/admin/settings
```

讀取和變更{{label:shell.tabSettings}}工作區背後的設定。若要了解各項設定的作用，請參見[{{label:workspace.general}}](guide:window.settingsGeneral)、[{{label:workspace.safety}}](guide:window.settingsSafety)、[{{label:workspace.logs}}](guide:window.settingsLogs)、[{{label:settings.agentcliCard}}](guide:window.settingsChat)、[{{label:workspace.homeAssistant}}](guide:window.settingsHome)、[{{label:settings.healthLabel}}](guide:window.settingsHealth) 和 [{{label:workspace.aiProviders}}](guide:window.settingsProviders)。

### 讀取設定 {#settings-read}

`GET /api/phoenix-mcp/admin/settings` 傳回每項[可寫設定](guide:#writable-settings)以及這些唯讀欄位：

- `tool_routing_qualified_languages`
- `assist_api_supported`
- `voice_agent_pipeline_supported`
- `voice_agent_pipeline_preferred`
- `voice_agent_pipeline_id`，僅由[{{label:settings.voiceCard}}助理](guide:#voice-pipeline)端點設定
- `ai_task_supported`
- `esphome_integration`、`esphome_builder` 和 `esphome_builder_live`

### 變更設定 {#settings-change}

`PATCH /api/phoenix-mcp/admin/settings` 接受可寫設定的任意子集。沒有設定需要確認欄位，`kill_switch` 也不例外。

Phoenix 在寫入任何內容之前檢查每個值。只要有任何值未通過驗證，Phoenix 就會拒絕整個請求，不做任何變更。

已接受的變更會有這些效果：

- Phoenix 會取消正在進行的決策工作，並捨棄尚未使用的路由結果。仍在等待核准的路由命令在您核准時會失敗。
- 啟用 `access_key_presets_enabled` 會給每個沒有預置的金鑰一個名為「Default preset」的預置。
- 開啟 `kill_switch` 會捨棄開放中的 OAuth 登入時段和等待核准的登入。已核准的登入會保留並暫停。
- 開啟 `kill_switch` 還會取消正在執行的健康掃描，並結束所有健康存取。
- 關閉 `kill_switch` 會重新開啟智慧體路由。
- `kill_switch` 開啟時，{{label:settings.voiceCard}}只會回覆它無法使用，{{label:settings.assistCard}}不提供任何工具。{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和{{label:settings.aiDecisionsHeading}}實體無法使用。
- 變更 `voice_agent_`、`ai_task_` 或 `ai_image_` 設定會立即套用到該功能。變更 `decision_provider_id` 也會套用到{{label:settings.aiDecisionsHeading}}。
- `rule_buttons_enabled` 和 `agentcli_global` 會在頁面下次完整載入時生效。

稽核日誌會記錄變更，包含每個已變更設定的舊值和新值。回應與讀取相同。

如果{{label:settings.voiceCard}}不再完全設定好，但 Home Assistant 保留了 Phoenix 的助理，回應會加上 `voice_agent_pipeline_kept: true`。它是唯一助理或刪除失敗時，Home Assistant 會保留它。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.unknownFields` | 某個欄位不可寫，例如 `voice_agent_pipeline_id`。`message_params` 包含 `fields`。 |
| 400 | `invalid_request` | `adminError.booleanRequired` | 某個布林設定的值不是 `true` 或 `false`。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.valueAllowed` | `audit_flush_interval`、`audit_log_maxlen`，或某個風格、詳細程度或路由模式設定的值不被允許。`message_params` 包含 `field` 和 `values`。 |
| 400 | `invalid_request` | `adminError.integerRequired` | `audit_flush_interval`、`audit_log_maxlen`、`agentcli_memory_chars`、`agentcli_max_iterations` 或 `provider_catalog_refresh_hours` 無法讀作整數。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.routingLanguagesInvalid` | `command_routing_languages` 不是清單、重複了某種語言，或指定了已安裝的助理語言、`zh-Hans` 和 `zh-Hant` 以外的語言。 |
| 400 | `invalid_request` | `adminError.conversationLimitInvalid` | 對話記錄限制、`command_routing_timeout_ms`、`decision_timeout_ms` 或 `decision_request_budget` 不是 JSON 整數或超出範圍。`message_params` 包含 `field`、`min` 和 `max`。 |
| 400 | `invalid_request` | `adminError.accessKeyIdOrNull` | `assist_bound_access_key_id` 不是字串或 `null`。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.activeAccessKeyRequired` | 某個存取金鑰設定指定的不是有效金鑰。 |
| 400 | `invalid_request` | `adminError.stringOrNull` | 其他存取金鑰設定，或某個提供者、決策帳戶或模型設定，不是字串或 `null`。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.configuredProviderRequired` | 某個提供者設定指定的帳戶不存在。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.imageProviderRequired` | `ai_image_provider_id` 指定的帳戶類型不是 `chatgpt`、`gemini`、`grok`、`meta`、`minimax`、`opencode`、`openrouter` 或 `qwen`，或其端點沒有影像 API。 |
| 400 | `invalid_request` | `adminError.decisionProviderRequired` | 在沒有決策帳戶的情況下啟用了某個決策功能。 |
| 400 | `invalid_request` | `adminError.toolRoutingUnqualified` | 為沒有合格語言的模型把工具審核模式設為 `advise`。 |

### 可寫設定 {#writable-settings}

「拒絕」表示超出範圍的值傳回 `400`。「修正」表示 Phoenix 將其移到最近的邊界。「決策帳戶」是決策提供者帳戶，「對話帳戶」是其他任何帳戶。對於接受 `null` 的設定，空字串同樣會將其設為 `null`。

| 設定 | 類型和範圍 | 預設值 | 說明 |
|---|---|---|---|
| `kill_switch` | boolean | `false` | 關閉它會開啟智慧體路由。開啟時，聊天路由傳回 `503`。參見[緊急停止開關](guide:window.settingsSafety#kill-switch)。 |
| `disable_all_logging` | boolean | `false` | 面板以相反方式顯示它，即 **{{label:settings.logEnableLabel}}**。參見[{{label:workspace.logs}}](guide:window.settingsLogs#log-enable)。 |
| `log_allowed` | boolean | `true` | 參見[{{label:workspace.logs}}](guide:window.settingsLogs#log-allowed)。 |
| `log_denied` | boolean | `true` | 參見[{{label:workspace.logs}}](guide:window.settingsLogs#log-denied)。 |
| `log_rate_limited` | boolean | `true` | 參見[{{label:workspace.logs}}](guide:window.settingsLogs#log-rate-limited)。 |
| `log_entity_names` | boolean | `true` | 參見[{{label:workspace.logs}}](guide:window.settingsLogs#log-entity-ids)。 |
| `log_client_ip` | boolean | `true` | 參見[{{label:workspace.logs}}](guide:window.settingsLogs#log-client-ip)。 |
| `notify_on_rate_limit` | boolean | `false` | 參見[{{label:workspace.logs}}](guide:window.settingsLogs#notify-rate-limit)。 |
| `notify_on_approval` | boolean | `true` | 參見[{{label:workspace.logs}}](guide:window.settingsLogs#notify-approval)。 |
| `audit_flush_interval` | integer：0、5、10、15、30 或 60 分鐘 | 15 | 其他值一律拒絕。也接受數字字串。參見[{{label:workspace.logs}}](guide:window.settingsLogs#log-flush)。 |
| `audit_log_maxlen` | integer：100、1,000、5,000 或 10,000 | 10,000 | 其他值一律拒絕。也接受數字字串。參見[{{label:workspace.logs}}](guide:window.settingsLogs#log-max-entries)。 |
| `conversation_log_enabled` | boolean | `false` | 參見[{{label:workspace.logs}}](guide:window.settingsLogs#conversation-log)。 |
| `conversation_log_max_entries` | integer，1 到 2,000 | 100 | 拒絕。需要 JSON 整數。參見[{{label:workspace.logs}}](guide:window.settingsLogs#conversation-entries)。 |
| `conversation_log_max_days` | integer，1 到 365 | 7 | 拒絕。需要 JSON 整數。參見[{{label:workspace.logs}}](guide:window.settingsLogs#conversation-days)。 |
| `conversation_log_max_mb` | integer，1 到 250（十進位 MB） | 25 | 拒絕。需要 JSON 整數。參見[{{label:workspace.logs}}](guide:window.settingsLogs#conversation-size)。 |
| `debug_capture_all` | boolean | `false` | 僅限 [Phoenix MCP Pro](guide:topic.pro)。參見[{{label:workspace.logs}}](guide:window.settingsLogs#debug-capture-all)。 |
| `rule_buttons_enabled` | boolean | `false` | 在頁面下次完整載入時生效。參見[{{label:workspace.general}}](guide:window.settingsGeneral#inject)。 |
| `hide_empty_my_workspace` | boolean | `false` | 參見[{{label:workspace.general}}](guide:window.settingsGeneral#hide-empty-my)。 |
| `access_key_presets_enabled` | boolean | `false` | 啟用會給每個沒有預置的金鑰一個名為「Default preset」的預置。參見[{{label:workspace.general}}](guide:window.settingsGeneral#presets)。 |
| `agentcli_global` | boolean | `true` | 在頁面下次完整載入時生效。參見[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-global)。 |
| `health_enabled` | boolean | `true` | 停用後會結束每位管理員的健康存取，並停止正在執行的掃描。參見[健康檢查端點](guide:topic.adminApiHealth)。 |
| `agentcli_memory_chars` | integer，0 到 960,000 | 200,000 | 修正。也接受數字字串。參見[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-memory)。 |
| `agentcli_max_iterations` | integer，3 到 100 | 20 | 修正。也接受數字字串。參見[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-steps)。 |
| `agentcli_conversation_style` | `direct`、`warm`、`calm_guide`、`lively`、`technical`、`explanatory`、`sarcastic`、`caveman`、`pirate`、`butler`、`shakespearean`、`drama_queen`、`grumpy_teenager`、`nature_documentary`、`starship_computer` 或 `noir_detective` | `direct` | 參見[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style)。 |
| `agentcli_detail_level` | `concise`、`balanced` 或 `detailed` | `concise` | 參見[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-detail)。 |
| `agentcli_home_focused` | boolean | `false` | 偏好，不是安全控制。參見[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-home-focused)。 |
| `agentcli_routing_mode` | `off`、`auto`、`local` 或 `hybrid` | `off` | 面板只寫入 `off` 和 `auto`。`hybrid` 需要決策帳戶。參見[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-commands)和[僅 API 設定](guide:#api-only)。 |
| `agentcli_routing_shadow_enabled` | boolean | `false` | 僅 API。參見[僅 API 設定](guide:#api-only)。 |
| `voice_agent_routing_mode` | `off`、`auto`、`local_shadow`、`local` 或 `hybrid` | `off` | 面板只寫入 `off` 和 `auto`。參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-commands)和[僅 API 設定](guide:#api-only)。 |
| `command_routing_languages` | 路由語言代碼清單，無重複 | `["en"]` | 僅 API。空清單會暫停使用它的模式中的辨識。參見[僅 API 設定](guide:#api-only)。 |
| `command_routing_timeout_ms` | integer，50 到 5,000 | 500 | 僅 API。拒絕。需要 JSON 整數。 |
| `decision_provider_id` | 決策帳戶 ID 或 `null` | `null` | 正在使用的決策帳戶。設定它也會設定預設值。`null` 會停用影子觀察、所有工具審核、{{label:settings.aiDecisionsHeading}}和每個 `hybrid` 模式。參見[{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-provider)。 |
| `decision_provider_default_id` | 決策帳戶 ID 或 `null` | `null` | 選定的預設值，在決策提供者停用時保留。正在使用決策帳戶時，設定它也會切換到該帳戶。 |
| `decision_shadow_enabled` | boolean | `false` | 僅 API。啟用它需要決策帳戶。參見[僅 API 設定](guide:#api-only)。 |
| `decision_timeout_ms` | integer，250 到 30,000 | 5,000 | 拒絕。需要 JSON 整數。參見[{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-timeout)。 |
| `decision_request_budget` | integer，每小時 0 到 100,000 | 0 | 0 表示不限。拒絕。需要 JSON 整數。參見[{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-request-limit)。 |
| `agentcli_tool_routing_mode` | `off`、`observe` 或 `advise` | `off` | 僅 API。參見[僅 API 設定](guide:#api-only)。 |
| `voice_agent_tool_routing_mode` | `off`、`observe` 或 `advise` | `off` | 僅 API。參見[僅 API 設定](guide:#api-only)。 |
| `ai_task_tool_routing_mode` | `off`、`observe` 或 `advise` | `off` | 僅 API。參見[僅 API 設定](guide:#api-only)。 |
| `provider_catalog_refresh_enabled` | boolean | `true` | 參見[{{label:workspace.aiProviders}}](guide:window.settingsProviders#provider-checks)。 |
| `provider_catalog_refresh_hours` | integer，6 到 720 | 24 | 修正。也接受數字字串。參見[{{label:workspace.aiProviders}}](guide:window.settingsProviders#provider-checks-hours)。 |
| `assist_bound_access_key_id` | 有效存取金鑰 ID 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#assist-access-key)。 |
| `voice_agent_enabled` | boolean | `false` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-enable)。 |
| `voice_agent_access_key_id` | 有效存取金鑰 ID 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-access-key)。 |
| `voice_agent_provider_id` | 對話帳戶 ID 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-provider)。 |
| `voice_agent_model` | string 或 `null` | `null` | Phoenix 不會對照提供者檢查它。參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-model)。 |
| `voice_agent_conversation_style` | 同 `agentcli_conversation_style` | `direct` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-style)。 |
| `voice_agent_detail_level` | 同 `agentcli_detail_level` | `concise` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-detail)。 |
| `voice_agent_home_focused` | boolean | `false` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-home-focused)。 |
| `ai_task_enabled` | boolean | `false` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-enable)。 |
| `ai_task_access_key_id` | 有效存取金鑰 ID 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-access-key)。 |
| `ai_task_decisions_enabled` | boolean | `false` | 需要正在使用決策帳戶。參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-decisions-enable)。 |
| `ai_task_decisions_access_key_id` | 有效存取金鑰 ID 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-decisions-access-key)。 |
| `ai_task_provider_id` | 對話帳戶 ID 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-provider)。 |
| `ai_task_model` | string 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-model)。 |
| `ai_task_conversation_style` | 同 `agentcli_conversation_style` | `direct` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-style)。 |
| `ai_task_detail_level` | 同 `agentcli_detail_level` | `balanced` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-detail)。 |
| `ai_image_enabled` | boolean | `false` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-enable)。 |
| `ai_image_access_key_id` | 有效存取金鑰 ID 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-access-key)。 |
| `ai_image_provider_id` | `chatgpt`、`gemini`、`grok`、`meta`、`minimax`、`opencode`、`openrouter` 或 `qwen` 帳戶 ID，或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-provider)。 |
| `ai_image_model` | string 或 `null` | `null` | 參見[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-model)。 |

## 沒有面板控制項的設定 {#api-only}

面板沒有這些設定和值的控制項。只能透過 API 設定它們。

- `agentcli_routing_mode` 的 `local` 和 `hybrid`：面板都顯示為啟用。`hybrid` 需要決策帳戶。
- `voice_agent_routing_mode` 的 `local_shadow`、`local` 和 `hybrid`。使用決策帳戶時，面板設定的 `auto` 值會以 `hybrid` 運作；否則以 `local` 運作。
- `agentcli_routing_shadow_enabled`：在聊天路由關閉時，執行 {{label:agentchat.title}} 命令辨識但不據此執行操作。任何把任一路由模式設為 `off` 或 `auto` 的 `PATCH` 都會停用它。
- `command_routing_languages`：用於 `local_shadow`、`local`、`hybrid` 和背景觀察的語言，來自已安裝的助理句子語言加上 `zh-Hans` 和 `zh-Hant`。`auto` 則使用每個已安裝的助理語言。
- `command_routing_timeout_ms`：本機辨識可以花費的時間，以毫秒為單位。
- `decision_shadow_enabled`：把辨識遺漏的{{label:settings.voiceCard}}命令傳送給決策提供者，僅作為觀察，在 `voice_agent_routing_mode` 為 `local` 或 `local_shadow` 時生效。任一路由模式設為 `off` 或 `auto` 會停用它。

三種工具審核模式要求決策提供者在模型提議的每次工具呼叫執行前檢查它。它們是 `agentcli_tool_routing_mode`、`voice_agent_tool_routing_mode` 和 `ai_task_tool_routing_mode`。

- `observe` 和 `advise` 需要決策帳戶。
- `advise` 還需要合格語言。`tool_routing_qualified_languages` 列出它們。為空時，Phoenix 會以 `adminError.toolRoutingUnqualified` 拒絕 `advise`。
- {{label:personas.home_companion.label}} 金鑰跳過工具審核。

相關：[命令如何路由](guide:topic.commandRouting)

## 移除時保留設定 {#keep-settings}

```
GET /api/phoenix-mcp/admin/keep_settings
POST /api/phoenix-mcp/admin/keep_settings
DELETE /api/phoenix-mcp/admin/keep_settings
```

如果在一天內移除 Phoenix，`POST` 會讓下一次移除保留存取金鑰、OAuth 登入和設定。`DELETE` 取消該選擇，`GET` 傳回它。

```json
{"confirm": "KEEP", "providers": true}
```

| 欄位 | 類型 | 說明 |
|---|---|---|
| `confirm` | string | 必填。必須正好是 `"KEEP"`。 |
| `providers` | boolean | 必填。`true` 會保留 AI 和決策提供者帳戶及其 API 金鑰。 |

三者都會傳回目前的選擇：

```json
{"active": true, "providers": true, "expires_at": "2026-12-16T09:30:00+00:00"}
```

沒有選擇時，`active` 為 `false`，另外兩個欄位為 `null`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.keepConfirmationRequired` | `confirm` 不是正好 `"KEEP"`。 |
| 400 | `invalid_request` | `adminError.keepProvidersInvalid` | `providers` 缺少或不是布林值。 |
| 500 | `internal_error` | `adminError.keepNotSaved` | Phoenix 無法儲存該選擇，因此移除時仍會刪除所有內容。 |

相關：[更換 Phoenix 發行版](guide:topic.pro#change-editions)

## 清除資料 {#wipe}

```
DELETE /api/phoenix-mcp/admin/wipe
```

依範圍刪除 Phoenix 的資料。此操作無法復原。

```json
{"confirm": "WIPE", "wipe_core": true, "wipe_providers": true, "wipe_rules": false}
```

| 欄位 | 類型 | 說明 |
|---|---|---|
| `confirm` | string | 必填。必須完全為 `"WIPE"`。 |
| `wipe_core` | boolean | 預設 `true`。 |
| `wipe_providers` | boolean | 預設 `true`。 |
| `wipe_rules` | boolean | 預設 `false`。 |

缺少旗標，或旗標不是布林值，會使用其預設值。因此僅 `{"confirm": "WIPE"}` 就會清除核心資料和提供者帳戶。

`wipe_core` 會清除：

- 存取金鑰、已封存金鑰、實體提示，以及每項設定（都會恢復為預設值）。
- 所有 OAuth 登入，以及開放中的登入時段和等待核准的登入。
- 所有核准，無論待處理或已結束。Phoenix 會關閉待處理核准的通知，並回報它們已解決。
- 稽核日誌、{{label:conversations.title}}、版本歷史，以及{{label:attention.title}}列出的結果未知的智慧體寫入。
- 路由統計、決策請求計數、卡片目錄快取和路由釐清。
- 速率限制計數、請求計數和通知標記。
- 每個金鑰的感測器和過期計時器。Phoenix 也會還原智慧體限時變更的整合日誌等級。
- {{label:settings.healthLabel}}資料：報告、設定、排除項、已忽略的發現、判斷、健康存取和{{label:health.placesTitle}}。正在執行的掃描會停止。
- Phoenix 的助理設定，除非它是 Home Assistant 唯一的一個。
- [保留設定](guide:#keep-settings)的選擇。

之後，Phoenix 會套用恢復後的預設值，例如套用到{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}，以及它新增到 Home Assistant 頁面的內容。如果智慧體路由已關閉，Phoenix 會開啟它們。

`wipe_providers` 會清除每個對話帳戶和決策帳戶及其 API 金鑰。它還會清除使用它們的設定，也就是{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}的提供者與模型，以及正在使用的決策帳戶及其預設值。{{label:settings.aiDecisionsHeading}}、影子觀察、工具審核和每個 `hybrid` 模式也會停用。

`wipe_rules` 會刪除每條護欄。初始護欄不會回來，因此之後不會有任何護欄適用。它還會修復 Phoenix 無法讀取的護欄檔案。

沒有任何旗標會清除設定復原記錄、行事曆寫入記錄或儀表板資源記錄。若要移除已解決的復原記錄，請使用[審核和刪除](guide:topic.adminApiApprovals#recovery-review)。

回應為 `204`，沒有本文。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.wipeConfirmationRequired` | `confirm` 不完全是 `"WIPE"`。 |
| 409 | `conflict` | `adminError.approvalWipeInProgress` | 有核准正在執行。請等待它完成。僅在使用 `wipe_core` 時。 |
| 409 | `conflict` | `adminError.approvalWipeExecutionUncertain` | 某個核准可能已套用但未回報。請先檢查其結果。僅在使用 `wipe_core` 時。 |
| 500 | `internal_error` | `adminError.wipeIncomplete` | 部分所選資料未能刪除。您選擇的其他內容均已刪除。Home Assistant 日誌會列出剩餘的內容。 |
| 503 | `service_unavailable` | `adminError.rulesSaveFailed` | Phoenix 無法儲存變更。僅限 `wipe_rules`。 |

相關：[安全設定](guide:window.settingsSafety#data-management)

### 確認欄位 {#confirmations}

本頁有四個路由在本文中要求確認。設定 PATCH 不要求任何確認。

| 路由 | 本文 |
|---|---|
| [移除時保留設定](guide:#keep-settings) | `{"confirm": "KEEP"}` 加上 `providers` |
| [清除資料](guide:#wipe) | `{"confirm": "WIPE"}` 加上選填的範圍旗標 |
| [清除對話記錄](guide:#clear-conversations) | 完全為 `{"confirm": true}` |
| [重設路由統計](guide:#reset-statistics) | 完全為 `{"surface": "voice", "confirm": true}`，或 `"chat"`、`"ai_task"` |

## 版本和工具 {#info}

```
GET    /api/phoenix-mcp/admin/info
```

傳回 Phoenix 的版本以及它向智慧體提供什麼。

| 欄位 | 說明 |
|---|---|
| `version` | Phoenix 的版本。 |
| `min_ha_version` | Phoenix 支援的最舊 Home Assistant 版本。 |
| `edition` | `marketplace` 或 `pro`：正在執行的發行版。 |
| `github_url` | 正在執行的發行版的存放庫 URL。 |
| `marketplace_url`、`pro_url` | `marketplace` 和 `pro` 發行版的存放庫 URL。 |
| `tool_count` | `total`、`native` 和 `additional`，依完整工具目錄計數，與啟用了哪些功能無關。 |
| `home_companion_reach` | {{label:personas.home_companion.label}} 金鑰的 `control_domains`、`read_domains` 和 `sensor_classes`。 |

## 面板字串 {#catalog}

```
GET    /api/phoenix-mcp/admin/catalog/{language}
```

傳回面板某種語言的字串。與所有其他端點不同，它在 Phoenix 仍在啟動時就會回應。

回應為 `{"language": "<code>", "resources": {...}}`，使用扁平的點分鍵。Phoenix 會選擇它提供的最接近語言，然後回退到英文。未知語言會以英文傳回，`"language": "en"`。未翻譯或預留位置不符合的字串會以英文傳回。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.catalogNotFound` | Phoenix 既找不到請求的目錄，也找不到英文目錄。 |

## 稽核日誌 {#audit}

```
GET    /api/phoenix-mcp/admin/audit
```

分頁讀取稽核日誌，最新的在前。它包含智慧體請求、核准決定和管理員變更。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `limit` | integer | 預設 100，最多 500。 |
| `offset` | integer | 參見[請求主體](guide:topic.adminApi#bodies)。 |
| `access_key_id` | string | 精確符合。 |
| `outcome` | string | 精確符合：`allowed`、`denied`、`not_found`、`rate_limited`、`not_implemented`、`invalid_request`、`pending_approval`、`cancelled` 或 `unknown`。 |
| `ip` | string | 用戶端位址的一部分。 |
| `method` | string | 方法的一部分，不區分大小寫。 |
| `resource` | string | 資源的一部分，不區分大小寫。 |
| `request_id` | string | 精確符合。 |
| `since` | string | ISO 時間。沒有時區的時間視為本地時間。 |

回應包含 `entries` 和 `total`。每個條目有 `request_id`、`timestamp`、`access_key_id`、`access_key_name`、`method`、`resource`、`outcome`、`client_ip` 和 `pass_through`。

條目還可能包含 `payload`、`preset`、`stale_tools_advisory`、`ha_user_id` 和 `originating_access_key_id`。由早期版本的 Phoenix 寫入的條目還可能包含 `mesa_advisory`，Phoenix 已不再設定它。

由 OAuth 登入發出的請求所寫入的條目還有 `oauth_app`，包含該登入的 `name` 和 `host`。

由 Phoenix 的 AI 模型發出的請求所寫入的條目還有 `provider` 和 `model`：提供者類型和所用的模型。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badPagination`、`adminError.paginationNonNegative` | `limit` 或 `offset` 不是大於等於 0 的整數。 |
| 400 | `invalid_request` | `adminError.sinceTimestampInvalid` | `since` 不是有效時間。 |
| 400 | `invalid_request` | `adminError.outcomeFilterUnknown` | `outcome` 不是欄位表中的 `outcome` 值之一，或為空。`message_params` 包含 `value`。 |

相關：[{{label:shell.tabAudit}}](guide:window.auditLog)、[日誌記錄](guide:topic.logRecords)

## 對話記錄 {#conversations}

```
GET    /api/phoenix-mcp/admin/conversations
DELETE /api/phoenix-mcp/admin/conversations
GET    /api/phoenix-mcp/admin/conversations/{entry_id}
```

讀取和清除已記錄的對話。使用 `conversation_log_enabled` 啟用記錄。

相關：[對話記錄](guide:window.conversationLog)

### 列出對話 {#list-conversations}

`GET /api/phoenix-mcp/admin/conversations`

| 欄位 | 類型 | 說明 |
|---|---|---|
| `limit` | integer | 預設 25，最多 100。 |
| `offset` | integer | 參見[請求主體](guide:topic.adminApi#bodies)。 |
| `search` | string | 符合已記錄內容，不區分大小寫。Phoenix 只使用前 512 個字元。 |
| `source` | string | `mcp`、`agentcli`、`assist`、`voice`、`ai_task`、`ai_image`、`home_companion` 或 `health`。Phoenix 只使用前 64 個字元。 |
| `outcome` | string | 一個狀態值，例如 `completed`、`failed`、`denied`、`pending_approval`、`cancelled`、`interrupted`、`unknown` 或 `running`。`failed` 和 `denied` 也符合結果混合的輪次。Phoenix 只使用前 64 個字元。 |
| `since` | string | ISO 時間。沒有時區的時間視為本地時間。 |
| `grouped` | string | 為分組列設為 `true`。 |
| `request_id` | string | 只傳回包含此稽核請求 ID 的對話。Phoenix 只使用前 128 個字元。 |

回應包含 `entries`、`total`、`enabled`、`available`、`bytes` 和 `max_bytes`。條目最新的在前。

每個條目有 `id`、`source`、`started_at`、`updated_at`、`finished_at`、`coverage`、`status` 和 `execution_status`。它還有 `response_status`、`tool_count`、`change_count`、`omissions`、`omitted_events`、`first_tool`、`excerpt`、`prompt_attachments` 和 `health_step`。

分組條目還有 `latest_at`。{{label:agentchat.title}} 對話串會新增 `turns`（最早的在前）和 `history_missing`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badPagination`、`adminError.paginationNonNegative` | `limit` 或 `offset` 不是大於等於 0 的整數。 |
| 400 | `invalid_request` | `adminError.sinceTimestampInvalid` | `since` 不是有效時間。 |

### 開啟對話 {#open-conversation}

`GET /api/phoenix-mcp/admin/conversations/{entry_id}` 傳回完整的已儲存記錄，包含其事件以及任何內容被省略的原因。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.conversationNotFound` | 沒有對話具有此 ID，或它已過期。 |

### 清除對話記錄 {#clear-conversations}

`DELETE /api/phoenix-mcp/admin/conversations` 只接受 `{"confirm": true}`，並傳回 `{"cleared": true}`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.conversationClearConfirm` | 本文不完全是 `{"confirm": true}`。 |
| 503 | `service_unavailable` | `adminError.conversationStorageUnavailable` | 日誌已在記憶體中清除，但儲存失敗。請重試。 |

## {{label:settings.voiceCard}}助理 {#voice-pipeline}

```
POST   /api/phoenix-mcp/admin/voice_agent/pipeline
DELETE /api/phoenix-mcp/admin/voice_agent/pipeline
POST   /api/phoenix-mcp/admin/voice_agent/pipeline/preferred
DELETE /api/phoenix-mcp/admin/voice_agent/pipeline/preferred
```

建立和移除使用 Phoenix {{label:settings.voiceCard}}的 Home Assistant 助理，並選擇它是否為首選助理。

相關：[Home Assistant 設定](guide:window.settingsHome#voice-assistant)

### 建立助理 {#create-pipeline}

`POST /api/phoenix-mcp/admin/voice_agent/pipeline`

| 欄位 | 類型 | 說明 |
|---|---|---|
| `preferred` | boolean | 選填。預設 `true`。使助理成為 Home Assistant 的首選助理。 |

請先完整設定{{label:settings.voiceCard}}：已啟用，並有存取金鑰、提供者和模型。如果 Phoenix 的助理仍然存在，Phoenix 會重複使用它。

回應包含 `pipeline_id`、`name` 和 `preferred`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.booleanRequired` | `preferred` 不是布林值。 |
| 404 | `not_found` | `adminError.setupMissing` | Phoenix 尚未設定。 |
| 400 | `invalid_request` | `adminError.assistPipelineUnavailable` | Home Assistant 沒有助理支援。 |
| 400 | `invalid_request` | `adminError.voiceAgentNotConfigured` | {{label:settings.voiceCard}}尚未完全設定並啟用。 |
| 400 | `invalid_request` | `adminError.assistPipelineFailed` | 建立助理失敗。 |

### 移除助理 {#remove-pipeline}

`DELETE /api/phoenix-mcp/admin/voice_agent/pipeline` 會在需要時把首選設定移到另一個助理，然後刪除 Phoenix 的助理。回應包含 `ok: true` 和 `kept`。

當 Home Assistant 仍保留該助理時，`kept` 為 `true`，因為它已經是唯一助理，或刪除失敗。

### 首選助理 {#preferred-pipeline}

`POST` 讓 Phoenix 的助理成為首選助理，`DELETE` 讓它不再是首選，但會保留它。兩者都不接受本文。回應包含 `pipeline_id` 和 `preferred`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.assistPipelineUnavailable` | Home Assistant 沒有助理支援。 |
| 400 | `invalid_request` | `adminError.assistantSetupFirst` | 還沒有 Phoenix 助理。 |
| 400 | `invalid_request` | `adminError.assistantOnlyOneStaysPreferred` | Phoenix 的助理是唯一的助理，因此它仍為首選。 |
| 400 | `invalid_request` | `adminError.assistantPreferredFailed` | 儲存首選設定失敗。 |

## 預設實體 {#ai-task}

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

讀取和設定 Home Assistant 的預設資料生成實體。`POST` 讓 Phoenix 的{{label:settings.aiTaskCard}}實體成為預設，取代其他任何實體。如果預設實體是 Phoenix 的，`DELETE` 會清除它；否則不會變更預設實體。

`preferred` 端點傳回以下欄位：

| 欄位 | 說明 |
|---|---|
| `supported` | Home Assistant 的 AI 任務整合是否可用。 |
| `entity_id` | Phoenix 的 {{label:settings.aiTaskCard}}實體，或在 {{label:settings.aiTaskCard}}完全設定好之前為 `null`。 |
| `gen_data_entity_id` | 目前預設實體。 |
| `gen_data_name` | 目前預設實體的名稱。 |
| `is_preferred` | Phoenix 的實體是否為預設。 |

`evaluate_preferred` 端點對 Home Assistant 的預設{{label:settings.aiDecisionsHeading}}實體執行相同操作。它們傳回 `entity_id`、`evaluate_entity_id`、`evaluate_name` 和 `is_preferred`。

`image_preferred` 端點對 Home Assistant 的預設影像生成實體執行相同操作。它們傳回 `entity_id`、`gen_image_entity_id`、`gen_image_name` 和 `is_preferred`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.setupMissing` | Phoenix 尚未設定。 |
| 400 | `invalid_request` | `adminError.aiTaskNotConfigured` | 僅限對 `preferred` 的 `POST`。Phoenix 的 {{label:settings.aiTaskCard}}尚未完全設定並啟用。 |
| 400 | `invalid_request` | `adminError.aiDecisionsNotConfigured` | 僅限對 `evaluate_preferred` 的 `POST`。Phoenix 的{{label:settings.aiDecisionsHeading}}實體已停用，或沒有存取金鑰。 |
| 400 | `invalid_request` | `adminError.aiImageNotConfigured` | 僅限對 `image_preferred` 的 `POST`。Phoenix 的{{label:settings.aiImageCard}}尚未完全設定並啟用。 |
| 400 | `invalid_request` | `adminError.aiTaskPreferencesUnavailable` | 僅限 `POST`。Home Assistant 沒有儲存預設值的位置。 |
| 400 | `invalid_request` | `adminError.aiTaskPreferredFailed` | 僅限對 `preferred` 的 `POST`。儲存預設值失敗。 |

相關：[{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task-default)、[{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image-default)

## 命令路由 {#routing}

```
GET    /api/phoenix-mcp/admin/command-routing/preview
POST   /api/phoenix-mcp/admin/command-routing/preview
GET    /api/phoenix-mcp/admin/command-routing/statistics
DELETE /api/phoenix-mcp/admin/command-routing/statistics
```

測試 Phoenix 會如何路由一個句子，並讀取路由計數和總量。

相關：[命令如何路由](guide:topic.commandRouting)、[閱讀路由統計](guide:topic.routingStatistics)

### 即時計數 {#routing-counters}

`GET /api/phoenix-mcp/admin/command-routing/preview` 傳回即時計數。除了 `request_budget`，Phoenix 重新啟動時它們都從零開始。

| 欄位 | 說明 |
|---|---|
| `observations`、`candidates`、`reasons`、`mean_elapsed_ms`、`agent_chat` | 語音辨識計數。 |
| `decision_shadow` | 決策計數：`observations`、`reasons`、`choices`、`busy`、`requests`、`tool_routing`、`mean_elapsed_ms`、`hybrid`、`chat_hybrid` 和 `agent_chat`。 |
| `request_budget` | `limit`、`used`、`remaining`（不限時為 `null`）、`reset_at` 和 `available`。`reset_at` 為 Unix 秒，位於下一個 UTC 小時的開始。 |

### 測試句子 {#routing-preview}

`POST /api/phoenix-mcp/admin/command-routing/preview` 顯示 Phoenix 會如何路由一個句子，而不執行它。它不計入觀察。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `access_key_id` | string | 必填。一個有效存取金鑰。 |
| `sentence` | string | 必填。不能為空，最多 512 個字元。 |
| `language` | string | 預設 `en`。任何已安裝的助理語言，包括地區變體和中文的繁簡變體。 |
| `decision` | boolean | 還會詢問決策提供者。 |
| `targets` | boolean | 需要 `decision`。 |
| `batch` | boolean | 需要 `decision` 和 `targets`，且不能有 `messages`。 |
| `numeric` | boolean | 需要 `batch`。 |
| `messages` | list | 更早的輪次，用於檢查對話歷史。需要 `decision`，且不能有 `targets`。 |
| `references` | boolean | 需要 `messages`。 |

Phoenix 會拒絕任何其他欄位。使用 `decision` 時，測試可能向決策提供者傳送請求，每個請求都計入 `decision_request_budget`。

回應包含 `route`（`local_candidate` 或 `provider`）、`reason`、`proposal`、`executed: false`、`elapsed_ms`、`voice_observations` 和 `decision_observations`。依選項，它還可能包含 `decision_shadow`、`batch_review` 或 `context_review`。

如果測試期間金鑰或設定發生變化，結果為 `route: provider`，`reason: authority_changed`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.routingPreviewInvalid` | 某個欄位缺少、過長、類型錯誤、不允許，或組合不允許。 |
| 400 | `invalid_request` | `adminError.activeAccessKeyRequired` | `access_key_id` 指定的不是有效金鑰。 |

### 路由統計 {#routing-statistics}

`GET /api/phoenix-mcp/admin/command-routing/statistics` 傳回已儲存的總量，重新啟動後仍會保留。回應包含 `voice`、`chat` 和 `ai_task`（「評估」操作），各含：

- `since`
- `outcomes`：`local`、`decision`、`provider`、`pending`、`failed`、`cancelled` 和 `refused`
- `provider_turns`
- `decision_usage` 和 `provider_usage`，各含 `requests`、`reports`、`input_tokens` 和 `output_tokens`

對於 `ai_task`，`decision` 表示回答，`refused` 表示拒絕。

### 重設統計 {#reset-statistics}

`DELETE /api/phoenix-mcp/admin/command-routing/statistics` 重設一個介面的總量：

```json
{"surface": "voice", "confirm": true}
```

把 `surface` 設為 `voice`、`chat` 或 `ai_task`。回應會顯示重設後的所有介面。重設不會變更決策請求計數。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.routingStatisticsResetInvalid` | 本文不完全是有效的 `surface` 加上 `confirm: true`。 |
