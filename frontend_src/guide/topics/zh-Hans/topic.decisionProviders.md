---
{ "id": "topic.decisionProviders", "title": "选择决策提供商", "parent": "window.settingsProviders", "order": 13, "keywords": ["决策模型", "快速路径", "简单命令"], "sectionKeywords": { "providers": ["TypeSafe", "JEV", "jev-preview", "OpenCode", "System One", "Gemini Decision", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "账户 ID", "谷歌", "OpenAI Decisions", "gpt-6-luna", "Microsoft-Decision-1", "Local / System One", "本地 / System One", "Ollama", "llama.cpp", "OLLAMA_KEEP_ALIVE", "num_ctx", "num_batch"], "differences": ["后续消息", "对话", "数值", "亮度", "灯", "状态"] } }
---
决策提供商负责执行简单命令，这样您的主 AI 模型就不必处理。请添加它的账户，并在[{{label:routing.providerSection}}](guide:window.settingsProviders#decision-provider)中选择它。

## 提供商 {#providers}

从以下决策提供商中选择：

- Cloudflare / Clef：Workers AI 上的 Clef 或 Clef Flash，使用您的 Cloudflare 账户 ID 和 API 令牌。
- Google / Gemini Decision：Google 的 Gemini Decision 模型，使用 Gemini API 密钥。
- {{label:settings.providerLocalSystemOne}}：您自己服务器上的决策模型，例如 Ollama 或 llama.cpp。Ollama 请设置 `OLLAMA_KEEP_ALIVE` 保持模型加载，并把 `num_ctx` 调到 `16384`。对于 `d3` 模型，还要调高 `num_batch`。
- Microsoft / Decision：Azure AI Foundry 中的 Microsoft-Decision-1，使用资源的终结点和密钥。
- OpenAI / Decisions：OpenAI 的 gpt-6-luna 决策模型，使用 OpenAI API 密钥。
- OpenCode / System One：JEV、Gemini Decision 或 GPT Luna Decision，使用 OpenCode Console API 密钥。
- TypeSafe / JEV：TypeSafe 的 JEV 模型，使用 TypeSafe API 密钥。其 jev-preview 模型只观察，从不执行命令。

## 后续消息和数值 {#differences}

除 Microsoft / Decision 外，所有决策提供商也会处理依赖对话内容的后续消息。使用 {{label:settings.providerLocalSystemOne}} 时，只有 `clef` 模型会处理。它能处理句子匹配可以识别的后续消息，以及用“它”代替设备名称的后续消息。其他后续消息会交给您的主 AI 模型。

{{label:settings.providerLocalSystemOne}} 和 Microsoft / Decision 只会打开或关闭灯，或读取您说出名称的设备的状态。其他所有命令，例如带数值的命令，都会交给您的主 AI 模型。

相关：[后续消息](guide:topic.commandRouting#follow-ups)
