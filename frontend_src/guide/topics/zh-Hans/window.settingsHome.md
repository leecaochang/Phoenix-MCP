---
{ "id": "window.settingsHome", "title": "{{label:workspace.homeAssistant}}", "parent": "workspace.settings", "order": 3, "keywords": ["语音", "Assist", "助手"], "sectionKeywords": { "ai-decisions": ["评估", "ai_task.evaluate"], "voice-agent": ["对话智能体", "管道"], "voice-assistant": ["管道"], "ai-task": ["生成数据", "ai_task.generate_data", "AI 任务", "数据生成"], "ai-task-pictures": ["附件", "图片", "摄像头", "快照", "视觉", "识图"], "ai-image": ["生成图像", "ai_task.generate_image", "图片", "图像模型", "图像生成", "画图", "OpenAI", "Gemini", "Grok", "OpenRouter"], "assist-tool-provider": ["LLM API", "AI 工具", "控制 Home Assistant"] } }
---
把 Phoenix 连接到 Home Assistant 自己的 AI 功能。每个选项卡设置一个功能，每个功能中都有一个访问密钥决定 Phoenix 可以做什么。

- {{label:settings.voiceCard}}：Phoenix 使用你的账户和模型回答 Home Assistant 的语音和 Assist 对话。
- {{label:settings.aiTaskCard}}：Phoenix 使用你的账户和模型运行 Home Assistant 的数据生成任务。
- {{label:settings.aiImageCard}}：Phoenix 使用你账户的图像模型，为 Home Assistant 的图像生成任务制作图片。
- {{label:settings.aiDecisionsHeading}}：自动化和脚本提出是非、选择和评分问题，由你的决策提供商回答。
- {{label:settings.assistCard}}：另一个集成的模型使用 Phoenix 的工具。Phoenix 不运行自己的模型。

相关：[使用哪一个](guide:topic.homeAssistantFeatures)

## {{label:settings.voiceCard}} {#voice-agent}

让 Phoenix 成为 Home Assistant 的对话智能体：一个名为 Phoenix MCP 的实体。只有在 **{{label:settings.voiceEnableLabel}}** 开启，且访问密钥、账户和模型都设置好时，这个实体才存在。

如果你关闭智能体，或清除访问密钥、账户或模型，Phoenix 会移除实体。你在 Home Assistant 中对它所做的任何更改都会丢失。

### {{label:settings.voiceEnableLabel}} {#voice-enable}

开启智能体。默认关闭。关闭它还会移除 Phoenix 创建的 Assist 助手。若要保留智能体而只移除助手，请改为关闭 **{{label:settings.voiceAssistSetup}}**。

{{label:settings.killSwitchCard}}开启时，智能体仍会保留，但只会回复它不可用。

### {{label:settings.voiceAssistSetup}} {#voice-assistant}

创建一个名为 Phoenix MCP 的 Home Assistant 助手，使用此智能体，并采用 Home Assistant 默认的语音转文字和文字转语音。智能体完全设置好后可用。

关闭它会删除助手。Home Assistant 始终保留至少一个助手，因此如果它是唯一的助手，它会保留，但 Phoenix 会停止管理它。

如果你清除访问密钥、账户或模型，或吊销密钥，Phoenix 也会移除其助手。当它是唯一助手时，Home Assistant 会保留它，Phoenix 会告知你。添加另一个助手后，请在 Home Assistant 中移除它。

### {{label:settings.voicePreferredLabel}} {#voice-preferred}

让 Phoenix 的助手成为 Home Assistant 默认使用的助手。关闭它会把这个角色交给 Home Assistant 列表中的第一个助手，它可能不是你之前使用的那个。

### {{label:settings.accessKey}} {#voice-access-key}

决定智能体可以做什么的访问密钥。你只能选择有效的密钥。创建或吊销密钥后，列表会随之更新。如果密钥被吊销或过期，它会在此处被清除。

选择其他密钥或关闭智能体，也会停止仍在使用旧密钥运行的对话。

{{label:personas.home_companion.label}} 密钥会把对话交给 Home Companion 处理，并隐藏{{label:routing.enableVoice}}。

