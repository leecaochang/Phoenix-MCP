---
{ "id": "window.settingsHome", "title": "{{label:workspace.homeAssistant}}", "parent": "workspace.settings", "order": 3, "keywords": ["语音", "Assist", "助手"], "sectionKeywords": { "ai-decisions": ["评估", "ai_task.evaluate"], "voice-agent": ["对话代理", "管道"], "voice-assistant": ["管道"], "ai-task": ["生成数据", "ai_task.generate_data", "AI 任务", "数据生成"], "ai-task-pictures": ["附件", "图片", "摄像头", "快照", "视觉", "识图"], "ai-image": ["生成图像", "ai_task.generate_image", "图片", "图像模型", "图像生成", "画图", "OpenAI", "Gemini", "Grok", "OpenRouter"], "assist-tool-provider": ["LLM API", "AI 工具", "控制 Home Assistant"] } }
---
把 Phoenix 连接到 Home Assistant 自己的 AI 功能。每个选项卡设置一个功能，每个功能中都有一个访问密钥决定 Phoenix 可以做什么。

- {{label:settings.voiceCard}}：Phoenix 使用您的账户和模型回答 Home Assistant 的语音和语音助手对话。
- {{label:settings.aiTaskCard}}：Phoenix 使用您的账户和模型运行 Home Assistant 的数据生成任务。
- {{label:settings.aiImageCard}}：Phoenix 使用您账户的图像模型，为 Home Assistant 的图像生成任务制作图片。
- {{label:settings.aiDecisionsHeading}}：自动化和脚本提出是非、选择和评分问题，由您的决策提供商回答。
- {{label:settings.assistCard}}：另一个集成的模型使用 Phoenix 的工具。Phoenix 不运行自己的模型。

相关：[使用哪一个](guide:topic.homeAssistantFeatures)

## {{label:settings.voiceCard}} {#voice-agent}

让 Phoenix 成为 Home Assistant 的对话代理：一个名为 Phoenix MCP 的实体。只有在{{label:settings.voiceCard}}启用，且访问密钥、账户和模型都设置好时，这个实体才存在。

如果您禁用智能体，或清除访问密钥、账户或模型，Phoenix 会移除实体。您在 Home Assistant 中对它所做的任何更改都会丢失。

如果 Phoenix 询问您指的是哪个设备，或 AI 模型的回复以问题结尾，语音卫星会继续聆听，您无需唤醒词即可回答。如果请求正在等待批准，语音卫星不会继续聆听。

### {{label:settings.voiceEnableLabel}} {#voice-enable}

将智能体添加到 Home Assistant。默认关闭。禁用它还会移除 Phoenix 创建的语音助手，除非它是 Home Assistant 唯一的助手。若要保留智能体而只移除助手，请改为禁用 **{{label:settings.voiceAssistSetup}}**。

{{label:settings.killSwitchCard}}开启时，智能体仍会保留，但只会回复它不可用。

### {{label:settings.voiceAssistSetup}} {#voice-assistant}

创建一个名为 Phoenix MCP 的语音助手，使用此智能体，并采用 Home Assistant 默认的语音转文字和文字转语音。智能体完全设置好后可用。

禁用它会删除助手。Home Assistant 始终保留至少一个助手，因此如果它是唯一的助手，它会保留，但 Phoenix 会停止管理它。

如果您清除访问密钥、账户或模型，或吊销密钥，Phoenix 也会移除其助手。当它是唯一助手时，Home Assistant 会保留它，Phoenix 不会显示通知。添加另一个助手后，请在 Home Assistant 中移除它。

### {{label:settings.voicePreferredLabel}} {#voice-preferred}

让 Phoenix 的助手成为 Home Assistant 默认使用的助手。禁用它会把这个角色交给 Home Assistant 列表中的第一个助手，它可能不是您之前使用的那个。

### {{label:settings.accessKey}} {#voice-access-key}

决定智能体可以做什么的访问密钥。您只能选择有效的密钥。创建或吊销密钥后，列表会随之更新。如果密钥被吊销或过期，它会在此处被清除。

选择其他密钥或禁用智能体，也会停止仍在使用旧密钥运行的对话。

{{label:personas.home_companion.label}} 密钥会把对话交给 {{label:personas.home_companion.label}} 处理，并隐藏{{label:routing.enableVoice}}。

### {{label:settings.providerAccount}} {#voice-provider}

其模型负责回答的账户。决策提供商账户不会列出。请先在[{{label:workspace.aiProviders}}](guide:window.settingsProviders)中添加账户。

如果您在智能体回答时删除或编辑该账户，智能体会停止，并说明模型无法回答。

### {{label:settings.model}} {#voice-model}

