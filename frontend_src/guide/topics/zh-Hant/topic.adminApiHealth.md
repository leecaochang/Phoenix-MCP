---
{"id": "topic.adminApiHealth", "title": "健康檢查端點", "parent": "topic.adminApi", "order": 60, "keywords": ["健康", "檢查", "掃描", "發現", "存取", "忽略", "排除"], "sectionKeywords": {"grant": ["同意", "延長", "結束"], "scan": ["進度", "取消", "摘要"], "report": ["發現", "涵蓋範圍"], "finding": ["檢查", "序列"], "ignores": ["忽略"], "verdicts": ["判斷", "推翻"], "settings": ["閾值"], "exclusions": ["區域", "標籤"]}, "covers": ["custom_components/phoenix_mcp/admin/health.py", "custom_components/phoenix_mcp/health/__init__.py", "custom_components/phoenix_mcp/health/agent.py", "custom_components/phoenix_mcp/health/battery.py", "custom_components/phoenix_mcp/health/context.py", "custom_components/phoenix_mcp/health/findings.py", "custom_components/phoenix_mcp/health/fixes.py", "custom_components/phoenix_mcp/health/manager.py", "custom_components/phoenix_mcp/health/plausible.py", "custom_components/phoenix_mcp/health/report.py", "custom_components/phoenix_mcp/health/scan.py", "custom_components/phoenix_mcp/health/scope.py", "custom_components/phoenix_mcp/health/sections.py", "custom_components/phoenix_mcp/health/silence.py", "custom_components/phoenix_mcp/health/store.py", "custom_components/phoenix_mcp/health/summary.py", "custom_components/phoenix_mcp/health/triage.py", "custom_components/phoenix_mcp/health/update_review.py"]}
---
這些端點執行健康檢查：對整個家庭進行唯讀掃描，對存在的問題排序，並讓智慧體逐一修復，每次修復都需要批准。登入、錯誤正文和請求正文的運作方式見[管理 API](guide:topic.adminApi)。

每個端點都需要 Home Assistant 管理員。在設定中關閉健康檢查後，除報告外的所有端點都傳回 `conflict` 和 `adminError.healthDisabled`。健康檢查無法使用時傳回 `service_unavailable` 和 `adminError.healthUnavailable`。

## 健康檢查存取 {#grant}

```
GET   /api/phoenix-mcp/admin/health/grant
POST  /api/phoenix-mcp/admin/health/grant
PATCH /api/phoenix-mcp/admin/health/grant
```

健康檢查存取讓健康智慧體在一小時內讀取整個家庭。它只能為修復目前掃描的發現而變更內容，每次變更都等待你的批准。

`POST` 在你同意後開始存取；再次 `POST` 會取代它。`PATCH` 傳送 `{"action": "extend"}` 延長一小時，最多到同意後八小時；傳送 `{"action": "end"}` 立即結束。存取結束時，仍在等待批准的請求會被取消。

每個請求都傳回 `active`、`id`、`expires_at` 和 `scan`（正在執行的掃描進度，或 `null`）。非管理員開始存取會傳回 `forbidden` 和 `adminError.healthAdminOnly`。沒有存取時延長會傳回 `conflict` 和 `adminError.healthNoGrant`，未知的 `action` 傳回 `invalid_request` 和 `adminError.healthActionInvalid`。

存取只屬於你自己：其他管理員會開始自己的存取；你不再是管理員時存取結束。Home Assistant 重新啟動後存取仍保留，直到時間用完。

## 掃描 {#scan}

```
GET    /api/phoenix-mcp/admin/health/scan
POST   /api/phoenix-mcp/admin/health/scan
DELETE /api/phoenix-mcp/admin/health/scan
```

`POST` 以你的健康檢查存取開始掃描；整個家庭同一時間只執行一個掃描，再次 `POST` 會傳回正在執行的掃描。

傳送 `instance_id` 和 `model`，掃描結束時由該 AI 模型審閱發現並寫一段簡短摘要。未傳送時，如果設定了決策模型帳戶，則由它審閱發現。

`GET` 傳回 `running` 和 `progress`，其中每個部分為 `waiting`、`running`、`done`、`off`、`timed_out`、`failed` 或 `cancelled`。`DELETE` 取消掃描；已完成的部分保留結果。

## 報告 {#report}

```
GET    /api/phoenix-mcp/admin/health/report
DELETE /api/phoenix-mcp/admin/health/report
```

傳回所有管理員共用的最近一次掃描。`scan` 包含執行時間和每個部分的 `coverage`。`summary` 包含模型的文字，以及 `sent` 中模型收到的確切內容。

`DELETE` 為所有管理員清除所有掃描結果：發現、摘要、審閱和判斷。已忽略的發現、排除項和設定會保留，等待核准的修復會被取消。掃描執行期間傳回 `conflict` 和 `adminError.healthScanRunning`。

每個發現都有 `ref`、`section`、`severity`（`high`、`medium`、`low`）、`problem`、`name`、`params`，以及 `fix` 或 `manual` 原因。`ignored`、`new` 和 `fixable` 已為你算好；`resolved` 列出上次掃描不再發現的問題。從未掃描過的家庭傳回 `"scan": null`。

`scan.triage` 說明由誰審閱了發現：`by` 為 `model`、`decision`，或無人審閱時為 `null`。它還包含 `model`、`judged`、`unjudged` 和 `causes`，每項 `causes` 包含 `cause` 及其涵蓋的 `refs`。`sent` 是模型收到的內容。

帶有 `count` 的列代表同一類的這麼多個發現，並附幾個 `examples`；審閱用了多次呼叫時會出現 `calls`。

