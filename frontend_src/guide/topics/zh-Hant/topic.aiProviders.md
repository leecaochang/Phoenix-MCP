---
{ "id": "topic.aiProviders", "title": "AI 提供者要求", "parent": "window.settingsProviders", "order": 10, "keywords": ["API 金鑰", "帳戶", "模型", "LLM"], "sectionKeywords": { "provider-kinds": ["Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通義千問", "千問", "阿里雲百煉", "百煉", "智譜", "月之暗面", "騰訊雲", "小米", "離線", "本機模型", "區域", "跨區域", "推論設定檔", "資料落地"], "coding-plans": ["Coding Plan", "Token Plan", "程式設計工具", "條款", "封鎖"], "tool-limits": ["128 個工具", "工具太多"], "billing-limits": ["價格", "計費", "付款", "免費方案", "每分鐘 Token", "速率限制", "Contributor"] } }
---
在[新增帳戶](guide:window.settingsProviders#provider-add)之前，先查看您的提供者需要什麼，以及哪些限制會影響 Phoenix。

## 每個提供者要求什麼 {#provider-kinds}

許多提供者只需要 API 金鑰。其他提供者需要不同的或額外的資訊，例如區域或位址：

- OpenAI、Kimi 和 MiniMax：金鑰簽發所在的區域。MiniMax 的{{label:settings.agentcliRegionUs}}區域只接受按用量付費金鑰，並且只提供 MiniMax-M4 和 MiniMax-M4-Highspeed。
- OpenRouter：區域。{{label:settings.agentcliRegionEu}}和{{label:settings.agentcliRegionUs}}區域需要 Business 或 Enterprise 方案，每個請求都留在該區域內。該區域不提供的模型會失敗。
- Grok 和 Mistral AI：要使用的端點。區域端點價格較高，也可能不提供所有模型。
- Xiaomi MiMo：按用量付費，或您的 Token Plan 區域。
- Tencent Cloud TokenHub：簽發金鑰的網站。金鑰只能在該網站使用。
- OpenCode：Console 或 Zen 路由。每個金鑰只能在一條路由上新增。
- Z.ai：Standard API、Coding Plan 或 China。同一個金鑰可以為這些選項各新增一次。
- {{label:settings.providerQwen}}：API 金鑰和您的工作區基礎 URL，後者是一個公開的 HTTPS 位址。
- Cloudflare Workers AI：您的 Cloudflare 帳戶 ID，以及具有 Workers AI 權限的 API 權杖。Phoenix 只列出標記為可使用工具的模型。免費方案每天只有少量額度，部分模型需要 Workers Paid 方案。
- Microsoft Azure：資源的端點及其中一個金鑰。也可以填寫 Foundry 中的專案端點。請先在 Foundry 中部署模型：Phoenix 依部署名稱列出您的聊天模型部署。
- Amazon Bedrock：Bedrock 長期 API 金鑰，以及使用該金鑰的 AWS 區域（預設 us-east-1）。短期金鑰最多只能使用 12 小時。Phoenix 列出該區域中的聊天模型。
- {{label:settings.providerOllamaLocal}}：您的 Ollama 伺服器位址。Home Assistant 會連線它，因此請使用 Home Assistant 主機可以存取的位址。一般 `http://` 流量不加密；請參閱[哪些資料會離開您的家](guide:topic.security#leaves-home)。
- {{label:settings.providerLocalOpenAI}}：您的 llama.cpp、vLLM、Bionic 或 LocalAI 伺服器位址，例如 `http://host:8080/v1`。位址沒有路徑時，Phoenix 會加上 `/v1`。只有伺服器需要時才填寫 API 金鑰。

大多數模型在您第一次使用時由 Bedrock 自動啟用。如果某個模型表示它對您的帳戶無法使用，請另選一個模型。只有 AWS 能授予模型的存取權限。

名稱以區域群組開頭（例如 `us.` 或 `eu.`）的 Bedrock 模型透過跨區域推論設定檔執行。AWS 可能會在該群組的任一區域處理它的請求。以 `global.` 開頭時，可能是任一 AWS 商業區域。

如果 MiniMax 方案金鑰達到用量上限，該金鑰會停止運作，Phoenix 不會重試。要繼續使用，請在 MiniMax 主控台中開啟自動使用額度，或改用按量付費的金鑰。

對於 Microsoft Azure，GPT-5.6 或 GPT-6 部署的名稱請以模型名稱開頭，例如 `gpt-6.2-sol`。Phoenix 依名稱讓這些模型改走 Responses API，因為 Azure 在 Chat Completions 上限制它們的工具呼叫。

## 程式設計方案 {#coding-plans}

Z.ai 的 Coding Plan、Xiaomi MiMo 的 Token Plan、Tencent Cloud TokenHub 的 Token Plan，以及阿里雲的 Coding Plan 和 Token Plan 只供程式設計工具使用。它們的條款不允許在 Home Assistant 這類應用程式中使用，如果這樣做，提供者可能會對您的金鑰限速，或封鎖它。

選擇這些方案時 Phoenix 會發出警告。{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和 {{label:agentchat.title}} 請使用提供者的按量付費 API。

## 工具數量限制 {#tool-limits}

Groq、Mistral AI 和 Z.ai 每個請求最多接受 128 個工具。Phoenix 對 Gemini、Kimi、OpenRouter、Infron、Cloudflare Workers AI、Microsoft Azure、Amazon Bedrock 和本機 OpenAI 相容伺服器也採用同樣的上限。

存取金鑰的工具超過 128 個時，無論[{{label:settings.toolLoadingLabel}}](guide:window.settingsProviders#tool-loading)如何設定，Phoenix 都會為這些提供者分批載入工具。Home Assistant 自己的 Gemini 整合使用 Phoenix 的工具時，不受這個上限限制。

## 計費與 Token 限制 {#billing-limits}

Meta 依用量收費，因此新增金鑰前，請先在 Meta 開發者帳戶中設定付款。Phoenix 不提供 Meta 的 Contributor 模型，這些模型會用您傳送的內容進行訓練。

Groq 的免費方案限制每個模型每分鐘接受的 Token 數，而單一 Phoenix 請求就超過了這個上限。Groq 會拒絕該請求，等待也無濟於事。請使用 Groq 的付費方案或其他提供者。

Cerebras 免費試用對 `gpt-oss-120b` 每分鐘只允許 5 個請求，對 Inkling 2 Small 只允許 15 個。使用工具的回覆每一步都會傳送一個請求，因此可能中途達到上限。請使用 Cerebras 的付費方案或其他模型。

每個 Azure 部署都有自己的每分鐘 Token 上限。先前的請求用完上限時，{{label:agentchat.title}} 最多等待一分鐘。

不過，單一 Phoenix 請求可能超過較低的上限（例如 20,000 個 Token），這時等待也無濟於事。Phoenix 會立即停止並顯示該部署的上限。請在 Foundry 中提高該部署的上限，或選擇上限更高的部署。
