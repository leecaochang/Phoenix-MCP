---
{ "id": "topic.adminApiKeys", "title": "存取金鑰端點", "parent": "topic.adminApi", "order": 10, "keywords": ["存取金鑰 API", "權杖 API", "phx_", "建立金鑰", "權限 API", "能力 API"], "sectionKeywords": { "access-keys": ["存取金鑰記錄", "金鑰清單"], "capability-fields": ["cap_", "deny", "allow", "confirm", "能力欄位"], "oauth": ["OAuth", "登入", "連接器", "登入時段"], "key-create": ["新金鑰", "access_key", "原始值", "201"], "key-change": ["PATCH", "角色", "備註", "重新命名", "unknownFields"], "key-revoke": ["刪除金鑰", "撤銷", "phoenix_mcp_access_key_revoked"], "key-rotate": ["輪換", "新值", "phoenix_mcp_access_key_rotated"], "key-stats": ["request_count", "denied_count", "rate_limit_hits"], "key-tools": ["tools/list", "工具目錄", "catalog_bytes", "loads_in_parts"], "key-audit": ["稽核列", "結果篩選", "用戶端 IP"], "key-archived": ["已封存金鑰", "已過期金鑰", "已撤銷金鑰"], "presets": ["預置", "已儲存設定", "access_key_presets_enabled"], "permissions": ["權限樹", "節點", "域", "裝置", "實體"], "permissions-replace": ["PUT", "取代權限樹", "清除全部"], "permissions-node": ["單一節點", "設定狀態"], "bulk-select": ["分區", "分類", "整合", "選擇器"], "integration-options": ["設定條目", "整合清單"], "entity-hints": ["提示", "全域提示", "entity_hints"], "entities": ["實體樹", "範圍", "解析", "force_reload"], "resolve": ["resolution_path", "有效權限", "NO_ACCESS", "NOT_FOUND"], "scope": ["readable", "writable", "capability_flags"] } }
---
這些端點管理存取金鑰：建立金鑰、變更其設定和能力，以及設定每個金鑰可以讀取和控制什麼。每個路徑都以 `/api/phoenix-mcp/admin` 開頭，並且需要管理員。