负责回答的模型。请先选择账户。如果提供商停用该模型，Phoenix 会切换到其[后续模型](guide:window.settingsProviders#change-model)（如果有）。

相关：[时间限制](guide:topic.homeAssistantFeatures#time-limits)

### {{label:routing.enableVoice}} {#voice-commands}

像在{{label:agentchat.title}}中一样，在不使用您的 AI 模型的情况下执行简单命令。默认关闭。

相关：[命令如何路由](guide:topic.commandRouting)

### {{label:settings.conversationStyle}} {#voice-style}

回复的语气，选项与 [{{label:agentchat.title}}](guide:window.settingsChat#chat-style) 相同。默认：{{label:settings.styleDirect}}。

选择 {{label:settings.styleExplanatory}} 时，每条语音回复都以一段说明结尾，因此听完回复需要更长时间。

### {{label:settings.detailLevel}} {#voice-detail}

回复说多少内容，选项与 [{{label:agentchat.title}}](guide:window.settingsChat#chat-detail) 相同。默认：{{label:settings.detailConcise}}。

### {{label:settings.homeFocused}} {#voice-home-focused}

要求模型只谈论您的家，并拒绝其他话题，与在 [{{label:agentchat.title}}](guide:window.settingsChat#chat-home-focused) 中相同。默认关闭。不要依赖它来保障安全，因为模型可能忽略它。

### {{label:routingStats.title}} {#voice-statistics}

**{{label:routingStats.show}}** 会打开一个窗口，统计语音命令的处理方式。

相关：[阅读统计](guide:topic.routingStatistics)

## {{label:settings.aiTaskCard}} {#ai-task}

为 Home Assistant 提供一个名为 Phoenix MCP Data Generation 的实体，自动化和脚本用它生成文本或数据。Home Assistant 把它列在**数据生成任务**下。它在自己的访问密钥范围内代表整个家庭行动。如果 Home Assistant 告知任务由谁发起，任务只拥有该用户的权限。

### {{label:settings.aiTaskEnableLabel}} {#ai-task-enable}

将实体添加到 Home Assistant。默认关闭。只有当访问密钥、账户和模型都已设置时，实体才会存在。

如果您清除了其中任何一项，Phoenix 会移除实体，您在 Home Assistant 中对它所做的任何更改都会丢失。

### {{label:settings.aiTaskDefaultLabel}} {#ai-task-default}

让 Phoenix 的实体成为 Home Assistant 数据生成任务的默认实体。这会立即替换任何当前默认项，不会先询问您。Phoenix 会显示一条消息，写明它替换了哪个默认项。

禁用它会让 Home Assistant 没有默认项。之前的默认项不会恢复。

### {{label:settings.accessKey}} {#ai-task-access-key}

决定这些任务可以做什么、可以使用哪些图片的访问密钥。它的工作方式与[{{label:settings.voiceCard}}的密钥](guide:#voice-access-key)相同。

### {{label:settings.providerAccount}} {#ai-task-provider}

其模型运行任务的账户。如果您在任务运行时删除或编辑该账户，任务会停止并失败。

### {{label:settings.model}} {#ai-task-model}

运行任务的模型。

相关：[时间限制](guide:topic.homeAssistantFeatures#time-limits)

### {{label:settings.conversationStyle}} {#ai-task-style}

文本结果的语气，选项与 [{{label:agentchat.title}}](guide:window.settingsChat#chat-style) 相同。默认：{{label:settings.styleDirect}}。

选择 {{label:settings.styleExplanatory}} 时，说明会成为结果的一部分。使用该文本的自动化也会收到这段说明。

### {{label:settings.detailLevel}} {#ai-task-detail}

文本结果说多少内容。默认：{{label:settings.detailBalanced}}。请求结构化数据的任务则使用它们自己的格式。

### 图片 {#ai-task-pictures}

一旦 Phoenix 知道[模型](guide:#ai-task-model)能识别图像，任务就可以包含图片，例如摄像头快照。[{{label:settings.accountCheckOptions}}](guide:window.settingsProviders#check-options) 会查明这一点。在此之前，Home Assistant 会拒绝带图片的任务。

每张图片都必须是访问密钥可以读取的摄像头或图像实体，且该密钥的{{label:caps.cap_camera_read.label}}设为 {{label:caps.modeAllow}}。同一密钥最近用 `ai_task.generate_image` 制作的图片也可以。

相关：[任务发送的图片](guide:topic.homeAssistantPictures#source-pictures)

## {{label:settings.aiImageCard}} {#ai-image}

为 Home Assistant 提供一个名为 Phoenix MCP Image Generation 的实体，自动化和脚本用它制作图片。Home Assistant 把它列在**图像生成任务**下，并把每张图片保存到它的媒体中。

任务把您的指令和任何源图片发送给账户的图像模型，模型返回一张图片。

相关：[图像生成任务](guide:topic.homeAssistantPictures#image-tasks)

### {{label:settings.aiImageEnableLabel}} {#ai-image-enable}

将实体添加到 Home Assistant。默认关闭。只有当访问密钥、账户和模型都已设置时，实体才会存在。

如果您清除了其中任何一项，或吊销密钥，Phoenix 会移除实体，您在 Home Assistant 中对它所做的任何更改都会丢失。{{label:settings.killSwitchCard}}开启时，实体不可用。

### {{label:settings.aiImageDefaultLabel}} {#ai-image-default}

让 Phoenix 的实体成为 Home Assistant 图像生成任务的默认实体。这会立即替换任何当前默认项。禁用它会让 Home Assistant 没有默认项。

### {{label:settings.accessKey}} {#ai-image-access-key}

图像任务使用其权限的密钥，包括它们可以作为源图片发送的摄像头和图像。如果您吊销该密钥或它过期，图像任务就会停止。

### {{label:settings.providerAccount}} {#ai-image-provider}

一个 OpenAI、Google Gemini、xAI Grok、Meta、MiniMax、Qwen、OpenCode Console 或 OpenRouter 账户。Phoenix 调用该提供商的图像 API，提供商按它制作的图片向您收费。如果您在模型制作图片时删除或编辑该账户，任务会失败。

列表不包含位于没有图像 API 的端点上的账户。

相关：[图像提供商和模型](guide:topic.homeAssistantPictures#image-models)

### {{label:settings.model}} {#ai-image-model}

制作图片的模型，从该账户自己的列表中选择。

相关：[图像提供商和模型](guide:topic.homeAssistantPictures#image-models)、[时间限制](guide:topic.homeAssistantFeatures#time-limits)

## {{label:settings.aiDecisionsHeading}} {#ai-decisions}

为 Home Assistant 提供一个名为 Phoenix MCP Decisions 的实体，用于“评估”动作。自动化和脚本可以用它对传入的文本或数据提出是非题、选择题和评分题。决策提供商负责回答，每个回答都附带概率。

每次回答后，该实体的 `answering_model` 属性会写明给出回答的模型，例如 `jev-1.14.0`。用阈值比较概率的自动化可以检查它，因为 `jev-latest` 会随每个新的 JEV 版本而变化。

这些设置需要决策提供商。要添加或选择决策提供商，请前往 [{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-provider)。

问题和传入的数据会发送到您的决策提供商，每次发送的请求都计入[请求限额](guide:window.settingsProviders#decision-request-limit)。根据回答执行动作的自动化以 Home Assistant 的身份运行，不受 Phoenix 检查。

发起“评估”动作的人需要对 Decisions 实体有控制权限，即使动作未指定实体。不是由人发起的自动化不需要。每次调用和拒绝都会写入[审计日志](guide:topic.logRecords#audit-entries)。

### {{label:settings.aiDecisionsEnableLabel}} {#ai-decisions-enable}

将实体添加到 Home Assistant。默认关闭。只有在此开关启用且已选择访问密钥时，实体才存在。

吊销访问密钥或移除决策提供商会禁用此功能并移除实体，您在 Home Assistant 中对它所做的更改也会丢失。

### {{label:settings.aiDecisionsDefaultLabel}} {#ai-decisions-default}

将其设为 Home Assistant 中未指定实体的“评估”动作的默认实体，并立即替换当前默认实体。禁用它会让 Home Assistant 没有默认项。

### {{label:settings.accessKey}} {#ai-decisions-access-key}

允许“评估”动作运行的访问密钥。它与{{label:settings.aiTaskCard}}的密钥相互独立。它必须处于有效状态，并将{{label:caps.cap_service_response.label}}设为 {{label:caps.modeAllow}}。直通密钥视为已有此设置。

此密钥的实体权限不适用于“评估”动作，护栏也不适用，因为该动作不会读取或更改您家中的任何内容。

### {{label:routingStats.aiTaskTitle}} {#ai-decisions-statistics}

**{{label:routingStats.aiTaskShow}}** 会在单独的窗口中打开“评估”计数。各项计数的含义见[评估](guide:topic.routingStatistics#evaluate)。

## {{label:settings.assistCard}} {#assist-tool-provider}

把 Phoenix 的工具借给在别处运行的模型，例如 **AI 工具**设置为 **Phoenix MCP (scoped)** 的对话代理。不要在那里选择其他选项，否则模型会得到不受 Phoenix 检查的工具。Phoenix 在这里不运行自己的模型。

### {{label:settings.assistBoundAccessKey}} {#assist-access-key}

另一个模型获得其工具的访问密钥。使用 **{{label:settings.assistNotBound}}**（默认）时，不提供任何工具。{{label:settings.killSwitchCard}}开启时也是如此。

如果您更改密钥，Phoenix 会拒绝之前轮次的工具调用，因此对话无法保留旧密钥的权限。Home Assistant 的 Model Context Protocol 集成也使用此密钥，但密钥的速率限制不适用于该集成。

相关：[通过 Home Assistant 的 Model Context Protocol 集成](guide:topic.connecting#ha-mcp-server)
