---
{ "id": "window.settingsProviders", "title": "{{label:workspace.aiProviders}}", "parent": "workspace.settings", "order": 1, "keywords": ["API 密钥", "模型", "LLM", "账户", "额度", "TypeSafe", "JEV", "Clef", "Gemini Decision"], "sectionKeywords": { "provider-add": ["新账户", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通义千问", "千问", "阿里云百炼", "百炼", "智谱", "月之暗面", "腾讯云", "小米", "谷歌", "离线", "本地模型", "价格", "计费", "免费套餐", "每分钟 Token"], "decision-threshold": ["阈值", "置信度", "概率", "0.90"], "decision-provider": ["TypeSafe", "JEV", "快速路径", "OpenCode", "Cloudflare"], "tool-loading": ["load_tools", "延迟加载", "工具搜索", "Token", "工具太多", "上下文"] } }
---
添加 Phoenix 使用的 AI 提供商账户。每个账户需要 API 密钥，或者对于本地模型，需要服务器地址。

{{label:shell.agentChat}}、{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}各使用其中一个账户，并搭配您选择的模型。它们会把对话和工具结果发送给该提供商。{{label:settings.aiImageCard}}也使用一个账户，搭配该账户的图像模型。它只把任务的指令和所有源图片发送给提供商。

{{label:settings.healthLabel}}也使用一个账户，并把它的发现发送给该提供商进行审阅。

相关：[哪些数据会离开您的家](guide:topic.security#leaves-home)

## 账户 {#provider-accounts}

列出每个账户及其提供商和默认模型。选择一个账户以显示其选项，再次选择则隐藏它们。

如果账户有问题，例如提供商不再提供某个模型，其选项中会显示警告。

### {{label:settings.accountChangeModel}} {#change-model}

从提供商提供的模型中选择。无法使用工具的模型会灰显，因为 Phoenix 需要工具来执行操作。

**{{label:settings.agentcliModelAuto}}** 使用适合智能体工作的当前模型。如果您自己选择模型，Phoenix 会一直保留它，直到提供商停用它，然后切换到替代模型。如果没有替代模型，Phoenix 会保留已停用的模型并显示警告。请另选一个模型。

当 **{{label:settings.agentcliVerifyOptions}}** 启用时，保存时还会检查模型支持哪些选项。这可能会消耗少量 API 额度。

相关：[Phoenix 如何选择模型](guide:topic.modelChoice)

### {{label:settings.accountRefreshModels}} {#refresh-models}

重新加载提供商的模型列表。这不消耗 Token。在本地 Ollama 服务器上，Phoenix 还会分别询问每个模型的信息。

### {{label:settings.accountCheckOptions}} {#check-options}

通过发送几个非常简短的请求，查明模型支持哪些思考级别以及是否能读取图像。

这可能会消耗少量 API 额度，因此 Phoenix 会先询问。将指针悬停在按钮上可查看上次运行的时间。

Microsoft Azure、Amazon Bedrock、Infron、NVIDIA NIM、OpenCode 和 Tencent Cloud TokenHub 的模型在检测之前不显示思考级别。在 {{label:shell.agentChat}} 的下拉菜单中选择这样的模型时，{{label:shell.agentChat}} 会直接检测一次，不再询问。

### 移除账户 {#remove-account}

移除账户会删除其存储的密钥。您需要先就地确认。

如果{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}或{{label:settings.aiImageCard}}使用了该账户，它们会失去它。Phoenix 还会移除为它们创建的语音助手和实体。如果该语音助手是唯一的一个，Home Assistant 会保留它。

相关：[{{label:settings.voiceCard}}](guide:window.settingsHome#voice-agent)、[{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task)、[{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)

### {{label:settings.toolLoadingLabel}} {#tool-loading}

设置 {{label:shell.agentChat}}、{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}是一次全部还是分批把访问密钥的工具发送给此账户的模型。

**{{label:settings.toolLoadingAuto}}**（默认）在访问密钥的工具很多或体量很大，或者工具数量超过提供商接受的上限时，分批加载工具。否则，Phoenix 会一次发送所有工具。

**{{label:settings.toolLoadingAlways}}** 无论工具多少都分批加载。**{{label:settings.toolLoadingNever}}** 每次都发送全部工具，除非密钥的工具数量超过[提供商接受的上限](guide:topic.aiProviders#tool-limits)。

{{label:personas.home_companion.label}} 密钥不受{{label:settings.toolLoadingLabel}}设置影响。

相关：[分批加载工具](guide:topic.toolLoading)

## 添加账户 {#provider-add}

1. 选择工具栏上的 **{{label:settings.addAccount}}** 以显示提供商。
2. 选择一个提供商并填写其字段。选择 **{{label:settings.showSecret}}** 可检查您粘贴的 API 密钥。
3. 选择 **{{label:settings.agentcliValidate}}**。这会向提供商核实详细信息，但暂时不保存任何内容。
4. 选择一个模型，或保留 **{{label:settings.agentcliModelAuto}}**，然后选择 **{{label:settings.agentcliDone}}**。

如果验证后更改了字段，请再次验证。Phoenix 会在保存账户前再检查一次详细信息。

大多数提供商只需要 API 密钥，有些还会询问区域、方案、地址或账户 ID。有些方案和免费套餐无法与 Phoenix 配合使用。

相关：[AI 提供商要求](guide:topic.aiProviders)

## {{label:settings.catalogChecks}} {#catalog-checks}

Phoenix 会按计划重新读取每个 AI 提供商账户的模型列表。这能让列表保持最新，使 **{{label:settings.agentcliModelAuto}}** 可以切换到更新的模型。

### {{label:settings.providerChecksLabel}} {#provider-checks}

重新读取早于 **{{label:settings.providerChecksHoursLabel}}** 所设时段的模型列表。这不消耗 Token。默认开启。

禁用时，Phoenix 仍会在需要时读取列表：新账户、提供商报告缺少模型，以及您切换到 **{{label:settings.agentcliModelAuto}}** 时。

### {{label:settings.providerChecksHoursLabel}} {#provider-checks-hours}

模型列表超过这个时间后，Phoenix 会重新读取它：6 到 720 小时（默认 24）。时间越短，越早发现新模型。

## {{label:routing.providerSection}} {#decision-provider}

决策提供商是一个小型快速模型，负责执行简单命令，这样您的主 AI 模型就不必处理。它节省完整模型轮次的费用和等待时间。

它与 **{{label:routing.enableChat}}** 和 **{{label:routing.enableVoice}}** 配合使用。Phoenix 会先尝试 Home Assistant 自己的句子匹配，决策提供商处理句子匹配遗漏的命令。

决策提供商来自 Cloudflare、Google、Liquid、Microsoft、NVIDIA、OpenAI、OpenCode、OpenRouter、Perplexity 和 TypeSafe，也可以在您自己的服务器上运行。[选择决策提供商](guide:topic.decisionProviders)列出了每个提供商及其所需信息。

为每个要使用的提供商添加一个账户。如果运行本地服务器，请为每个模型各添加一个账户。Phoenix 同一时间只使用一个决策提供商。

决策账户与同一家公司的任何 AI 提供商账户相互独立。如果您已在 AI 提供商账户中使用该密钥，请在此再次添加。

要使用某个决策提供商，请在 **{{label:routing.providerSection}}** 顶部的列表中选择其账户。新账户一经添加，Phoenix 也会选择它。如果只想依靠句子匹配，请选择 **{{label:routing.noProvider}}**。

表格列出每个账户及其模型。选择某个账户所在的行，即可更改其模型、设置其阈值或移除它。再次选择该行则隐藏这些选项。

移除正在使用的账户后，Phoenix 将没有决策提供商。命令会回退到句子匹配，{{label:settings.aiDecisionsHeading}}会禁用。

决策提供商还可以为自动化和脚本回答 Home Assistant 的“评估”动作，请参阅[{{label:settings.aiDecisionsHeading}}](guide:window.settingsHome#ai-decisions)。

健康检查也会用它读取待安装更新的发行说明。如果没有健康模型，或该模型没有给出可用的审阅结果，决策提供商会改为判断健康检查的发现。这些请求同样计入[每小时决策请求上限](guide:#decision-request-limit)。

相关：[命令如何路由](guide:topic.commandRouting)

### {{label:routing.decisionThreshold}} {#decision-threshold}

决策提供商只有在至少达到这个确定程度时才执行命令，否则会把命令交给您的主 AI 模型。范围 0.70 到 1.00。每个账户各自保存阈值，选择账户即可显示。

在您设置之前，阈值随账户的模型而定。Phoenix 测试过的模型从适合它的值开始，无论由哪个提供商提供。其他模型从 0.90 开始，账户选项中会注明尚未测试。

阈值越低，决策提供商自己处理的命令越多，转给您的主 AI 模型的命令越少。这也可能让更多错误通过，具体取决于模型。

决策提供商会对照对话检查后续命令。无论阈值是多少，这项检查始终至少需要 0.90，但决策提供商选择设备和操作时，仍然使用该阈值。

## {{label:routing.connectionSettings}} {#decision-connection}

这些限制在使用决策提供商时适用。

### {{label:routing.decisionBudget}} {#decision-timeout}

Phoenix 等待决策提供商的时间，从 250 到 30,000 毫秒（默认 5,000）。如果提示超时，请求会照常交给您的主 AI 模型。本地服务器如果要先加载模型，所需时间可能超过默认值，请求就会超时。

### {{label:routing.requestLimit}} {#decision-request-limit}

Phoenix 每小时可以发送的最大决策请求数。设为 0（默认）表示不限制。每次使用决策提供商都会增加计数，包括失败的请求。

达到限制后，命令会交给您的主 AI 模型，直到该小时结束。
