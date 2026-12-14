---
{"id": "topic.adminApiHealth", "title": "健康檢查端點", "parent": "topic.adminApi", "order": 60, "keywords": ["健康", "檢查", "掃描", "發現", "存取", "忽略", "排除"], "sectionKeywords": {"grant": ["同意", "延長", "結束"], "scan": ["進度", "取消", "摘要"], "report": ["發現", "涵蓋範圍"], "finding": ["檢查", "序列"], "ignores": ["忽略"], "verdicts": ["判斷", "推翻"], "places": ["登入地點", "忘記"], "settings": ["臨界值"], "exclusions": ["分區", "分類"]}, "covers": ["custom_components/phoenix_mcp/admin/health.py", "custom_components/phoenix_mcp/health/__init__.py", "custom_components/phoenix_mcp/health/agent.py", "custom_components/phoenix_mcp/health/battery.py", "custom_components/phoenix_mcp/health/context.py", "custom_components/phoenix_mcp/health/findings.py", "custom_components/phoenix_mcp/health/fixes.py", "custom_components/phoenix_mcp/health/manager.py", "custom_components/phoenix_mcp/health/plausible.py", "custom_components/phoenix_mcp/health/report.py", "custom_components/phoenix_mcp/health/scan.py", "custom_components/phoenix_mcp/health/scope.py", "custom_components/phoenix_mcp/health/sections.py", "custom_components/phoenix_mcp/health/silence.py", "custom_components/phoenix_mcp/health/store.py", "custom_components/phoenix_mcp/health/summary.py", "custom_components/phoenix_mcp/health/triage.py", "custom_components/phoenix_mcp/health/update_review.py"]}
---
這些端點執行{{label:settings.healthLabel}}。它掃描整個家庭而不做任何變更，並為發現的問題排序。之後您或智慧體可以修復它發現的問題，每項修復各需一次核准。登入、錯誤本文和請求主體的運作方式見[管理 API](guide:topic.adminApi)。

每個端點都需要 Home Assistant 管理員。{{label:settings.healthLabel}}停用時，存取、掃描、`check`、`fix`、`fixes`、`restart`、地點和翻譯端點都傳回 `conflict` 和 `adminError.healthDisabled`。對報告發出的 `DELETE` 也是如此。如果 Phoenix 尚未設定好{{label:settings.healthLabel}}，以上所有端點都傳回 `service_unavailable` 和 `adminError.healthUnavailable`。

{{label:settings.healthLabel}}停用時，報告的 `GET` 以及 `series`、`notes`、忽略、判斷、設定和排除端點仍會回應。

緊急停止開關開啟時，以下呼叫傳回 `503`、`service_unavailable` 和 `adminError.serviceDisabled`：

- 存取的 `POST`，以及用 `PATCH` 延長存取
- 掃描的 `POST`
- `check`、`fix`、`fixes` 和 `restart`
- 翻譯的 `POST`
- `notes`，因為整合可能從網際網路取得版本資訊

開啟緊急停止開關還會取消正在執行的掃描（`reason` 為 `access_ended`），並結束所有健康存取。其他操作照常運作，例如讀取報告、變更忽略和設定、忘記登入地點、清除結果以及結束存取。

## 健康存取 {#grant}

```
GET   /api/phoenix-mcp/admin/health/grant
POST  /api/phoenix-mcp/admin/health/grant
PATCH /api/phoenix-mcp/admin/health/grant
```

健康存取讓健康檢查智慧體在一小時內讀取整個家庭，護欄隱藏的內容除外。它只能為修復目前掃描的發現而變更內容，每次變更都等待您的核准。

`POST` 記錄您的同意並開始存取，再次 `POST` 會取代它。`PATCH` 傳送 `{"action": "extend"}` 延長一小時，最多到同意後八小時。`PATCH` 傳送 `{"action": "end"}` 立即結束存取。存取結束時，Phoenix 會取消它仍在等待核准的請求。

每個請求都傳回 `active`、`id`、`expires_at` 和 `scan`（正在執行的掃描進度，或 `null`）。如果 Home Assistant 不再把您列為啟用中的管理員，`POST` 傳回 `forbidden` 和 `adminError.healthAdminOnly`。沒有存取時延長會傳回 `conflict` 和 `adminError.healthNoGrant`，未知的 `action` 傳回 `invalid_request` 和 `adminError.healthActionInvalid`。

