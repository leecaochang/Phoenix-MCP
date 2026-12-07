---
{ "id": "topic.logRecords", "title": "日誌記錄的內容", "parent": "workspace.logs", "order": 10, "keywords": ["稽核", "歷史", "保留", "隱私", "遮蔽"], "sectionKeywords": { "audit-entries": ["工具呼叫", "管理", "核准", "MESA"], "admin-entries": ["舊值", "新值", "變更", "omitted", "建立", "刪除"], "not-audited": ["缺少", "401", "未授權"], "outcomes": ["已允許", "已拒絕存取", "速率受限", "待核准", "無效請求", "未找到", "未實現", "已取消", "結果未知"], "audit-keeping": ["保留", "儲存", "磁碟", "清除"], "conversation-sources": ["agent chat", "語音", "AI 任務", "資料生成", "影像生成", "Assist", "MCP 用戶端", "Home Companion", "健康檢查"], "conversation-contents": ["工具結果", "提供者", "模型", "機密", "代碼"], "conversation-keeping": ["保留", "儲存", "限制"], "linked": ["請求 ID", "核准 ID"] } }
---
Phoenix 保留兩種日誌。稽核日誌是操作及其結果的簡短記錄。開啟{{label:conversations.title}}後，它會保留智慧體說過和做過的事情。

## 什麼構成稽核條目 {#audit-entries}

