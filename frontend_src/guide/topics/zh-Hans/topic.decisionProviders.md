---
{ "id": "topic.decisionProviders", "title": "选择决策提供商", "parent": "window.settingsProviders", "order": 13, "keywords": ["决策模型", "快速路径", "简单命令"], "sectionKeywords": { "providers": ["TypeSafe", "JEV", "jev-preview", "OpenCode", "System One", "Gemini Decision", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "账户 ID", "谷歌", "OpenAI Decisions", "gpt-6-luna", "Microsoft-Decision-1", "Gemini Decision 2", "Clef 2", "Clef Omni", "jev-1.16.0", "Perplexity", "Decider", "pplx-decider", "Liquid", "d1.3", "NVIDIA", "Nemotron", "OpenRouter", "Local / System One", "本地 / System One", "Ollama", "llama.cpp", "OLLAMA_KEEP_ALIVE", "num_ctx", "num_batch"], "observe": ["观察", "未测试", "新模型", "校准"], "differences": ["后续消息", "对话", "数值", "亮度", "灯", "状态"] } }
---
决策提供商负责执行简单命令，这样您的主 AI 模型就不必处理。请添加它的账户，并在[{{label:routing.providerSection}}](guide:window.settingsProviders#decision-provider)中选择它。

## 提供商 {#providers}

从以下决策提供商中选择：

- Cloudflare：Workers AI 上的 Clef、Clef Flash、Clef 2 或 Clef Omni，使用您的 Cloudflare 账户 ID 和 API 令牌。
- Google：Gemini Decision 1 或 2，使用 Gemini API 密钥。
- Liquid：Liquid 的 d1 模型，例如 d1.3，使用 Liquid API 密钥。
- {{label:settings.providerLocalSystemOne}}：您自己服务器上的决策模型，例如 Ollama 或 llama.cpp。Ollama 请设置 `OLLAMA_KEEP_ALIVE` 保持模型加载，并把 `num_ctx` 调到 `16384`。对于 `d3` 模型，还要调高 `num_batch`。
- Microsoft：Azure AI Foundry 中的 Microsoft-Decision-1，使用资源的终结点和密钥。
- NVIDIA：Nemotron 3.5 Decision 或 Perplexity Decider 1.3，使用 NVIDIA API 密钥。
- OpenAI：OpenAI 的 gpt-6-luna 决策模型，使用 OpenAI API 密钥。
- OpenCode：JEV、Gemini Decision 或 GPT Luna Decision，使用 OpenCode Console API 密钥。
- OpenRouter：多家公司的决策模型，例如 Gemini Decision 2 或 Liquid d1.3，使用 OpenRouter API 密钥。
- Perplexity：Decider 1.3 或 Decider Flash 1.3，使用 Perplexity API 密钥。
- TypeSafe：TypeSafe 的 JEV 模型，使用 TypeSafe API 密钥。其 jev-preview 模型只观察。

## 只观察的模型 {#observe}

Phoenix 只用测试过的模型执行命令。其他模型仍会回答“评估”操作和 {{label:settings.healthLabel}}。句子匹配未识别的命令会交给您的主 AI 模型。

测试过的模型通过任何提供它的提供商都能执行命令。免费版本（例如名称以 `:free` 结尾的 OpenRouter 模型）只观察，因为免费服务可能保留您发送的内容。

以下模型只观察：

- Nemotron 3.5 Decision、Clef Omni 和 Decider Flash 1.3
- d1.3 以外的 Liquid 模型
- Phoenix 尚未测试的 OpenRouter 模型，以及所有免费版本
- 比 Microsoft-Decision-1 更新的模型的 Microsoft 部署

模型的较新版本对答案的信心可能更高或更低。切换版本后，请重新检查[{{label:routing.decisionThreshold}}](guide:window.settingsProviders#decision-threshold)。

## 后续消息和数值 {#differences}

大多数执行命令的模型也会处理依赖对话内容的后续消息。以下模型只处理首条消息：Microsoft-Decision-1、Liquid d1.3、Clef 2，以及您按版本选择的 JEV 1.14 或 1.16。

使用 {{label:settings.providerLocalSystemOne}} 时，只有 `clef` 模型处理后续消息。它能处理句子匹配可以识别的后续消息，以及用“它”代替设备名称的后续消息。其他后续消息会交给您的主 AI 模型。

{{label:settings.providerLocalSystemOne}} 和只处理首条消息的模型只会打开或关闭灯，或读取您说出名称的设备的状态。其他所有命令，例如带数值的命令，都会交给您的主 AI 模型。

相关：[后续消息](guide:topic.commandRouting#follow-ups)