每位管理員各自開始自己的存取。您不再是管理員時，您的存取就會結束。Home Assistant 重新啟動後存取仍保留，直到時間用完。

## 掃描 {#scan}

```
GET    /api/phoenix-mcp/admin/health/scan
POST   /api/phoenix-mcp/admin/health/scan
DELETE /api/phoenix-mcp/admin/health/scan
```

`POST` 在您的健康存取下開始掃描。整個家庭同一時間只執行一個掃描，所以再次 `POST` 會傳回正在執行的掃描進度。

掃描結束時，由 AI 模型審閱發現並撰寫簡短摘要。Phoenix 使用 [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) 設定中選擇的模型。如果沒有選擇，或該帳戶已不存在，則使用您傳送的 `instance_id` 和 `model`。兩者都無法使用時，`POST` 傳回 `conflict` 和 `adminError.healthNoModel`。掃描不會開始，您的健康存取也會結束。

傳送 `language`（面板語言，例如 `zh-Hans`）時，模型用該語言撰寫原因、成因和摘要；不傳送時用英文。

`GET` 傳回 `running` 和 `progress`，其中每個部分為 `waiting`、`running`、`done`、`off`、`timed_out`、`failed` 或 `cancelled`。

只有完成的掃描才會取代最近一次報告。如果您以 `DELETE` 取消掃描、AI 模型呼叫失敗或健康存取結束，掃描會停止，`progress` 會提供 `reason`。取消或模型呼叫失敗也會結束健康存取。

## 報告 {#report}

```
GET    /api/phoenix-mcp/admin/health/report
DELETE /api/phoenix-mcp/admin/health/report
```

`GET` 傳回所有管理員共用的最近一次掃描。它不需要健康存取，{{label:settings.healthLabel}}停用時也能使用。`scan` 包含掃描執行的時間，並在 `coverage` 中列出每個部分的結果。`summary` 包含模型的文字，其 `sent` 欄位是 Phoenix 傳送給模型的掃描資料。

`failure` 說明最新一次掃描為何沒有完成，包含 `reason` 和時間。它會一直保留，直到有掃描完成或您清除結果。`providers` 是已設定的 AI 提供者帳戶數量。掃描至少需要一個。

`DELETE` 為所有管理員清除所有掃描結果：發現、摘要、審閱和判斷。已忽略的發現、排除項和設定會保留，Phoenix 會取消等待核准的修復。掃描執行期間，它傳回 `conflict` 和 `adminError.healthScanRunning`。

每個發現都有 `ref`、`section`、`severity`（`high`、`medium`、`low`）、`problem`、`name`、`params`，以及 `fix` 或 `manual` 原因。

對於修復項的 `name` 和 `evidence.description`，以及失敗整合的 `evidence.reason`，`GET` 會傳回 Home Assistant 目前顯示的完整文字。加上 `language`（例如 `?language=de`）時，文字會使用該語言；如果 Home Assistant 沒有該語言的翻譯，則使用英文。

如果修復項的文字提到操作，`repair_actions` 會列出它們。這些操作看起來像實體 ID（例如 `light.turn_on`），但它們不是實體。

Home Assistant 重新啟動後，在整合再次提出該修復項之前，`GET` 會傳回掃描時保留的該修復項完整英文文字。

智慧體和 AI 模型讀取的則是這段文字的儲存副本。副本會去除隱藏的實體、位址和路徑，並縮短長文字。如果儲存的名稱與 `name` 不同，`agent_name` 會包含儲存的名稱。

Phoenix 會為您算好 `ignored`、`new`、`fixable` 和 `resolved`，其中 `resolved` 列出上次掃描不再發現的問題。第一次掃描之前，`GET` 傳回 `"scan": null`。

`scan.triage` 說明由誰審閱了發現：`by` 為 `model`、`decision`，或無人審閱時為 `null`。它還包含 `model`、`judged`、`unjudged` 和 `causes`，其中每個原因包含 `cause` 及其涵蓋的 `refs`。`sent` 是模型收到的內容。