被審閱的發現帶有 `verdict`（`expected`、`real`、`unsure`）、`verdict_by`（`admin`、`model`、`decision`）和 `triage`（模型自己的回答）。其 `severity` 是審閱後的嚴重程度；規則給出不同嚴重程度時會出現 `rule_severity`。

`control` 部分的發現完全來自模型：`scan.control_review` 包含 `model`、它審閱的裝置數 `judged`，以及 `sent` 中它收到的內容。沒有模型能審閱時，`coverage.control` 為 `skipped`，`reason` 為 `no_model` 或 `model_answer`。

家中既沒有 Zigbee 網路，也沒有需要 Home Assistant 判斷的 Thread 網路時，`coverage.radio` 為 `skipped`，`reason` 為 `no_radio`。較早掃描的報告寫的是 `no_zigbee`。

## 單個發現 {#finding}

```
POST /api/phoenix-mcp/admin/health/findings/{ref}/check
POST /api/phoenix-mcp/admin/health/findings/{ref}/fix
POST /api/phoenix-mcp/admin/health/fixes
GET  /api/phoenix-mcp/admin/health/findings/{ref}/series
```

`check` 重新掃描該發現所在的部分並傳回 `status`：`fixed` 或 `remains`，需要你的健康檢查存取。`series` 傳回電池發現的每日電量、到空電量的 `projection` 以及 `replacements`。未知的 `ref` 傳回 `not_found` 和 `adminError.healthFindingNotFound`。

`fix` 以你的健康檢查存取身分，把無需選擇的修復加入佇列。例如繪製 Zigbee 網狀網路地圖、開啟 Zigbee2MQTT 的離線回報、移除遺留實體，以及把唯一保存的 Thread 網路設為偏好。保存了多個 Thread 網路時，由代理選擇。

`fix` 傳回 `outcome`（掃描等待核准時為 `pending_approval`）以及已排入佇列請求的 `approval_id`。修復需要選擇的發現傳回 `conflict` 和 `adminError.healthFixNeedsAgent`。

`fixes` 接收 `refs`，即同一類、共享同一修復的發現，例如遺留實體或只有一個建議區域的裝置。它依批次上限以盡量少的核准把該修復加入佇列。

它傳回 `queued`，每項包含 `outcome`、`approval_id` 和 `count`。`refs` 不是清單時傳回 `invalid_request` 和 `adminError.healthRefsInvalid`；沒有共享修復的發現傳回 `conflict` 和 `adminError.healthFixNeedsAgent`。

## 忽略 {#ignores}

```
PUT    /api/phoenix-mcp/admin/health/ignores/{ref}
DELETE /api/phoenix-mcp/admin/health/ignores/{ref}
```

`PUT` 將 `mode` 設為 `until_changed`、`seven_days` 或 `always`，為所有管理員隱藏一個發現；`DELETE` 恢復它。其他模式傳回 `invalid_request` 和 `adminError.healthIgnoreModeInvalid`。

## 判斷 {#verdicts}

```
PUT    /api/phoenix-mcp/admin/health/verdicts/{ref}
DELETE /api/phoenix-mcp/admin/health/verdicts/{ref}
```

`PUT` 並將 `verdict` 設為 `expected` 或 `real`，即為所有管理員推翻審閱結果；`real` 還會恢復規則給出的嚴重程度。`DELETE` 把該發現交還給審閱。其他判斷值傳回 `invalid_request` 和 `adminError.healthVerdictInvalid`；未知的發現或有關 MESA 禁止的裝置的發現傳回 `not_found`。

## 設定 {#settings}

```
GET /api/phoenix-mcp/admin/health/settings
PUT /api/phoenix-mcp/admin/health/settings
```

掃描排序所用的閾值、`sections` 中每個部分的開關，以及健康代理和掃描摘要使用的帳戶和模型。`PUT` 只變更它傳送的欄位。

| 設定 | 預設值 | 範圍 |
|---|---|---|
| `battery_high_days` | 14 | 1 到 365 |
| `battery_medium_days` | 60 | 1 到 730 |
| `battery_empty_level` | 10 | 0 到 50 |
| `offline_grace_minutes` | 60 | 5 到 10080 |
| `automation_idle_days` | 90 | 0 到 3650，0 表示關閉 |
| `database_window_days` | 1 | 1 或 7 |
| `instance_id` | 空 | AI 帳戶 ID；為空表示使用 Agent Chat 的帳戶 |
| `model` | 空 | 該帳戶的模型；為空表示使用帳戶的預設模型 |

## 排除 {#exclusions}

```
GET /api/phoenix-mcp/admin/health/exclusions
PUT /api/phoenix-mcp/admin/health/exclusions
```

掃描略過的 `areas`、`labels`、`integrations`、`devices` 和 `entities` 清單。規則跟隨目前成員關係：你新增到被排除區域的裝置也會被略過。

## 常用登入地點 {#places}

```
GET /api/phoenix-mcp/admin/health/places
POST /api/phoenix-mcp/admin/health/places
```

`GET` 在 `users` 中列出每位使用者記住的公用登入位址，含 `user_id`、`name` 和 `places`。每個地點有 `address` 和最近一次 `seen`。`learned` 說明第一次檢查是否已經學習。

`POST` 用於忘記。`user_id` 加 `address` 忘記一個位址，只有 `user_id` 忘記該使用者的全部位址，空的請求內容忘記全部並重新學習。它回傳清單，並在 `forgotten` 中給出刪除的位址數。

只有 `address` 而沒有 `user_id` 時回傳 `invalid_request` 和 `adminError.healthPlacesInvalid`。不需要核准：只改變 Phoenix 自己的紀錄。

## 批准訊息 {#approval-messages}

當你的健康檢查存取即將結束、無法安全開始某個修復時，批准會傳回 `conflict` 和 `adminError.approvalHealthEnding`。
