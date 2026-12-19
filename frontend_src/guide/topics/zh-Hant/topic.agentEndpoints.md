---
{ "id": "topic.agentEndpoints", "title": "智慧體端點", "parent": "topic.adminApi", "order": 60, "keywords": ["MCP 端點", "JSON-RPC", "智慧體 API", "phx_", "Streamable HTTP"], "sectionKeywords": { "routes": ["405", "尾隨斜線", "緊急停止開關"], "oauth": ["OAuth", "PKCE", "well-known", "權杖端點", "重新整理權杖", "phxo_", "phxr_", "Client ID Metadata Document"], "bearer": ["Authorization", "Bearer", "401", "WWW-Authenticate", "未授權"], "origin": ["Origin", "瀏覽器", "403", "CORS"], "mcp": ["POST", "JSON-RPC", "批次", "-32700", "-32600", "-32601", "SSE", "text/event-stream", "協定版本", "2026-07-28", "2025-03-26"], "sessions": ["Mcp-Session-Id", "舊版", "工作階段限制", "initialize"], "end-session": ["DELETE", "關閉工作階段"], "context": ["內容文件", "format=json", "實體"], "skill": ["SKILL.md", "技能指南", "Markdown"], "skill-mcp": ["skills/list", "skills/get", "resources/read", "skill://", "io.modelcontextprotocol/skills", "技能擴充", "摘要", "sha256"], "device": ["Home-Assistant-Device-Id", "io.home-assistant/device_id", "裝置 ID", "_meta", "分區"], "rate-limit": ["X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After", "429", "rate_limited", "突發"] } }
---
智慧體使用 Phoenix 存取金鑰（`phx_...`）或 OAuth 登入透過這些路由存取 Phoenix，絕不使用 Home Assistant 權杖。[技能指南](guide:#skill)兩者都不需要。

相關：[連線外部應用程式](guide:topic.connecting)、[存取金鑰](guide:topic.security#keys)

## 路由 {#routes}

```
POST   /api/phoenix-mcp
DELETE /api/phoenix-mcp
GET    /api/phoenix-mcp/context
GET    /api/phoenix-mcp/skill
```

智慧體向 `POST /api/phoenix-mcp` 傳送 MCP 請求，用 `DELETE` 關閉舊版工作階段，從 `/context` 讀取其金鑰的內容，並從 `/skill` 取得技能指南。透過 OAuth 登入的應用程式還會使用[登入路由](guide:#oauth)。

- POST 和 DELETE 也支援帶尾隨斜線的 `/api/phoenix-mcp/`。
- `GET /api/phoenix-mcp` 傳回 `405`。
- 如果您在 Home Assistant 執行期間開啟緊急停止開關，這些路由會傳回 `503`。
- 如果 Home Assistant 啟動時緊急停止開關已開啟，在您關閉它之前，這些路由和[登入路由](guide:#oauth)都會傳回 `404`。

## 傳送金鑰 {#bearer}

在 `Authorization` 標頭中把金鑰作為 `Bearer phx_...` 傳送。金鑰是 `phx_` 後接 64 個字元。絕不要把它放在 URL 中。Phoenix 會拒絕 `token` 或 `access_token` 查詢參數，以及任何包含金鑰或 OAuth 權杖的其他參數，即使標頭正確也一樣。

透過 OAuth 登入的應用程式會以同樣方式傳送其存取權杖，即 `Bearer phxo_...`。該權杖代表登入時被核准的金鑰。本節中的每項金鑰檢查都適用於該金鑰。

除技能外的每個路由都會依此順序檢查金鑰：

| 狀態 | `error` | 條件 |
|---|---|---|
| 503 | `service_unavailable` | Phoenix 正在啟動或關閉。 |
| 503 | `service_unavailable` | 緊急停止開關已開啟。 |
| 401 | `unauthorized` | URL 帶有 `token` 或 `access_token` 查詢參數，或其他包含金鑰或 OAuth 權杖的參數。 |
| 401 | `unauthorized` | `Authorization` 標頭不以 `Bearer ` 開頭。 |
| 401 | `unauthorized` | 值不是完整的金鑰或 OAuth 存取權杖。 |
| 401 | `unauthorized` | 沒有金鑰具有此值。 |
| 401 | `unauthorized` | 金鑰已被撤銷或已過期。已過期的金鑰會移到封存。 |
| 429 | `rate_limited` | 金鑰超過其速率限制。參見[速率限制](guide:#rate-limit)。 |

每個 `401` 都帶有 `WWW-Authenticate: Bearer realm="Phoenix MCP"`。如果有任何金鑰允許 OAuth 登入，且請求透過 HTTPS 送達 Home Assistant 自己的某個 URL，該標頭還會指明 `resource_metadata`。在這種情況下，對於已結束的 OAuth 權杖，該標頭也會包含 `error="invalid_token"`。

Phoenix 會更新通過這些檢查的金鑰的 `last_used_at`，即使速率限制隨後拒絕了該請求。

當 `phx_` 金鑰未知、已撤銷或已過期時，Home Assistant 日誌會記錄一則警告，包含用戶端位址，但絕不包含金鑰。第一次之後，每個位址每 10 分鐘最多記錄一則警告，並附上期間被拒絕的次數。

Phoenix 不會記錄缺少或格式錯誤的金鑰。應用程式會刻意傳送沒有金鑰的請求，以找到登入頁面。

這些檢查未通過時，錯誤本文比管理 API 的更簡單，只有 `error` 和 `message`。這些錯誤帶有 `X-Phoenix-Request-ID`，但沒有 `message_key`，也沒有 `Cache-Control`。

```json
{ "error": "unauthorized", "message": "Unauthorized." }
```

相關：[錯誤](guide:topic.adminApi#errors)

## OAuth 登入 {#oauth}

Phoenix 為無法傳送金鑰的應用程式執行自己的 OAuth 2.1 伺服器。它從不使用 Home Assistant 自己的登入，並拒絕 Home Assistant 的權杖。

```
GET    /.well-known/oauth-protected-resource/api/phoenix-mcp
GET    /.well-known/oauth-authorization-server/api/phoenix-mcp/oauth
GET    /api/phoenix-mcp/oauth/authorize
POST   /api/phoenix-mcp/oauth/token
POST   /api/phoenix-mcp/oauth/revoke
```

- 簽發者是您的 HTTPS 位址加上 `/api/phoenix-mcp/oauth`。它的文件也會在兩個 OpenID 探索路徑上提供。
- 應用程式用 Client ID Metadata Document 表明身分：`client_id` 是一個 HTTPS 位址。不支援動態註冊。
- 只接受 S256 PKCE。如果傳送了 `resource`，它必須是您的位址加上 `/api/phoenix-mcp`。
- 授權會把瀏覽器轉到 Phoenix 面板，由管理員為一個金鑰核准此次登入。無論登入時段是否開啟，它的回應都一樣。授權回應帶有 `iss`。
- 授權碼須在 60 秒內使用，且只能用一次。用戶端、重新導向、resource 或 PKCE 驗證碼不對，也會用掉它。首次使用後 60 秒內再次使用，會結束它產生的登入。
- 存取權杖（`phxo_`）有效期為一小時，但一小時結束時已在執行的工具呼叫仍會完成並傳回結果。
- 每次重新整理都會取代重新整理權杖（`phxr_`），較早的存取權杖會在 60 秒內失效。
- 在 60 秒內，應用程式可以再使用被取代的重新整理權杖兩次，以防回應遺失或同時發起了多次重新整理。
- 第四次使用、之後的任何使用，或再次使用更早的重新整理權杖，都會結束此次登入。
- 撤銷端點接受任一種權杖，並結束整個登入。

如果沒有金鑰允許 OAuth 登入，或請求不是透過 HTTPS 送達 Home Assistant 自己的某個 URL，這些路由會傳回 `404`。緊急停止開關不會改變這一點。除此之外，如果您在 Home Assistant 執行期間開啟緊急停止開關，它們會傳回 `503`。

每個位址每分鐘最多可向它們發出 30 個請求。IPv6 位址依其 /64 網段計數。

相關：[透過 OAuth 登入的應用程式](guide:topic.connecting#oauth)、[OAuth 登入端點](guide:topic.adminApiKeys#oauth)

## 瀏覽器來源 {#origin}

MCP 端點和內容路由都會拒絕來自其他網站網頁的請求。如果請求的 `Origin` 標頭不是 Home Assistant 自己的 URL 之一，Phoenix 會傳回 `403`、`forbidden` 和訊息 "Origin not allowed."。這項檢查在檢查金鑰之前進行。

桌面和命令列應用程式不傳送 `Origin`，因此不受影響。

## MCP 端點 {#mcp}

`POST /api/phoenix-mcp` 接受一則 JSON-RPC 訊息或一個批次。本文最大 1 MiB。Phoenix 支援協定修訂 `2026-07-28` 和 `2025-03-26`（舊版）。

| 狀態 | 本文 | 條件 |
|---|---|---|
| 200 | JSON-RPC 結果 | 請求成功。 |
| 202 | 無 | 訊息是通知。 |
| 400 | JSON-RPC 錯誤 `-32700` | 本文為空或不是有效 JSON。 |
| 400 | JSON-RPC 錯誤 `-32600` | 本文不是 JSON 物件或批次。 |
| 200 | JSON-RPC 錯誤 `-32601` | 舊版：方法不存在。 |
| 404 | JSON-RPC 錯誤 `-32601` | `2026-07-28`：方法不存在。 |
| 400 | JSON-RPC 錯誤 `-32600` | `2026-07-28` 下的批次，或者為空、過大或包含 `initialize` 的舊版批次。 |
| 400 | JSON-RPC 錯誤，或無 | 不含任何請求的舊版批次，且 Phoenix 拒絕了其中某則訊息。 |
| 400 | 無 | 請求沒有 `id`。 |
| 400 | JSON-RPC 錯誤 `-32020` 或 `-32600` | 請求重複了協定標頭或工作階段標頭。`2026-07-28` 傳回 `-32020`，舊版傳回 `-32600`。 |
| 413 | `request_too_large` | 本文超過 1 MiB。 |
| 400 | `invalid_request` | 無法讀取本文，或 30 秒後本文仍未傳完。 |
| 403 | `forbidden` | `Origin` 不被允許。 |
| 503 | `service_unavailable` | Phoenix 正在啟動或關閉，或緊急停止開關已開啟。 |

與請求不符合的協定標頭會傳回 JSON-RPC 錯誤 `-32020`。不支援的協定版本會傳回 `-32022`。

若要以串流方式取得回應，請傳送 `Accept: text/event-stream`。Phoenix 會把單一回應作為一個 SSE `message` 事件傳送，並在工作時每 15 秒傳送一次保活訊息。

### 批次 {#batches}

只有舊版請求可以是批次。當批次超過 50 項、超過金鑰的突發上限，或超過其每分鐘限制時，Phoenix 會以 `400` 和 `-32600` 拒絕它。

Phoenix 在執行前會把整個批次計入速率限制。當剩餘限制太少時，批次會傳回 `429`、`rate_limited` 和 `Retry-After`，且其中沒有任何內容執行。

如果批次執行期間金鑰不再有效，或其權限發生變更，Phoenix 會扣留結果，並以 `-32000` 回應這些請求。Phoenix 已經送出的寫入則可能得到一般結果，說明操作已送出，但結果被扣留。重複操作前，請先檢查 Home Assistant。

### 舊版工作階段 {#sessions}

在舊版修訂下，`initialize` 傳回 `Mcp-Session-Id` 標頭。在之後每個請求中傳送它。

- Phoenix 總共最多保留 256 個工作階段，每個金鑰最多 8 個。
- 工作階段在無使用一小時後關閉；如果從未完成初始化，則在 60 秒後關閉。
- 達到工作階段限制時，Phoenix 會關閉該金鑰最近最少使用的閒置工作階段。
- 當沒有閒置工作階段時，請求傳回 `429`、JSON-RPC 錯誤 `-32000` 和 `Retry-After`。
- 未知的 `Mcp-Session-Id` 傳回 `404` 和 `-32000`。缺少時傳回 `400`。

當金鑰自己的工作階段都忙時，`Retry-After` 為 5 秒。否則它是距下一個工作階段過期的時間，至少 5 秒。

### 結束工作階段 {#end-session}

`DELETE /api/phoenix-mcp` 關閉舊版工作階段。它執行與 POST 相同的就緒、來源和金鑰檢查，但只套用每分鐘速率限制。回應為 `204`，沒有本文。

| 狀態 | `error` | 條件 |
|---|---|---|
| 400 | `invalid_request` | `Mcp-Session-Id` 標頭缺少或重複。 |
| 404 | `not_found` | 工作階段不存在、已過期或屬於另一個金鑰。 |
| 405 | 無 | 請求使用協定修訂版 `2026-07-28`，該版本沒有工作階段。 |

### 發出請求的裝置 {#device}

應用程式可以指明它所代表的 Home Assistant 裝置，與使用 Home Assistant 自帶的 MCP 伺服器時相同。在 `Home-Assistant-Device-Id` 標頭中傳送裝置 ID，或放在請求的 `_meta` 中的 `io.home-assistant/device_id` 下。如果兩者都傳送，以 `_meta` 中的值為準。`_meta` 中的 `null` 表示沒有裝置。

如果金鑰能讀取該裝置，Phoenix 會以兩種方式使用它的分區：

- 如果 `intent__HassTurnOn` 等內建命令使用的名稱由兩個實體共用，命令會作用於該分區中的那個實體。如果命令要等您核准，您核准時它仍使用該分區。
- 有些命令沒有指明分區，例如「打開燈」。對於這類命令，`initialize`、`server/discover` 和 `prompts/get` 的回覆會告訴智慧體使用該裝置的分區。

如果裝置未知、金鑰無法讀取它，或 ID 格式不正確，Phoenix 會當作沒有傳送裝置。

## 內容 {#context}

`GET /api/phoenix-mcp/context` 描述金鑰可以存取什麼，預設為純文字，加上 `?format=json` 則為 JSON。它會執行與 MCP 端點相同的金鑰檢查和速率限制。Phoenix 會在稽核日誌中記錄每次被允許的呼叫，除非您的日誌設定將其排除。

| 欄位 | 類型 | 說明 |
|---|---|---|
| `access_key_name` | string | |
| `pass_through` | boolean | |
| `persona` | string | |
| `notes` | string 或 null | 金鑰的備註。 |
| `entities` | array | 每個有 `entity_id`、`permission`（`READ` 或 `READ/WRITE`）、`area_id`，以及設定後的 `hint`。 |
| `capability_flags` | object | 適用於智慧體的能力值。 |
| `rate_limit` | object | `requests_per_minute` 和 `burst_per_second`。 |

{{label:personas.home_companion.label}} 金鑰只會收到 `access_key_name`、`persona`、空的 `entities`、`capability_flags` 和 `message`。

## 技能 {#skill}

`GET /api/phoenix-mcp/skill` 以 Markdown（`text/markdown`）傳回完整的 Phoenix MCP 技能指南。此路由不需要金鑰，也沒有速率限制。指南不包含關於您家的任何內容，對所有人都相同。

Phoenix 正在啟動或關閉，或緊急停止開關開啟時，它傳回 `503` 和純文字 "Service unavailable."。其回應不帶有 `X-Phoenix-Request-ID`。

### 透過 MCP 取得技能 {#skill-mcp}

MCP 端點也透過技能擴充，以名為 `phoenix` 的技能提供該指南。`server/discover` 和 `initialize` 都在其 capabilities 中宣告 `io.modelcontextprotocol/skills`。支援 MCP 技能的應用程式會在那裡找到該指南，因此您無需安裝。

```
skills/list      the phoenix skill
skills/get       uri: skill://phoenix/SKILL.md
resources/read   uri: skill://phoenix/SKILL.md
```

- 和其他所有 MCP 請求一樣，Phoenix 會檢查這些方法的金鑰或 OAuth 權杖。它會在稽核日誌中記錄每次呼叫，除非您的日誌設定將其排除。
- Phoenix 會依 `tools/list` 為每個金鑰提供的工具，精簡該金鑰的指南。例如，唯讀金鑰不會得到編寫自動化或儀表板的建議。金鑰的工具改變時，它的指南也隨之改變。
- {{label:personas.home_companion.label}} 金鑰是例外，不會得到指南。`skills/list` 對它傳回空清單，`skills/get` 和 `resources/read` 則傳回 `-32602`。
- 每個 `skills/list` 項目提供技能的名稱和描述，以及 `SKILL.md` 的 `sha256:` 摘要和以位元組為單位的大小。摘要和大小與 `resources/read` 傳回給同一金鑰的位元組一致。
- 這三個方法都會在結果中把 `cacheScope` 設為 `private`，告訴共用快取不要把一個金鑰的指南交給另一個金鑰。
- 以其他任何 `uri` 呼叫 `skills/get` 都會傳回 `-32602`。

相關：[智慧體會收到什麼](guide:topic.connecting#primer)

## 速率限制 {#rate-limit}

每個金鑰有兩個限制。`rate_limit_requests` 計算滑動 60 秒內的請求，`rate_limit_burst` 計算任意一秒內的請求。將 `rate_limit_burst` 設為 0 可停用突發限制。將 `rate_limit_requests` 設為 0 可同時停用兩者。

單獨的 `notifications/initialized` 和工作階段 `DELETE` 計入每分鐘限制，但從不計入突發限制。

相關：[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

### 限制標頭 {#limit-headers}

成功的 MCP 回應會告訴智慧體它的狀況：

```http
X-RateLimit-Limit: 60
X-RateLimit-Remaining: 47
X-RateLimit-Reset: 1793612345
```

| 標頭 | 含義 |
|---|---|
| `X-RateLimit-Limit` | 金鑰的 `rate_limit_requests`。 |
| `X-RateLimit-Remaining` | 目前 60 秒內，在本次請求之後剩餘的請求數。批次會計入每一項。 |
| `X-RateLimit-Reset` | Unix 時間，以整秒為單位，表示時間範圍中最舊的請求離開的時間。 |

這些標頭只出現在 `POST /api/phoenix-mcp` 的 `200` JSON 和 SSE 回應中，以及它的批次回應中。通知、協定錯誤、其他錯誤、DELETE、內容和技能不會收到它們。停用速率限制的金鑰不會收到任何標頭。

### 達到限制時 {#limit-hit}

請求傳回 `429`、`rate_limited` 和一個以秒為單位的 `Retry-After` 標頭，至少為 1。它是直到足夠多的舊請求離開每分鐘或突發時間範圍的時間。`429` 不帶有 `X-RateLimit` 標頭。

```json
{ "error": "rate_limited", "message": "Rate limit exceeded." }
```

在重試前等待 `Retry-After`。

相關：[金鑰統計](guide:topic.adminApiKeys#key-stats)
