---
{ "id": "topic.adminApi", "title": "管理 API", "parent": "topic.about", "order": 60, "keywords": ["API", "REST", "開發者", "端點", "整合", "腳本", "curl"], "sectionKeywords": { "auth": ["身分驗證", "長期存取權杖", "401", "403", "管理員", "Bearer"], "responses": ["信封", "X-Phoenix-Request-ID", "Cache-Control", "204"], "errors": ["錯誤代碼", "message_key", "message_params", "message_passthrough", "狀態代碼"], "bodies": ["413", "請求體", "JSON", "分頁", "limit", "offset"], "ids": ["節點 ID", "實體 ID", "域"], "states": ["GREY", "YELLOW", "GREEN", "RED", "權限狀態"] } }
---
面板建置在 Phoenix 的管理 API 之上，你也可以使用它：從腳本、自動化工具或你自己的應用程式。面板也是透過同樣的呼叫管理 Phoenix 的，因此你的程式碼同樣可以做到。

相關：[存取金鑰端點](guide:topic.adminApiKeys)、[核准與變更端點](guide:topic.adminApiApprovals)、[MESA 端點](guide:topic.adminApiMesa)、[Agent Chat 端點](guide:topic.adminApiChat)、[設定與系統端點](guide:topic.adminApiSettings)、[健康檢查端點](guide:topic.adminApiHealth)、[智慧體端點](guide:topic.agentEndpoints)

## 登入 {#auth}

每個管理端點都需要 Home Assistant 管理員。除了執行 [Agent Chat 輪次](guide:topic.adminApiChat#chat)的 `/api/phoenix-mcp/agentcli/chat`，它們都位於 `/api/phoenix-mcp/admin` 下。傳送任何管理員的權杖，例如長期存取權杖，作為 `Authorization: Bearer <token>`。

- 沒有有效權杖時，Home Assistant 本身會在 Phoenix 執行前傳回 `401`，沒有 JSON 本文。
- 已登入但不是管理員的使用者會收到 `403`，錯誤為 `forbidden`。
- Phoenix 正在啟動或重新載入時，每個端點都會傳回 `503`，錯誤為 `service_unavailable`，但位於 `/api/phoenix-mcp/admin/catalog/{language}` 的翻譯目錄除外。
- Phoenix 存取金鑰（`phx_...`）和 OAuth 登入權杖都無法呼叫這些端點。這些憑證僅供智慧體使用。

緊急停止開關開啟時，管理 API 仍會運作。Phoenix 只拒絕以下呼叫：

- Agent Chat 輪次
- 為金鑰開啟 OAuth 登入、開放登入時段，以及讀取或核准應用程式的登入請求
- 開啟或延長健康檢查存取、開始掃描、檢查或修復發現，以及讀取更新說明的[健康檢查呼叫](guide:topic.adminApiHealth)
- 核准等待中的請求（同時會取消該請求），設定復原審核除外

相關：[管理員這一側](guide:topic.security#admin)

## 回應 {#responses}

成功的呼叫會傳回 `200` 或 `201` 和 JSON 本文，或傳回 `204` 且沒有本文。來自 Phoenix 的每個回應都帶有 `X-Phoenix-Request-ID`。Home Assistant 的日誌會在 info 層級記錄它，變更的稽核條目也會記錄它。帶本文的回應還會新增 `Cache-Control: no-store`，但 Agent Chat 串流除外，它傳送 `no-cache`。

{{label:settings.logEnableLabel}}和{{label:settings.logAllowedLabel}}開啟時，Phoenix 會以發起變更的管理員身分，把你透過 API 所做的變更記錄到稽核日誌中。除了 MESA 匯出，讀取不會被記錄。

## 錯誤 {#errors}

呼叫失敗時，Phoenix 會傳回狀態代碼和此本文：

```json
{
  "error": "invalid_request",
  "message": "English description of the problem.",
  "message_key": "adminError.badJson",
  "message_params": {}
}
```

- `error` 是後面列出的代碼之一。請在程式碼中檢查它，而不是 `message`。
- `message_key` 指定面板對訊息的翻譯，`message_params` 填入它。`message_params` 僅在訊息有值時出現。
- 來自 Phoenix 外部的文字，例如 AI 提供者自己的錯誤，會帶有 `message_passthrough: true`，而不是鍵。

| 代碼 | 通常狀態 | 含義 |
|---|---|---|
| `invalid_request` | 400 | 請求格式錯誤，或某個值超出範圍。 |
| `unauthorized` | 401 | 未登入。通常由 Home Assistant 先傳回，如[登入](guide:#auth)所述。如果由 Phoenix 傳回，`message_key` 為 `adminError.authRequired`。 |
| `forbidden` | 403 | 已登入，但不是管理員。 |
| `not_found` | 404 | 項目不存在。 |
| `conflict` | 409 | 項目的目前狀態不允許此操作，例如名稱已被使用。 |
| `already_exists` | 409 | 項目已存在。 |
| `stale_version` | 409 | 另一項變更改先到達。請重新讀取並重試。 |
| `restore_unverified` | 409 | 已傳送還原，但結果不符合。重試前請檢查。 |
| `oauth_busy` | 404 | 來自該應用程式位址的等待中登入請求已經太多。參見 [OAuth 登入](guide:topic.adminApiKeys#oauth)。 |
| `precondition_failed` | 412 | 缺少必要的確認或條件。 |
| `request_too_large` | 413 | 本文超過 1 MiB。 |
| `internal_error` | 500 | Phoenix 內部有內容失敗。 |
| `service_unavailable` | 503 | Phoenix 正在啟動，或該功能已關閉。 |

## 請求體 {#bodies}

傳送最大 1 MiB 的 JSON 物件。空本文視為 `{}`。無論 Content-Type 是什麼，Phoenix 都會把本文按 JSON 讀取。

| 問題 | 狀態 | `message_key` |
|---|---|---|
| 本文超過 1 MiB | 413 | `adminError.bodyTooLarge` |
| 本文無法讀取，或 2 分鐘後仍未傳完 | 400 | `adminError.bodyUnreadable` |
| 不是有效 JSON | 400 | `adminError.badJson` |
| JSON 不是物件 | 400 | `adminError.bodyNotObject` |

大多數分頁清單接受 `limit` 和 `offset`，兩者都是大於等於 0 的整數。超過端點上限的 `limit` 會被降到該上限。如果值為負數或不是整數，Phoenix 會傳回 `400` 和 `adminError.badPagination` 或 `adminError.paginationNonNegative`。[MESA 策略清單](guide:topic.adminApiMesa#list-profiles)改用游標分頁。

## 路徑中的 ID {#ids}

- 域是小寫字母、數字和底線，以字母開頭，例如 `light`。
- 實體 ID 是域、一個點，以及小寫字母、數字和底線，例如 `light.kitchen`。
- 裝置 ID 是 Home Assistant 的裝置登錄檔 ID。
- 任何 ID 最多 255 個字元，不能包含 `<`、`>`、`"`、`'`、`&` 或 `;`。

## 權限狀態 {#states}

API 對四種權限狀態的命名與面板不同：

| API | 面板 | 含義 |
|---|---|---|
| `GREY` | N | 沒有自己的設定。沿用上一層。 |
| `YELLOW` | R | 唯讀。 |
| `GREEN` | W | 讀取和控制。 |
| `RED` | D | 拒絕存取。 |

相關：[權限如何判定](guide:topic.permissionResolution)
