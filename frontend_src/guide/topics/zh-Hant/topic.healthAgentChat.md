---
{ "id": "topic.healthAgentChat", "title": "{{label:agentchat.title}} 的健康模式", "parent": "workspace.health", "order": 9, "keywords": ["健康模式", "健康檢查智慧體", "詢問代理", "聊天"], "sectionKeywords": { "connection": ["帳戶", "模型", "健康檢查模型", "連線列"], "leaving": ["離開", "重新載入", "取消修復", "新對話"], "answers": ["計畫", "已排隊的修復", "風格", "詳細程度", "核准", "拒絕"] } }
---
在[健康工作區](guide:workspace.health)中選擇 **{{label:health.toolAsk}}**，即可把發現交給 {{label:agentchat.title}} 中的健康檢查智慧體，每次都會開始新的對話。它使用你的[健康檢查存取](guide:window.healthSummary#access)而不是所選的存取金鑰，並使用[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model)中設定的模型。

相關：[{{label:agentchat.title}}](guide:window.agentChat#health)

## 健康模式下的連線 {#connection}

健康模式下，連線列會顯示 {{label:agentchat.healthCheckup}}，以及智慧體使用的帳戶和模型。如果你在連線欄位中變更帳戶或模型，[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) 設定也會隨之變更。

## 離開健康模式 {#leaving}

選擇 **{{label:agentchat.healthLeave}}** 時，Phoenix 會取消本次對話中仍在等待你決定的修復，因為已沒有智慧體能回應你的決定。離開不會結束你的健康檢查存取，先前透過 {{label:health.toolAsk}} 排入佇列的修復會繼續等待，直到有人作出決定或存取結束。

在你離開或健康檢查存取結束之前重新載入頁面，聊天會保持健康模式和原來的對話。存取結束或被取代後，聊天會返回一般模式並開始新的對話。

重新載入頁面後，或其他分頁做出變更後，{{label:agentchat.title}} 會先核對你的存取以及健康檢查帳戶和模型，然後才傳送內容。如果無法核對，它會保留對話，並告訴你什麼都沒有傳送。

## 代理如何回答 {#answers}

在健康模式下，代理會用平實的語言說明。它使用{{label:settings.styleDirect}}風格和{{label:settings.detailBalanced}}詳細程度，不受你在 [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style) 中的選擇影響。

在健康模式下，代理不會等待你對大多數修復的決定。它把一次回答中提出的修復一起排隊，組成[一個計畫](guide:window.review#health-plan)。它們會在{{label:shell.tabApprovals}}中等待，直到你作出決定或離開健康模式。不會加入計畫的修復（例如韌體更新），與其他[聊天中的核准](guide:window.agentChat#approvals)運作方式相同。

你核准或拒絕已排隊的修復後，智慧體會在聊天中回覆你的決定。
