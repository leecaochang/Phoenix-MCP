---
{ "id": "window.settingsHome", "title": "{{label:workspace.homeAssistant}}", "parent": "workspace.settings", "order": 3, "keywords": ["語音", "Assist", "助理"], "sectionKeywords": { "ai-decisions": ["評估", "ai_task.evaluate"], "voice-agent": ["對話智慧體", "管線"], "voice-assistant": ["管線"], "ai-task": ["產生資料", "資料生成", "ai_task.generate_data", "AI 任務"], "ai-task-pictures": ["附件", "圖片", "攝影機", "快照", "視覺"], "ai-image": ["生成影像", "影像生成", "ai_task.generate_image", "圖片", "影像模型", "OpenAI", "Gemini", "Grok", "OpenRouter"], "assist-tool-provider": ["LLM API", "AI 工具", "控制 Home Assistant"] } }
---
把 Phoenix 連接到 Home Assistant 自己的 AI 功能。每個分頁設定一個功能，每個功能中都有一個存取金鑰決定 Phoenix 可以做什麼。

- {{label:settings.voiceCard}}：Phoenix 使用你的帳戶和模型回答 Home Assistant 的語音和 Assist 對話。
- {{label:settings.aiTaskCard}}：Phoenix 使用你的帳戶和模型執行 Home Assistant 的資料生成任務。
- {{label:settings.aiImageCard}}：Phoenix 使用你帳戶的影像模型，為 Home Assistant 的影像生成任務製作圖片。
- {{label:settings.aiDecisionsHeading}}：自動化和腳本提出是非、選擇和評分問題，由你的決策提供者回答。
- {{label:settings.assistCard}}：另一個整合的模型使用 Phoenix 的工具。Phoenix 不執行自己的模型。

相關：[使用哪一個](guide:topic.homeAssistantFeatures)

## {{label:settings.voiceCard}} {#voice-agent}

讓 Phoenix 成為 Home Assistant 的對話智慧體：一個名為 Phoenix MCP 的實體。只有在 **{{label:settings.voiceEnableLabel}}** 開啟，且存取金鑰、帳戶和模型都設定好時，這個實體才存在。

如果你關閉智慧體，或清除存取金鑰、帳戶或模型，Phoenix 會移除實體。你在 Home Assistant 中對它所做的任何變更都會遺失。

### {{label:settings.voiceEnableLabel}} {#voice-enable}

開啟智慧體。預設為關閉。關閉它還會移除 Phoenix 建立的 Assist 助理。若要保留智慧體而只移除助理，請改為關閉 **{{label:settings.voiceAssistSetup}}**。

{{label:settings.killSwitchCard}}開啟時，智慧體仍會保留，但只會回覆它無法使用。

### {{label:settings.voiceAssistSetup}} {#voice-assistant}

建立一個名為 Phoenix MCP 的 Home Assistant 助理，使用此智慧體，並採用 Home Assistant 預設的語音轉文字和文字轉語音。智慧體完全設定好後可用。

關閉它會刪除助理。Home Assistant 始終保留至少一個助理，因此如果它是唯一的助理，它會保留，但 Phoenix 會停止管理它。

如果你清除存取金鑰、帳戶或模型，或撤銷金鑰，Phoenix 也會移除其助理。當它是唯一助理時，Home Assistant 會保留它，Phoenix 會告知你。新增另一個助理後，請在 Home Assistant 中移除它。

### {{label:settings.voicePreferredLabel}} {#voice-preferred}

讓 Phoenix 的助理成為 Home Assistant 預設使用的助理。關閉它會把這個角色交給 Home Assistant 清單中的第一個助理，它可能不是你之前使用的助理。

### {{label:settings.accessKey}} {#voice-access-key}

決定智慧體可以做什麼的存取金鑰。你只能選擇有效的金鑰。建立或撤銷金鑰後，清單會隨之更新。如果金鑰已撤銷或過期，它會在此處被清除。

選擇其他金鑰或關閉智慧體，也會停止仍在使用舊金鑰執行的對話。

{{label:personas.home_companion.label}} 金鑰會把對話交給 Home Companion 處理，並隱藏{{label:routing.enableVoice}}。

### {{label:settings.providerAccount}} {#voice-provider}

