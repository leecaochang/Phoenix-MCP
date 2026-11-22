---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["授權", "同意", "掃描"], "sectionKeywords": { "access": ["一小時", "延長", "結束", "同意"], "scan": ["取消", "進度"], "results": ["摘要", "涵蓋範圍", "傳送的內容"] } }
---
你的健康存取權限、掃描，以及上次掃描發現內容的簡短說明。

## 健康存取權限 {#access}

健康代理需要健康存取權限才能讀取家中資訊並提出修復方案。選擇 **{{label:health.accessStart}}**，並同意它允許的操作：

- 它讀取每個裝置和實體，MESA 禁止的除外。
- 它只為修復掃描發現的問題而變更內容，並且只在你核准該變更之後。
- 它持續一小時。**{{label:health.accessExtend}}** 增加一小時，最多到你同意後的八小時；**{{label:health.accessEnd}}** 會將其停止。

存取權限只屬於你。其他管理員各自開始自己的存取權限。當你不再是管理員時，它就會結束；在時間用完之前，它在 Home Assistant 重新啟動後依然有效。結束時，它仍在等待核准的所有變更都會被取消。

## 掃描 {#scan}

**{{label:health.scanStart}}** 按部分逐一檢查整個家，並顯示每個部分的進度。**{{label:health.scanCancel}}** 會將其停止。已完成的部分保留新結果，其餘部分保留先前的結果。整個家同一時間只執行一次掃描。

掃描只讀取。在大多數家中只需幾秒鐘。

## 結果 {#results}

計數顯示每種嚴重程度有多少未處理的發現。如果你在 Agent Chat 中使用 AI 模型，它會在掃描後寫一段簡短摘要。**{{label:health.whatWasSent}}** 準確顯示模型收到的內容：問題類型、計數和名稱，絕不包含實體 ID 或日誌文字。

涵蓋範圍清單顯示每個部分檢查了什麼，以及哪些部分被關閉、逾時或被略過。
