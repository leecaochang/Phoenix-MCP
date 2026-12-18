---
{ "id": "topic.homeAssistantFeatures", "title": "語音智慧體、資料生成或助理工具提供者", "parent": "window.settingsHome", "order": 2, "keywords": ["對話助理", "LLM API", "AI 工具", "控制 Home Assistant", "裝置控制", "哪個模型"], "sectionKeywords": { "time-limits": ["逾時", "等待", "太慢", "本機伺服器"] } }
---
Phoenix 可以透過三種方式與 Home Assistant 的 AI 功能協作。差別在於由誰的模型回答，以及存取金鑰控制什麼。

## {{label:settings.voiceCard}} {#voice-agent}

Phoenix 使用您的帳戶和模型，自己回答 Home Assistant 對話。它能做什麼受其存取金鑰以及說話者權限的限制。

如果您希望語音和助理背後使用 Phoenix 自己的模型和工具，請使用{{label:settings.voiceCard}}。

回覆在 8,000 個字元處停止，並說明已被截斷。助理顯示相同的文字。

在{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}中，如果模型的一次回覆要求超過 64 個操作，這些操作都不會執行。

## {{label:settings.aiTaskCard}} {#ai-task}

Phoenix 使用您的帳戶和模型，為自動化和腳本執行 Home Assistant 的資料生成任務。它在自己的存取金鑰範圍內代表整個家庭行動。如果 Home Assistant 告知任務由誰發起，任務只擁有該使用者的權限。

該使用者需要對 Phoenix MCP Data Generation 實體有控制權限，即使任務未指定實體。不是由人發起的自動化不需要。

Phoenix 也可以使用您的決策提供者，為自動化和腳本回答 Home Assistant 的「評估」操作。

相關：[決策](guide:window.settingsHome#ai-decisions)

## 時間限制 {#time-limits}

{{label:settings.voiceCard}}最多等待 30 秒讓模型開始回答。本機 Ollama 或 OpenAI 相容伺服器最多有 15 分鐘開始回答，因為它可能需要先載入模型。之後，{{label:settings.voiceCard}}最多等待 3 分鐘接收新內容。

{{label:settings.voiceCard}}的每次回覆最多可用 10 分鐘，在本機伺服器上最多可用一小時。整個回答連同它的所有步驟也受同樣的限制。

如果{{label:settings.aiTaskCard}}的模型 3 分鐘內沒有傳送新內容，任務就會失敗。如果一次回覆或整個任務連同它的所有步驟超過 10 分鐘，任務也會失敗。在本機 Ollama 或 OpenAI 相容伺服器上，這個限制為一小時，模型最多有 15 分鐘開始回答。

如果{{label:settings.aiImageCard}}的模型在 5 分鐘內沒有傳送圖片，任務就會失敗。

## {{label:settings.assistCard}} {#assist-tool-provider}

由另一個整合的模型回答，Phoenix 只提供工具給它使用。綁定的存取金鑰決定該模型取得哪些工具，發起請求的 Home Assistant 使用者會進一步限制它們。Phoenix 在這裡不執行模型，也不使用您的額度。

如果想讓您正在使用的對話助理透過 Phoenix 的控制存取您的家，請使用{{label:settings.assistCard}}。

在該智慧體的 **AI 工具**設定中，只選擇 **Phoenix MCP (scoped)**，不要選其他。

Home Assistant 自帶的**裝置控制**和 **Home Assistant** 選項不經過 Phoenix。如果同時選擇它們，模型會得到繞過金鑰、核准、護欄和稽核日誌的工具。**Home Assistant** 選項能觸及的最多：所有實體和操作、模板、日誌和設定。

Home Assistant 無法把攝影機或影像實體的影像傳給該智慧體的模型。Phoenix 會告訴模型，這張影像沒有送到它那裡。

如果金鑰能在支援附件的 AI 任務實體上執行 `ai_task.generate_data`，Phoenix 還會向該智慧體的模型建議這個操作。要讓 Phoenix 提出這個建議，金鑰還需要把 [{{label:caps.cap_service_response.label}}](guide:window.capabilities#service-response) 設為**{{label:caps.modeAllow}}**。

AI 任務實體的模型描述影像，因此影像會傳送給該模型的提供者。Phoenix 會請該智慧體的模型告訴使用者，這段描述出自另一個模型。

一次對話會保留開始時的工具。對金鑰指引或權限的變更會隨下一次工具呼叫送達模型。如果模型呼叫已失去的工具，Phoenix 會立即拒絕，但新增的工具需要開始新的對話。

相關：[{{label:workspace.homeAssistant}}](guide:window.settingsHome)
