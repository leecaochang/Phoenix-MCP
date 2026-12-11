---
{ "id": "topic.adminApiApprovals", "title": "核准與變更端點", "parent": "topic.adminApi", "order": 20, "keywords": ["核准 API", "核准", "拒絕", "取消", "版本", "回復", "還原", "復原", "需要關注", "卡片目錄"], "sectionKeywords": { "approvals": ["待處理", "approval_id", "PendingApproval"], "list-approvals": ["in_progress", "狀態篩選", "access_key_id"], "approve": ["approvalExecutionInterrupted", "approvalProcessing", "killSwitchEngaged", "approvalCapabilityDenied", "approvalAccessKeyInactive", "execution_failed", "refused_before_write"], "batch-approve": ["approval_ids", "批次", "applied", "remaining", "全部核准"], "reject": ["原因", "closure_reason"], "cancel": ["DELETE", "admin_cancelled"], "claims": ["phoenix_mcp_approval_claimed", "phoenix_mcp_approval_resolved", "claim", "認領", "事件"], "history": ["版本", "resource_type", "resource_id", "truncated"], "read-version": ["restore_refusals", "restore_active_content", "yaml_tags", "audit_only", "template_incompatible", "entity_missing"], "restore-version": ["expected_latest_id", "stale_version", "restore_unverified", "rollback", "side"], "attention": ["attention", "未知結果", "checked_outcome", "行事曆"], "recovery": ["config-recovery", "安全副本", "快照", "phase"], "recovery-action": ["inspect", "reviewed", "delete", "recoveryBlocked"], "recovery-restore": ["isError", "recoveryManualOnly", "zigbee"], "card-catalog": ["自訂卡片", "收集", "resource_fingerprint", "stub_config"] } }
---
使用這些端點處理核准、設定歷史、復原記錄、{{label:attention.title}}和儀表板卡片目錄。登入、錯誤本文和請求主體請參閱[管理 API](guide:topic.adminApi)。

