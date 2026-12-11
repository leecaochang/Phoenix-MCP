---
{"id": "topic.adminApiRules", "title": "規則端點", "parent": "topic.adminApi", "order": 32, "keywords": ["規則 API", "全域規則", "護欄", "允許", "確認", "read_only", "hide"], "sectionKeywords": {"shared": ["rulesUnreadable", "rulesSaveFailed", "503", "稽核日誌"], "list-rules": ["rules", "unreadable", "integration_names", "列出規則"], "set-rule": ["level", "mode", "ruleLevelInvalid", "ruleModeInvalid", "entities", "devices", "areas", "integrations", "domains", "設定規則", "移除規則"], "clear-rules": ["移除全部", "初始規則"], "effective-rule": ["rules-effective", "entity_id", "device_id", "inherited", "哪條規則適用", "deviceNotFound"]}, "covers": ["custom_components/phoenix_mcp/admin/rules.py", "custom_components/phoenix_mcp/rules.py"]}
---
這些端點讀取並變更[護欄](guide:workspace.guardrails)，API 稱之為規則。它們適用於每把存取金鑰。登入、錯誤本文和請求主體的運作方式，請參閱[管理 API](guide:topic.adminApi)。

相關：[錯誤](guide:topic.adminApi#errors)、[請求主體](guide:topic.adminApi#bodies)

## 所有規則端點通用 {#shared}

規則是 `allow`、`confirm`、`read_only` 或 `hide` 之一。每條規則設在五個層級之一：`entities`、`devices`、`areas`、`integrations` 或 `domains`。實體沿用最具體且有規則的層級的規則。如果每個層級都沒有規則，該實體為 `allow`。

如果您重新命名實體，它的規則會跟著它。

如果 Home Assistant 把開關變成了其他類型，而新實體的規則更嚴格，開關也會沿用該規則。有自己規則的開關只沿用自己的規則。

變更規則的端點可能傳回這些錯誤：

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 503 | `service_unavailable` | `adminError.rulesUnreadable` | Phoenix 無法讀取護欄檔案。訊息說明如何修復。 |
| 503 | `service_unavailable` | `adminError.rulesSaveFailed` | Phoenix 無法儲存變更，因此先前的規則仍然適用。 |

每次變更都會新增一筆含請求路徑的稽核日誌條目，除非您的日誌設定排除了它。

## 列出規則 {#list-rules}

```
GET    /api/phoenix-mcp/admin/rules
```

回應為 `{ rules, unreadable, integration_names, area_names }`。`rules` 每個層級有一個物件，各自把 ID 對應到它的規則。實體以實體 ID 列出。

`integration_names` 把每個提供實體或設有規則的整合的域對應到該整合的名稱，例如 `hue` 對應到 `Philips Hue`。`area_names` 把每個分區 ID 對應到分區名稱。

如果 Home Assistant 不再列出某個實體，它的規則會以儲存的鍵顯示，您可以用這個鍵變更或移除它。

`unreadable` 為 `null`，或在 Phoenix 無法讀取護欄檔案時為一則訊息。在您修復檔案之前，Phoenix 會對智慧體隱藏每個實體，就像它的模式是 `hide` 一樣，而且會拒絕對規則的任何變更。

## 設定或移除規則 {#set-rule}

```
PUT    /api/phoenix-mcp/admin/rules/{level}/{id}
DELETE /api/phoenix-mcp/admin/rules/{level}/{id}
```

`PUT` 設定某個層級上某個 ID 的規則。傳送 `{"mode": "confirm"}`，內容為您要的規則。`DELETE` 移除規則。該 ID 之後沿用較廣層級的規則，如果每個層級都沒有規則則為 `allow`。

使用符合該層級的 ID：實體、裝置或分區 ID，整合的域（例如 `hue`），或實體域（例如 `light`）。回應為 `{ level, key, mode }`。移除之後，`mode` 為 `null`。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.ruleLevelInvalid` | `level` 不是五個層級之一。 |
| 400 | `invalid_request` | `adminError.ruleModeInvalid` | `mode` 缺少，或不是四種規則之一。 |
| 400 | `invalid_request` | `adminError.badEntityId` | 實體 ID 格式不正確。 |
| 400 | `invalid_request` | `adminError.badDomain` | 域格式不正確。 |
| 400 | `invalid_request` | `adminError.integrationNameInvalid` | 整合域格式不正確。 |
| 400 | `invalid_request` | `adminError.nodeIdTooLong` | ID 太長。 |
| 400 | `invalid_request` | `adminError.nodeIdInvalidChars` | ID 含有 ID 不能有的字元。 |

## 移除所有規則 {#clear-rules}

```
DELETE /api/phoenix-mcp/admin/rules
```

`DELETE` 會移除每條規則，包括把門鎖和警報控制面板設為 `confirm` 的兩條初始規則。回應為 `{ rules, unreadable }`，`rules` 中的每個層級都是空物件。如果 Phoenix 無法讀取護欄檔案，它會以 `adminError.rulesUnreadable` 拒絕請求。請改用[清除資料](guide:topic.adminApiSettings#wipe)中的 `wipe_rules`。

## 找出實體適用的規則 {#effective-rule}

```
GET    /api/phoenix-mcp/admin/rules-effective?entity_id={entity_id}
GET    /api/phoenix-mcp/admin/rules-effective?device_id={device_id}
```

實體的回應為 `{ entity_id, mode, level, key, inherited }`，裝置的回應為 `{ device_id, mode, level, key, inherited }`。裝置採用依序在裝置本身、其主裝置、其分區或其整合上設定的第一條規則。

`level` 和 `key` 指出規則設在哪裡，如果每個層級都沒有規則，兩者皆為 `null`。如果護欄檔案無法讀取，`mode` 為 `hide`，`level` 為 `unreadable`。

`inherited` 有相同的 `mode`、`level` 和 `key` 欄位。它顯示如果該實體或裝置沒有自己的規則時會適用的規則。

| 狀態 | `error` | `message_key` | 條件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badEntityId` | `entity_id` 缺少或格式不正確。 |
| 400 | `invalid_request` | `adminError.nodeIdTooLong` | `device_id` 太長。 |
| 400 | `invalid_request` | `adminError.nodeIdInvalidChars` | `device_id` 含有 ID 不能有的字元。 |
| 404 | `not_found` | `adminError.deviceNotFound` | 沒有裝置具有此 ID。 |
