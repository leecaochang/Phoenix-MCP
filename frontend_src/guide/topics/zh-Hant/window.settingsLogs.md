---
{ "id": "window.settingsLogs", "title": "{{label:workspace.logsNotifications}}", "parent": "workspace.settings", "order": 5, "keywords": ["日誌記錄", "記錄"], "sectionKeywords": { "audit-log": ["稽核"], "log-max-entries": ["保留"], "conversation-log": ["歷史", "保留"], "privacy": ["遮蔽"], "log-client-ip": ["IP 位址"], "notifications": ["通知", "警示"], "debug-capture-all": ["偵錯", "整合日誌", "Pro"] } }
---
選擇 Phoenix 記錄什麼、保留多久，以及 Home Assistant 何時通知你。此視窗也可以從{{label:workspace.logs}}工作區中的 **{{label:logs.logSettings}}** 開啟。

## {{label:shell.tabAudit}} {#audit-log}

稽核日誌會記錄智慧體透過 Phoenix 做了什麼，以及管理員變更了什麼，並記錄各自的結果。

相關：[日誌記錄的內容](guide:topic.logRecords)

### {{label:settings.logEnableLabel}} {#log-enable}

兩種日誌的總開關。關閉它會停止寫入新條目，其他日誌設定也會顯示為灰色。預設為開啟。

Phoenix 的感測器會繼續計數，通知仍會到達。

### {{label:settings.logAllowedLabel}} {#log-allowed}

記錄被執行的操作。預設為開啟。

### {{label:settings.logDeniedLabel}} {#log-denied}

記錄被拒絕存取、格式錯誤、不受支援或指向不存在內容的請求。MESA 阻止也計在這裡。預設為開啟。

### {{label:settings.logRateLimitedLabel}} {#log-rate-limited}

記錄因金鑰傳送過多而被拒絕的請求。預設為開啟。

這三個開關只影響新條目。已有條目保持不變。

**{{label:settings.logEnableLabel}}** 開啟時，Phoenix 一律會記錄等待核准的請求、你的核准決定，以及在變更可能已執行時中斷的請求。

每把金鑰每分鐘的前 30 個格式錯誤、不受支援或超出速率限制的請求各有一筆條目。該分鐘內其餘的此類請求共用一筆條目，並在其負載中計數。

被權限或 MESA 拒絕存取的請求，以及指向不存在內容的請求，從不共用條目。可能已執行的寫入也是如此。

### {{label:settings.flushIntervalLabel}} {#log-flush}

稽核日誌儲存到磁碟的頻率：每 5、10、15（預設）、30 或 60 分鐘，或從不。Home Assistant 停止或 Phoenix 重新載入時也會儲存。

### {{label:settings.maxLogEntriesLabel}} {#log-max-entries}

稽核日誌保留多少筆條目：100、1,000、5,000 或 10,000（預設）。降低它會立即移除最舊的條目。磁碟上的副本會在下次儲存時縮小。

Phoenix 把核准決定和結果以及管理員條目保存在一個大小相同的獨立清單中。智慧體的請求不會將它們擠出。等待核准的請求及其過期，與該金鑰的其他請求保存在一起。

## {{label:conversations.title}} {#conversation-log}

**{{label:conversations.enable}}** 會保留智慧體說了什麼、做了什麼：{{label:agentchat.title}} 和語音對話、{{label:settings.aiTaskCard}}，以及 MCP 用戶端、Assist 和{{label:personas.home_companion.label}}的工具呼叫。在{{label:workspace.logs}}工作區中檢視。預設為關閉。關閉它會保留已記錄的內容。

只有在[{{label:settings.logEnableLabel}}](guide:#log-enable)開啟時才會記錄。

三個限制控制保留多少內容。每個限制在你變更後片刻儲存。日誌超過限制時，最舊的對話會先被移除。

### {{label:conversations.limit.entries}} {#conversation-entries}

保留多少個對話：1 到 2,000（預設 100）。

### {{label:conversations.limit.days}} {#conversation-days}

對話保留多少天：1 到 365（預設 7）。

### {{label:conversations.limit.mb}} {#conversation-size}

日誌可以佔用多少空間：1 到 250 MB（預設 25）。目前使用的空間會顯示在限制下方。日誌較大時，Home Assistant 啟動時載入它所需的時間更長，記憶體用量也可能達到日誌大小的約兩倍。

## {{label:settings.privacySection}} {#privacy}

選擇日誌顯示關於你家和使用 Phoenix 的人的哪些資訊。

### {{label:settings.logEntityIdsLabel}} {#log-entity-ids}

關閉時，稽核日誌的 {{label:audit.rowResource}} 欄會顯示 [redacted]，{{label:conversations.title}}會省略說了什麼和做了什麼。預設為開啟。

此時稽核日誌的負載只保留工具呼叫參數的名稱，不保留它們的值。負載中的其他文字（例如核准原因）仍可能提到實體。已記錄的對話內容會在 Phoenix 下次啟動時移除。

### {{label:settings.logClientIpLabel}} {#log-client-ip}

關閉時，兩種日誌都會隱藏呼叫方的 IP 位址。預設為開啟。寫入工具呼叫參數中的位址會留在稽核負載中。{{label:agentchat.title}}、語音、Assist、{{label:settings.aiTaskCard}}、{{label:personas.home_companion.label}}和{{label:settings.healthLabel}}仍會依名稱顯示。

## {{label:settings.debugCaptureSection}} {#debug-capture}

### {{label:settings.debugCaptureAllLabel}} {{pro}} {#debug-capture-all}
保留每個整合的資訊和偵錯日誌記錄，包括你自己開啟的偵錯日誌。僅在 [Phoenix MCP Pro](guide:topic.pro) 中提供。預設為關閉。

只有當[{{label:caps.cap_debug_read.label}}](guide:window.capabilities#debug-read)設為{{label:caps.modeAllow}}時，智慧體才能讀取這些記錄。Phoenix 會從每筆記錄中移除密碼和其他機密。金鑰只能看到它可以存取的整合的記錄。

偵錯日誌仍可能透露其他用戶端的請求和裝置。只對你信任、可以看到這些內容的金鑰允許它。

Phoenix 總共保留最新的 1,000 筆記錄，其中包括每個金鑰為它調高級別的整合保留的記錄。繁忙的整合可能會更早把某個金鑰的記錄擠出。關閉此設定會刪除僅由此設定保留的記錄。

## {{label:settings.haNotifications}} {#notifications}

Phoenix 可以傳送 Home Assistant 通知，它們會出現在 Home Assistant 側邊欄中。

### {{label:settings.notifyApprovalLabel}} {#notify-approval}

為每個等待你核准的請求傳送一則帶連結的通知。你做出決定後它會消失。預設為開啟。工具列上的{{label:shell.tabApprovals}}計數無論如何都會顯示。

### {{label:settings.notifyRateLimitLabel}} {#notify-rate-limit}

當存取金鑰傳送請求的速度超過其限制時通知你。預設為關閉。每個金鑰有一則通知，每分鐘最多更新一次。
