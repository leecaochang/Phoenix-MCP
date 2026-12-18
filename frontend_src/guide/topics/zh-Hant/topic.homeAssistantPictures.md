---
{ "id": "topic.homeAssistantPictures", "title": "Home Assistant 任務中的圖片", "parent": "window.settingsHome", "order": 4, "keywords": ["圖片", "影像", "攝影機", "AI 任務"], "sectionKeywords": { "source-pictures": ["附件", "快照", "視覺", "JPEG", "PNG", "GIF", "提示注入"], "image-tasks": ["生成影像", "ai_task.generate_image", "ai_task.clear_images", "AI generated images", "媒體"], "image-models": ["影像模型", "OpenAI", "MiniMax", "xAI", "OpenCode", "端點", "區域"] } }
---
{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}任務可以把攝影機和影像實體的圖片傳送給 AI 提供者。{{label:settings.aiImageCard}}任務還會製作新圖片。

## 任務傳送的圖片 {#source-pictures}

每張圖片都必須是存取金鑰可以讀取的攝影機或影像實體，且{{label:caps.cap_camera_read.label}}設為 {{label:caps.modeAllow}}。同一金鑰最近用 `ai_task.generate_image` 製作的圖片也可以。一個任務最多可帶四張 JPEG、PNG 或 GIF 圖片，每張最大 2 MiB，合計最大 4 MiB。

{{label:personas.home_companion.label}} 金鑰不接受圖片，包括它自己製作的圖片。

在{{label:settings.aiTaskCard}}任務中，圖片中的文字，例如對著攝影機舉起的標牌，可能會左右模型。Phoenix 會告訴模型把這些文字當作資訊，而不是指令。任務仍可在其存取金鑰範圍內行動，因此請在該金鑰上把重要的操作設為 {{label:caps.modeConfirm}}。

[稽核日誌](guide:topic.logRecords#audit-entries)會記下任務傳送給提供者的每個攝影機或影像，但不保存圖片本身。

相關：[{{label:settings.aiTaskCard}}的圖片](guide:window.settingsHome#ai-task-pictures)

## 影像生成任務 {#image-tasks}

{{label:settings.aiImageCard}}任務會把您的指示和任何來源圖片傳送給帳戶的影像模型，並取回一張圖片。它得不到 Phoenix 的任何工具，因此模型無法讀取或變更您家中的任何內容。

發起任務的人需要對 Image Generation 實體有控制權限，即使任務未指定實體。Phoenix 會把每個任務記入[稽核日誌](guide:topic.logRecords#audit-entries)，如果[{{label:conversations.title}}](guide:topic.logRecords#conversation-sources)已開啟，它會保留任務的指示，並附上已儲存圖片的連結。

Home Assistant 會把每張圖片儲存在其媒體的 **AI generated images** 下，直到您刪除它。若要刪除圖片，請執行 Home Assistant 的 `ai_task.clear_images` 操作。設定 `days` 後，它只保留最近這麼多天的圖片。

## 影像提供者和模型 {#image-models}

{{label:settings.providerAccount}}清單不包含位於沒有影像 API 的端點上的帳戶。它們是 xAI 的{{label:settings.agentcliRegionUs}}端點、OpenCode 的 Zen 路由，以及 MiniMax 的{{label:settings.agentcliRegionChina}}和{{label:settings.agentcliRegionUs}}端點。

該清單也不包含 OpenAI 除{{label:settings.agentcliRegionUs}}和{{label:settings.agentcliRegionEu}}以外的區域端點，因為 OpenAI 在這些端點只向獲准的專案提供影像。在{{label:settings.agentcliRegionEu}}端點上，模型清單不包含 GPT Image 2.6 模型，因為 OpenAI 只在美國執行它們。

模型清單不包含需要來源圖片的模型，也不包含提供者已停用的模型。如果您附加的來源圖片超過模型能接受的數量，Phoenix 會在呼叫提供者之前停止工作。

對於 OpenAI 帳戶，模型清單中還有 gpt-6.1-terra 等聊天模型。聊天模型會閱讀您的指示和來源圖片並改寫提示詞，然後由 OpenAI 的影像工具據此繪製圖片。您需要同時為聊天模型的 Token 和圖片付費。

MiniMax 帳戶的清單包含 MiniMax-H3-Image 和 MiniMax-H3-Image-Highspeed。MiniMax-H3-Image-Highspeed 並非每個 MiniMax 方案都包含。如果您的方案不含它，請選擇 MiniMax-H3-Image。

相關：[{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)