在 `sent` 中，帶有 `count` 的列代表同一類的這麼多個發現，並附幾個 `examples`。審閱用了多次呼叫時，`sent` 還包含 `calls`。

被審閱的發現帶有 `verdict`（`expected`、`real`、`unsure`）、`verdict_by`（`admin`、`model`、`decision`）和 `triage`（模型自己的回答）。其 `severity` 是報告顯示的嚴重程度，規則給出不同嚴重程度時會出現 `rule_severity`。

`control` 部分的發現完全來自模型。`scan.control_review` 包含該 `model`、它審閱的實體數 `judged`，以及 `sent`，即模型收到的內容。沒有模型能審閱時，`coverage.control` 為 `skipped`，`reason` 為 `no_model` 或 `model_answer`。

家中沒有需要檢查的 Zigbee、Thread、Matter 或 Z-Wave 網路時，`coverage.radio` 為 `skipped`，`reason` 為 `no_radio`。

`scan.language` 是模型撰寫使用的語言。

如果審閱已翻譯成您加上的 `language`，`translation` 包含該譯文。它有 `model`，以及 `texts`（每則原文及其譯文）。`total` 是傳送的則數，`kept` 是譯文保留了所有數字、實體 ID 和項目名稱的則數。`texts` 不包含其餘各則，因此請顯示原文。

## 翻譯 {#translate}

```
POST   /api/phoenix-mcp/admin/health/translate
```

帶 `language` 的 `POST` 把上次掃描的原因、成因和摘要翻譯成該面板語言，使用與掃描相同的模型。它需要您的健康存取，並傳回 `translation`。Phoenix 會保留譯文到下次掃描。再次請求，或請求審閱本身的語言，都不會向模型傳送任何內容。

它傳回 `conflict` 和：

- 沒有健康存取時：`adminError.healthNoGrant`
- 掃描執行時：`adminError.healthScanRunning`
- AI 模型沒有為上次掃描寫下任何文字時：`adminError.healthNoTextToTranslate`
- 沒有模型時：`adminError.healthNoModel`

第一次掃描之前傳回 `not_found` 和 `adminError.healthNothingToTranslate`。模型失敗時傳回 `service_unavailable` 和 `adminError.healthTranslateFailed`，且不保留任何內容。

## 單一發現 {#finding}

```
POST /api/phoenix-mcp/admin/health/findings/{ref}/check
POST /api/phoenix-mcp/admin/health/findings/{ref}/fix
POST /api/phoenix-mcp/admin/health/fixes
POST /api/phoenix-mcp/admin/health/restart
GET  /api/phoenix-mcp/admin/health/findings/{ref}/series
GET  /api/phoenix-mcp/admin/health/findings/{ref}/notes
```

`check` 重新掃描該發現所在的部分並傳回 `status`：`fixed` 或 `remains`。該部分已停用，或 Phoenix 無法讀取其全部內容時，它傳回 `null` 並保留原狀態。它需要您的健康存取。未知的 `ref` 傳回 `not_found` 和 `adminError.healthFindingNotFound`。

`series` 傳回發現圖表背後的歷史記錄。它的 `kind` 說明是哪種歷史記錄：

- `battery`：每日電量、到空電量的 `projection` 以及 `replacements`。
- `reading`，用於讀數卡住或超出常見範圍的讀數：以 `points` 提供讀數和 `unit`。對於超出範圍的讀數，`limits` 還會提供該範圍的最低值和最高值。
- `availability`，用於斷線或離線裝置：`start` 到 `end` 之間的離線 `spells`。
- `rate`，用於塞滿資料庫的實體：以 `points` 提供每小時狀態的 `count`。

對於待處理更新的發現，`notes` 傳回 Home Assistant 在安裝該更新之前顯示的內容。Phoenix 會在您請求時讀取這些詳細資料。在傳回內容中，`notes` 是 Markdown 格式的版本資訊，`url` 是發行連結，`messages` 列出更新的整合要求的步驟。

對於其他發現，`notes` 只傳回它的 `ref`。Phoenix 從不把版本資訊與發現一起儲存，因此讀取發現的智慧體看不到它們。

