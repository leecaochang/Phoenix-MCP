---
{ "id": "topic.decisionProviders", "title": "選擇決策提供者", "parent": "window.settingsProviders", "order": 13, "keywords": ["決策模型", "快速路徑", "簡單命令"], "sectionKeywords": { "providers": ["TypeSafe", "JEV", "jev-preview", "OpenCode", "System One", "Gemini Decision", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "帳戶 ID", "谷歌", "OpenAI Decisions", "gpt-6-luna", "Microsoft-Decision-1", "Local / System One", "本機 / System One", "Ollama", "llama.cpp", "OLLAMA_KEEP_ALIVE", "num_ctx", "num_batch"], "differences": ["後續訊息", "對話", "數值", "亮度", "燈", "狀態"] } }
---
決策提供者負責執行簡單命令，這樣您的主 AI 模型就不必處理。請新增它的帳戶，並在[{{label:routing.providerSection}}](guide:window.settingsProviders#decision-provider)中選擇它。

## 提供者 {#providers}

從以下決策提供者中選擇：

- Cloudflare / Clef：Workers AI 上的 Clef 或 Clef Flash，使用您的 Cloudflare 帳戶 ID 和 API 權杖。
- Google / Gemini Decision：Google 的 Gemini Decision 模型，使用 Gemini API 金鑰。
- {{label:settings.providerLocalSystemOne}}：您自己伺服器上的決策模型，例如 Ollama 或 llama.cpp。Ollama 請設定 `OLLAMA_KEEP_ALIVE` 保持模型載入，並把 `num_ctx` 調到 `16384`。`d3` 模型還要調高 `num_batch`。
- Microsoft / Decision：Azure AI Foundry 中的 Microsoft-Decision-1，使用資源的端點和金鑰。
- OpenAI / Decisions：OpenAI 的 gpt-6-luna 決策模型，使用 OpenAI API 金鑰。
- OpenCode / System One：JEV、Gemini Decision 或 GPT Luna Decision，使用 OpenCode Console API 金鑰。
- TypeSafe / JEV：TypeSafe 的 JEV 模型，使用 TypeSafe API 金鑰。其 jev-preview 模型只觀察，從不執行命令。

## 後續訊息和數值 {#differences}

除 Microsoft / Decision 外，所有決策提供者也會處理依賴對話內容的後續訊息。使用 {{label:settings.providerLocalSystemOne}} 時，只有 `clef` 模型會處理。它能處理句子比對認得出的後續訊息，或用「它」代替裝置名稱的後續訊息。其他後續訊息會交給您的主 AI 模型。

{{label:settings.providerLocalSystemOne}} 和 Microsoft / Decision 只會開燈或關燈，或讀取您說出名稱的裝置狀態。其他所有命令（例如帶數值的命令）都會交給您的主 AI 模型。

相關：[後續訊息](guide:topic.commandRouting#follow-ups)
