---
{ "id": "topic.healthAgentChat", "title": "{{label:agentchat.title}} 的健康模式", "parent": "workspace.health", "order": 9, "keywords": ["健康模式", "健康檢查智慧體", "詢問智慧體", "聊天"], "sectionKeywords": { "connection": ["帳戶", "模型", "健康檢查模型", "連線列"], "leaving": ["離開", "重新載入", "取消修復", "新對話"], "answers": ["計畫", "已排隊的修復", "風格", "詳細程度", "核准", "拒絕"] } }
---
在[健康工作區](guide:workspace.health)中選擇 **{{label:health.toolAsk}}**，即可把發現交給 {{label:agentchat.title}} 中的健康檢查智慧體，每次都會開始新的對話。它使用您的[健康存取](guide:window.healthSummary#access)而不是所選的存取金鑰，並使用[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model)中設定的模型。

相關：[{{label:agentchat.title}}](guide:window.agentChat#health)

## 健康模式下的連線 {#connection}

健康模式下，連線列會顯示 {{label:agentchat.healthCheckup}}，以及智慧體使用的帳戶和模型。如果您在連線欄位中變更帳戶或模型，[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) 設定也會隨之變更。

## 離開健康模式 {#leaving}

如果您選擇 **{{label:agentchat.healthLeave}}**，或新的 **{{label:health.toolAsk}}** 取代目前對話，Phoenix 會取消智慧體仍在等待您決定的修復。如果 Phoenix 無法取消某項修復，聊天會告訴您，該修復會繼續在{{label:shell.tabApprovals}}中等待。離開不會結束您的健康存取。

在您離開或健康存取結束之前重新載入頁面，聊天會保持健康模式和原來的對話。存取結束或被取代後，聊天會返回一般模式並開始新的對話。

重新載入頁面後，或其他分頁做出變更後，{{label:agentchat.title}} 會先核對您的存取以及健康檢查帳戶和模型，然後才傳送內容。如果無法核對，它會保留對話，並告訴您什麼都沒有傳送。

## 智慧體如何回答 {#answers}

在健康模式下，智慧體會用平實的語言說明。它使用{{label:settings.styleDirect}}風格和{{label:settings.detailBalanced}}詳細程度，不受您在 [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style) 中的選擇影響。

在健康模式下，對於大多數修復，智慧體不會等待您的決定。它把一次回答中提出的修復一起排隊，組成[一個計畫](guide:window.review#health-plan)。它們會在{{label:shell.tabApprovals}}中等待，直到您作出決定或離開健康模式。不會加入計畫的修復（例如韌體更新），與其他[聊天中的核准](guide:window.agentChat#approvals)運作方式相同。

您核准或拒絕已排隊的修復後，智慧體會在聊天中回覆您的決定。要改為請求變更，請在修復的卡片上選擇 **{{label:agentchat.modifyReject}}**，然後依照[聊天中的核准](guide:window.agentChat#approvals)操作。