`fix` 在您的健康存取下，把無需選擇的修復加入佇列。例如繪製 Zigbee 網狀網路地圖、啟用 Zigbee2MQTT 的離線回報、移除遺留實體，以及把唯一儲存的 Thread 網路設為首選。儲存了多個 Thread 網路時，由智慧體選擇。

`fix` 傳回 `outcome` 以及已排入佇列核准的 `approval_id`。修復等待核准時，`outcome` 為 `pending_approval`。如果修復已在等待，`fix` 會再次傳回該核准的 `approval_id`，而不會排入第二個。報告會把該核准作為該發現的 `queued_approval` 列出。

如果 Phoenix 無法將修復加入佇列，`fix` 會傳回 `conflict` 和以下某個鍵：

- `adminError.healthFixHidden`：護欄隱藏了該發現的裝置或實體。
- `adminError.healthFixNeedsAgent`：該發現沒有修復方式，或其修復需要健康檢查智慧體，例如要由它做選擇。
- `adminError.healthFixChanged`：Phoenix 無法準備修復，可能是因為掃描之後問題已有變化。請對該發現執行 `check`。
- `adminError.healthFixQueueFull`：您的健康存取等待中的請求已達到上限。`message_params.max` 提供該數量。
- `adminError.healthFixRefused`：修復因其他原因被拒絕，例如另一條護欄或發現的目前狀態。

在 Phoenix MCP Pro 中，有些修復會寫入由您選擇的替代項目。這些修復的 `choose` 為 `true`，並在 `choices` 中列出替代項目。請在請求本文中把其中一個作為 `choice` 傳送。

如果沒有傳送列出的 `choice`，或者對沒有可選項目的修復傳送了 `choice`，`fix` 會以 `invalid_request` 和 `adminError.healthChoiceInvalid` 回應。智慧體不能傳送選擇。

`fixes` 接收 `refs`，即同一類、共用同一修復的發現，例如遺留實體或只有一個建議分區的裝置。它依批次上限以盡量少的核准把該修復加入佇列。它傳回 `queued`，列出每個核准及其 `outcome`、`approval_id` 和 `count`。

如果 `refs` 不是含有一個或多個 ref 的清單，`fixes` 傳回 `invalid_request` 和 `adminError.healthRefsInvalid`。如果這些發現沒有共用的修復，它傳回 `conflict` 和 `adminError.healthGroupNoFix`。如果任一 ref 不在目前的報告中，它不會排入任何修復，並傳回 `not_found` 和 `adminError.healthFindingNotFound`。

`restart` 把已核准的修復留下的待重新啟動排入佇列，例如重新安裝整合之後。它需要您的健康存取。它傳回 `outcome` 和 `approval_id`。

如果重新啟動已在等待，`restart` 會再次傳回該重新啟動的 `approval_id`，而不會排入第二個。如果沒有待重新啟動，`restart` 傳回 `conflict` 和 `adminError.healthNoRestartPending`。如果 Phoenix 無法將重新啟動加入佇列，`restart` 會和 `fix` 一樣，傳回 `conflict` 和 `adminError.healthFixQueueFull` 或 `adminError.healthFixRefused`。

## 忽略 {#ignores}

```
PUT    /api/phoenix-mcp/admin/health/ignores/{ref}
DELETE /api/phoenix-mcp/admin/health/ignores/{ref}
```

`PUT` 將 `mode` 設為 `until_changed`、`seven_days` 或 `always`，為所有管理員隱藏一個發現。`DELETE` 會讓它重新顯示。其他模式傳回 `invalid_request` 和 `adminError.healthIgnoreModeInvalid`。

忽略生效期間，Phoenix 會拒絕該發現的任何修復。`fix` 傳回 `conflict` 和 `adminError.healthFixRefused`，`fixes` 則把 `outcome` 回報為 `denied`。

執行 `DELETE` 後，Phoenix 會立即重新允許該修復。如果忽略自行結束，Phoenix 會在下一次掃描之後，或您重新開始健康存取時，再次允許該修復。

## 判斷 {#verdicts}

```
PUT    /api/phoenix-mcp/admin/health/verdicts/{ref}
DELETE /api/phoenix-mcp/admin/health/verdicts/{ref}
```

