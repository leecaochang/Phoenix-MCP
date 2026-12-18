---
{ "id": "topic.aiProviders", "title": "AI 提供商要求", "parent": "window.settingsProviders", "order": 10, "keywords": ["API 密钥", "账户", "模型", "LLM"], "sectionKeywords": { "provider-kinds": ["Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通义千问", "千问", "阿里云百炼", "百炼", "智谱", "月之暗面", "腾讯云", "小米", "谷歌", "离线", "本地模型", "区域", "跨区域", "推理配置文件", "数据驻留"], "coding-plans": ["Coding Plan", "Token Plan", "编程工具", "条款", "封禁"], "tool-limits": ["128 个工具", "工具太多"], "billing-limits": ["价格", "计费", "付款", "免费套餐", "每分钟 Token", "速率限制", "限流", "Contributor"] } }
---
在[添加账户](guide:window.settingsProviders#provider-add)之前，先查看您的提供商需要什么，以及哪些限制会影响 Phoenix。

## 每个提供商要求什么 {#provider-kinds}

许多提供商只需要 API 密钥。其他提供商需要不同的或额外的信息，例如区域或地址：

- OpenAI、Kimi 和 MiniMax：密钥签发所在的区域。MiniMax 的{{label:settings.agentcliRegionUs}}区域只接受按量付费密钥，并且只提供 MiniMax-M4 和 MiniMax-M4-Highspeed。
- OpenRouter：区域。{{label:settings.agentcliRegionEu}}和{{label:settings.agentcliRegionUs}}区域需要 Business 或 Enterprise 套餐，每个请求都留在该区域内。该区域不提供的模型会失败。
- Grok 和 Mistral AI：要使用的端点。区域端点价格更高，也可能不提供所有模型。
- Xiaomi MiMo：按量付费，或您的 Token Plan 区域。
- Tencent Cloud TokenHub：签发密钥的站点。密钥只能在该站点使用。
- OpenCode：Console 或 Zen 路由。每个密钥只能在一条路由上添加。
- Z.ai：Standard API、Coding Plan 或 China。同一个密钥可以为这些选项各添加一次。
- {{label:settings.providerQwen}}：API 密钥和您的工作区基础 URL，后者是一个公开的 HTTPS 地址。
- Cloudflare Workers AI：您的 Cloudflare 账户 ID，以及具有 Workers AI 权限的 API 令牌。Phoenix 只列出标记为可使用工具的模型。免费方案每天只有少量额度，部分模型需要 Workers Paid 方案。
- Microsoft Azure：资源的终结点及其中一个密钥。也可以填写 Foundry 中的项目终结点。请先在 Foundry 中部署模型：Phoenix 按部署名称列出您的聊天模型部署。
- Amazon Bedrock：Bedrock 长期 API 密钥，以及使用该密钥的 AWS 区域（默认 us-east-1）。短期密钥最多只能使用 12 小时。Phoenix 列出该区域中的聊天模型。
- {{label:settings.providerOllamaLocal}}：您的 Ollama 服务器地址。Home Assistant 会连接它，因此请使用 Home Assistant 主机可以访问的地址。普通 `http://` 流量不加密；请参阅[哪些数据会离开您的家](guide:topic.security#leaves-home)。
- {{label:settings.providerLocalOpenAI}}：您的 llama.cpp、vLLM、Bionic 或 LocalAI 服务器地址，例如 `http://host:8080/v1`。地址没有路径时，Phoenix 会加上 `/v1`。只有服务器需要时才填写 API 密钥。

大多数模型在您第一次使用时由 Bedrock 自动启用。如果某个模型提示它对您的账户不可用，请另选一个模型。只有 AWS 能授予模型的访问权限。

名称以区域组开头（例如 `us.` 或 `eu.`）的 Bedrock 模型通过跨区域推理配置文件运行。AWS 可能会在该组的任一区域处理它的请求。以 `global.` 开头时，可能是任一 AWS 商业区域。

如果 MiniMax 套餐密钥达到用量上限，该密钥会停止工作，Phoenix 不会重试。要继续使用，请在 MiniMax 控制台中开启自动使用额度，或改用按量付费的密钥。

对于 Microsoft Azure，GPT-5.6 或 GPT-6 部署的名称请以模型名称开头，例如 `gpt-6.2-sol`。Phoenix 按名称让这些模型改走 Responses API，因为 Azure 在 Chat Completions 上限制它们的工具调用。

## 编程方案 {#coding-plans}

Z.ai 的 Coding Plan、Xiaomi MiMo 的 Token Plan、Tencent Cloud TokenHub 的 Token Plan，以及阿里云的 Coding Plan 和 Token Plan 只供编程工具使用。它们的条款不允许在 Home Assistant 这类应用中使用，如果这样做，提供商可能会限制您的密钥的速率或将其封禁。

选择这些方案时 Phoenix 会给出警告。{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和 {{label:agentchat.title}} 请使用提供商的按量付费 API。

## 工具数量限制 {#tool-limits}

Groq、Mistral AI 和 Z.ai 每个请求最多接受 128 个工具。Phoenix 对 Gemini、Kimi、OpenRouter、Infron、Cloudflare Workers AI、Microsoft Azure、Amazon Bedrock 和本地 OpenAI 兼容服务器也采用同样的上限。

访问密钥的工具超过 128 个时，无论[{{label:settings.toolLoadingLabel}}](guide:window.settingsProviders#tool-loading)如何设置，Phoenix 都会为这些提供商分批加载工具。Home Assistant 自己的 Gemini 集成使用 Phoenix 的工具时，不受这个上限限制。

## 计费与 Token 限制 {#billing-limits}

Meta 按用量收费，因此添加密钥前，请先在 Meta 开发者账户中设置付款。Phoenix 不提供 Meta 的 Contributor 模型，这些模型会用您发送的内容进行训练。

Groq 的免费套餐限制每个模型每分钟接受的 Token 数，而单个 Phoenix 请求就超过了这个上限。Groq 会拒绝该请求，等待也无济于事。请使用 Groq 的付费套餐或其他提供商。

Cerebras 免费试用对 `gpt-oss-120b` 每分钟只允许 5 个请求，对 Inkling 2 Small 只允许 15 个。使用工具的回复每一步都会发送一个请求，因此可能中途达到上限。请使用 Cerebras 的付费方案或其他模型。

每个 Azure 部署都有自己的每分钟 Token 上限。之前的请求用完上限时，{{label:agentchat.title}} 最多等待一分钟。

单个 Phoenix 请求可能超过较低的上限（例如 20,000 个 Token），这时等待也无济于事。Phoenix 会立即停止并显示该部署的上限。请在 Foundry 中提高该部署的上限，或选择上限更高的部署。