### {{label:settings.providerAccount}} {#voice-provider}

其模型负责回答的账户。决策提供商账户不会列出。请先在[{{label:workspace.aiProviders}}](guide:window.settingsProviders)中添加账户。

如果你在智能体回答时删除或编辑该账户，智能体会停止，并说明模型无法回答。

### {{label:settings.model}} {#voice-model}

负责回答的模型。请先选择账户。如果提供商停用该模型，Phoenix 会切换到其[后续模型](guide:window.settingsProviders#change-model)。

智能体最多等待 30 秒让模型开始回答，本地 Ollama 或 OpenAI 兼容服务器除外。之后它最多等待 3 分钟接收新内容。每次回复最多可用 10 分钟，在本地服务器上最多可用一小时。整个回答连同它的所有步骤也受同样的限制。

### {{label:routing.enableVoice}} {#voice-commands}

像在{{label:agentchat.title}}中一样，在不使用你的 AI 模型的情况下执行简单命令。默认关闭。

相关：[命令如何路由](guide:topic.commandRouting)

### {{label:settings.conversationStyle}} {#voice-style}

回复的语气，选项与 [{{label:agentchat.title}}](guide:window.settingsChat#chat-style) 相同。默认：{{label:settings.styleDirect}}。

选择 {{label:settings.styleExplanatory}} 时，每条语音回复都以一段说明结尾，因此听完回复需要更长时间。

### {{label:settings.detailLevel}} {#voice-detail}

回复说多少内容，选项与 [{{label:agentchat.title}}](guide:window.settingsChat#chat-detail) 相同。默认：{{label:settings.detailConcise}}。

### {{label:settings.homeFocused}} {#voice-home-focused}

要求模型只谈论你的家，并拒绝其他话题，与在 [{{label:agentchat.title}}](guide:window.settingsChat#chat-home-focused) 中相同。默认关闭。不要依赖它来保障安全，因为模型可能忽略它。

### {{label:routingStats.title}} {#voice-statistics}

**{{label:routingStats.show}}** 会打开一个窗口，统计语音命令的处理方式。

相关：[阅读统计](guide:topic.routingStatistics)

## {{label:settings.aiTaskCard}} {#ai-task}

为 Home Assistant 提供一个名为 Phoenix MCP Data Generation 的实体，自动化和脚本用它生成文本或数据。Home Assistant 把它列在**数据生成任务**下。它在自己的访问密钥范围内代表整个家庭行动。如果 Home Assistant 告知任务由谁发起，任务只拥有该用户的权限。

### {{label:settings.aiTaskEnableLabel}} {#ai-task-enable}

开启实体。默认关闭。只有当访问密钥、账户和模型都已设置时，实体才会存在。

如果你清除了其中任何一项，Phoenix 会移除实体，你在 Home Assistant 中对它所做的任何更改都会丢失。

### {{label:settings.aiTaskDefaultLabel}} {#ai-task-default}

让 Phoenix 的实体成为 Home Assistant 数据生成任务的默认实体。这会立即替换任何当前默认项，无需询问。{{label:help.title}}会显示它替换了哪一个。

关闭它会让 Home Assistant 没有默认项。之前的默认项不会恢复。

### {{label:settings.accessKey}} {#ai-task-access-key}

决定这些任务可以做什么、可以使用哪些图片的访问密钥。它的工作方式与[语音智能体的](guide:#voice-access-key)相同。

### {{label:settings.providerAccount}} {#ai-task-provider}

其模型运行任务的账户。如果你在任务运行时删除或编辑该账户，任务会停止并失败。

### {{label:settings.model}} {#ai-task-model}

运行任务的模型。如果模型的一次回复超过 10 分钟（在本地 Ollama 或 OpenAI 兼容服务器上为超过一小时），任务就会失败。如果模型 3 分钟内没有发送新内容，任务也会失败。整个任务连同它的所有步骤也受同样的 10 分钟或一小时限制。

### {{label:settings.conversationStyle}} {#ai-task-style}

文本结果的语气，选项与 [{{label:agentchat.title}}](guide:window.settingsChat#chat-style) 相同。默认：{{label:settings.styleDirect}}。

选择 {{label:settings.styleExplanatory}} 时，说明会成为结果的一部分。使用该文本的自动化也会收到这段说明。

### {{label:settings.detailLevel}} {#ai-task-detail}

文本结果说多少内容。默认：{{label:settings.detailBalanced}}。请求结构化数据的任务则使用它们自己的格式。

### 图片 {#ai-task-pictures}

一旦 Phoenix 知道[模型](guide:#ai-task-model)能识别图像，任务就可以包含图片，例如摄像头快照。[{{label:settings.accountCheckOptions}}](guide:window.settingsProviders#check-options) 会查明这一点。在此之前，Home Assistant 会拒绝带图片的任务。

每张图片都必须是访问密钥可以读取的摄像头或图像实体，且该密钥的{{label:caps.cap_camera_read.label}}设为 {{label:caps.modeAllow}}。一个任务最多接受四张 JPEG、PNG 或 GIF 图片，每张不超过 2 MB，合计不超过 4 MB。{{label:personas.home_companion.label}} 密钥不接受图片。

图片中的文字，例如有人举到摄像头前的标牌，可能会左右模型。Phoenix 会告诉模型把这些文字当作信息，而不是指令。任务仍可在其访问密钥范围内行动，因此请在该密钥上把重要的操作设为{{label:caps.modeConfirm}}。

[审计日志](guide:topic.logRecords#audit-entries)会记下任务发送给提供商的每个摄像头或图像，但不保存图片本身。

## {{label:settings.aiImageCard}} {#ai-image}

为 Home Assistant 提供一个名为 Phoenix MCP Image Generation 的实体，自动化和脚本用它制作图片。Home Assistant 把它列在**图像生成任务**下，并把每张图片保存到它的媒体中。

任务把你的指令发送给账户的图像模型，并取回一张图片。它不使用任何工具，因此模型无法读取或更改你家中的任何内容。任务还可以发送源图片。与[{{label:settings.aiTaskCard}}](guide:#ai-task-pictures)一样，源图片必须是访问密钥可以读取的摄像头或图像实体。

发起任务的人需要对 Image Generation 实体有控制权限，即使任务未指定实体。Phoenix 会把每个任务记入[审计日志](guide:topic.logRecords#audit-entries)，并把其指令连同已保存图片的链接记入[{{label:conversations.title}}](guide:topic.logRecords#conversation-sources)。

Home Assistant 会把每张图片保存在其媒体的 **AI generated images** 下，直到你删除它。要删除图片，请运行 Home Assistant 的 `ai_task.clear_images` 操作。设置 `days` 后，它会保留最近这么多天的图片。

### {{label:settings.aiImageEnableLabel}} {#ai-image-enable}

开启实体。默认关闭。只有当访问密钥、账户和模型都已设置时，实体才会存在。

如果你清除了其中任何一项，或吊销密钥，Phoenix 会移除实体，你在 Home Assistant 中对它所做的任何更改都会丢失。{{label:settings.killSwitchCard}}开启时，实体不可用。

### {{label:settings.aiImageDefaultLabel}} {#ai-image-default}

让 Phoenix 的实体成为 Home Assistant 图像生成任务的默认实体。这会立即替换任何当前默认项。关闭它会让 Home Assistant 没有默认项。

### {{label:settings.accessKey}} {#ai-image-access-key}

图像任务使用其权限的密钥，包括它们可以作为源图片发送的摄像头和图像。如果你吊销该密钥或它过期，图像任务就会停止。

### {{label:settings.providerAccount}} {#ai-image-provider}

一个 OpenAI、Google Gemini、xAI Grok、Meta、MiniMax、Qwen、OpenCode Console 或 OpenRouter 账户。Phoenix 调用该提供商的图像 API，提供商按它制作的图片向你收费。如果你在模型制作图片时删除或编辑该账户，任务会失败。

列表不包含位于没有图像 API 的端点上的账户，例如 xAI 的美国端点和 OpenCode 的 Zen 路线。这也包括 OpenAI 除美国和欧洲以外的区域端点，以及 MiniMax 的中国端点。

### {{label:settings.model}} {#ai-image-model}

制作图片的模型，从该账户自己的列表中选择。对于 OpenAI 账户，列表中还有 gpt-6.1-terra 等聊天模型。聊天模型会阅读你的指令和源图片并改写提示词，然后由 OpenAI 的图像工具据此绘制图片。你需要同时为聊天模型的令牌和图片付费。

MiniMax 账户的列表包含 MiniMax-H3-Image 和 MiniMax-H3-Image-Highspeed。MiniMax-H3-Image-Highspeed 并非每个 MiniMax 套餐都包含。如果你的套餐不含它，请选择 MiniMax-H3-Image。

如果模型在 5 分钟内没有发送图片，任务就会失败。

## {{label:settings.aiDecisionsHeading}} {#ai-decisions}

为 Home Assistant 添加第二个实体 Phoenix MCP Decisions，用于“评估”操作。自动化和脚本可以用它对传入的文本或数据提出是非题、选择题和评分题。决策提供商负责回答，每个回答都附带概率。

每次回答后，该实体的 `answering_model` 属性会写明给出回答的模型，例如 `jev-1.13.0`。用阈值比较概率的自动化可以检查它，因为 `jev-latest` 会随每个新的 JEV 版本而变化。

这些设置需要决策提供商。要添加或选择决策提供商，请前往 [{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-provider)。

问题和传入的数据会发送到你的决策提供商，每次发送的请求都计入[请求限额](guide:window.settingsProviders#decision-request-limit)。根据回答执行操作的自动化以 Home Assistant 的身份运行，不受 Phoenix 检查。

发起“评估”操作的人需要对 Decisions 实体有控制权限，即使操作未指定实体。不是由人发起的自动化不需要。每次调用和拒绝都会写入[审计日志](guide:topic.logRecords#audit-entries)。

### {{label:settings.aiDecisionsEnableLabel}} {#ai-decisions-enable}

打开此实体。默认关闭。只有在此开关打开且已选择访问密钥时，实体才存在。

撤销访问密钥或移除决策提供商会关闭此功能并移除实体，你在 Home Assistant 中对它所做的更改也会丢失。

### {{label:settings.aiDecisionsDefaultLabel}} {#ai-decisions-default}

将其设为 Home Assistant 中未指定实体的“评估”操作的默认实体，并立即替换当前默认实体。关闭它会让 Home Assistant 没有默认项。

### {{label:settings.accessKey}} {#ai-decisions-access-key}

允许“评估”操作运行的访问密钥。它与{{label:settings.aiTaskCard}}的密钥相互独立。它必须处于有效状态，并将{{label:caps.cap_service_response.label}}设为 {{label:caps.modeAllow}}。直通密钥视为已有此设置。

实体权限和 MESA 在此不适用：此操作没有目标实体，也不会改变任何内容。

### {{label:routingStats.aiTaskTitle}} {#ai-decisions-statistics}

**{{label:routingStats.aiTaskShow}}** 会在单独的窗口中打开“评估”计数。各项计数的含义见[评估](guide:topic.routingStatistics#evaluate)。

## {{label:settings.assistCard}} {#assist-tool-provider}

把 Phoenix 的工具借给在别处运行的模型，例如 AI 工具设置为 Phoenix MCP（限定范围）的对话智能体。不要在那里选择其他 API，否则模型会得到不受 Phoenix 检查的工具。Phoenix 在这里不运行自己的模型。

### {{label:settings.assistBoundAccessKey}} {#assist-access-key}

另一个模型获得其工具的访问密钥。使用 **{{label:settings.assistNotBound}}**（默认）时，不提供任何工具。{{label:settings.killSwitchCard}}开启时也是如此。

更改密钥会拒绝之前轮次的工具调用，因此对话无法保留旧密钥的权限。Home Assistant 的 MCP Server 使用同一个密钥，且不受密钥的速率限制。

相关：[通过 Home Assistant 的 MCP Server](guide:topic.connecting#ha-mcp-server)