`PUT` 將 `verdict` 設為 `expected` 或 `real`，即為所有管理員推翻審閱結果。該發現的 `severity` 恢復為規則給出的嚴重程度。其他任何判斷值都傳回 `invalid_request` 和 `adminError.healthVerdictInvalid`。未知的發現，或有關護欄所隱藏實體的發現，傳回 `not_found`。

`DELETE` 移除管理員的判斷，讓審閱的判斷重新生效。

## 設定 {#settings}

```
GET /api/phoenix-mcp/admin/health/settings
PUT /api/phoenix-mcp/admin/health/settings
```

這些端點讀取和更新掃描排序所用的臨界值、`sections` 中每個部分的開關，以及 `security_enabled` 中的安全檢查開關。它們也讀取和更新為掃描審閱和健康檢查智慧體選定的帳戶和模型。

`PUT` 只變更它傳送的欄位。超出範圍或類型錯誤的值會恢復為預設值，且不回報錯誤。在 `sections` 和 `security_enabled` 中，除 `false` 以外的任何值都會啟用該部分。`outside` 部分是例外：只有 `true` 才會啟用它。

| 設定 | 預設值 | 範圍 |
|---|---|---|
| `battery_high_days` | 14 | 1 到 365 |
| `battery_medium_days` | 60 | 1 到 730 |
| `battery_empty_level` | 10 | 0 到 50 |
| `offline_grace_minutes` | 60 | 5 到 10080 |
| `automation_idle_days` | 90 | 0 到 3650，0 表示停用 |
| `database_window_days` | 1 | 1 或 7 |
| `sections` | 除 `outside` 外每個部分都啟用 | 每個部分名稱為 `true` 或 `false`，未列出的名稱保持目前的開關 |
| `security_enabled` | `true` | `true` 或 `false` |
| `instance_id` | 空 | AI 提供者帳戶 ID；為空表示使用 {{label:shell.agentChat}} 的帳戶 |
| `model` | 空 | 該帳戶的模型；為空表示使用帳戶的預設模型 |

## 排除 {#exclusions}

```
GET /api/phoenix-mcp/admin/health/exclusions
PUT /api/phoenix-mcp/admin/health/exclusions
```

`GET` 和 `PUT` 使用掃描略過的 `areas`、`labels`、`integrations`、`devices` 和 `entities` 清單。`PUT` 會取代全部五個清單，所以請傳送每個您想保留的清單。排除項跟隨目前成員關係，所以您之後新增到被排除分區的裝置，掃描也會略過。

## 常用登入地點 {#places}

```
GET /api/phoenix-mcp/admin/health/places
POST /api/phoenix-mcp/admin/health/places
```

`GET` 在 `users` 中列出每位使用者記住的公用登入位址，含 `user_id`、`name` 和 `places`。每個地點有 `address` 和最近一次 `seen`。`learned` 說明第一次掃描是否已經學習到它們。

安全檢查和 `outside` 部分都啟用時，地點還可能帶有 `location`，包含其 `country` 代碼、`network` 擁有者和 `asn`。

`POST` 用於忘記地點。傳送 `user_id` 加 `address` 忘記一個位址，只傳送 `user_id` 則忘記該使用者的全部位址。空本文會忘記所有地點並重新學習。`POST` 傳回更新後的清單，並在 `forgotten` 中給出刪除的位址數。

只有 `address` 而沒有 `user_id` 時傳回 `invalid_request` 和 `adminError.healthPlacesInvalid`。忘記地點不需要核准，因為它只改變 Phoenix 自己的記錄。

## 核准所需的剩餘時間 {#approval-messages}

如果您的健康存取剩餘不足 2 分鐘，核准修復會傳回 `conflict` 和 `adminError.approvalHealthEnding`，Phoenix 會取消該請求而不執行。

有些修復需要健康存取剩餘更多時間，您才能核准：

- 繪製 Zigbee 或 Matter 網路圖，或重新載入整合：7 分鐘
- 啟用 Zigbee2MQTT 的離線回報：5 分鐘
- Z-Wave 修復、重新探訪裝置，或來自「{{label:health.sectionRepairs}}」的修復：4 分鐘

請在核准之前延長存取。
