---
{ "id": "window.settingsProviders", "title": "{{label:workspace.aiProviders}}", "parent": "workspace.settings", "order": 1, "keywords": ["API 密钥", "模型", "LLM", "账户", "额度", "TypeSafe", "JEV", "Clef", "Gemini Decision"], "sectionKeywords": { "provider-add": ["新账户", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通义千问", "千问", "阿里云百炼", "百炼", "智谱", "月之暗面", "腾讯云", "小米", "谷歌", "离线", "本地模型", "价格", "计费"], "decision-threshold": ["threshold", "confidence", "probability", "0.90"], "decision-provider": ["TypeSafe", "JEV", "快速路径", "OpenCode", "System One", "Gemini Decision", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "账户 ID", "谷歌", "OpenAI Decisions", "gpt-6-luna", "Local / System One", "llama.cpp", "OLLAMA_KEEP_ALIVE", "本地 / System One"], "tool-loading": ["load_tools", "延迟加载", "工具搜索", "token", "工具太多", "上下文"] } }
---
添加 Phoenix 使用的 AI 账户。每个账户需要 API 密钥，或者对于本地模型，需要服务器地址。

{{label:shell.agentChat}}、{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}各使用其中一个账户，并搭配你选择的模型。它们会把对话和工具结果发送给该提供商。{{label:settings.aiImageCard}}也使用一个账户，搭配该账户的图像模型。它只把任务的指令和所有源图片发送给提供商。

相关：[哪些数据会离开你的家](guide:topic.security#leaves-home)

## 账户 {#provider-accounts}

列出每个账户及其提供商和默认模型。选择一个账户以显示其选项，再次选择则隐藏它们。

如果账户有问题，例如提供商不再提供某个模型，其选项中会显示警告。

### {{label:settings.accountChangeModel}} {#change-model}

从提供商提供的模型中选择。无法使用工具的模型会灰显，因为 Phoenix 需要工具来执行操作。

**{{label:settings.agentcliModelAuto}}** 使用适合代理工作的当前模型，跳过预览版和已宣布停用的模型。如果你自己选择模型，Phoenix 会一直保留它，直到提供商停用它。

之后会切换到提供商指定的后续模型。没有的话，切换到同系列中最新的模型，再没有就切换到同一档次中最新的模型，例如另一个 Haiku 模型。

如果都没有，Phoenix 会保留已停用的模型并显示警告，请另选一个模型。

名称以 `:free` 结尾的模型只会切换到另一个免费模型。在本地 Ollama 服务器上，Phoenix 只在同一系列内切换，**{{label:settings.agentcliModelAuto}}** 也从不选择云端模型。

Google 仍列出一些较旧的 Gemini 模型，但由较新的模型代为回答，并按较新模型的价格计费。账户选项和模型列表会写出实际回答的模型。**{{label:settings.agentcliModelAuto}}** 会跳过这些模型。

当 **{{label:settings.agentcliVerifyOptions}}** 开启时，保存时还会检查模型支持哪些选项。这会消耗少量 API 额度。

### {{label:settings.accountRefreshModels}} {#refresh-models}

重新加载提供商的模型列表。这不消耗 token。在本地 Ollama 服务器上，Phoenix 会逐个询问每个模型。

### {{label:settings.accountCheckOptions}} {#check-options}

通过发送几个非常简短的请求，查明模型支持哪些思考级别以及是否能读取图像。

这会消耗少量额度，因此 Phoenix 会先询问。将指针悬停在按钮上可查看上次运行的时间。

Microsoft Azure、Amazon Bedrock、Infron、NVIDIA NIM、OpenCode 和 Tencent Cloud TokenHub 的模型在检测之前不显示思考级别。在 Agent Chat 的下拉菜单中选择这样的模型时，Agent Chat 会直接检测一次，不再询问。

### 移除账户 {#remove-account}

移除账户会删除其存储的密钥。你需要先就地确认。

如果语音智能体、{{label:settings.aiTaskCard}}或{{label:settings.aiImageCard}}使用了该账户，它们会失去它，Phoenix 会移除为它们创建的 Assist 助手和实体。如果该助手是唯一的一个，Home Assistant 会保留它。

相关：[语音智能体](guide:window.settingsHome#voice-agent)、[{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task)、[{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)

### {{label:settings.toolLoadingLabel}} {#tool-loading}

决定 Agent Chat、语音智能体和{{label:settings.aiTaskCard}}如何把访问密钥的工具交给此账户的模型。

**{{label:settings.toolLoadingAuto}}**（默认）只发送一小组常用工具，其余工具按组列出。请求需要时，模型会加载更多工具。访问密钥的工具很多或体量很大，或者工具数量超过提供商接受的上限时，Phoenix 才这样做；否则会一次发送所有工具。

分批加载让每个请求发送的 token 少得多，结果相同。请求需要尚未加载的工具时，会多一步。语音智能体一开始就带有设备控制工具，因此语音命令不用等这一步。

**{{label:settings.toolLoadingAlways}}** 无论工具多少都分批加载。**{{label:settings.toolLoadingNever}}** 总是发送全部工具，但[只接受 128 个工具的提供商](guide:topic.aiProviders#tool-limits)除外。

分批加载工具不会给模型更多权限，Phoenix 照常检查每次调用。{{label:personas.home_companion.label}} 密钥不受{{label:settings.toolLoadingLabel}}设置影响。

## 添加账户 {#provider-add}

1. 选择工具栏上的 **{{label:settings.addAccount}}** 以显示提供商。
2. 选择一个提供商并填写其字段。选择 **{{label:settings.showSecret}}** 可检查你粘贴的 API 密钥。
3. 选择 **{{label:settings.agentcliValidate}}**。这会向提供商核实详细信息，但暂时不保存任何内容。
4. 选择一个模型，或保留 **{{label:settings.agentcliModelAuto}}**，然后选择 **{{label:settings.agentcliDone}}**。

如果验证后更改了字段，请再次验证。Phoenix 会在保存账户前再检查一次详细信息。

大多数提供商只需要 API 密钥，有些还会询问区域、方案、地址或账户 ID。有些方案和免费套餐无法与 Phoenix 配合使用。

相关：[AI 提供商要求](guide:topic.aiProviders)

## {{label:settings.catalogChecks}} {#catalog-checks}

Phoenix 会按计划重新读取每个 AI 账户的模型列表。这能让列表保持最新，使 **{{label:settings.agentcliModelAuto}}** 可以切换到更新的模型。

### {{label:settings.providerChecksLabel}} {#provider-checks}

重新读取早于 **{{label:settings.providerChecksHoursLabel}}** 所设时段的模型列表。这不消耗 token。默认开启。

关闭时，Phoenix 仍会在需要时读取列表：新账户、提供商报告缺少模型，以及你切换到 **{{label:settings.agentcliModelAuto}}** 时。

### {{label:settings.providerChecksHoursLabel}} {#provider-checks-hours}

模型列表超过这个时间后，Phoenix 会重新读取它：6 到 720 小时（默认 24）。时间越短，越早发现新模型。

## {{label:routing.providerSection}} {#decision-provider}

决策提供商是一个小型快速模型，负责执行简单命令，这样你的主 AI 模型就不必处理。它节省完整模型轮次的费用和等待时间。

它与 **{{label:routing.enableChat}}** 和 **{{label:routing.enableVoice}}** 配合使用。Phoenix 会先尝试 Home Assistant 自己的句子匹配，决策提供商处理句子匹配遗漏的命令。

从以下决策提供商中选择：

- Cloudflare / Clef：Workers AI 上的 Clef 或 Clef Flash，使用你的 Cloudflare 账户 ID 和 API 令牌。
- Google / Gemini Decision：Google 的 Gemini Decision 模型，使用 Gemini API 密钥。
- {{label:settings.providerLocalSystemOne}}：你自己服务器上的决策模型，例如 Ollama 或 llama.cpp。Ollama 请设置 `OLLAMA_KEEP_ALIVE` 保持模型加载，并把 `num_ctx` 调到 `16384`。`d3` 的 `num_batch` 也一样。
- Microsoft / Decision：Azure AI Foundry 中的 Microsoft-Decision-1，使用资源的终结点和密钥。
- OpenAI / Decisions：OpenAI 的 gpt-6-luna 决策模型，使用 OpenAI API 密钥。
- OpenCode / System One：JEV、Gemini Decision 或 GPT Luna Decision，使用 OpenCode Console API 密钥。
- TypeSafe / JEV：TypeSafe 的 JEV 模型，使用 TypeSafe API 密钥。其 jev-preview 模型只观察，从不执行命令。

添加一个账户并选择其模型。同一时间只能使用一个决策提供商。每个账户的名称旁会显示其模型。一台本地服务器可以有多个账户，每个模型一个。

决策账户与同一家公司的任何 AI 提供商账户相互独立。如果你已经在 AI 提供商中使用该密钥，也必须在此再次添加。

除 Microsoft / Decision 外，所有决策提供商也会处理依赖对话内容的后续消息。使用 {{label:settings.providerLocalSystemOne}} 时，只有 clef 模型会处理。参见[后续消息](guide:topic.commandRouting#follow-ups)。{{label:settings.providerLocalSystemOne}} 和 Microsoft / Decision 还会把带数值的命令（例如亮度）交给你的 AI 模型。

要使用它，请选择其账户。选择 **{{label:routing.noProvider}}** 可停止使用它；命令随后只依赖句子匹配。

选择一个账户会显示更改其模型、设置其阈值或移除它的选项。再次选择则隐藏。

移除正在使用的账户后，Phoenix 将没有决策提供商。命令会回退到句子匹配，{{label:settings.aiDecisionsHeading}}会关闭。

决策提供商还可以为自动化和脚本回答 Home Assistant 的“评估”操作，请参阅[{{label:settings.aiDecisionsHeading}}](guide:window.settingsHome#ai-decisions)。

健康检查也会用它读取待处理更新的发行说明。如果没有健康模型，或该模型没有给出可用的审核结果，决策提供商会改为判断健康检查的发现。这些请求同样计入[每小时决策请求上限](guide:#decision-request-limit)。

相关：[命令如何路由](guide:topic.commandRouting)

### {{label:routing.decisionThreshold}} {#decision-threshold}

决策提供商只有在至少达到这个确定程度时才执行命令，否则会把命令交给你的主 AI 模型。范围 0.70 到 1.00（默认 0.90）。每个账户各自保存阈值，选择账户即可显示。

阈值越低，决策提供商自己处理的命令越多，转给你的主 AI 模型的命令越少。这也可能让更多错误通过，具体取决于模型。

决策提供商会先对照对话检查后续消息：这条消息是否是真正的请求、之前的指示是否排除了它，以及“它”指的是什么。无论阈值是多少，这项检查始终至少需要 0.90。

决策提供商选择设备和操作时，仍然使用该阈值。

## {{label:routing.connectionSettings}} {#decision-connection}

这些限制在使用决策提供商时适用。

### {{label:routing.decisionBudget}} {#decision-timeout}

Phoenix 等待决策提供商的时间，从 250 到 30,000 毫秒（默认 5,000）。如果提示超时，请求会照常交给你的主 AI 模型。

### {{label:routing.requestLimit}} {#decision-request-limit}

Phoenix 每小时可以发送的最大决策请求数。设为 0（默认）表示不限制。每次使用决策提供商都会增加计数，包括失败的请求。

达到限制后，命令会交给你的主 AI 模型，直到该小时结束。
