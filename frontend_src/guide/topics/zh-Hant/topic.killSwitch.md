---
{ "id": "topic.killSwitch", "title": "緊急停止開關會停止什麼", "parent": "window.settingsSafety", "order": 1, "keywords": ["緊急", "停止", "停用", "503", "恐慌"] }
---
緊急停止開關會切斷 AI 透過 Phoenix 接觸您家的所有途徑。它不會復原已經發生的操作。

## 什麼會停止 {#stops}

- 透過 MCP 連線的外部應用程式會被拒絕。已在執行的請求會在下一次檢查時停止。
- {{label:agentchat.title}} 會關閉，開關開啟期間您無法再次開啟它。
- 正在執行的 {{label:agentchat.title}}、{{label:settings.voiceCard}}或{{label:settings.aiTaskCard}}輪次不會再向其 AI 模型傳送任何內容。仍在接收中的{{label:settings.voiceCard}}或{{label:settings.aiTaskCard}}回覆會在一秒內停止。
- {{label:settings.voiceCard}}只會回覆它無法使用。
- Phoenix MCP Data Generation、Phoenix MCP Image Generation 和 Phoenix MCP Decisions 實體會變成無法使用。
- {{label:settings.assistCard}}不再提供任何工具。
- 您核准等待中的請求時，請求會改為取消。設定復原審核是例外：它仍會執行。
- 透過 OAuth 登入的應用程式會暫停，且任何應用程式都無法發起新的登入。開關關閉後，已核准的登入會恢復運作。
- 開放中的登入時段和等待核准的登入會被捨棄，因此正在登入的應用程式之後需要重新開始。
- Phoenix 會取消正在執行的健康掃描，結束所有健康存取，並取消仍在等待核准的健康修復。
- 在{{label:settings.healthLabel}}中，您無法開始掃描、開始或延長健康存取、使用 **{{label:health.toolAsk}}**、重新檢查發現、翻譯審閱，或將修復加入佇列。更新不顯示版本資訊。您仍可查看和忘記{{label:health.placesTitle}}。
- {{label:settings.healthLabel}}不會進行任何外部查詢，您的決策提供者也不會評估任何待處理的更新。

## 什麼繼續運作 {#keeps}

此面板繼續運作，讓您可以查看發生了什麼並重新關閉開關。您仍然可以在{{label:shell.tabChanges}}中還原變更、變更護欄，以及查看並移除已登入某個金鑰的應用程式。{{label:settings.injectLabel}}也會繼續運作。

在健康工作區中，您仍然可以閱讀上次的結果、忽略發現、變更[{{label:health.scopeTitle}}](guide:window.healthScope)和健康檢查設定，以及清除結果。

## 重新啟動之後 {#restart}

如果 Home Assistant 啟動時開關處於開啟狀態，只要關閉開關，外部應用程式和 {{label:agentchat.title}} 就會恢復運作，不需要再次重新啟動。

相關：[緊急停止開關](guide:window.settingsSafety#kill-switch)
