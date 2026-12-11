---
{ "id": "window.settingsLogs", "title": "{{label:workspace.logsNotifications}}", "parent": "workspace.settings", "order": 5, "keywords": ["日誌記錄", "記錄"], "sectionKeywords": { "audit-log": ["稽核"], "log-max-entries": ["保留"], "conversation-log": ["歷史", "保留"], "privacy": ["遮蔽"], "log-client-ip": ["IP 位址"], "notifications": ["通知", "警示"], "debug-capture-all": ["偵錯", "整合日誌", "Pro"] } }
---
選擇 Phoenix 記錄什麼、保留多久，以及 Home Assistant 何時通知您。此視窗也可以從{{label:workspace.logs}}工作區中的 **{{label:logs.logSettings}}** 開啟。

## {{label:shell.tabAudit}} {#audit-log}

稽核日誌會記錄智慧體透過 Phoenix 做了什麼，以及管理員變更了什麼，並記錄各自的結果。

相關：[日誌記錄的內容](guide:topic.logRecords)

### {{label:settings.logEnableLabel}} {#log-enable}

兩種日誌的總開關。停用它會停止寫入新條目，其他稽核日誌設定、{{label:conversations.title}}設定、{{label:settings.logEntityIdsLabel}}和{{label:settings.logClientIpLabel}}也會顯示為灰色。預設為開啟。

Phoenix 的感測器會繼續計數，通知仍會到達。

### {{label:settings.logAllowedLabel}} {#log-allowed}

記錄被執行的操作。預設為開啟。

### {{label:settings.logDeniedLabel}} {#log-denied}

記錄被拒絕存取、格式錯誤、不受支援或指向不存在內容的請求。被護欄拒絕的請求也計在這裡。預設為開啟。

### {{label:settings.logRateLimitedLabel}} {#log-rate-limited}

記錄因金鑰傳送過多而被拒絕的請求。預設為開啟。

這三個開關只影響新條目。

日誌記錄啟用時，Phoenix 一律會記錄等待核准的請求、您的核准決定，以及在變更可能已執行時中斷的請求。

### {{label:settings.flushIntervalLabel}} {#log-flush}

稽核日誌儲存到磁碟的頻率：每 5、10、15（預設）、30 或 60 分鐘，或從不。Home Assistant 停止或 Phoenix 重新載入時也會儲存。

### {{label:settings.maxLogEntriesLabel}} {#log-max-entries}

稽核日誌保留多少筆條目：100、1,000、5,000 或 10,000（預設）。降低它會立即移除最舊的條目。磁碟上的副本會在下次儲存時縮小。

## {{label:conversations.title}} {#conversation-log}

**{{label:conversations.enable}}** 會記錄智慧體說了什麼、做了什麼。它涵蓋 {{label:agentchat.title}} 和語音對話、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:settings.aiDecisionsHeading}}，以及{{label:settings.healthLabel}}向模型詢問的內容。它還涵蓋 MCP 用戶端、助理和 {{label:personas.home_companion.label}} 的工具呼叫。

在{{label:workspace.logs}}工作區中檢視。預設為關閉。停用它會保留已記錄的內容。

只有在[日誌記錄啟用](guide:#log-enable)時才會記錄。

三個限制控制保留多少內容。每個限制在您變更後會自動儲存。日誌超過限制時，Phoenix 會先移除最舊的條目。

### {{label:conversations.limit.entries}} {#conversation-entries}

保留多少筆條目：1 到 2,000（預設 100）。聊天的每個輪次算一筆條目，來自 MCP 用戶端或助理的每次工具呼叫也各算一筆。

### {{label:conversations.limit.days}} {#conversation-days}

條目保留多少天：1 到 365（預設 7）。

### {{label:conversations.limit.mb}} {#conversation-size}

日誌可以佔用多少空間：1 到 250 MB（預設 25）。目前使用的空間會顯示在限制下方。日誌較大時，Home Assistant 啟動時載入它所需的時間更長。

## {{label:settings.privacySection}} {#privacy}

選擇日誌顯示關於您家和使用 Phoenix 的人的哪些資訊。

### {{label:settings.logEntityIdsLabel}} {#log-entity-ids}

停用時，稽核日誌的 {{label:audit.rowResource}} 欄會顯示 [redacted]，{{label:conversations.title}}會省略說了什麼和做了什麼。預設為開啟。

此時稽核日誌的負載只保留工具呼叫參數的名稱，不保留它們的值。負載中的其他文字（例如核准原因）仍可能提到實體。已記錄的對話內容會在 Phoenix 下次啟動時移除。

### {{label:settings.logClientIpLabel}} {#log-client-ip}

停用時，稽核日誌會隱藏呼叫方的 IP 位址，{{label:conversations.title}}會隱藏它記錄的所有 IP 位址。預設為開啟。寫入工具呼叫參數中的位址會留在稽核負載中。{{label:agentchat.title}}、語音、助理、{{label:settings.aiTaskCard}}、{{label:personas.home_companion.label}} 和{{label:settings.healthLabel}}仍會依名稱顯示。

### {{label:settings.debugCaptureAllLabel}} {{pro}} {#debug-capture-all}

保留除 Phoenix MCP 以外每個整合的資訊和偵錯日誌記錄，包括您自己啟用的偵錯日誌。預設為關閉。

只有當[{{label:caps.cap_debug_read.label}}](guide:window.capabilities#debug-read)設為{{label:caps.modeAllow}}時，智慧體才能讀取這些記錄，而且只能讀取其金鑰可以存取的整合的記錄。Phoenix 會從每筆記錄中移除它能偵測到的密碼和其他機密。

偵錯日誌仍可能透露其他用戶端的請求和裝置。只為您信任、可以看到這些內容的金鑰把{{label:caps.cap_debug_read.label}}設為{{label:caps.modeAllow}}。

此設定單獨保留自己最新的 1,000 筆記錄，與金鑰調高某個整合的日誌等級後保留的記錄分開。它的記錄從不會把金鑰的記錄擠出。停用此設定會刪除僅由它保留的記錄。

## {{label:settings.haNotifications}} {#notifications}

Phoenix 可以傳送出現在 Home Assistant 側邊欄中的通知。

### {{label:settings.notifyApprovalLabel}} {#notify-approval}

為每個等待您核准的請求傳送一則帶連結的通知。您做出決定後它會消失。預設為開啟。工具列上的{{label:shell.tabApprovals}}計數無論如何都會顯示。

### {{label:settings.notifyRateLimitLabel}} {#notify-rate-limit}

當存取金鑰傳送請求的速度超過其限制時通知您。預設為關閉。每個金鑰有一則通知，每分鐘最多更新一次。
