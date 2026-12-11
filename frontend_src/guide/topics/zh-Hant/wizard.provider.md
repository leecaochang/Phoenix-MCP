---
{ "id": "wizard.provider", "title": "設定模型提供者", "parent": "workspace.accessKeys", "order": 104, "keywords": ["Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Llama", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通義千問", "千問", "阿里雲百煉", "百煉", "智譜", "月之暗面", "騰訊雲", "小米", "離線", "本機模型"] }
---
{{label:agentchat.title}} 會使用您自己的帳戶，把對話以及智慧體的工具讀取到的內容傳送給您選擇的模型提供者。

相關：[哪些資料會離開您的家](guide:topic.security#leaves-home)

選擇一個已新增的帳戶，或新增一個：選擇提供者、填寫其欄位，然後選擇 **{{label:settings.agentcliValidate}}**。大多數提供者只需要 API 金鑰；有些還會要求區域，本機 Ollama 或 OpenAI 相容伺服器則需要其位址。

驗證後，選擇一個模型，或保留 **{{label:settings.agentcliModelAuto}}**。**{{label:settings.agentcliProbeOnAdd}}** 預設為開啟。

**{{label:wizard.tryNow}}** 會儲存新帳戶，並用新金鑰開啟 {{label:agentchat.title}}，其中已輸入一個測試問題。在此之前，Phoenix 不會儲存該帳戶。