- 智慧體操作：來自 MCP 用戶端、{{label:shell.agentChat}}、{{label:settings.voiceCard}}、Assist、{{label:settings.aiTaskCard}}或 {{label:personas.home_companion.label}} 的每次工具呼叫。條目包含工具名稱和參數，絕不包含其結果。
- Phoenix 的 AI 模型：來自 {{label:shell.agentChat}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:personas.home_companion.label}} 或決策提供者的操作還會在 [{{label:workspace.logDetails}}](guide:window.logDetails#audit-entry) 中寫明發出請求的提供者和模型。
- 其他 MCP 請求：列出工具、開始和結束工作階段，以及金鑰無權發出的請求。如果應用程式在變更期間中斷連線，名為 `request/cancelled` 的條目會記錄這一情況。
- 評估動作：每次 `ai_task/evaluate` 呼叫和拒絕，記在{{label:settings.aiDecisionsHeading}}所用的存取金鑰名下。條目包含拒絕原因，絕不包含問題或資料。
- 影像生成：每次 `ai_task/generate_image` 任務和拒絕，記在{{label:settings.aiImageCard}}所用的存取金鑰名下。每筆條目都會記下任務傳送的攝影機和影像，但既不包含指示，也不包含圖片。
- {{label:settings.aiTaskCard}}的圖片：`ai_task/generate_data` 條目記下任務傳送給提供者的攝影機和影像，或被 Phoenix 拒絕傳送的攝影機和影像。條目不包含它們本身。
- MESA 阻止：MESA 每拒絕一個實體就多一筆條目。這需要 `mesa_core.audit` 記錄器保持預設層級 INFO。若在 Home Assistant 的記錄器設定中提高其層級，這些條目會停止，但 MESA 仍會阻止。
- OAuth 登入：應用程式每次完成登入，以及每次拒絕屬於某個金鑰的代碼或權杖。已登入應用程式的請求所寫入的任何條目，都會在[{{label:workspace.logDetails}}](guide:window.logDetails#audit-entry)中註明該應用程式。
- 健康檢查：每次掃描一筆 `health/scan` 條目，**{{label:health.checkAgain}}** 每檢查一個已開啟的部分一筆 `health/check` 條目。兩者統計發現數和檢查項數，不寫出實體。掃描呼叫的工具各有條目。
- 核准：每個進入核准佇列的請求，以及它的後續結果：已核准、已執行、已拒絕、已取消或失敗。取消會註明原因，例如金鑰已輪換或登入已移除。
- 你在面板中的變更：存取金鑰、權限、設定、MESA 策略、還原、清除、健康掃描等管理員操作。記為管理員而非金鑰，並顯示[你變更了什麼](guide:#admin-entries)。

## 你的變更顯示什麼 {#admin-entries}

你自己的變更在條目負載中顯示的內容取決於你做了什麼：

- 變更會列出每個改變的值及其舊值和新值。清單顯示你新增和移除的項目。你送出但未改變的值不會列出。
- 你建立或刪除的物件顯示其 ID 和名稱，因此刪除後條目仍能指明它。
- 操作（如輪換金鑰、開始掃描或核准登入）顯示它作用於什麼以及你的選擇。
- 較大的變更（如整個權限樹）顯示條目能容納的變更，其餘的數量記在 `omitted` 中。

金鑰的機密值、AI 提供商的 API 金鑰和登入代碼絕不會出現在這些條目中。

即使設定變更關閉了稽核日誌，Phoenix 也會記錄它。

## 什麼不被記錄 {#not-audited}

沒有有效存取金鑰的請求、Phoenix 啟動期間或緊急停止開關阻止的請求，以及不呼叫任何工具的聊天或語音輪次。大多數面板讀取也不被記錄。應用程式為既有登入續期權杖，以及你的[日誌設定](guide:window.settingsLogs#audit-log)關閉的條目，同樣不被記錄。

開啟[{{label:conversations.title}}](guide:window.settingsLogs#conversation-log)以查看對話本身。

## 結果 {#outcomes}

- {{label:audit.outcomeAllowed}}：已執行。
- {{label:audit.outcomeDenied}}：被權限或 MESA 拒絕存取，或被拒絕、過期、取消、失敗的核准。
- {{label:audit.outcomePendingApproval}}：在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待你的核准。
- {{label:audit.outcomeRateLimited}}：金鑰傳送過多請求。如果這在預期之內，請在[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)中提高它的限制。
- {{label:audit.outcomeInvalidRequest}}、{{label:audit.outcomeNotFound}}和{{label:audit.outcomeNotImplemented}}：請求格式錯誤、指向不存在的對象，或要求 Phoenix 不支援的操作。Phoenix 無法確認的變更也記為{{label:audit.outcomeInvalidRequest}}，儘管它可能已經生效。請在 Home Assistant 中檢查。
- {{label:audit.outcomeCancelled}}和{{label:audit.outcomeUnknown}}：請求完成之前，應用程式已離開或失去權限。{{label:audit.outcomeCancelled}}表示沒有任何操作到達你的家。{{label:audit.outcomeUnknown}}表示變更可能已執行，請在 Home Assistant 中檢查。

記錄哪些結果由[稽核日誌設定](guide:window.settingsLogs#audit-log)決定。

## 稽核條目保留多久 {#audit-keeping}

稽核日誌預設保留最新的 10,000 筆條目，並每 15 分鐘以及 Home Assistant 停止時儲存到磁碟。可在[{{label:workspace.logsNotifications}}](guide:window.settingsLogs#log-max-entries)中變更這兩項。

核准決定和結果，以及你在面板中所做的變更，分開保留，數量上限相同。來自代理程式的請求不會將它們擠出。等待核准的請求及其過期，與該代理程式的其他請求保存在一起。

金鑰格式錯誤、不受支援和超出速率限制的請求，每分鐘只有前 30 個各有一筆條目。該分鐘內其餘的此類請求共用一筆條目，依結果分別計數。被權限拒絕存取的請求、指向不存在內容的請求以及可能已執行的變更從不這樣合併。

面板中沒有只清除稽核日誌的按鈕，移除 Phoenix 也會保留它。要清除它，請在[{{label:workspace.safety}}](guide:window.settingsSafety#wipe-core)中勾選 **{{label:settings.wipeCoreLabel}}** 後清除 Phoenix 的資料。

## 對話記錄記錄什麼 {#conversation-sources}

- {{label:shell.agentChat}}、{{label:settings.voiceCard}}和 {{label:settings.aiTaskCard}}：每個輪次，包含你的話、回覆以及每次工具呼叫。
- {{label:settings.aiImageCard}}：每個任務的指示、它傳送的攝影機和影像、模型改寫後的提示詞，以及圖片的類型和大小。
- MCP 用戶端、Assist 和 {{label:personas.home_companion.label}}：每次工具呼叫及其結果。Phoenix 看不到使用者輸入的內容，因此沒有提示。
- {{label:conversations.source.health}}：檢查每次詢問模型時，Phoenix 傳送的內容和模型的回答。檢查自己進行的工具呼叫只記在稽核日誌中。

影像任務完成後不久，它的條目會連結到已儲存的圖片。條目會顯示小預覽和該圖片在 Home Assistant 媒體面板中的位置。如果你刪除了該圖片，預覽會顯示它已被移除。

輪次內完成的工作，例如之後執行的已核准操作，會加入該輪次。同一聊天中的 Agent Chat 輪次會歸為一組。

## 對話包含什麼 {#conversation-contents}

對話包含每次工具呼叫及其結果、帶變更前後內容的變更、核准、錯誤，以及請求經過的路由。來自 {{label:shell.agentChat}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和{{label:conversations.source.health}}的條目還會註明 AI 提供者和模型。

工具結果按 AI 收到的樣子記錄。如果發起呼叫的存取金鑰無法讀取某個實體，結果中該實體顯示為 `<redacted-entity>`。核准按{{label:shell.tabApprovals}}中顯示的樣子記錄，會寫出每個實體。關閉[{{label:settings.logEntityIdsLabel}}](guide:window.settingsLogs#log-entity-ids)後，Phoenix 不記錄對話內容。

有些工具會向 AI 隱藏某些值，例如 YAML 設定中的密碼、日誌行中的機密、當機日誌中的檔案路徑，以及自動化執行的 webhook ID。工具隱藏某個值時，條目會保留兩個版本。**{{label:conversations.details}}** 顯示工具讀取到的結果。**{{label:conversations.agentCopy}}** 顯示 AI 收到的內容。

只有管理員能開啟此日誌。它會按原樣保留密碼和警報或門鎖代碼。儲存之前，Phoenix 會隱藏用於登入的內容，例如 Phoenix 存取金鑰、存取權杖、登入標頭、AI 提供者的 API 金鑰和私密金鑰。關閉[{{label:settings.logClientIpLabel}}](guide:window.settingsLogs#log-client-ip)時，它還會隱藏 IP 位址。

Phoenix 只記錄包含了影像或檔案，不會儲存它們。Phoenix 給 AI 的指令也不會被記錄，所以傳給 AI 提供者的請求只顯示你的訊息。token 用量進入路由統計。

## 對話保留多久 {#conversation-keeping}

預設保留最新的 100 個對話，最長 7 天、25 MB。在[{{label:workspace.logsNotifications}}](guide:window.settingsLogs#conversation-log)中變更限制。過大的條目會保留其結果，但捨棄部分詳細資料。

Phoenix 大約每 30 秒儲存一次新的對話。當機或斷電可能會遺失最後 30 秒的內容。

使用{{label:conversations.title}}視窗中的 **{{label:conversations.clear}}** 清除日誌。核心資料清除也會清除它。

## 在兩種日誌中找到同一個請求 {#linked}

兩種日誌對工具呼叫使用相同的請求 ID，對核准也使用相同的 ID。{{label:settings.aiImageCard}}任務、「評估」動作以及{{label:settings.aiTaskCard}}任務傳送的圖片也是如此。在稽核日誌中依 **{{label:audit.rowRequestId}}** 或 **{{label:audit.rowResource}}** 篩選，或在{{label:conversations.title}}中搜尋該 ID。

Phoenix 執行的核准會記錄在發出它的請求 ID 下。它取消的核准同樣如此，但在你嘗試核准時發生的取消除外。即使隱藏了實體名稱，核准條目也會包含核准的 ID。