相關：[錯誤](guide:topic.adminApi#errors)、[請求主體](guide:topic.adminApi#bodies)、[核准如何運作](guide:topic.approvalLifecycle)、[{{label:shell.tabChanges}}記錄哪些內容](guide:topic.configurationHistory)

## 核准 {#approvals}

```
GET    /api/phoenix-mcp/admin/approvals
GET    /api/phoenix-mcp/admin/approvals/{approval_id}
DELETE /api/phoenix-mcp/admin/approvals/{approval_id}
POST   /api/phoenix-mcp/admin/approvals/{approval_id}/approve
POST   /api/phoenix-mcp/admin/approvals/batch/approve
POST   /api/phoenix-mcp/admin/approvals/{approval_id}/reject
```

使用它們審核、核准、拒絕或取消智慧體正在等待的操作。針對單一核准的端點傳回此核准記錄：

| 欄位 | 說明 |
|---|---|
| `id` | 核准 ID。 |
| `access_key_id`、`access_key_name` | 發起請求的存取金鑰。 |
| `tool_name`、`cap_name` | 被暫緩等待核准的工具，以及它需要的能力。 |
| `args` | 智慧體傳送的工具參數。用於登入的值（例如存取金鑰和權杖）以及每個以 `_` 開頭的鍵都顯示為 `<redacted>`。 |
| `diff` | 提議的變更。其中的護欄原因會寫出每個實體，包括該存取金鑰無法讀取的實體。 |
| `status` | `pending`、`approved`、`rejected`、`failed`、`expired` 或 `cancelled`。 |
| `created_at`、`expires_at`、`resolved_at` | 請求時間、過期時間和結束時間。 |
| `approved_by_user_id`、`approved_at` | 誰核准了它，以及何時。 |
| `closure_reason` | 為什麼它未執行就結束，或為什麼執行失敗。取值見下文。 |
| `result` | 核准後工具的結果，形式為 `{ tool_result, outcome }`。`tool_result` 是智慧體讀取的內容。如果重新啟動讓 Phoenix 在儲存結果前就結束，則改為 `{ "restarted": true }`。 |
| `request_id`、`client_ip` | 發起請求的智慧體請求。 |
| `oauth_app` | 透過 OAuth 登入發出請求的應用程式的 `name` 和 `host`；直接用金鑰發出的請求為 `null`。 |
| `provider`, `model` | 發出請求的 Phoenix AI 模型的提供者類型和模型；其他請求為 `null`。 |
| `household_request`、`ha_user_id` | 當請求由{{label:settings.assistCard}}、{{label:settings.voiceCard}}或{{label:settings.aiTaskCard}}傳送時，`household_request` 為 `true`。`ha_user_id` 是請求背後的 Home Assistant 使用者、{{label:settings.healthLabel}}修復背後的管理員，或 `null`。 |
| `plan_id` | 由智慧體同一輪次提出的{{label:settings.healthLabel}}修復共用，或為 `null`。 |
| `execution_started_at` | 已核准的操作開始執行的時間。 |

`closure_reason` 是您自己的拒絕原因，或以下值之一：

```text
access_key_inactive        capability_denied
kill_switch                admin_cancelled
access_key_revoked         access_key_expired
phoenix_mcp_data_wiped     execution_interrupted
execution_failed           agent_chat_ended
agent_chat_wait_timed_out  integration_removed
recovery_review_replaced   phoenix_mcp_restarted
access_key_rotated         oauth_sign_in_removed
oauth_turned_off           oauth_sign_in_ended
health_grant_ended         health_finding_closed
health_disabled            health_grant_ending
approval_format_incompatible
```

核准結束約一小時後，Phoenix 會清空 `args` 和 `diff`，並把 `result` 設為 `null`。如果 `closure_reason` 為 `execution_interrupted`，Phoenix 會保留它們七天。

相關：[核准](guide:window.approvals)、[它可能如何結束](guide:topic.approvalLifecycle#outcomes)

### 列出核准 {#list-approvals}

列出核准，最新的在前。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `status` | query, string | 僅列出狀態完全為此值的核准。未知值傳回空清單。 |
| `access_key_id` | query, string | 僅列出此存取金鑰的核准。 |
| `limit` | query, integer | 預設 50，最多 500。更大的值視為 500。 |
| `offset` | query, integer | 預設 0。 |

回應為 `{ approvals, total, in_progress, limit, offset }`，`approvals` 中的每一項都是記錄加上 `in_progress`。

Phoenix 執行已核准的操作時，該標誌為 `true`。如果操作一直沒有回報結果，該標誌會保持 `true`，直到 Phoenix 關閉該核准。對於 `in_progress: true` 的核准，即使其狀態仍為 `pending`，也不要處理它。

頂層的 `in_progress` 表示 `total` 個核准中有多少個已在執行。使用 `status=pending` 時，`total` 減去該數字，就是工具列上的{{label:shell.tabApprovals}}計數。您一核准某個請求，它就不再計入該計數。

錯誤：[請求主體](guide:topic.adminApi#bodies)中的分頁錯誤。

### 讀取單一核准 {#read-approval}

傳回核准記錄加上 `in_progress`，與[列出核准](guide:#list-approvals)相同。

已核准、已拒絕、已取消或失敗的核准還有 `agent_outcome`，即智慧體收到的有關該決定的文字。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.approvalNotFound` | 沒有核准具有此 ID。 |

### 核准 {#approve}

核准一個待處理的請求，並依智慧體的請求執行暫緩的操作。本文是選用的。只有當請求的 `diff` 含有 `approver_input` 時才傳送 `{ "secret_value": "..." }`。Phoenix 只把這個值交給這一次執行，從不儲存或傳回它。批次操作不能核准這類請求。

Phoenix 依錯誤表列出的順序檢查核准，並在執行任何內容之前把 `execution_started_at` 儲存到磁碟。`approvalRecordFailed` 之後的各列說明此後可能出現的問題。

如果某次執行到達操作卻從未回報，`execution_started_at` 會保持設定。在 Phoenix 關閉該核准之前，之後每次核准、拒絕或取消呼叫都會傳回 `409`。

如果用戶端中斷連線，操作仍會完成。請從記錄或 `phoenix_mcp_approval_resolved` 事件讀取結果。

復原審核，以及 `cap_name` 為 `rule_confirm` 的核准，會跳過能力檢查。復原審核還會跳過緊急停止開關檢查。`rule_confirm` 核准執行時，操作仍需要其能力，因此如果該能力現在為{{label:caps.modeDeny}}，它會失敗。

回應為 `200`，包含更新後的記錄：

- 操作已執行，或 Phoenix 停止等待時仍在執行，則為 `status: "approved"`。
- 工具傳回錯誤時 `status: "failed"`，且 `closure_reason: "execution_failed"`。這仍是 `200`。
- 工具已傳送變更，但 Home Assistant 回報失敗，或工具無法確認變更是否生效時 `status: "failed"`，且 `closure_reason: "execution_interrupted"`。重試前請先檢查結果。這仍是 `200`。
- `result` 為 `{ tool_result, outcome }`。當工具在寫入任何內容之前拒絕，或取消了從未開始播放的媒體時，它會加上 `refused_before_write: true`。
- 已經結束的核准會原樣傳回。

Phoenix 最多等待 Home Assistant 操作 30 秒，或最多等待通知 15 秒。此後仍在執行的操作通常會繼續進行，`tool_result` 中的文字會帶有 `partial: true`。如果它之後失敗，只有 Home Assistant 日誌會顯示。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 409 | `conflict` | `adminError.approvalWipeInProgress` | Phoenix 資料正在被刪除。 |
| 404 | `not_found` | `adminError.approvalNotFound` | 沒有核准具有此 ID。 |
| 409 | `conflict` | `adminError.approvalProcessing` | 另一個核准呼叫正在執行它。 |
| 409 | `conflict` | `adminError.approvalExecutionInterrupted` | 較早的核准呼叫已到達操作，但從未回報。在做其他任何事情之前，請檢查結果。 |
| 400 | `invalid_request` | `adminError.approvalSecretValueMissing` | 請求需要一個值，但本文沒有 `secret_value`，或它為空。請求保持待處理。 |
| 400 | `invalid_request` | `adminError.approvalSecretValueTooLong` | `secret_value` 超過 4,096 個字元。請求保持待處理。 |
| 400 | `invalid_request` | `adminError.approvalSecretValueControl` | `secret_value` 含有換行字元或其他控制字元。請求保持待處理。 |
| 400 | `invalid_request` | `adminError.approvalTakesNoSecretValue` | 本文含有 `secret_value`，但請求不需要值。請求保持待處理。 |
| 409 | `conflict` | `adminError.approvalExpired` | 它已超過 `expires_at`，因此本次呼叫以 `expired` 關閉它。沒有執行任何內容。 |
| 404 | `not_found` | `adminError.approvalAccessKeyInactive` | 存取金鑰不再有效。Phoenix 以 `cancelled` 關閉核准，原因為 `access_key_inactive`。 |
| 409 | `conflict` | `adminError.approvalHealthEnding` | 您的健康存取結束得太早，此修復無法完成。Phoenix 以 `cancelled` 關閉核准，原因為 `health_grant_ending`。沒有執行任何操作。 |
| 404 | `not_found` | `adminError.approvalCredentialEnded` | 請求到達之後金鑰已輪換，或發出請求的 OAuth 登入已結束。Phoenix 以 `cancelled` 關閉核准，原因為 `access_key_rotated` 或 `oauth_sign_in_ended`。 |
| 403 | `forbidden` | `adminError.approvalCapabilityDenied` | 此金鑰的能力現在設為{{label:caps.modeDeny}}。Phoenix 以 `failed` 關閉核准，原因為 `capability_denied`。 |
| 503 | `service_unavailable` | `adminError.killSwitchEngaged` | 緊急停止開關已開啟。Phoenix 以 `cancelled` 關閉核准，原因為 `kill_switch`。 |
| 409 | `conflict` | `adminError.healthDisabled` | 該請求是健康檢查修復，且{{label:settings.healthLabel}}已停用。Phoenix 以 `cancelled` 關閉核准，原因為 `health_disabled`。沒有執行任何操作。 |
| 503 | `service_unavailable` | `adminError.approvalRecordFailed` | Phoenix 無法儲存 `execution_started_at`，或無法關閉已不能執行的核准。沒有執行任何內容，核准仍為待處理。 |
| 400 | `invalid_request` | `adminError.approvalExecutorMissing` | Phoenix 沒有執行此工具的方式。沒有執行任何內容。 |
| 500 | `internal_error` | `adminError.approvalExecutionUncertain` | 執行引發錯誤。Phoenix 以 `failed` 關閉核准，原因為 `execution_interrupted`，您無法再核准它。 |
| 500 | `internal_error` | `adminError.approvalOutcomeNotSaved` | 操作已完成，但 Phoenix 無法把結果儲存到核准中。您無法再核准它。稽核日誌中它的 `approval/executed` 或 `approval/failed` 條目會說明發生了什麼。 |

在該稽核日誌條目中，`finalization` 說明 Phoenix 為什麼無法儲存結果：

- `not_saved`：儲存失敗。之後 Phoenix 會以 `failed` 關閉核准，原因為 `execution_interrupted`。
- `missing_after_execution`：操作執行期間，核准消失了。
- `conflict`：操作執行期間，核准以另一種狀態結束。

這六個錯誤會永久關閉核准，即使原因看起來是暫時的：`approvalAccessKeyInactive`、`approvalHealthEnding`、`approvalCredentialEnded`、`approvalCapabilityDenied`、`killSwitchEngaged` 和 `healthDisabled`。之後修復原因也不會重新開啟核准。

### 核准多個 {#batch-approve}

依序逐個核准一組請求，步驟與[核准](guide:#approve)相同。除非 `continue_on_failure` 為 `true`，批次會在第一個未傳回 `200` 且 `status: "approved"` 的核准處停止。如果用戶端中斷連線，正在執行的核准會完成，其餘核准維持待處理。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `approval_ids` | 字串陣列 | 必填。1 到 50 個 ID，每個為非空字串，不能重複。 |
| `continue_on_failure` | 布林值 | 選用，預設為 `false`。為 `true` 時，Phoenix 會嘗試每個核准，回應會增加 `failures`。健康檢查計畫會使用它，因為其中的修復彼此獨立。 |

有效的請求一律回應 `200`：

```json
{
  "applied": [{ "approval_id": "...", "tool_name": "..." }],
  "failed": {
    "approval_id": "...",
    "tool_name": "...",
    "status": 409,
    "error": "conflict",
    "message": "...",
    "message_key": "adminError.approvalProcessing"
  },
  "remaining": ["..."]
}
```

- `applied` 列出成功執行的核准。已經核准的核准也算作已套用。
- 當每個核准都已套用時，`failed` 為 `null`。否則，它描述第一個未套用的核准。
- 在 `failed` 中，`status` 是 HTTP 狀態，`error` 是錯誤代碼。沒有代碼時，`error` 為 `closure_reason`，否則為 `"failed"`。
- 當項目的錯誤帶有 `message_key` 和 `message_params` 時，`failed` 也會攜帶它們。
- `remaining` 列出批次未嘗試的 ID。如果 `continue_on_failure` 為 `true`，它為空。
- `failures` 僅在 `continue_on_failure` 為 `true` 時出現。它列出所有未套用的核准，格式與 `failed` 相同。它的第一項就是 `failed`。

批次嘗試的每個核准都會新增其一般稽核日誌條目，批次還會新增一筆帶有計數的 `approval/batch_approve` 條目。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.approvalIdsNonEmpty` | `approval_ids` 缺少、為空，或包含非空字串以外的內容。 |
| 400 | `invalid_request` | `adminError.approvalIdsUnique` | 某個 ID 重複。 |
| 400 | `invalid_request` | `adminError.approvalBatchMaximum` | 超過 50 個 ID。`message_params.max` 為 50。 |
| 400 | `invalid_request` | `adminError.approvalBatchContinueBoolean` | `continue_on_failure` 不是布林值。 |

### 拒絕 {#reject}

拒絕待處理的核准，使操作永不執行。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `reason` | string | 選填。儲存在 `closure_reason` 中。 |

回應為更新後的記錄，`status: "rejected"`。已經結束的核准會以 `200` 原樣傳回。超過 `expires_at` 的待處理核准會改為以 `expired` 關閉。

拒絕復原審核還會記錄您已檢查它。如果復原記錄拒絕這一點，您會收到 `409` `conflict`，並帶有[對記錄執行操作](guide:#recovery-action)中的某個鍵。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.approvalReasonString` | `reason` 不是字串。 |
| 404 | `not_found` | `adminError.approvalNotFound` | 沒有核准具有此 ID。 |
| 409 | `conflict` | `adminError.approvalProcessing` | 核准呼叫正在執行它。 |
| 409 | `conflict` | `adminError.approvalExecutionInterrupted` | 較早的核准呼叫已到達操作，但從未回報。請先檢查結果。 |
| 503 | `service_unavailable` | `adminError.approvalDecisionNotSaved` | Phoenix 無法儲存決定，因此核准仍為待處理。請重試。 |

### 取消 {#cancel}

取消待處理的核准。它會以 `status: "cancelled"` 和 `closure_reason: "admin_cancelled"` 結束。不要傳送本文。

回應以及已結束和逾期核准的處理與[拒絕](guide:#reject)相同。錯誤相同，但 `approvalReasonString` 除外。取消復原審核不會記錄您已檢查它。

### 認領和事件 {#claims}

Phoenix 在 Home Assistant 的事件匯流排上觸發三個事件，以便腳本無需輪詢即可追蹤核准：

- 請求開始等待時觸發 `phoenix_mcp_approval_requested`。[自動化事件](guide:topic.running#events)列出了它的資料。
- 已核准的操作執行前觸發 `phoenix_mcp_approval_claimed`，並帶有 `claimed: true`。如果執行前的失敗使核准保持待處理，它會再次以 `claimed: false` 觸發。資料：`approval_id`、`claimed`、`timestamp`。
- 核准達到最終狀態時觸發 `phoenix_mcp_approval_resolved`。資料：`approval_id`、`access_key_id`、`access_key_name`、`tool_name`、`status`、`closure_reason`、`approved_by_user_id`、`timestamp`。

執行期間載入的頁面會在[列出核准](guide:#list-approvals)和[讀取單一核准](guide:#read-approval)中看到 `in_progress: true`。

相關：[自動化事件](guide:topic.running#events)

## 設定歷史 {#history}

```
GET    /api/phoenix-mcp/admin/versions
GET    /api/phoenix-mcp/admin/versions/{version_id}
POST   /api/phoenix-mcp/admin/versions/{version_id}/restore
```

使用它們讀取智慧體和還原所做的變更，並把變更的其中一側放回去。

Phoenix 記錄這些資源類型的版本：

```text
automation  script  scene      helper     dashboard  entity  device
blueprint   energy  config_entry  area    floor      label   category
statistic
```

[Phoenix MCP Pro](guide:topic.pro) 還會記錄 `file`、`yaml_config` 和 `esphome_yaml`。

每個版本都有一個操作：`create`、`edit`、`delete` 或 `rollback`。

Phoenix 保留每個資源最新的 20 個版本。超過 100,000 位元組的原始文字會存為 `{ "content": null, "truncated": true, "bytes": <size> }`，且無法還原。

相關：[變更](guide:window.changes)、[{{label:shell.tabChanges}}記錄哪些內容](guide:topic.configurationHistory)

### 列出設定版本 {#list-versions}

列出所有資源的近期變更，或一個資源的所有版本。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `resource_type` | query, string | 與 `resource_id` 一起使用時，列出該資源儲存的每個版本，最新的在前，不分頁。 |
| `resource_id` | query, string | 與 `resource_type` 一起傳送，或兩者都省略以取得近期清單。 |
| `limit` | query, integer | 僅用於近期清單。預設 50，最多 500。更大的值視為 500。 |
| `offset` | query, integer | 僅用於近期清單。預設 0。 |

回應為 `{ resource_type, resource_id, versions, total }`。`versions` 中的每一項都是摘要：

| 欄位 | 說明 |
|---|---|
| `id` | 版本 ID。 |
| `resource_type`、`resource_id`、`alias` | 變更了什麼，以及其名稱。 |
| `action` | `create`、`edit`、`delete` 或 `rollback`。 |
| `access_key_id`、`access_key_name` | 做出變更的存取金鑰。 |
| `approved_by_user_id` | 核准變更或執行還原的管理員。 |
| `timestamp` | 變更時間。 |
| `summary`、`summary_key`、`summary_params` | 簡短描述，以及其翻譯鍵和值。 |
| `has_before`、`has_after` | 版本是否包含變更前或變更後的一側。 |

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.versionResourcePairRequired` | `resource_type` 和 `resource_id` 只傳送了一個。 |

[請求主體](guide:topic.adminApi#bodies)中的分頁錯誤也適用。

### 讀取單一版本 {#read-version}

完整傳回一個版本：摘要欄位（不含 `has_before` 和 `has_after`），加上 `before`、`after` 和 `request_id`。

它會新增 `restore_refusals: { before, after }`。每一側為 `null`，或 Phoenix 拒絕還原該側的原因：`yaml_tags`、`audit_only`、`template_incompatible` 或 `entity_missing`。

儀表板版本還有 `restore_active_content: { before, after }`。每一側列出還原該側會在目前佈局中新增或變更的模板、自訂卡片和外部 URL。還原不會等待核准，因此請先檢查它們。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.versionNotFound` | 沒有版本具有此 ID。 |

### 還原一個版本 {#restore-version}

把一個版本的其中一側套用到目前設定。空本文也可以。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `side` | string | 選填。`"before"` 或 `"after"`。預設 `"after"`，當版本沒有變更後一側時預設 `"before"`。 |
| `expected_latest_id` | string 或 null | 選填。設定後，除非這是資源最新版本的 ID，否則還原不會套用任何內容。 |

傳送 `expected_latest_id` 可確保您上次讀取歷史後沒有其他變更到達。如果有，您會收到 `stale_version`；請再次讀取歷史並決定。

還原以您的管理員權限執行。Phoenix 會把它記錄為一個 `rollback` 版本，`approved_by_user_id` 為您。稽核日誌條目會以 `originating_access_key_id` 保留做出原始變更的存取金鑰。

回應為 `200`，包含 `{ "restored": true, version_id, resource_type, resource_id }`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.versionNotFound` | 沒有版本具有此 ID。 |
| 400 | `invalid_request` | `adminError.restoreSideInvalid` | `side` 不是 `"before"` 或 `"after"`。 |
| 400 | `invalid_request` | `adminError.stringOrNull` | `expected_latest_id` 不是字串或 null。`message_params.field` 為 `expected_latest_id`。 |
| 409 | `stale_version` | `adminError.restoreStale` | `expected_latest_id` 不再是最新版本的 ID。沒有套用任何內容。 |
| 500 | `internal_error` | `adminError.restoreFailed` | 還原引發錯誤。 |
| 409 | `restore_unverified` | `adminError.restoreUnverified` | Phoenix 傳送了還原，但讀回的資源不符合。它可能已部分套用，因此重試前請檢查。 |
| 400 | `invalid_request` | `adminError.restoreNoConfigSide` | 該側沒有可還原的設定。 |
| 400 | `invalid_request` | `adminError.restoreYamlTags` | 版本包含 `!secret` 或 `!include` 等 YAML 標籤。請手動重新建立。 |
| 400 | `invalid_request` | 某個復原鍵 | 設定復原拒絕還原，例如因為 Phoenix 無法建立完整的安全副本。相關鍵列在[對記錄執行操作](guide:#recovery-action)中。 |
| 400 | `invalid_request` | `adminError.restoreToolReported` | 還原工具因其他原因拒絕。`message_params.detail` 帶有其自己的英文文字。 |
| 400 | `invalid_request` | `adminError.restoreNotApplicable` | 還原無法套用到目前設定。 |

## {{label:attention.title}} {#attention}

```
GET    /api/phoenix-mcp/admin/attention
POST   /api/phoenix-mcp/admin/attention/{kind}/{record_id}
```

使用它們尋找 Phoenix 不知道結果的智慧體和行事曆操作，並在您查看後把它們標記為已檢查。

相關：[{{label:attention.title}}](guide:window.attention)

### 列出項目 {#attention-items}

回應為 `{ items }`。每個項目是以下之一：

- 結果未知的智慧體操作：`{ id, "kind": "agent", tool, access_key_name, started_at, dispatch_result }`。
- 結果未知的行事曆寫入：`{ id, "kind": "calendar", tool, access_key_name, started_at, entity_id, "dispatch_result": "unknown" }`。其 `tool` 為 `<operation>_calendar_event`。
- 當 Phoenix 無法讀取其行事曆記錄時：`{ "id": "calendar_storage", "kind": "calendar_storage" }`。
- 當 Phoenix 上一次儲存稽核日誌失敗時：`{ "id": "audit_storage", "kind": "audit_storage" }`。
- 當 Phoenix 無法讀取護欄檔案時：`{ "id": "rules", "kind": "rules_unreadable" }`。在您修復該檔案之前，每個實體對智慧體都是隱藏的。

請求寫入行事曆時，其行事曆項目會取代同一請求的智慧體項目。

### 標記操作已檢查 {#attention-review}

記錄您已檢查某個智慧體或行事曆操作的結果。在路徑中使用項目的 `kind` 和 `id`。Phoenix 只儲存您的核對，不會再次執行或復原該操作。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `checked_outcome` | boolean | 必填。必須完全為 `true`。 |

您必須仍是 Home Assistant 中的有效管理員。回應為 `{ "reviewed": true }`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.attentionCheckRequired` | `checked_outcome` 不為 `true`。 |
| 403 | `forbidden` | `adminError.adminRequired` | 您不再是有效管理員。 |
| 404 | `not_found` | `adminError.attentionNotReviewable` | `kind` 不是 `agent` 或 `calendar`。 |
| 503 | `service_unavailable` | `adminError.attentionSaveFailed` | Phoenix 無法儲存您的核對。該操作仍需核對。 |
| 409 | `conflict` | `adminError.attentionReviewConflict` | 操作仍在執行，或已有人核對過它。請重新載入清單。 |

## 設定復原 {#recovery}

```
GET    /api/phoenix-mcp/admin/config-recovery
POST   /api/phoenix-mcp/admin/config-recovery/{recovery_id}
```

使用它們讀取 Phoenix 在設定寫入前保留的安全副本，並檢查、清除或還原它們。

相關：[安全副本](guide:topic.configurationHistory#recovery)

### 列出復原記錄 {#recovery-records}

傳回 `{ records }`，最新的在前，不分頁。每筆記錄有這些欄位：

| 欄位 | 說明 |
|---|---|
| `id` | 復原 ID。 |
| `resource`、`operation` | 寫入變更了什麼，以及如何變更。 |
| `access_key_id` | 做出寫入的存取金鑰。 |
| `created_at` | Phoenix 取得副本的時間。 |
| `phase` | `prepared`、`dispatching`、`partial`、`unknown`、`verified`、`not_applied` 或 `reviewed`。 |
| `before`、`source`、`expected` | 儲存的副本，以及寫入原本應產生的內容。 |
| `observations` | 階段變化後 Phoenix 觀察到的內容。 |
| `reviewed_by` | 有人審核後，審核者。 |
| `active` | 寫入仍在執行時為 `true`。 |

Phoenix 一律保留進行中的記錄，以及處於 `prepared`、`dispatching`、`partial` 或 `unknown` 的記錄。其餘記錄保留 30 天，每個資源最多 20 筆，總共 256 筆。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 503 | `service_unavailable` | `adminError.recoveryStorageUnavailable` | Phoenix 無法載入其復原記錄。 |

### 對記錄執行操作 {#recovery-action}

透過 `action` 選擇檢查、審核、刪除或還原一筆記錄。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `action` | string | 必填。`inspect`、`reviewed`、`delete` 或 `restore`。 |
| `side` | string | 僅用於 `restore`。`"before"` 或 `"source"`。 |

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.recoveryNotFound` | 沒有記錄具有此 ID。 |
| 400 | `invalid_request` | `adminError.recoveryUnknownAction` | `action` 不是四者之一。 |
| 400 | `invalid_request` | `adminError.recoverySideRequired` | `side` 缺少，或該側沒有儲存的副本。 |
| 400 | `invalid_request` | `adminError.recoveryManualOnly` | Phoenix 無法還原此類副本。請手動還原。 |
| 409 | `conflict` | 某個復原鍵 | 記錄拒絕該操作。鍵名說明原因。 |

復原鍵為 `adminError.recoveryStorageUnavailable`、`adminError.recoveryOperationActive`、`adminError.recoveryCommandRunning`、`adminError.recoveryResolveInApprovals`、`adminError.recoveryFull`、`adminError.recoveryReviewBeforeRemoving`、`adminError.recoveryReviewBeforeRestoring`、`adminError.recoveryChangedAfterReview`、`adminError.recoveryAuthorityChanged`、`adminError.recoveryHelperUnreadable`、`adminError.recoverySnapshotUnsafe` 和 `adminError.recoverySnapshotUnsafeAt`。任何其他拒絕使用 `adminError.recoveryBlocked`。`adminError.recoverySnapshotUnsafeAt` 在 `message_params.location` 中提供被拒絕的位置。

### 檢查 {#recovery-inspect}

讀取記錄所涵蓋內容的目前狀態。它絕不證明是哪個請求造成了該狀態。回應取決於副本類型：

- 重新啟動回執：`{ runtime_replaced, "execution_attribution": "unproven" }`。
- 儲存輔助項目：`{ observed, helper_present, "execution_attribution": "unproven" }`。
- 模板輔助項目：`{ observed, entry_present, "execution_attribution": "unproven" }`。
- 其他任何類型：`{ "status": "manual_verification_required" }`。

### 審核和刪除 {#recovery-review}

`reviewed` 把記錄標記為已審核，並傳回 `{ "status": "reviewed" }`。`delete` 刪除它，並傳回 `{ "status": "delete" }`。刪除要求階段為 `verified`、`not_applied` 或 `reviewed`。

寫入仍在執行，或 Phoenix 傳送的某個 Home Assistant 命令尚未完成時，兩者都會被拒絕。

### 還原 {#recovery-restore}

把所選的一側寫回。記錄不能處於進行中，階段須為 `verified`、`not_applied` 或 `reviewed`，並且該側有儲存的副本。

- Phoenix 會還原儲存輔助項目、模板輔助項目、能源偏好、藍圖來源，以及儀表板登錄檔、佈局和資源副本。
- Marketplace 發行版一律會拒絕設定檔文字的副本，因為它不會把檔案文字寫回。[Phoenix MCP Pro](guide:topic.pro) 可以還原它們。
- 其他所有類型，包括重新啟動回執和 Zigbee 副本，都會傳回 `400` 和 `adminError.recoveryManualOnly`。

還原傳回 `200`，包含 `{ result, outcome }`，其中 `result` 是還原工具的結果。如果還原工具本身拒絕或失敗，狀態仍為 `200`，並帶有 `result.isError: true` 和工具自己的文字。除了狀態代碼，也請檢查 `result`。

## 儀表板卡片目錄 {#card-catalog}

```
GET    /api/phoenix-mcp/admin/card_catalog
POST   /api/phoenix-mcp/admin/card_catalog
```

卡片目錄列出瀏覽器找到的自訂儀表板卡片。面板會傳送報告，因此您很少需要這樣做。

### 讀取目錄 {#read-catalog}

回應為 `{ harvested, entries, harvested_at, resource_count, failed_imports, resource_fingerprint }`。在瀏覽器報告之前，`harvested` 會保持 `false`。這不等於沒有自訂卡片。

`entries` 中的每一項有 `type`、`name`、`description`、`documentation_url`、`preview`、`available`、`has_visual_editor`、`stub_config` 和 `source`。`source` 為 `picker` 或 `element`。

### 報告收集結果 {#report-catalog}

用瀏覽器找到的內容取代整個目錄。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `entries` | array | 必填。Phoenix 最多保留 500 個條目，每個 `type` 一個。它會把 `type` 截斷到 120 個字元，並捨棄超過 2,000 位元組的 `stub_config`。 |
| `resource_count` | number | 選填。瀏覽器看到的儀表板資源數量。 |
| `failed_imports` | `{ url, error }` 的陣列 | 選填。最多保留 50 個。 |

Phoenix 會清理每個欄位，並跳過錯誤條目，而不是失敗。它會自行讀取儀表板資源，並儲存 `resource_fingerprint`，即對其類型和 URL 的 SHA-256。當 Phoenix 無法讀取它們時，指紋為 `null`。

回應為 `{ harvested, harvested_at, cards, available, failed_imports }`。最後三個是計數。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.entriesListRequired` | `entries` 缺少或不是陣列。 |
