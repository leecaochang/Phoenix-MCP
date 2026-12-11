---
{ "id": "topic.adminApi", "title": "管理 API", "parent": "topic.about", "order": 60, "keywords": ["API", "REST", "開發者", "端點", "整合", "腳本", "curl"], "sectionKeywords": { "auth": ["身分驗證", "永久有效存取權杖", "401", "403", "管理員", "Bearer"], "responses": ["信封", "X-Phoenix-Request-ID", "Cache-Control", "204"], "errors": ["錯誤代碼", "message_key", "message_params", "message_passthrough", "狀態代碼"], "bodies": ["413", "請求主體", "請求體", "JSON", "分頁", "limit", "offset"], "ids": ["節點 ID", "實體 ID", "域"], "states": ["GREY", "YELLOW", "GREEN", "RED", "權限狀態"] } }
---
面板建置在 Phoenix 的管理 API 之上，您也可以使用它：從腳本、自動化工具或您自己的應用程式。面板也是透過同樣的呼叫管理 Phoenix 的，因此您的程式碼同樣可以做到。

相關：[存取金鑰端點](guide:topic.adminApiKeys)、[核准與變更端點](guide:topic.adminApiApprovals)、[規則端點](guide:topic.adminApiRules)、[Agent Chat 端點](guide:topic.adminApiChat)、[設定與系統端點](guide:topic.adminApiSettings)、[健康檢查端點](guide:topic.adminApiHealth)、[智慧體端點](guide:topic.agentEndpoints)

## 登入 {#auth}

每個管理端點都需要 Home Assistant 管理員。除了執行 [{{label:agentchat.title}} 輪次](guide:topic.adminApiChat#chat)的 `/api/phoenix-mcp/agentcli/chat`，它們都位於 `/api/phoenix-mcp/admin` 下。傳送任何管理員的權杖，例如永久有效存取權杖，作為 `Authorization: Bearer <token>`。

- 沒有有效權杖時，Home Assistant 本身會在 Phoenix 執行前傳回 `401`，沒有 JSON 本文。
- 已登入但不是管理員的使用者會收到 `403`，錯誤為 `forbidden`。
- Phoenix 正在啟動或重新載入時，每個端點都會傳回 `503`，錯誤為 `service_unavailable`，但位於 `/api/phoenix-mcp/admin/catalog/{language}` 的翻譯目錄除外。
- Phoenix 存取金鑰（`phx_...`）和 OAuth 登入權杖都無法呼叫這些端點。這些憑證僅供智慧體使用。

緊急停止開關開啟時，管理 API 仍會運作。Phoenix 只拒絕以下呼叫：

- {{label:agentchat.title}} 輪次
- 為金鑰啟用 OAuth 登入、開放登入時段，以及讀取或核准應用程式的登入請求
- [{{label:settings.healthLabel}}呼叫](guide:topic.adminApiHealth)：開始或延長存取、開始掃描、檢查或修復發現、排入重新啟動、翻譯審閱，以及讀取更新的版本資訊
- 核准等待中的請求，設定復原審核除外

Phoenix 以這種方式拒絕核准時，也會取消該請求。

相關：[管理員這一側](guide:topic.security#admin)

## 回應 {#responses}

成功的呼叫會傳回 `200` 或 `201` 和 JSON 本文，或傳回 `204` 且沒有本文。

Phoenix 傳送的每個管理 API 回應都帶有 `X-Phoenix-Request-ID`。Phoenix 會以 info 等級把它寫入 Home Assistant 的日誌，也會寫入變更的稽核條目。帶本文的回應還會加上 `Cache-Control: no-store`，但 {{label:agentchat.title}} 串流除外，它傳送 `no-cache`。

日誌記錄已啟用且「{{label:settings.logAllowedLabel}}」啟用時，Phoenix 會以發起變更的管理員身分，把您透過 API 所做的變更記錄到稽核日誌中。Phoenix 不記錄讀取，但即使「{{label:settings.logAllowedLabel}}」停用，它也會記錄核准決定。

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
| `forbidden` | 403 | 您不是管理員、預置已停用，或存取金鑰不再具有該能力。 |
| `not_found` | 404 | 項目不存在。 |
| `conflict` | 409 | 目前狀態不允許此操作，例如名稱已被使用，或{{label:settings.healthLabel}}已停用。 |
| `already_exists` | 409 | 項目已存在。 |
| `stale_version` | 409 | 另一項變更先到達。請重新讀取並重試。 |
| `restore_unverified` | 409 | 已傳送還原，但結果不符合。重試前請檢查。 |
| `oauth_busy` | 404 | 來自同一 IP 位址的等待中登入請求已經太多。參見 [OAuth 登入](guide:topic.adminApiKeys#oauth)。 |
| `request_too_large` | 413 | 本文超過其大小上限。 |
| `internal_error` | 500 | Phoenix 內部發生錯誤。 |
| `service_unavailable` | 503 | Phoenix 正在啟動、緊急停止開關已開啟，或呼叫所需的某項內容無法使用，例如 Phoenix 無法儲存的檔案。 |

## 請求主體 {#bodies}

傳送最大 1 MiB 的 JSON 物件。{{label:agentchat.title}} 輪次可以更大，因為[它的影像](guide:topic.adminApiChat#chat-images)有自己的上限。空本文視為 `{}`。無論 Content-Type 是什麼，Phoenix 都會把本文當作 JSON 讀取。

| 問題 | 狀態 | `message_key` |
|---|---|---|
| 本文超過其大小上限 | 413 | `adminError.bodyTooLarge` |
| 本文無法讀取，或 2 分鐘後仍未傳完 | 400 | `adminError.bodyUnreadable` |
| 不是有效 JSON | 400 | `adminError.badJson` |
| JSON 不是物件 | 400 | `adminError.bodyNotObject` |

大多數分頁清單接受 `limit` 和 `offset`，兩者都是大於等於 0 的整數。如果 `limit` 超過端點上限，Phoenix 會使用該上限。如果值為負數，Phoenix 會傳回 `400` 和 `adminError.paginationNonNegative`；如果值不是整數，則附帶 `adminError.badPagination`。

## 路徑中的 ID {#ids}

- 域是小寫字母、數字和底線，以字母開頭，例如 `light`。
- 實體 ID 是域、一個點，以及小寫字母、數字和底線，例如 `light.kitchen`。
- 裝置 ID 是 Home Assistant 的裝置登錄檔 ID。
- 這些 ID 最多 255 個字元，不能包含 `<`、`>`、`"`、`'`、`&` 或 `;`。

## 權限狀態 {#states}

API 對四種權限狀態的命名與面板不同：

| API | 面板 | 含義 |
|---|---|---|
| `GREY` | N | 沒有自己的設定。沿用上一層。 |
| `YELLOW` | R | 唯讀。 |
| `GREEN` | W | 讀取和控制。 |
| `RED` | D | 拒絕存取。 |

相關：[權限如何判定](guide:topic.permissionResolution)