請求主體、錯誤信封和 ID 規則如[管理 API](guide:topic.adminApi)所述。下方的錯誤表列出每個端點自己的錯誤。來自[請求主體](guide:topic.adminApi#bodies)的本文錯誤適用於每個接受本文的端點。

相關：[錯誤](guide:topic.adminApi#errors)、[路徑中的 ID](guide:topic.adminApi#ids)、[權限狀態](guide:topic.adminApi#states)

## 存取金鑰 {#access-keys}

```
GET    /api/phoenix-mcp/admin/access-keys
POST   /api/phoenix-mcp/admin/access-keys
GET    /api/phoenix-mcp/admin/access-keys/{id}
PATCH  /api/phoenix-mcp/admin/access-keys/{id}
DELETE /api/phoenix-mcp/admin/access-keys/{id}
POST   /api/phoenix-mcp/admin/access-keys/{id}/rotate
GET    /api/phoenix-mcp/admin/access-keys/{id}/stats
GET    /api/phoenix-mcp/admin/access-keys/{id}/tools
GET    /api/phoenix-mcp/admin/access-keys/{id}/connection
GET    /api/phoenix-mcp/admin/access-keys/{id}/audit
GET    /api/phoenix-mcp/admin/access-keys/{id}/oauth
POST   /api/phoenix-mcp/admin/access-keys/{id}/oauth/window
DELETE /api/phoenix-mcp/admin/access-keys/{id}/oauth/window
DELETE /api/phoenix-mcp/admin/access-keys/{id}/oauth/sign-ins/{sign_in_id}
GET    /api/phoenix-mcp/admin/access-keys/archived
DELETE /api/phoenix-mcp/admin/access-keys/archived/{id}
```

使用它們建立、變更、輪換和撤銷金鑰，以及讀取其使用情況。`{id}` 是存取金鑰的 ID。

如果沒有有效金鑰使用該 ID，指定金鑰的端點會傳回此錯誤，除非其自己的表另有說明：

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

### 存取金鑰記錄 {#key-record}

大多數端點傳回金鑰的記錄。它絕不包含金鑰本身。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `id` | string | 金鑰的 ID。 |
| `name` | string | 金鑰的名稱。 |
| `created_at` | string | ISO 8601 時間。 |
| `created_by` | string | 建立它的管理員的 Home Assistant 使用者 ID。 |
| `expires_at` | string 或 null | ISO 8601 時間，或 `null` 表示永不過期。 |
| `revoked` | boolean | |
| `last_used_at` | string 或 null | 智慧體上次使用金鑰的時間。 |
| `updated_at` | string | 金鑰的最後變更。 |
| `pass_through` | boolean | 參見[直通模式](guide:topic.passThrough)。 |
| `use_assist_exposure` | boolean | 僅在 `pass_through` 為 `true` 時出現。 |
| `announce_all_tools` | boolean | |
| `confirm_inline_wait_seconds` | integer | 停用時為 `0`。 |
| `rate_limit_requests` | integer | 每分鐘請求數。`0` 會停用速率限制。 |
| `rate_limit_burst` | integer | 每秒請求數。 |
| `persona` | string | 角色標籤。 |
| `notes` | string 或 null | 給智慧體的備註。 |
| `oauth_enabled` | boolean | 應用程式是否可以透過 OAuth 登入來使用此金鑰。參見[OAuth 登入](guide:#oauth)。 |
| `permissions` | object | 權限樹，如[權限](guide:#permissions)所述。 |
| `presets` | array | 已儲存的預置，如[預置](guide:#presets)所述。 |
| `active_preset_id` | string 或 null | 目前的預置。金鑰的設定變更後，它仍為目前預置。 |
| `cap_*` | string | 每項能力一個欄位：`deny`、`allow` 或 `confirm`。 |

### 能力欄位 {#capability-fields}

每個金鑰都有這 33 個欄位，在 [Phoenix MCP Pro](guide:topic.pro) 中還多五個。每個欄位接受 `deny` 或 `allow`，標記為「是」的欄位還接受 `confirm`。`cap_dashboard_resources` 和 Pro 的 `cap_core_config` 拒絕 `allow`。

| 欄位 | 接受 `confirm` | 能力 |
|---|---|---|
| `cap_config_read` | 否 | [{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read) |
| `cap_camera_read` | 否 | [{{label:caps.cap_camera_read.label}}](guide:window.capabilities#camera-read) |
| `cap_template_render` | 否 | [{{label:caps.cap_template_render.label}}](guide:window.capabilities#template-render) |
| `cap_log_read` | 否 | [{{label:caps.cap_log_read.label}}](guide:window.capabilities#log-read) |
| `cap_log_control` | 是 | [{{label:caps.cap_log_control.label}}](guide:window.capabilities#log-control) |
| `cap_search` | 否 | [{{label:caps.cap_search.label}}](guide:window.capabilities#search) |
| `cap_registry_read` | 否 | [{{label:caps.cap_registry_read.label}}](guide:window.capabilities#registry-read) |
| `cap_traces` | 否 | [{{label:caps.cap_traces.label}}](guide:window.capabilities#traces) |
| `cap_diagnostics` | 否 | [{{label:caps.cap_diagnostics.label}}](guide:window.capabilities#diagnostics) |
| `cap_broadcast` | 否 | [{{label:caps.cap_broadcast.label}}](guide:window.capabilities#broadcast) |
| `cap_notify` | 是 | [{{label:caps.cap_notify.label}}](guide:window.capabilities#notify) |
| `cap_service_response` | 否 | [{{label:caps.cap_service_response.label}}](guide:window.capabilities#service-response) |
| `cap_automation_write` | 是 | [{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write) |
| `cap_script_write` | 是 | [{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write) |
| `cap_blueprint_write` | 是 | [{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write) |
| `cap_scene_write` | 是 | [{{label:caps.cap_scene_write.label}}](guide:window.capabilities#scene-write) |
| `cap_helper_write` | 是 | [{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write) |
| `cap_calendar_write` | 是 | [{{label:caps.cap_calendar_write.label}}](guide:window.capabilities#calendar-write) |
| `cap_physical_control` | 是 | [{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control) |
| `cap_restart` | 是 | [{{label:caps.cap_restart.label}}](guide:window.capabilities#restart) |
| `cap_integration_write` | 是 | [{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write) |
| `cap_integration_reconfigure` | 是 | [{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure) |
| `cap_lovelace_write` | 是 | [{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write) |
| `cap_registry_write` | 是 | [{{label:caps.cap_registry_write.label}}](guide:window.capabilities#registry-write) |
| `cap_radio_write` | 是 | [{{label:caps.cap_radio_write.label}}](guide:window.capabilities#radio-write) |
| `cap_energy_write` | 是 | [{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write) |
| `cap_statistics_write` | 是 | [{{label:caps.cap_statistics_write.label}}](guide:window.capabilities#statistics-write) |
| `cap_dashboard_resources` | 是 | [{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources) |
| `cap_backup` | 是 | [{{label:caps.cap_backup.label}}](guide:window.capabilities#backup) |
| `cap_filesystem` | 否 | [{{label:caps.cap_filesystem.label}}](guide:window.capabilities#filesystem) |
| `cap_yaml_edit` | 是 | [{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit) |
| `cap_esphome_yaml` | 否 | [{{label:caps.cap_esphome_yaml.label}}](guide:window.capabilities#esphome-yaml) |
| `cap_esphome_flash` | 是 | [{{label:caps.cap_esphome_flash.label}}](guide:window.capabilities#esphome-flash) |

Pro 新增 `cap_file_write`、`cap_yaml_write`、`cap_esphome_write`、`cap_core_config` 和 `cap_debug_read`。這五個欄位都接受 `confirm`。

相關：[拒絕存取、允許和確認](guide:window.capabilities#modes)

### 列出金鑰 {#key-list}

`GET /access-keys` 傳回有效金鑰記錄的裸 JSON 陣列。已撤銷和已過期的金鑰在[封存](guide:#key-archived)中。

### 建立金鑰 {#key-create}

`POST /access-keys` 建立金鑰。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `name` | string | 必填。3 到 32 個字母、數字、`-` 或 `_`。它必須不同於每個有效金鑰的名稱，忽略大小寫，並把 `-` 和 `_` 視為相同。已封存金鑰的名稱可以重複使用。 |
| `pass_through` | boolean | 預設 `false`。 |
| `confirm_pass_through` | boolean | 當 `pass_through` 為 `true` 時必須為 `true`。 |
| `use_assist_exposure` | boolean | 預設 `false`。僅在 `pass_through` 為 `true` 時保留。 |
| `expires_at` | string | 選填。未來的 ISO 8601 時間。沒有時區時，Phoenix 依 Home Assistant 的本地時間讀取，並以 UTC 儲存。省略該欄位表示永不過期；`null` 會被拒絕。 |
| `rate_limit_requests` | integer | 0 到 100,000（預設 60）。設為 0 可停用速率限制。 |
| `rate_limit_burst` | integer | 0 到 100,000（預設 10）。當 `rate_limit_requests` 為 0 時存為 0。 |
| `oauth_enabled` | boolean | 預設 `false`。`true` 還會開啟金鑰的登入時段。 |

`POST /access-keys` 會拒絕其他任何欄位。新金鑰一開始的角色為 `custom`，每項能力為 `deny`，權限樹為空。它的 `confirm_inline_wait_seconds` 為 0，`announce_all_tools` 為停用。之後用 [PATCH](guide:#key-change) 設定其餘內容。

回應為 `201`，包含新記錄以及 `access_key`，即金鑰本身：`phx_` 後接 64 個字元。Phoenix 僅在此回應中顯示它，請立即儲存。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.nameRequired` | 缺少 `name`。 |
| 400 | `invalid_request` | `adminError.accessKeyNameLengthPattern` | `name` 違反命名規則。`message_params` 包含 `min` 和 `max`。 |
| 400 | `invalid_request` | `adminError.booleanRequired` | `pass_through`、`use_assist_exposure` 或 `oauth_enabled` 不是布林值。`message_params` 指明 `field`。 |
| 400 | `invalid_request` | `adminError.passThroughConfirmationRequired` | `pass_through` 為 `true`，但沒有 `confirm_pass_through: true`。 |
| 503 | `service_unavailable` | `adminError.oauthKillSwitch` | 緊急停止開關開啟時 `oauth_enabled` 為 `true`。 |
| 400 | `invalid_request` | `adminError.oauthNoHttps` | `oauth_enabled` 為 `true`，但 Home Assistant 沒有 HTTPS 位址。 |
| 400 | `invalid_request` | `adminError.badExpiresAt` | `expires_at` 不是可用的時間。 |
| 400 | `invalid_request` | `adminError.expiresInPast` | `expires_at` 不在未來。 |
| 400 | `invalid_request` | `adminError.rateLimitsInteger` | 速率限制不是整數。 |
| 400 | `invalid_request` | `adminError.rateLimitsNonNegative` | 速率限制為負數。 |
| 400 | `invalid_request` | `adminError.rateLimitsMaximum` | 速率限制超過 `max`（100,000）。 |
| 400 | `invalid_request` | `adminError.unknownFields` | 本文包含該端點不接受的欄位。`message_params` 以 `fields` 列出它們。 |
| 409 | `conflict` | `adminError.accessKeyNameTaken` | 已有有效金鑰使用此名稱。 |

### 讀取金鑰 {#key-read}

`GET /access-keys/{id}` 傳回金鑰的記錄。

### 變更金鑰 {#key-change}

`PATCH /access-keys/{id}` 變更這些欄位的任意子集。回應為 `200`，包含更新後的記錄。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `name` | string | 與建立時相同的規則，並與每個其他有效金鑰比較。 |
| `pass_through` | boolean | 對已停用該選項的金鑰啟用它，還需要 `confirm_pass_through: true`。 |
| `confirm_pass_through` | boolean | 參見 `pass_through`。 |
| `use_assist_exposure` | boolean | 僅當金鑰最終啟用 `pass_through` 時允許。 |
| `announce_all_tools` | boolean | |
| `confirm_inline_wait_seconds` | integer | 0（關閉）或 30 到 180。 |
| `rate_limit_requests` | integer | 0 到 100,000。設為 0 也會把 `rate_limit_burst` 設為 0。 |
| `rate_limit_burst` | integer | 0 到 100,000。 |
| `persona` | string | 以下之一：`home_companion`、`read_only`、`voice_assistant`、`automation_builder`、`power_user`、`home_admin`、`new_user`、`dashboard_designer`、`maintenance`、`esphome`、`custom`。 |
| `notes` | string 或 null | 最多 2,000 個字元，以 Phoenix 把行尾轉換為 LF 並去除首尾空白後計算。Phoenix 會拒絕控制字元、雙向覆寫字元和標籤字元。`null` 或 `""` 會清除備註。 |
| `oauth_enabled` | boolean | 啟用它會開啟登入時段。停用它會結束該金鑰的每個 OAuth 登入，並取消這些登入排隊的核准，原因為 `oauth_turned_off`。 |
| `cap_*` | string | 任意[能力欄位](guide:#capability-fields)：`deny`、`allow` 或 `confirm`。 |

PATCH 拒絕不在此表中的任何欄位，且 `expires_at` 根本無法變更。

`persona` 設定金鑰的角色標籤，但不變更任何能力。如果同一請求還傳送了能力欄位，Phoenix 會依最終的能力設定標籤：使用完全相符的角色，否則為 `custom`。如果請求指定 `custom`，標籤保持為 `custom`。`home_companion` 金鑰保留其標籤。

角色為 `home_companion` 的金鑰一律停用 `pass_through` 和 `announce_all_tools`。要求啟用其中任一都會被拒絕。

重新命名金鑰會變更其感測器和裝置在 Home Assistant 中的顯示名稱。它們的實體 ID 保持不變。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.expiresImmutable` | 本文包含 `expires_at`。Phoenix 會在尋找金鑰之前檢查這一點。 |
| 400 | `invalid_request` | `adminError.unknownFields` | 本文包含該端點不接受的欄位。`message_params` 以 `fields` 列出它們。 |
| 400 | `invalid_request` | `adminError.nameRequired` | `name` 為空。 |
| 400 | `invalid_request` | `adminError.accessKeyNameLengthPattern` | `name` 違反命名規則。`message_params` 給出 `min` 和 `max`。 |
| 400 | `invalid_request` | `adminError.accessKeyNameTaken` | 另一個有效金鑰已使用此名稱。 |
| 400 | `invalid_request` | `adminError.booleanRequired` | 某個布林欄位使用了其他類型。`message_params` 指明 `field`。 |
| 400 | `invalid_request` | `adminError.passThroughConfirmationRequired` | `pass_through` 啟用但沒有 `confirm_pass_through: true`。 |
| 400 | `invalid_request` | `adminError.assistExposurePassThroughOnly` | 沒有直通模式卻使用了 `use_assist_exposure`。 |
| 503 | `service_unavailable` | `adminError.oauthKillSwitch` | 緊急停止開關開啟時開啟 `oauth_enabled`。 |
| 400 | `invalid_request` | `adminError.oauthNoHttps` | 啟用 `oauth_enabled`，但 Home Assistant 沒有 HTTPS 位址。 |
| 400 | `invalid_request` | `adminError.inlineWaitRange` | `confirm_inline_wait_seconds` 超出範圍。`message_params` 給出 `min` 和 `max`。 |
| 400 | `invalid_request` | `adminError.integerRequired` | 速率限制不是整數。`message_params` 指明 `field`。 |
| 400 | `invalid_request` | `adminError.nonNegativeRequired` | 速率限制為負數。`message_params` 指明 `field`。 |
| 400 | `invalid_request` | `adminError.maximumRequired` | 速率限制超過 100,000。`message_params` 給出 `field` 和 `max`。 |
| 400 | `invalid_request` | `adminError.unknownPersona` | `persona` 不是列出的值之一。 |
| 400 | `invalid_request` | `adminError.companionSettingRefused` | 請求為 {{label:personas.home_companion.label}} 金鑰啟用 `pass_through` 或 `announce_all_tools`。 |
| 400 | `invalid_request` | `adminError.notesString` | `notes` 不是字串或 `null`。 |
| 400 | `invalid_request` | `adminError.notesTooLong` | `notes` 超過 `max` 個字元。 |
| 400 | `invalid_request` | `adminError.notesInvalidCharacters` | `notes` 包含被拒絕的字元。 |
| 400 | `invalid_request` | `adminError.capabilityModeInvalid` | 某個 `cap_*` 值不是 `deny`、`allow` 或 `confirm`。`message_params` 指明 `capability`。 |
| 400 | `invalid_request` | `adminError.capabilityConfirmUnsupported` | 對不接受 `confirm` 的能力使用了 `confirm`。`message_params` 指明 `capability`。 |
| 400 | `invalid_request` | `adminError.capabilityAllowUnsupported` | 對一律需要核准的 `cap_dashboard_resources` 或 Pro 的 `cap_core_config` 使用了 `allow`。`message_params` 指明 `capability`。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

### 撤銷金鑰 {#key-revoke}

`DELETE /access-keys/{id}` 立即撤銷金鑰並將它移到封存。回應為 `204`，沒有本文。Phoenix 還會：

- 解除金鑰與{{label:settings.assistCard}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和{{label:settings.aiDecisionsHeading}}的關聯。
- 移除 Phoenix 為該金鑰建立的任何助理設定，以及任何{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}或{{label:settings.aiDecisionsHeading}}實體。如果該助理設定是 Home Assistant 唯一的一個，則會保留。
- 取消該金鑰排隊的核准。
- 捨棄其速率限制狀態和請求計數，並移除其感測器。
- 結束該金鑰的每個 OAuth 登入。
- 觸發 `phoenix_mcp_access_key_revoked` 事件，包含 `access_key_id`、`access_key_name`、`revoked_by` 和 `timestamp`。

相關：[{{label:accessKeys.revoke}}](guide:window.accessKeys#revoke)

### 輪換金鑰 {#key-rotate}

`POST /access-keys/{id}/rotate` 為金鑰提供新值，不接受本文。舊值以及該金鑰的每個 OAuth 登入都會立即失效。金鑰保留其速率限制狀態和計數。

輪換還會取消該金鑰下等待中的核准，原因為 `access_key_rotated`，因為持有舊值的人可能排隊了這些請求。來自{{label:settings.voiceCard}}、助理和{{label:settings.aiTaskCard}}的請求是例外，會保留。

回應為 `200`，包含記錄以及 `access_key`，即新值。與建立時一樣，Phoenix 只顯示一次。Phoenix 觸發 `phoenix_mcp_access_key_rotated` 事件，包含 `access_key_id`、`access_key_name`、`rotated_by` 和 `timestamp`。

相關：[{{label:accessKeys.rotate}}](guide:window.accessKeys#rotate)

### 金鑰統計 {#key-stats}

`GET /access-keys/{id}/stats` 傳回金鑰的請求計數。每次 Home Assistant 重新啟動後，計數會從 0 開始。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `access_key_id` | string | |
| `access_key_name` | string | |
| `request_count` | integer | 自重新啟動以來的請求數。 |
| `denied_count` | integer | 自重新啟動以來結果為 `denied` 或 `not_found` 的請求數。 |
| `rate_limit_hits` | integer | 自重新啟動以來因速率限制被拒絕的請求數。 |
| `last_used_at` | string 或 null | |
| `status` | string | `active` 或 `expired`。 |

### 金鑰工具 {#key-tools}

`GET /access-keys/{id}/tools` 列出 Phoenix 向使用此金鑰的智慧體提供的工具。它與此金鑰的 MCP 用戶端從 `tools/list` 取得的清單相同，取決於金鑰的角色和能力、金鑰能否控制任何實體，以及 ESPHome 是否可用。如果 `announce_all_tools` 已啟用，它會列出每個工具。

{{label:agentchat.title}} 不包含日期工具，因為它已經隨每則訊息向模型提供日期和時間。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `access_key_id` | string | |
| `persona` | string | 金鑰的角色。 |
| `count` | integer | 提供的工具數量。 |
| `catalog_bytes` | integer | 工具定義作為精簡 JSON 的大小。 |
| `loads_in_parts` | boolean | {{label:agentchat.title}} 在{{label:settings.toolLoadingLabel}}為{{label:settings.toolLoadingAuto}}時是否分批載入此目錄。 |
| `tools` | array | 每個工具一個物件，包含 `name`、`read_only` 和 `group`。`read_only` 說明工具是否只讀取。`group` 是 {{label:agentchat.title}} 分批載入工具時該工具所在的群組。對於 {{label:agentchat.title}} 一律傳送給模型的工具，它為 `null`。 |

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

### 連線檢查 {#key-connection}

`GET /access-keys/{id}/connection` 傳回 `last_used_at` 和 `request_count`。用該金鑰發出的每個請求都會增加 `request_count`，無論請求來自應用程式還是 Phoenix 功能。要檢查新應用程式是否已連線，請比較連線該應用程式前後的 `request_count`。

### OAuth 登入 {#oauth}

```
GET    /api/phoenix-mcp/admin/access-keys/{id}/oauth
POST   /api/phoenix-mcp/admin/access-keys/{id}/oauth/window
DELETE /api/phoenix-mcp/admin/access-keys/{id}/oauth/window
DELETE /api/phoenix-mcp/admin/access-keys/{id}/oauth/sign-ins/{sign_in_id}
GET    /api/phoenix-mcp/admin/oauth/summary
GET    /api/phoenix-mcp/admin/oauth/requests/{request_id}
POST   /api/phoenix-mcp/admin/oauth/requests/{request_id}/approve
POST   /api/phoenix-mcp/admin/oauth/requests/{request_id}/deny
```

`GET /access-keys/{id}/oauth` 傳回金鑰的登入狀態：

| 欄位 | 類型 | 說明 |
|---|---|---|
| `oauth_enabled` | boolean | |
| `window_open_until` | string 或 null | 登入時段關閉的時間；已關閉時為 `null`。 |
| `kill_switch` | boolean | |
| `public_url` | string 或 null | 應用程式應使用的 HTTPS 位址；Home Assistant 沒有該位址時為 `null`。 |
| `max_sign_ins` | integer | 一個金鑰最多可有的登入數（10）。 |
| `sign_ins` | array | 每項包含 `id`、`client_id`、`client_name`、`redirect_host`、`created_at`、`created_by` 和 `last_used_at`。 |

`GET /oauth/summary` 傳回 `keys`，以每個允許 OAuth 登入的金鑰 ID 為鍵。每一項包含 `sign_ins`（已登入應用程式的數量）和 `window_open_until`。回應中也包含 `kill_switch`。

`POST /access-keys/{id}/oauth/window` 把登入時段開啟 10 分鐘，並傳回同樣的狀態。它不接受本文。

`DELETE /access-keys/{id}/oauth/window` 提前關閉登入時段，並傳回同樣的狀態。緊急停止開關開啟時它也能使用。

`DELETE /access-keys/{id}/oauth/sign-ins/{sign_in_id}` 結束一個登入並傳回 `204`。它還會取消該登入排隊的核准，原因為 `oauth_sign_in_removed`。緊急停止開關開啟時它也能使用。

`GET /oauth/requests/{request_id}` 傳回一個等待中的請求。其欄位為 `id`、`client_id`、`client_host`、`client_name`、`verified`、`problem`。它還有 `redirect_host`、`loopback_only`、`created_at`、`expires_at` 和 `keys`。首次呼叫會擷取應用程式的中繼資料文件，每個請求只擷取一次。

`keys` 列出允許 OAuth 登入且登入時段處於開啟狀態的有效金鑰。`at_cap` 為 `true` 的金鑰已達到登入數量上限。

`POST /oauth/requests/{request_id}/approve` 接受 `access_key_id`，並傳回 `redirect_to`，即帶有 `code`、`state` 和 `iss` 的應用程式位址。請把瀏覽器轉到那裡。`POST .../deny` 傳回 `redirect_to`；如果應用程式未經驗證，則傳回 `null`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 503 | `service_unavailable` | `adminError.oauthKillSwitch` | 緊急停止開關已開啟。讀取登入狀態、拒絕請求、關閉登入時段和移除登入仍然可用。 |
| 404 | `not_found` | `adminError.oauthRequestExpired` | 請求已結束、已獲回覆或從未存在。 |
| 404 | `oauth_busy` | `adminError.oauthBusy` | 僅限 `GET`：來自同一 IP 位址的等待中請求已經太多，因此 Phoenix 沒有加入此請求，也沒有告知應用程式。 |
| 400 | `invalid_request` | `adminError.oauthClientNotVerified` | 核准一個應用程式未經驗證的請求。 |
| 400 | `invalid_request` | `adminError.oauthKeyNotEligible` | 金鑰不存在或已失效、已停用 OAuth，或沒有開放的登入時段。 |
| 409 | `conflict` | `adminError.oauthSignInLimit` | 金鑰已有 `max` 個登入。 |
| 400 | `invalid_request` | `adminError.accessKeyInactive` | 在已過期的金鑰上開啟登入時段。 |
| 400 | `invalid_request` | `adminError.oauthNotEnabled` | 在已停用 OAuth 的金鑰上開啟登入時段。 |
| 400 | `invalid_request` | `adminError.oauthNoHttps` | 在 Home Assistant 沒有 HTTPS 位址時開啟登入時段。 |
| 404 | `not_found` | `adminError.oauthSignInNotFound` | 此金鑰沒有使用此 ID 的登入。 |
| 503 | `service_unavailable` | `adminError.oauthSaveFailed` | 無法移除該登入。 |

相關：[應用程式的 OAuth 登入](guide:topic.connecting#oauth)、[智慧體端點](guide:topic.agentEndpoints#oauth)

### 金鑰稽核日誌 {#key-audit}

`GET /access-keys/{id}/audit` 傳回金鑰稽核列的裸陣列，最新的在前。管理員對金鑰所做的變更會以管理員身分記錄，因此不會出現在這裡。

| 查詢參數 | 說明 |
|---|---|
| `limit` | 最多 500（預設 100）。 |
| `offset` | 要跳過的列數。 |
| `outcome` | 以下之一：`allowed`、`denied`、`not_found`、`rate_limited`、`not_implemented`、`invalid_request`、`pending_approval`、`cancelled`、`unknown`。 |
| `ip` | 符合用戶端 IP 包含此文字的列。 |

每一列有 `request_id`、`timestamp`、`access_key_id`、`access_key_name`、`method`、`resource`、`outcome`、`client_ip` 和 `pass_through`。列還可能包含 `payload`、`preset`、`stale_tools_advisory`、`ha_user_id` 和 `originating_access_key_id`。

由早期版本的 Phoenix 寫入的列還可能包含 `mesa_advisory`，Phoenix 已不再設定它。

由 OAuth 登入發出的請求所寫入的條目還有 `oauth_app`，包含該登入的 `name` 和 `host`。

由 Phoenix 呼叫的 AI 模型發出的請求所寫入的條目還有 `provider` 和 `model`：提供者類型和所用的模型。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badPagination` | `limit` 或 `offset` 不是整數。 |
| 400 | `invalid_request` | `adminError.paginationNonNegative` | `limit` 或 `offset` 為負數。 |
| 400 | `invalid_request` | `adminError.outcomeFilterUnknown` | `outcome` 不是列出的值之一。`message_params` 給出 `value`。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

### 已封存金鑰 {#key-archived}

`GET /access-keys/archived` 傳回已撤銷和已過期金鑰的裸陣列。每個條目有 `id`、`name`、`created_at`、`created_by`、`revoked_at`、`revoked`、`expires_at` 和 `last_used_at`。已過期的金鑰顯示 `revoked: false`。

`DELETE /access-keys/archived/{id}` 永久刪除已封存記錄。回應為 `204`，沒有本文。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.archivedAccessKeyNotFound` | 沒有已封存記錄具有此 ID。 |

## 預置 {#presets}

```
POST   /api/phoenix-mcp/admin/access-keys/{id}/presets
PATCH  /api/phoenix-mcp/admin/access-keys/{id}/presets/{pid}
DELETE /api/phoenix-mcp/admin/access-keys/{id}/presets/{pid}
POST   /api/phoenix-mcp/admin/access-keys/{id}/presets/{pid}/apply
```

預置會儲存金鑰的設定，以便您之後切回。`{pid}` 是預置的 ID。每個預置端點都傳回金鑰的記錄。

預置預設為關閉。請先啟用 `access_key_presets_enabled` 設定。在此之前，每個預置端點都會在尋找金鑰之前傳回 `403`。

預置會儲存金鑰的設定：`caps`（每一項能力）、`persona`、`permissions`、`pass_through`、`use_assist_exposure` 和 `announce_all_tools`。

它還儲存 `confirm_inline_wait_seconds`、`rate_limit_requests` 和 `rate_limit_burst`，以及自己的 `id`、`name` 和 `created_at`。金鑰的名稱和備註不屬於其中。

每個金鑰最多儲存八個預置。預置名稱去除首尾空白後為 1 到 40 個字元，不能包含 `<`、`>`、`"`、`'`、`&` 或 `;`。同一金鑰內的名稱必須不同，忽略大小寫。

每個預置端點還可能傳回：

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 403 | `forbidden` | `adminError.presetsDisabled` | `access_key_presets_enabled` 已停用。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

### 儲存預置 {#preset-create}

`POST /access-keys/{id}/presets` 把金鑰的目前設定儲存為新預置，並使其成為目前預置。回應為 `201`。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `name` | string | 必填。遵循[預置](guide:#presets)中的預置名稱規則。 |

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.nameRequired` | 缺少 `name`。 |
| 400 | `invalid_request` | `adminError.presetNameTooLong` | `name` 超過 `max` 個字元。 |
| 400 | `invalid_request` | `adminError.presetNameInvalidCharacters` | `name` 包含被拒絕的字元。 |
| 400 | `invalid_request` | `adminError.presetNameTaken` | 金鑰已有使用此名稱的預置。 |
| 400 | `invalid_request` | `adminError.presetLimitReached` | 金鑰已有 8 個預置。`message_params` 包含 `max`。 |
| 400 | `invalid_request` | `adminError.presetSaveRejected` | Phoenix 拒絕了傳送的預置。 |
| 400 | `invalid_request` | `adminError.unknownFields` | 本文包含該端點不接受的欄位。`message_params` 以 `fields` 列出它們。 |

### 重新命名預置 {#preset-rename}

`PATCH /access-keys/{id}/presets/{pid}` 重新命名預置。本文和名稱錯誤與儲存時相同。回應為 `200`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.presetRenameRejected` | 此金鑰的另一個預置使用了該名稱。 |
| 404 | `not_found` | `adminError.presetNotFound` | 金鑰沒有此 ID 的預置。 |

### 刪除預置 {#preset-delete}

`DELETE /access-keys/{id}/presets/{pid}` 刪除目前未使用的預置。它不接受本文，並傳回 `200` 和記錄，而不是 `204`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.presetDeleteRejected` | 該預置是目前預置。 |
| 404 | `not_found` | `adminError.presetNotFound` | 金鑰沒有此 ID 的預置。 |

### 套用預置 {#preset-apply}

`POST /access-keys/{id}/presets/{pid}/apply` 讓金鑰符合預置，並將其標記為目前預置。回應為 `200`。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `confirm_pass_through` | boolean | 選填。當預置為已停用直通模式的金鑰啟用直通模式時，必須為 `true`。 |

在切換到不同預置之前，Phoenix 會把金鑰的目前設定儲存到目前預置中。再次套用目前預置，會把金鑰恢復為該預置儲存的狀態。

套用會設定角色、直通模式、助理公開範圍、工具宣告、同步等待核准、速率限制、能力和權限樹。它還會重設金鑰的速率限制計數。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.presetPassThroughConfirmationRequired` | 預置啟用直通模式，但本文缺少 `confirm_pass_through: true`。 |
| 400 | `invalid_request` | `adminError.unknownFields` | 本文包含該端點不接受的欄位。`message_params` 以 `fields` 列出它們。 |
| 404 | `not_found` | `adminError.presetNotFound` | 金鑰沒有此 ID 的預置。 |

## 權限 {#permissions}

```
GET    /api/phoenix-mcp/admin/access-keys/{id}/permissions
PUT    /api/phoenix-mcp/admin/access-keys/{id}/permissions
PATCH  /api/phoenix-mcp/admin/access-keys/{id}/permissions/domains/{node}
PATCH  /api/phoenix-mcp/admin/access-keys/{id}/permissions/devices/{node}
PATCH  /api/phoenix-mcp/admin/access-keys/{id}/permissions/entities/{node}
GET    /api/phoenix-mcp/admin/access-keys/{id}/permissions/integration-options
POST   /api/phoenix-mcp/admin/access-keys/{id}/permissions/bulk-select
```

這些端點讀取和設定權限樹：金鑰可以讀取和控制哪些域、裝置和實體。每個節點有一個 `state` 和一個選填的 `hint`，供智慧體使用。

```json
{
  "domains":  { "light": { "state": "YELLOW", "hint": null } },
  "devices":  { "<device_id>": { "state": "GREEN", "hint": "Desk lamp" } },
  "entities": { "light.desk": { "state": "RED", "hint": null } }
}
```

節點 ID 遵循[路徑中的 ID](guide:topic.adminApi#ids)：域在 `domains` 下，裝置 ID 在 `devices` 下，實體 ID 在 `entities` 下。狀態參見[權限狀態](guide:topic.adminApi#states)。

相關：[權限如何判定](guide:topic.permissionResolution)、[{{label:accessKeys.permissionsTree}}](guide:window.permissions)

### 讀取權限樹 {#permissions-read}

`GET /access-keys/{id}/permissions` 傳回權限樹。

### 取代權限樹 {#permissions-replace}

`PUT /access-keys/{id}/permissions` 用本文取代整個權限樹。回應為 `200`，包含新權限樹。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `domains`、`devices`、`entities` | object | 每個都把節點 ID 對應到節點物件。Phoenix 忽略其他頂層欄位。 |
| `state` | string | 在每個節點中。預設為 `GREY`。 |
| `hint` | string 或 null | 在每個節點中。最多 200 個字元，依傳送內容原樣保留。 |

要清除所有權限，請傳送 `{"domains": {}, "devices": {}, "entities": {}}`。

相關：[{{label:workspace.clearAllPermissions}}](guide:window.permissions#clear-all)

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.permissionSectionObject` | 某個 `section` 不是物件。 |
| 400 | `invalid_request` | `adminError.permissionNodeObject` | 某個 `node` 不是物件。 |
| 400 | `invalid_request` | `adminError.nodeIdTooLong` | 某個節點 ID 超過 255 個字元。 |
| 400 | `invalid_request` | `adminError.nodeIdInvalidChars` | 某個節點 ID 包含被拒絕的字元。 |
| 400 | `invalid_request` | `adminError.badDomain` | 某個域 ID 不是有效域。 |
| 400 | `invalid_request` | `adminError.badEntityId` | 某個實體 ID 不是有效實體 ID。 |
| 400 | `invalid_request` | `adminError.permissionStateInvalidDomain`、`adminError.permissionStateInvalidDevice` 或 `adminError.permissionStateInvalidEntity` | 節點的 `state` 不是四種之一。`message_key` 指明節點類型；`message_params` 給出 `state`、`node` 和 `states`。 |
| 400 | `invalid_request` | `adminError.permissionHintString` | 節點的 `hint` 不是字串或 `null`。 |
| 400 | `invalid_request` | `adminError.permissionHintTooLong` | 節點的 `hint` 超過 `max` 個字元。 |
| 400 | `invalid_request` | `adminError.permissionTreeInvalid` | 權限樹無法依傳送內容儲存。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

### 設定一個節點 {#permissions-node}

`PATCH /access-keys/{id}/permissions/domains/{node}`、`.../devices/{node}` 和 `.../entities/{node}` 設定一個節點。`{node}` 是域、裝置 ID 或實體 ID。回應為 `200`，包含整個權限樹。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `state` | string | 必填。四種狀態之一。 |
| `hint` | string 或 null | 選填。最多 200 個字元。省略它可保留節點的提示；`null` 或 `""` 會清除它。 |

在沒有提示的節點上設定 `GREY` 會移除該節點。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.nodeIdTooLong` | `{node}` 超過 255 個字元。Phoenix 會先檢查節點 ID。 |
| 400 | `invalid_request` | `adminError.nodeIdInvalidChars` | `{node}` 包含被拒絕的字元。 |
| 400 | `invalid_request` | `adminError.badDomain` | `{node}` 不是有效域。 |
| 400 | `invalid_request` | `adminError.badEntityId` | `{node}` 不是有效實體 ID。 |
| 400 | `invalid_request` | `adminError.stateAllowed` | `state` 缺少或不是四種之一。`message_params` 列出 `states`。 |
| 400 | `invalid_request` | `adminError.hintString` | `hint` 不是字串或 `null`。 |
| 400 | `invalid_request` | `adminError.hintTooLong` | `hint` 超過 `max` 個字元。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

### 整合選項 {#integration-options}

`GET /access-keys/{id}/permissions/integration-options` 列出可與[批次選取](guide:#bulk-select)一起使用的整合。回應為 `{"integrations": [...]}`，依標題、域和條目 ID 排序。

每個至少擁有一個裝置或一個無裝置且有目前狀態之實體的設定條目，都對應一列：

| 欄位 | 類型 | 說明 |
|---|---|---|
| `entry_id` | string | 用作 `selector_id`。 |
| `domain` | string | 整合的域。 |
| `title` | string | 條目的標題。 |
| `device_count` | integer | |
| `deviceless_entity_count` | integer | |
| `device_ids` | array | |
| `entity_ids` | array | 沒有裝置、已啟用且有目前狀態的實體。 |
| `registry_only_deviceless_count` | integer | 沒有裝置，且已停用或沒有目前狀態的實體。 |
| `required_domain_ids` | array | |
| `shared_device_count` | integer | |

### 批次選取 {#bulk-select}

`POST /access-keys/{id}/permissions/bulk-select` 為分區、分類或整合中的所有內容設定一種狀態。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `selector_type` | string | `area`、`label` 或 `integration`。 |
| `selector_id` | string | 必填。分區 ID、分類 ID 或設定條目 ID。 |
| `state` | string | 四種狀態之一。 |

- 整合會設定其裝置節點及其沒有裝置的實體節點。
- 分區或分類只設定實體節點，適用於分區或分類符合的每個實體。實體的分類包括其裝置的分類。
- 現有提示會保留。使用 `GREY` 時，沒有提示的節點會被移除，有提示的節點保持為 `GREY`。

回應包含新權限樹和摘要：

```json
{
  "permissions": { "domains": {}, "devices": {}, "entities": {} },
  "summary": {
    "selector_type": "area", "selector_id": "kitchen", "state": "GREEN",
    "device_count": 0, "entity_count": 12,
    "registry_only_deviceless_count": 0, "required_domain_ids": [],
    "shared_device_count": 0
  }
}
```

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.selectorTypeInvalid` | `selector_type` 不是三者之一。 |
| 400 | `invalid_request` | `adminError.selectorIdRequired` | `selector_id` 缺少或為空。 |
| 400 | `invalid_request` | `adminError.stateAllowed` | `state` 不是四種之一。`message_params` 列出 `states`。 |
| 404 | `not_found` | `adminError.permissionSelectionNotFound` | 條目不存在，或沒有實體符合該分區或分類。Phoenix 會在尋找金鑰之前檢查這一點。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

相關：[{{label:selectBy.menu}}](guide:window.permissions#select-by)

## 實體提示 {#entity-hints}

```
GET    /api/phoenix-mcp/admin/entity-hints
PUT    /api/phoenix-mcp/admin/entity-hints/{entity_id}
```

全域提示會向金鑰能看到該實體的每個智慧體描述這個實體。

智慧體會先看到金鑰實體節點上的提示，然後是裝置節點，再是域節點，最後才是全域提示。Phoenix 會移除看起來像機密的文字，並把金鑰無法存取的實體 ID 取代為 `<redacted-entity>`。

相關：[實體提示](guide:window.permissions#hints)

### 讀取全域提示 {#hints-read}

`GET /entity-hints` 傳回每個全域提示：

```json
{ "entity_hints": { "light.desk": "Desk lamp by the window" } }
```

### 設定全域提示 {#hints-set}

`PUT /entity-hints/{entity_id}` 設定或清除一個提示。回應為整個 `entity_hints` 對應表。Phoenix 只檢查實體 ID 的格式，不檢查實體是否存在。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `hint` | string 或 null | 去除首尾空白後最多 200 個字元。`null`、`""` 或沒有 `hint` 欄位會清除它。 |

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badEntityId` | `{entity_id}` 不是有效實體 ID。 |
| 400 | `invalid_request` | `adminError.hintString` | `hint` 不是字串或 `null`。 |
| 400 | `invalid_request` | `adminError.hintTooLong` | `hint` 超過 `max` 個字元。 |

## 實體 {#entities}

```
GET    /api/phoenix-mcp/admin/entities
GET    /api/phoenix-mcp/admin/access-keys/{id}/resolve/{entity_id}
GET    /api/phoenix-mcp/admin/access-keys/{id}/scope
```

這些端點顯示{{label:accessKeys.permissionsTree}}所看到的您的家，以及一個金鑰可以存取什麼。

### 實體樹 {#entity-tree}

`GET /entities` 傳回家中的實體，依域和裝置分組。它不分頁。Phoenix 會快取該樹；新增任何非空值的 `force_reload` 可重建它。

```json
{
  "light": {
    "devices": {
      "<device_id>": {
        "device_id": "...", "parent_device_id": null, "name": "...",
        "area_id": "...", "area_name": "...", "entities": ["light.desk"]
      }
    },
    "deviceless_entities": ["light.porch"],
    "entity_details": {
      "light.desk": {
        "entity_id": "light.desk", "friendly_name": "...", "device_id": "...",
        "area_id": "...", "area_name": "...", "labels": [{"id": "...", "name": "..."}],
        "platform": "..."
      }
    }
  }
}
```

- Phoenix 會排除已停用的實體、`phoenix_mcp` 域和它自己的實體。
- 有狀態但沒有登錄檔條目的實體會出現在 `deviceless_entities` 中。
- 子裝置的主裝置會出現在子裝置所在的每個域中。
- `person`、`tag` 和 `zone` 一律存在，即使為空。
- 實體的 `labels` 包括其裝置的分類。
- 被 Home Assistant 變成其他類型的開關還有 `converted_to`，列出新實體。每項給出其 `entity_id`、`device_id`、`platform` 和 `area_id`。

### 解釋一項權限 {#resolve}

`GET /access-keys/{id}/resolve/{entity_id}` 顯示 Phoenix 如何判定金鑰對某個實體的權限。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `entity_id` | string | |
| `resolution_path` | array | `{level, state}` 步驟，最外層在前。 |
| `effective` | string | `WRITE`、`READ`、`DENY`、`NO_ACCESS` 或 `NOT_FOUND`。 |
| `effective_hint` | string 或 null | 智慧體看到的提示，順序見[實體提示](guide:#entity-hints)。 |

`level` 的取值依次為 `global`（一律為 `GREY`）、`domain:<domain>`，然後是對實體之上每個裝置的 `device:<name>`（主裝置在前），最後是 `entity:<entity_id>`。裝置層級顯示裝置名稱，而不是其 ID。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badEntityId` | `{entity_id}` 不是有效實體 ID。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 沒有有效金鑰具有此 ID。 |

相關：[權限如何判定](guide:topic.permissionResolution)

### 金鑰範圍 {#scope}

`GET /access-keys/{id}/scope` 列出金鑰可以讀取和控制的實體。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `access_key_id` | string | |
| `access_key_name` | string | |
| `readable` | array | 實體 ID，已排序。 |
| `writable` | array | 實體 ID，已排序。 |
| `persona` | string | |
| `capability_flags` | object | 金鑰儲存的能力值，在直通模式套用之前。 |
