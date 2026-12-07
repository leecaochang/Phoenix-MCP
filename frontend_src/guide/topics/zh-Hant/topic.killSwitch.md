---
{ "id": "topic.killSwitch", "title": "緊急停止開關會停止什麼", "parent": "window.settingsSafety", "order": 1, "keywords": ["緊急", "停止", "停用", "503", "恐慌"] }
---
緊急停止開關會切斷 AI 透過 Phoenix 接觸你家的所有途徑。它不會復原已經發生的操作。

## 什麼會停止 {#stops}

- 透過 MCP 連線的外部應用程式會被拒絕。已在執行的請求會在下一次檢查時停止。
- {{label:agentchat.title}} 會關閉，開關開啟期間你無法再次開啟它。
- 正在執行的 Agent Chat、語音智慧體或 AI 任務對話不會再向其 AI 模型傳送任何內容。仍在接收中的語音智慧體或 AI 任務回覆會在一秒內停止。
- {{label:settings.voiceCard}}只會回覆它無法使用。
- Phoenix MCP Data Generation 和 Phoenix MCP Image Generation 實體會變成無法使用。
- Assist 工具提供者不再提供任何工具。
- 核准等待中的請求會改為取消它。設定復原審核是例外：它仍會執行。
- 透過 OAuth 登入的應用程式會暫停，且任何應用程式都無法發起新的登入。開關關閉後，已核准的登入會恢復運作。
- 開放中的登入時段和等待核准的登入會被捨棄，因此正在登入的應用程式之後需要重新開始。
- Phoenix 會取消正在執行的健康掃描，結束所有健康檢查存取，並取消仍在等待核准的健康修復。
- 在健康檢查中，你無法開始掃描，也無法開啟或延長健康檢查存取。使用 **{{label:health.toolAsk}}**、重新檢查發現、將修復排入核准佇列也都無法使用。
- 更新的版本資訊不會顯示。你仍然可以查看和忘記{{label:health.placesTitle}}。
- 健康檢查不會進行任何外部查詢，你的決策提供者也不會審閱任何待處理的更新。

## 什麼繼續運作 {#keeps}

此面板繼續運作，讓你可以查看發生了什麼並重新關閉開關。你仍然可以在{{label:shell.tabChanges}}中還原更改、編輯 MESA 策略，以及查看並移除已登入某個金鑰的應用程式。{{label:settings.injectLabel}}也會繼續運作。

在健康工作區中，你仍然可以閱讀上次的結果、忽略發現、變更[{{label:health.scopeTitle}}](guide:window.healthScope)和健康檢查設定，以及清除結果。

## 重新啟動之後 {#restart}

如果 Home Assistant 啟動時開關處於開啟狀態，只要關閉開關，外部應用程式和 {{label:agentchat.title}} 就會恢復運作，不需要再次重新啟動。

相關：[緊急停止開關](guide:window.settingsSafety#kill-switch)
