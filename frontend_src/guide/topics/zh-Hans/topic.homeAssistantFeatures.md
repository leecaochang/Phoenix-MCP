---
{ "id": "topic.homeAssistantFeatures", "title": "语音智能体、数据生成或语音助手工具提供商", "parent": "window.settingsHome", "order": 2, "keywords": ["对话代理", "Assist", "LLM API", "AI 工具", "控制 Home Assistant", "设备控制", "哪个模型"], "sectionKeywords": { "time-limits": ["超时", "等待", "太慢", "本地服务器"] } }
---
Phoenix 可以通过三种方式与 Home Assistant 的 AI 功能协作。区别在于由谁的模型来回答，以及访问密钥控制什么。

## {{label:settings.voiceCard}} {#voice-agent}

Phoenix 使用您的账户和模型，自己回答 Home Assistant 对话。它能做什么受其访问密钥以及说话者权限的限制。

如果您希望语音和语音助手由 Phoenix 自己的模型和工具支持，请使用{{label:settings.voiceCard}}。

回复在 8,000 个字符处停止，并说明已被截断。语音助手显示相同的文本。

在{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}中，如果模型的一次回复要求超过 64 个操作，这些操作都不会运行。

## {{label:settings.aiTaskCard}} {#ai-task}

Phoenix 使用您的账户和模型，为自动化和脚本运行 Home Assistant 的数据生成任务。它在自己的访问密钥范围内代表整个家庭行动。如果 Home Assistant 告知任务由谁发起，任务只拥有该用户的权限。

该用户需要对 Phoenix MCP Data Generation 实体有控制权限，即使任务未指定实体。不是由人发起的自动化不需要。

Phoenix 还可以使用您的决策提供商，为自动化和脚本回答 Home Assistant 的“评估”动作。

相关：[决策](guide:window.settingsHome#ai-decisions)

## 时间限制 {#time-limits}

{{label:settings.voiceCard}}最多等待 30 秒让模型开始回答。本地 Ollama 或 OpenAI 兼容服务器最多有 15 分钟开始回答，因为它可能需要先加载模型。之后，{{label:settings.voiceCard}}最多等待 3 分钟接收新内容。

{{label:settings.voiceCard}}的每次回复最多可用 10 分钟，在本地服务器上最多可用一小时。整个回答连同它的所有步骤也受同样的限制。

如果{{label:settings.aiTaskCard}}的模型 3 分钟内没有发送新内容，任务就会失败。如果一次回复或整个任务连同它的所有步骤超过 10 分钟，任务也会失败。在本地 Ollama 或 OpenAI 兼容服务器上，这个限制为一小时，模型最多有 15 分钟开始回答。

如果{{label:settings.aiImageCard}}的模型在 5 分钟内没有发送图片，任务就会失败。

## {{label:settings.assistCard}} {#assist-tool-provider}

由另一个集成的模型回答，Phoenix 只把工具借给它。绑定的访问密钥决定该模型获得哪些工具，发起请求的 Home Assistant 用户会进一步限制它们。Phoenix 在这里不运行模型，也不使用您的额度。

如果想让您正在使用的对话代理在 Phoenix 的控制下访问您的家，请使用{{label:settings.assistCard}}。

在该代理的 **AI 工具**设置中，只选择 **Phoenix MCP (scoped)**，不要选其他。

Home Assistant 自带的**设备控制**和 **Home Assistant** 选项不经过 Phoenix。如果同时选择它们，模型会得到绕过密钥、审批、护栏和审计日志的工具。**Home Assistant** 选项能触及的最多：所有实体和动作、模板、日志和配置。

Home Assistant 无法把摄像头或图像实体的图像传给该代理的模型。Phoenix 会告诉模型，这张图像没有送到它那里。

如果密钥能在支持附件的 AI 任务实体上运行 `ai_task.generate_data`，Phoenix 还会向该代理的模型建议这个动作。要让 Phoenix 提出这个建议，密钥还需要把 [{{label:caps.cap_service_response.label}}](guide:window.capabilities#service-response) 设为**{{label:caps.modeAllow}}**。

AI 任务实体的模型描述图像，因此图像会发送给该模型的提供商。Phoenix 会请该代理的模型告诉用户，这段描述出自另一个模型。

一次对话会保留开始时的工具。对密钥指引或权限的修改会随下一次工具调用送达模型。如果模型调用已失去的工具，Phoenix 会立即拒绝，但新增的工具需要开始新的对话。

相关：[{{label:workspace.homeAssistant}}](guide:window.settingsHome)
