---
{ "id": "topic.logRecords", "title": "日誌記錄的內容", "parent": "workspace.logs", "order": 10, "keywords": ["稽核", "歷史", "保留", "隱私", "遮蔽"], "sectionKeywords": { "audit-entries": ["工具呼叫", "管理", "核准", "護欄"], "admin-entries": ["舊值", "新值", "變更", "omitted", "建立", "刪除"], "not-audited": ["缺少", "401", "未授權"], "outcomes": ["已允許", "已拒絕存取", "速率受限", "待核准", "無效請求", "找不到", "未實作", "已取消", "結果未知"], "audit-keeping": ["保留", "儲存", "磁碟", "清除"], "conversation-sources": ["agent chat", "語音", "AI 任務", "資料生成", "影像生成", "Assist", "MCP 用戶端", "Home Companion", "健康檢查"], "conversation-contents": ["工具結果", "提供者", "模型", "機密", "代碼"], "conversation-keeping": ["保留", "儲存", "限制"], "linked": ["請求 ID", "核准 ID"] } }
---
Phoenix 保留兩種日誌。稽核日誌是操作及其結果的簡短記錄。啟用{{label:conversations.title}}後，它會保留智慧體說過和做過的事情。

## 什麼構成稽核條目 {#audit-entries}

- 智慧體操作：來自 MCP 用戶端、{{label:shell.agentChat}}、{{label:settings.voiceCard}}、助理、{{label:settings.aiTaskCard}}或 {{label:personas.home_companion.label}} 的每次工具呼叫。條目包含工具名稱和參數，絕不包含其結果。
- Phoenix 的 AI 模型：來自 {{label:shell.agentChat}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:personas.home_companion.label}} 或決策提供者的操作，其條目還會寫明發出請求的提供者和模型。您可以在[{{label:workspace.logDetails}}](guide:window.logDetails#audit-entry)中查看這兩個名稱。
- 其他 MCP 請求：列出工具、開始和結束工作階段，以及金鑰無權發出的請求。如果應用程式在變更期間中斷連線，名為 `request/cancelled` 的條目會記錄這一情況。
- 評估操作：每次 `ai_task/evaluate` 呼叫和拒絕，記在{{label:settings.aiDecisionsHeading}}所用的存取金鑰名下。拒絕的條目會說明原因，但任何條目都不包含問題或資料。
- 影像生成：每次 `ai_task/generate_image` 任務和拒絕，記在{{label:settings.aiImageCard}}所用的存取金鑰名下。每筆條目都會記下任務傳送的攝影機和影像，但既不包含指示，也不包含圖片。
- {{label:settings.aiTaskCard}}的圖片：`ai_task/generate_data` 條目記下任務傳送給提供者的攝影機和影像，或被 Phoenix 拒絕傳送的攝影機和影像。條目不包含它們本身。
- OAuth 登入：應用程式完成的每次登入，以及每個被拒絕且屬於某個金鑰的授權碼或權杖。已登入應用程式的請求所寫入的任何條目，都會在[{{label:workspace.logDetails}}](guide:window.logDetails#audit-entry)中註明該應用程式。
- {{label:settings.healthLabel}}：每次掃描一筆 `health/scan` 條目，**{{label:health.checkAgain}}** 每次重新檢查一個已啟用的部分則有一筆 `health/check` 條目。兩者統計發現數和檢查項數，不寫出實體。掃描呼叫的工具各有條目。
- 核准：每個進入核准佇列的請求，以及它的後續結果：已核准、已執行、已拒絕、已取消或失敗。取消會註明原因，例如金鑰已輪換或登入已移除。
- 您在面板中的變更：存取金鑰、權限、設定、護欄、還原、清除、健康掃描等管理員操作。記為管理員而非金鑰，並顯示[您變更了什麼](guide:#admin-entries)。

## 您的變更顯示什麼 {#admin-entries}

您自己的變更在條目負載中顯示的內容取決於您做了什麼：

- 變更會列出每個改變的值及其舊值和新值。清單顯示您新增和移除的項目。您送出但未改變的值不會列出。
- 您建立或刪除的物件顯示其 ID 和名稱，因此刪除後條目仍能指明它。
- 操作（如輪換金鑰、開始掃描或核准登入）顯示它作用於什麼以及您的選擇。
- 較大的變更（如整個權限樹）顯示條目能容納的變更，其餘的數量記在 `omitted` 中。

金鑰的機密值、AI 提供者的 API 金鑰和登入代碼絕不會出現在這些條目中。

即使設定變更停用了稽核日誌，Phoenix 也會記錄它。

## 不記錄什麼 {#not-audited}

Phoenix 不會記錄：

- 沒有有效存取金鑰的請求
- Phoenix 啟動期間，或被緊急停止開關阻止的請求
- 不呼叫任何工具的聊天或語音輪次
- 大多數面板讀取
- 應用程式為既有登入續期的權杖
- 您的[日誌設定](guide:window.settingsLogs#audit-log)排除的條目

啟用[{{label:conversations.title}}](guide:window.settingsLogs#conversation-log)以查看對話本身。

## 結果 {#outcomes}

- {{label:audit.outcomeAllowed}}：已執行。
- {{label:audit.outcomeDenied}}：權限、能力或護欄拒絕了請求，或其核准已過期、失敗、被拒絕或被取消。
- {{label:audit.outcomePendingApproval}}：在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待您的核准。
- {{label:audit.outcomeRateLimited}}：金鑰傳送過多請求。如果這在預期之內，請在[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)中提高它的限制。
- {{label:audit.outcomeInvalidRequest}}、{{label:audit.outcomeNotFound}}和{{label:audit.outcomeNotImplemented}}：請求格式錯誤、指向不存在的對象，或要求 Phoenix 不支援的操作。Phoenix 無法確認的變更也記為{{label:audit.outcomeInvalidRequest}}，儘管它可能已經生效。請在 Home Assistant 中檢查。
- {{label:audit.outcomeCancelled}}和{{label:audit.outcomeUnknown}}：請求完成之前，應用程式已離開或失去權限。{{label:audit.outcomeCancelled}}表示沒有任何操作到達您的家。{{label:audit.outcomeUnknown}}表示變更可能已執行，請在 Home Assistant 中檢查。

記錄哪些結果由[稽核日誌設定](guide:window.settingsLogs#audit-log)決定。

## 稽核條目保留多久 {#audit-keeping}

稽核日誌預設保留最新的 10,000 筆條目，並每 15 分鐘以及 Home Assistant 停止時儲存到磁碟。可在[{{label:workspace.logsNotifications}}](guide:window.settingsLogs#log-max-entries)中變更這兩項。

核准決定和結果，以及您在面板中所做的變更，分開保留，數量上限相同。智慧體的請求不會將它們擠出。等待核准的請求及其過期記錄，與該智慧體的其他請求一起保留。

對於每個金鑰，格式錯誤、不受支援或超出速率限制的請求，每分鐘只有前 30 個各有一筆條目。該分鐘內其餘的此類請求共用一筆條目，依結果分別計數。被權限拒絕存取的請求、指向不存在內容的請求以及可能已執行的變更從不這樣合併。

面板中沒有只清除稽核日誌的按鈕，移除 Phoenix 也會保留它。要清除它，請在[{{label:workspace.safety}}](guide:window.settingsSafety#wipe-core)中勾選 **{{label:settings.wipeCoreLabel}}** 後清除 Phoenix 的資料。

## {{label:conversations.title}}記錄什麼 {#conversation-sources}

- {{label:shell.agentChat}}、{{label:settings.voiceCard}}和 {{label:settings.aiTaskCard}}：每個輪次，包含您的話、回覆以及每次工具呼叫。
- {{label:settings.aiImageCard}}：每個任務的指示、它傳送的攝影機和影像、模型改寫後的提示詞，以及圖片的類型和大小。
- MCP 用戶端、助理和 {{label:personas.home_companion.label}}：每次工具呼叫及其結果。Phoenix 看不到使用者在那裡輸入的內容，因此日誌中沒有提示詞。
- {{label:conversations.source.health}}：檢查每次詢問模型時，Phoenix 傳送的內容和模型的回答。檢查自己進行的工具呼叫只記在稽核日誌中。

影像任務完成後不久，它的條目會連結到已儲存的圖片。條目會顯示小預覽和該圖片在 Home Assistant 媒體面板中的位置。如果您刪除了該圖片，預覽會顯示它已被移除。

輪次內完成的工作，例如之後執行的已核准操作，會加入該輪次。同一聊天中的 {{label:shell.agentChat}} 輪次會歸為一組。

## 對話包含什麼 {#conversation-contents}

對話包含每次工具呼叫及其結果、帶變更前後內容的變更、核准、錯誤，以及請求經過的路由。來自 {{label:shell.agentChat}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和{{label:conversations.source.health}}的條目還會註明 AI 提供者和模型。

工具結果通常依 AI 收到的樣子記錄。如果發起呼叫的存取金鑰無法讀取某個實體，結果中該實體顯示為 `<redacted-entity>`。核准依{{label:shell.tabApprovals}}中顯示的樣子記錄，會寫出每個實體。停用[{{label:settings.logEntityIdsLabel}}](guide:window.settingsLogs#log-entity-ids)後，Phoenix 不記錄對話內容。

有些工具會向 AI 隱藏某些值，例如 YAML 設定中的密碼、日誌行中的機密、當機日誌中的檔案路徑，以及自動化執行的 webhook ID。

工具隱藏某個值時，條目會保留兩個版本。**{{label:conversations.toolResult}}** 顯示工具隱藏任何內容之前的結果。其下的 **{{label:conversations.agentCopy}}** 顯示 AI 收到的內容。

只有管理員能開啟此日誌。它會原樣保留密碼，以及警報或門鎖的代碼。儲存之前，Phoenix 會隱藏用於登入的內容，例如 Phoenix 存取金鑰、存取權杖、登入標頭、AI 提供者的 API 金鑰和私密金鑰。停用[{{label:settings.logClientIpLabel}}](guide:window.settingsLogs#log-client-ip)時，它還會隱藏 IP 位址。

Phoenix 只記錄包含了影像或檔案，不會儲存它們。Phoenix 給 AI 的指令也不會被記錄，所以傳給 AI 提供者的請求只顯示您的訊息。Token 用量進入路由統計。

## 對話保留多久 {#conversation-keeping}

預設保留最新的 100 筆條目，合計最多 25 MB，最長保留 7 天。聊天的每個輪次算一筆條目，來自 MCP 用戶端或助理的每次工具呼叫也各算一筆。在[{{label:workspace.logsNotifications}}](guide:window.settingsLogs#conversation-log)中變更限制。過大的條目會保留其結果，但捨棄部分詳細資料。

Phoenix 大約每 30 秒儲存一次新的對話。當機或斷電可能會遺失最後 30 秒的內容。

使用{{label:conversations.title}}視窗中的 **{{label:conversations.clear}}** 清除日誌。核心資料清除也會清除它。

## 在兩種日誌中找到同一個請求 {#linked}

兩種日誌對工具呼叫使用相同的請求 ID，對核准也使用相同的 ID。{{label:settings.aiImageCard}}任務、「評估」操作以及{{label:settings.aiTaskCard}}任務傳送的圖片也是如此。在稽核日誌中依 **{{label:audit.rowRequestId}}** 或 **{{label:audit.rowResource}}** 篩選，或在{{label:conversations.title}}中搜尋該 ID。

Phoenix 執行或取消核准時，會把它記錄在提出該核准之請求的 ID 下。即使隱藏了實體名稱，核准條目也會包含核准的 ID。
