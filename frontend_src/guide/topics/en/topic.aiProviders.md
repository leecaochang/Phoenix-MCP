---
{ "id": "topic.aiProviders", "title": "AI Provider Requirements", "parent": "window.settingsProviders", "order": 10, "keywords": ["API key", "account", "model", "LLM"], "sectionKeywords": { "provider-kinds": ["Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "offline", "local model", "region", "cross-Region", "inference profile", "data residency", "base URL"], "coding-plans": ["Coding Plan", "Token Plan", "coding tools", "terms", "blocked"], "tool-limits": ["128 tools", "too many tools"], "billing-limits": ["price", "pricing", "billing", "free tier", "tokens per minute", "rate limit", "Contributor"] }, "covers": ["frontend_src/components/ProviderAddForm.tsx", "custom_components/phoenix_mcp/provider_constants.py"] }
---
Before you [add a provider account](guide:window.settingsProviders#provider-add), check what the provider asks for and which of its limits affect Phoenix.

## What each provider asks for {#provider-kinds}

Many providers need only an API key. Others need different or extra details, such as a region or an address:

- OpenAI, Kimi, and MiniMax: the region your key was issued for. MiniMax's {{label:settings.agentcliRegionUs}} region takes only pay-as-you-go keys and offers only MiniMax-M4 and MiniMax-M4-Highspeed.
- OpenRouter: the region. The {{label:settings.agentcliRegionEu}} and {{label:settings.agentcliRegionUs}} regions need a Business or Enterprise plan and keep each request in that region. A model that isn't offered there fails.
- Grok and Mistral AI: the endpoint to use. A regional endpoint costs more and might not offer every model.
- Xiaomi MiMo: pay as you go, or your Token Plan region.
- Tencent Cloud TokenHub: the site that issued your key. A key works only on that site.
- OpenCode: the Console or Zen route. Add each key on one route only.
- Z.ai: Standard API, Coding Plan, or China. You can add the same key once for each of these choices.
- {{label:settings.providerQwen}}: the API key and your workspace's base URL, which is a public HTTPS address.
- Cloudflare Workers AI: your Cloudflare account ID and an API token with Workers AI permissions. Phoenix lists only models marked for tool use. The free plan has a small daily allowance, and some models need the Workers Paid plan.
- Microsoft Azure: your resource's endpoint and one of its keys. The project endpoint from Foundry works too. Deploy a model in Foundry first: Phoenix lists your chat model deployments by their names.
- Amazon Bedrock: a long-term Bedrock API key and the AWS Region to use it in (default us-east-1). A short-term key lasts at most 12 hours. Phoenix lists the chat models in that Region.
- {{label:settings.providerOllamaLocal}}: your Ollama server's address. Home Assistant connects to it, so use an address the Home Assistant host can reach. Plain `http://` traffic isn't encrypted. See [What leaves your home](guide:topic.security#leaves-home).
- {{label:settings.providerLocalOpenAI}}: the address of your llama.cpp, vLLM, Bionic, or LocalAI server, such as `http://host:8080/v1`. Phoenix adds `/v1` to an address without a path. Add an API key only if your server needs one.

Bedrock turns on most models the first time you use them. If a model says it isn't available for your account, select another model. Only AWS can grant access to a model.

A Bedrock model whose name starts with a Region group, such as `us.` or `eu.`, runs through a cross-Region profile. AWS might process its requests in any Region of that group. AWS might process requests to a `global.` model in any commercial AWS Region.

If a MiniMax plan key reaches its usage limit, the key stops working and Phoenix doesn't retry. To keep going, turn on automatic credit use in MiniMax's console, or use a pay-as-you-go key.

For Microsoft Azure, start the name of a GPT-5.6 or GPT-6 deployment with its model name, for example `gpt-6.2-sol`. Phoenix uses the name to send these models through the Responses API, because Azure restricts their tool calls on Chat Completions.

## Coding plans {#coding-plans}

Z.ai's Coding Plan, Xiaomi MiMo's Token Plan, Tencent Cloud TokenHub's Token Plan, and Alibaba Cloud's Coding Plan and Token Plan are for coding tools only. Their terms don't allow use in an app such as Home Assistant, and the provider might slow down or block your key if you do.

Phoenix warns when you choose one of these plans. For the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, and {{label:agentchat.title}}, use the provider's pay-as-you-go API.

## Tool limits {#tool-limits}

Groq, Mistral AI, and Z.ai accept at most 128 tools per request. Phoenix applies the same limit to Gemini, Kimi, OpenRouter, Infron, Cloudflare Workers AI, Microsoft Azure, Amazon Bedrock, and a local OpenAI-compatible server.

If the access key has more than 128 tools, Phoenix loads them in parts for these providers, whatever the [{{label:settings.toolLoadingLabel}}](guide:window.settingsProviders#tool-loading) setting. The limit doesn't apply when Home Assistant's own Gemini integration uses Phoenix's tools.

## Billing and token limits {#billing-limits}

Meta charges for what you use, so set up billing in your Meta developer account before you add the key. Phoenix doesn't offer Meta's Contributor models, which train on what you send.

On Groq's free tier, each model allows fewer tokens per minute than one Phoenix request uses. Groq refuses the request, and waiting doesn't help. Use a paid Groq tier or another provider.

The Cerebras Free Trial allows only 5 requests per minute for `gpt-oss-120b` and 15 for Inkling 2 Small. A reply that uses tools sends one request for each step, so it can hit the limit partway through. Use a paid Cerebras plan or another model.

Each Azure deployment has its own limit on tokens per minute. When earlier requests use up that limit, {{label:agentchat.title}} waits up to a minute.

If a single Phoenix request exceeds a low limit, such as 20,000 tokens per minute, waiting doesn't help. Phoenix stops straight away and shows the deployment's limit. Raise the deployment's limit in Foundry, or choose a deployment with a higher limit.