其模型負責回答的帳戶。決策提供者帳戶不會列出。請先在[{{label:workspace.aiProviders}}](guide:window.settingsProviders)中新增帳戶。

如果你在智慧體回答時刪除或編輯該帳戶，智慧體會停止，並說明模型無法回答。

### {{label:settings.model}} {#voice-model}

負責回答的模型。請先選擇帳戶。如果提供者停用該模型，Phoenix 會切換到其[後續模型](guide:window.settingsProviders#change-model)。

智慧體最多等待 30 秒讓模型開始回答，本機 Ollama 或 OpenAI 相容伺服器除外。之後它最多等待 3 分鐘接收新內容。每次回覆最多可用 10 分鐘，在本機伺服器上最多可用一小時。整個回答連同它的所有步驟也受同樣的限制。

### {{label:routing.enableVoice}} {#voice-commands}

像在{{label:agentchat.title}}中一樣，在不使用你的 AI 模型的情況下執行簡單命令。預設為關閉。

相關：[命令如何路由](guide:topic.commandRouting)

### {{label:settings.conversationStyle}} {#voice-style}

回覆的語氣，選項與 [{{label:agentchat.title}}](guide:window.settingsChat#chat-style) 相同。預設：{{label:settings.styleDirect}}。

選擇 {{label:settings.styleExplanatory}} 時，每則語音回覆都以一段說明結尾，因此聽完回覆需要更長時間。

### {{label:settings.detailLevel}} {#voice-detail}

回覆說多少內容，選項與 [{{label:agentchat.title}}](guide:window.settingsChat#chat-detail) 相同。預設：{{label:settings.detailConcise}}。

### {{label:settings.homeFocused}} {#voice-home-focused}

要求模型只談論你的家，並拒絕其他話題，與在 [{{label:agentchat.title}}](guide:window.settingsChat#chat-home-focused) 中相同。預設為關閉。不要依賴它來保障安全，因為模型可能忽略它。

### {{label:routingStats.title}} {#voice-statistics}

**{{label:routingStats.show}}** 會開啟一個視窗，統計語音命令的處理方式。

相關：[閱讀統計](guide:topic.routingStatistics)

## {{label:settings.aiTaskCard}} {#ai-task}

為 Home Assistant 提供一個名為 Phoenix MCP Data Generation 的實體，自動化和腳本用它產生文字或資料。Home Assistant 把它列在**資料生成任務**下。它在自己的存取金鑰範圍內代表整個家庭行動。如果 Home Assistant 告知任務由誰發起，任務只擁有該使用者的權限。

### {{label:settings.aiTaskEnableLabel}} {#ai-task-enable}

開啟實體。預設為關閉。只有當存取金鑰、帳戶和模型都已設定時，實體才會存在。

如果你清除了其中任何一項，Phoenix 會移除實體，你在 Home Assistant 中對它所做的任何變更都會遺失。

### {{label:settings.aiTaskDefaultLabel}} {#ai-task-default}

讓 Phoenix 的實體成為 Home Assistant 資料生成任務的預設實體。這會立即替換任何目前預設項目，無需詢問。{{label:help.title}}會顯示它替換了哪一個。

關閉它會讓 Home Assistant 沒有預設項目。先前的預設項目不會恢復。

### {{label:settings.accessKey}} {#ai-task-access-key}

決定這些任務可以做什麼、可以使用哪些圖片的存取金鑰。它的運作方式與[語音智慧體的](guide:#voice-access-key)相同。

### {{label:settings.providerAccount}} {#ai-task-provider}

其模型執行任務的帳戶。如果你在任務執行時刪除或編輯該帳戶，任務會停止並失敗。

### {{label:settings.model}} {#ai-task-model}

執行任務的模型。如果模型的一次回覆超過 10 分鐘（在本機 Ollama 或 OpenAI 相容伺服器上為超過一小時），任務就會失敗。如果模型 3 分鐘內沒有傳送新內容，任務也會失敗。整個任務連同它的所有步驟也受同樣的 10 分鐘或一小時限制。

### {{label:settings.conversationStyle}} {#ai-task-style}

文字結果的語氣，選項與 [{{label:agentchat.title}}](guide:window.settingsChat#chat-style) 相同。預設：{{label:settings.styleDirect}}。

選擇 {{label:settings.styleExplanatory}} 時，說明會成為結果的一部分。使用該文字的自動化也會收到這段說明。

### {{label:settings.detailLevel}} {#ai-task-detail}

文字結果說多少內容。預設：{{label:settings.detailBalanced}}。要求結構化資料的任務則使用它們自己的格式。

### 圖片 {#ai-task-pictures}

Phoenix 得知[模型](guide:#ai-task-model)能辨識影像後，任務就可以包含圖片，例如攝影機快照。[{{label:settings.accountCheckOptions}}](guide:window.settingsProviders#check-options)會查明這一點。在此之前，Home Assistant 會拒絕帶有圖片的任務。

每張圖片都必須是存取金鑰可以讀取的攝影機或影像實體，且{{label:caps.cap_camera_read.label}}設為 {{label:caps.modeAllow}}。一個任務最多可帶四張 JPEG、PNG 或 GIF 圖片，每張最大 2 MB，合計最大 4 MB。{{label:personas.home_companion.label}} 金鑰不接受圖片。

圖片中的文字，例如對著攝影機舉起的標牌，可能會左右模型。Phoenix 會告訴模型把這些文字當作資訊，而不是指令。任務仍可在其存取金鑰範圍內行動，因此請在該金鑰上把重要的操作設為 {{label:caps.modeConfirm}}。

[稽核日誌](guide:topic.logRecords#audit-entries)會記下任務傳送給提供者的每個攝影機或影像，但不保存圖片本身。

## {{label:settings.aiImageCard}} {#ai-image}

為 Home Assistant 提供一個名為 Phoenix MCP Image Generation 的實體，自動化和腳本用它製作圖片。Home Assistant 把它列在**影像生成任務**下，並把每張圖片儲存在它的媒體中。

任務會把你的指示傳送給帳戶的影像模型，並取回一張圖片。它不使用任何工具，因此模型無法讀取或變更你家中的任何內容。任務也可以傳送來源圖片。與[{{label:settings.aiTaskCard}}](guide:#ai-task-pictures)相同，它們必須是存取金鑰可以讀取的攝影機或影像實體。

發起任務的人需要對 Image Generation 實體有控制權限，即使任務未指定實體。Phoenix 會把每個任務記入[稽核日誌](guide:topic.logRecords#audit-entries)，並把其指示連同已儲存圖片的連結記入[{{label:conversations.title}}](guide:topic.logRecords#conversation-sources)。

Home Assistant 會把每張圖片儲存在其媒體的 **AI generated images** 下，直到你刪除它。若要刪除圖片，請執行 Home Assistant 的 `ai_task.clear_images` 動作。設定 `days` 後，它會保留最近這麼多天的圖片。

### {{label:settings.aiImageEnableLabel}} {#ai-image-enable}

開啟實體。預設為關閉。只有當存取金鑰、帳戶和模型都已設定時，實體才會存在。

如果你清除了其中任何一項，或撤銷了金鑰，Phoenix 會移除實體，你在 Home Assistant 中對它所做的任何變更都會遺失。{{label:settings.killSwitchCard}}開啟時，實體無法使用。

### {{label:settings.aiImageDefaultLabel}} {#ai-image-default}

讓 Phoenix 的實體成為 Home Assistant 影像生成任務的預設實體。這會立即替換任何目前預設項目。關閉它會讓 Home Assistant 沒有預設項目。

### {{label:settings.accessKey}} {#ai-image-access-key}

影像任務使用其權限的金鑰，包括它們可以作為來源圖片傳送的攝影機和影像。如果你撤銷金鑰或金鑰過期，影像任務會停止。

### {{label:settings.providerAccount}} {#ai-image-provider}

OpenAI、Google Gemini、xAI Grok、Meta、MiniMax、Qwen、OpenCode Console 或 OpenRouter 帳戶。Phoenix 呼叫該提供者的影像 API，提供者會為它製作的圖片向你收費。如果你在模型製作圖片時刪除或編輯該帳戶，任務會失敗。

清單不包含位於沒有影像 API 的端點上的帳戶，例如 xAI 的美國端點和 OpenCode 的 Zen 路線。這也包括 OpenAI 除美國和歐洲以外的區域端點，以及 MiniMax 的中國端點。

### {{label:settings.model}} {#ai-image-model}

製作圖片的模型，從該帳戶自己的清單中選擇。對於 OpenAI 帳戶，清單中還有 gpt-6.1-terra 等聊天模型。聊天模型會閱讀你的指示和來源圖片並改寫提示詞，然後由 OpenAI 的影像工具據此繪製圖片。你需要同時為聊天模型的權杖和圖片付費。

MiniMax 帳戶的清單包含 MiniMax-H3-Image 和 MiniMax-H3-Image-Highspeed。MiniMax-H3-Image-Highspeed 並非每個 MiniMax 方案都包含。如果你的方案不含它，請選擇 MiniMax-H3-Image。

如果模型在 5 分鐘內沒有傳送圖片，任務會失敗。

## {{label:settings.aiDecisionsHeading}} {#ai-decisions}

為 Home Assistant 新增第二個實體 Phoenix MCP Decisions，用於「評估」動作。自動化和腳本可以用它對傳入的文字或資料提出是非題、選擇題和評分題。決策提供者負責回答，每個回答都附帶機率。

每次回答後，該實體的 `answering_model` 屬性會寫明給出回答的模型，例如 `jev-1.13.0`。用閾值比較機率的自動化可以檢查它，因為 `jev-latest` 會隨每個新的 JEV 版本而變化。

這些設定需要決策提供者。若要新增或選擇決策提供者，請前往 [{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-provider)。

問題和傳入的資料會傳送到你的決策提供者，每次傳送的請求都計入[請求限額](guide:window.settingsProviders#decision-request-limit)。依回答執行動作的自動化以 Home Assistant 的身分執行，不受 Phoenix 檢查。

發起「評估」動作的人需要對 Decisions 實體有控制權限，即使動作未指定實體。不是由人發起的自動化不需要。每次呼叫和拒絕都會寫入[稽核日誌](guide:topic.logRecords#audit-entries)。

### {{label:settings.aiDecisionsEnableLabel}} {#ai-decisions-enable}

開啟此實體。預設為關閉。只有在此開關開啟且已選擇存取金鑰時，實體才存在。

撤銷存取金鑰或移除決策提供者會關閉此功能並移除實體，你在 Home Assistant 中對它所做的變更也會遺失。

### {{label:settings.aiDecisionsDefaultLabel}} {#ai-decisions-default}

將其設為 Home Assistant 中未指定實體的「評估」動作的預設實體，並立即取代目前的預設實體。關閉它會讓 Home Assistant 沒有預設項目。

### {{label:settings.accessKey}} {#ai-decisions-access-key}

允許「評估」動作執行的存取金鑰。它與{{label:settings.aiTaskCard}}的金鑰彼此獨立。它必須處於有效狀態，並將{{label:caps.cap_service_response.label}}設為 {{label:caps.modeAllow}}。直通金鑰視為已有此設定。

實體權限和 MESA 在此不適用：此動作沒有目標實體，也不會變更任何內容。

### {{label:routingStats.aiTaskTitle}} {#ai-decisions-statistics}

**{{label:routingStats.aiTaskShow}}** 會在單獨的視窗中開啟「評估」計數。各項計數的含義見[評估](guide:topic.routingStatistics#evaluate)。

## {{label:settings.assistCard}} {#assist-tool-provider}

把 Phoenix 的工具借給在別處執行的模型，例如 AI 工具設定為 Phoenix MCP（限定範圍）的對話智慧體。不要在那裡選擇其他 API，否則模型會得到不受 Phoenix 檢查的工具。Phoenix 在這裡不執行自己的模型。

### {{label:settings.assistBoundAccessKey}} {#assist-access-key}

另一個模型取得其工具的存取金鑰。使用 **{{label:settings.assistNotBound}}**（預設）時，不提供任何工具。{{label:settings.killSwitchCard}}開啟時也是如此。

變更金鑰會拒絕先前輪次的工具呼叫，因此對話無法保留舊金鑰的權限。Home Assistant 的 MCP Server 使用同一個金鑰，且不受金鑰的速率限制。

相關：[透過 Home Assistant 的 MCP Server](guide:topic.connecting#ha-mcp-server)
