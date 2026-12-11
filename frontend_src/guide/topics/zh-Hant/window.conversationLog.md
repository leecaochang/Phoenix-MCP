---
{ "id": "window.conversationLog", "title": "{{label:conversations.title}}", "parent": "workspace.logs", "order": 2, "keywords": ["對話", "聊天歷史", "記錄"], "sectionKeywords": { "recording": ["記錄對話", "開啟", "關閉"], "list": ["提示", "輪次", "工具呼叫", "變更", "載入更多"], "filters": ["搜尋", "來源", "結果", "日期"], "updates": ["暫停", "重新整理"], "clear": ["刪除歷史", "清除"] } }
---
智慧體說過和做過的事情，最新的在前。同一 {{label:shell.agentChat}} 聊天中的輪次會顯示為一個對話。

相關：[日誌記錄的內容](guide:topic.logRecords#conversation-sources)

## 啟用記錄 {#recording}

在您於[{{label:workspace.logsNotifications}}](guide:window.settingsLogs#conversation-log)中啟用 **{{label:conversations.enable}}** 之前，日誌是空的。選擇工具列上的 **{{label:logs.logSettings}}** 可在日誌上方開啟該視窗。記錄功能預設為關閉。

## 清單 {#list}

每一列顯示最先詢問的內容、結果、來源，以及它包含多少輪次、工具呼叫和變更。選擇一列，即可在[{{label:workspace.logDetails}}](guide:window.logDetails)中閱讀它。

顯示工具名稱而不是提示詞的列，是來自 MCP 用戶端、助理或 {{label:personas.home_companion.label}} 的工具呼叫。這些用戶端不會傳送使用者說的話。

{{label:conversations.source.health}}列顯示向模型提問的檢查步驟，例如{{label:conversations.healthStep.summary}}。在{{label:workspace.logDetails}}中開啟該列，可查看 Phoenix 傳送給模型的內容。

清單每次顯示 25 個對話。選擇 **{{label:common.loadMore}}** 載入更多。依其他欄排序前，先載入所需的全部對話，因為排序只涵蓋已載入的列。

## {{label:logs.filters}} {#filters}

依來源、結果和日期縮小清單範圍。搜尋會查看說過的話、工具名稱和參數，以及 AI 收到的結果。對話中任何位置符合，都會顯示整個對話。

隱藏篩選會停止套用它們，直到您再次顯示。

## 即時更新 {#updates}

清單顯示期間每 5 秒更新一次，{{label:workspace.logDetails}}中開啟的對話也是如此。**{{label:logs.pauseUpdates}}** 會讓它保持不動；暫停期間，**{{label:common.refresh}}** 會載入一次最新的對話。

## {{label:conversations.clear}} {#clear}

刪除所有已記錄的對話，包括被篩選隱藏的對話。Phoenix 會先請您確認，刪除後無法復原。稽核日誌會記錄此操作。進行中的對話會停止記錄，現有備份仍保留其副本。
