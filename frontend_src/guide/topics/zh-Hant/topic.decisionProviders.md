---
{ "id": "topic.decisionProviders", "title": "選擇決策提供者", "parent": "window.settingsProviders", "order": 13, "keywords": ["決策模型", "快速路徑", "簡單命令"], "sectionKeywords": { "providers": ["TypeSafe", "JEV", "jev-preview", "OpenCode", "System One", "Gemini Decision", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "帳戶 ID", "谷歌", "OpenAI Decisions", "gpt-6-luna", "Microsoft-Decision-1", "Gemini Decision 2", "Clef 2", "Clef Omni", "jev-1.16.0", "Perplexity", "Decider", "pplx-decider", "Liquid", "d1.3", "NVIDIA", "Nemotron", "OpenRouter", "Local / System One", "本機 / System One", "Ollama", "llama.cpp", "OLLAMA_KEEP_ALIVE", "num_ctx", "num_batch"], "observe": ["觀察", "未測試", "新模型", "校準"], "differences": ["後續訊息", "對話", "數值", "亮度", "燈", "狀態"] } }
---
決策提供者負責執行簡單命令，這樣您的主 AI 模型就不必處理。請新增它的帳戶，並在[{{label:routing.providerSection}}](guide:window.settingsProviders#decision-provider)中選擇它。

## 提供者 {#providers}

從以下決策提供者中選擇：

- Cloudflare：Workers AI 上的 Clef、Clef Flash、Clef 2 或 Clef Omni，使用您的 Cloudflare 帳戶 ID 和 API 權杖。
- Google：Gemini Decision 1 或 2，使用 Gemini API 金鑰。
- Liquid：Liquid 的 d1 模型，例如 d1.3，使用 Liquid API 金鑰。
- {{label:settings.providerLocalSystemOne}}：您自己伺服器上的決策模型，例如 Ollama 或 llama.cpp。Ollama 請設定 `OLLAMA_KEEP_ALIVE` 保持模型載入，並把 `num_ctx` 調到 `16384`。`d3` 模型還要調高 `num_batch`。
- Microsoft：Azure AI Foundry 中的 Microsoft-Decision-1，使用資源的端點和金鑰。
- NVIDIA：Nemotron 3.5 Decision 或 Perplexity Decider 1.3，使用 NVIDIA API 金鑰。
- OpenAI：OpenAI 的 gpt-6-luna 決策模型，使用 OpenAI API 金鑰。
- OpenCode：JEV、Gemini Decision 或 GPT Luna Decision，使用 OpenCode Console API 金鑰。
- OpenRouter：多家公司的決策模型，例如 Gemini Decision 2 或 Liquid d1.3，使用 OpenRouter API 金鑰。
- Perplexity：Decider 1.3 或 Decider Flash 1.3，使用 Perplexity API 金鑰。
- TypeSafe：TypeSafe 的 JEV 模型，使用 TypeSafe API 金鑰。其 jev-preview 模型只觀察。

## 只觀察的模型 {#observe}

Phoenix 只用測試過的模型執行命令。其他模型仍會回答「評估」動作和 {{label:settings.healthLabel}}。句子比對未認出的命令會交給您的主 AI 模型。

測試過的模型透過任何提供它的提供者都能執行命令。免費版本（例如名稱以 `:free` 結尾的 OpenRouter 模型）只觀察，因為免費服務可能保留您傳送的內容。

以下模型只觀察：

- Nemotron 3.5 Decision、Clef Omni 和 Decider Flash 1.3
- d1.3 以外的 Liquid 模型
- Phoenix 尚未測試的 OpenRouter 模型，以及所有免費版本
- 比 Microsoft-Decision-1 更新的模型的 Microsoft 部署

模型的較新版本對答案的信心可能更高或更低。切換版本後，請重新檢查[{{label:routing.decisionThreshold}}](guide:window.settingsProviders#decision-threshold)。

## 後續訊息和數值 {#differences}

大多數執行命令的模型也會處理依賴對話內容的後續訊息。以下模型只處理首則訊息：Microsoft-Decision-1、Liquid d1.3、Clef 2，以及您按版本選擇的 JEV 1.14 或 1.16。

使用 {{label:settings.providerLocalSystemOne}} 時，只有 `clef` 模型處理後續訊息。它能處理句子比對認得出的後續訊息，或用「它」代替裝置名稱的後續訊息。其他後續訊息會交給您的主 AI 模型。

{{label:settings.providerLocalSystemOne}} 和只處理首則訊息的模型只會開燈或關燈，或讀取您說出名稱的裝置狀態。其他所有命令（例如帶數值的命令）都會交給您的主 AI 模型。

相關：[後續訊息](guide:topic.commandRouting#follow-ups)
