---
{ "id": "window.attention", "title": "{{label:attention.title}}", "parent": "topic.windows", "order": 22, "keywords": ["未知結果", "已中斷", "被阻止的寫入", "審核"], "sectionKeywords": { "actions": ["檢查先前的操作", "未知", "行事曆"], "review": ["標記為已核對", "在稽核日誌中顯示", "被阻止", "寫入被拒絕"], "problems": ["MESA 無法啟動", "行事曆歷史"], "window": ["顯示需要關注", "關閉"] } }
---
Phoenix 自己無法解決的事情。有內容需要檢查時，視窗會出現在工作區上方；清單為空時它會消失。它每 15 秒檢查一次新項目。

## 結果未知的操作 {#actions}

操作已到達 Home Assistant，但 Phoenix 始終不知道它是否生效。這會在對話被切斷、外部應用程式在變更期間中斷連線，或 Home Assistant 在操作中途重新啟動時發生。{{label:shell.agentChat}} 做出 Phoenix 無法確認的變更時也會如此。

項目會註明存取金鑰、工具以及開始時間。結果未知的行事曆變更也會以相同方式列出。

在你審核之前，該存取金鑰無法再做任何變更。用它連線的應用程式仍可使用讀取工具。{{label:shell.agentChat}}、{{label:settings.voiceCard}}和 {{label:settings.aiTaskCard}}會拒絕每個需要 AI 模型的請求，即使只是一個問題。

Phoenix 在寫入任何內容之前就拒絕的變更不會列出，你拒絕的變更也不會。如果應用程式在等待你核准時中斷連線，該請求不會列在這裡，而是保留在{{label:shell.tabApprovals}}中。

當金鑰的某項變更仍在執行時，它的其他變更會被拒絕，直到該項完成，讀取則繼續進行。

## 審核操作 {#review}

在 Home Assistant 中檢查操作是否發生。對於智慧體的操作，**{{label:attention.showInAudit}}** 會在該請求處開啟{{label:shell.tabAudit}}。

然後選擇 **{{label:attention.continue}}**，勾選 **{{label:attention.checked}}** 並確認。Phoenix 不會重複或復原該操作。金鑰可以再次進行變更，稽核日誌會記錄你的審核。

## 需要修復的問題 {#problems}

- {{label:attention.mesaTitle}}：MESA 開啟時，Phoenix 會暫停受保護的變更。請檢查 Home Assistant 日誌。如果日誌提示策略儲存已損壞，請[依復原步驟操作](guide:topic.mesaCoverage#storage)。然後從 **設定** > **裝置與服務** 重新載入 Phoenix。
- {{label:attention.mesa_renameTitle}}：該策略仍然適用。若要以新 ID 儲存它，請在 Home Assistant 記錄中尋找儲存錯誤。然後從 **設定** > **裝置與服務** 重新載入 Phoenix。
- {{label:attention.calendar_storageTitle}}：行事曆變更會暫停，直到 Phoenix 能再次讀取其儲存的行事曆歷史。請在 Home Assistant 記錄中尋找儲存錯誤。
- {{label:attention.audit_storageTitle}}：最近的稽核條目只保存在記憶體中，重新啟動會遺失它們。重新啟動前，請在 Home Assistant 記錄中尋找磁碟或儲存錯誤並修復它。

問題修復後，這些會自行消失。

## 關閉視窗 {#window}

關閉視窗會在目前工作區隱藏它，直到出現它未顯示過的項目。**{{label:workspace.options}}** 中的 **{{label:workspace.showAttention}}** 會把它帶回來，**{{label:workspace.restoreOriginal}}** 和 **{{label:workspace.restorePanelDefaults}}** 也會如此。在手機上，請從標題列關閉它。
