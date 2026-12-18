---
{ "id": "topic.homeAssistantPictures", "title": "Home Assistant 任务中的图片", "parent": "window.settingsHome", "order": 4, "keywords": ["图片", "图像", "摄像头", "AI 任务"], "sectionKeywords": { "source-pictures": ["附件", "快照", "视觉", "识图", "JPEG", "PNG", "GIF", "提示注入"], "image-tasks": ["生成图像", "画图", "ai_task.generate_image", "ai_task.clear_images", "AI generated images", "媒体"], "image-models": ["图像模型", "OpenAI", "MiniMax", "xAI", "OpenCode", "端点", "区域"] } }
---
{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}任务可以把摄像头和图像实体的图片发送给 AI 提供商。{{label:settings.aiImageCard}}任务还会制作新图片。

## 任务发送的图片 {#source-pictures}

每张图片都必须是访问密钥可以读取的摄像头或图像实体，且该密钥的{{label:caps.cap_camera_read.label}}设为 {{label:caps.modeAllow}}。同一密钥最近用 `ai_task.generate_image` 制作的图片也可以。一个任务最多接受四张 JPEG、PNG 或 GIF 图片，每张不超过 2 MiB，合计不超过 4 MiB。

{{label:personas.home_companion.label}} 密钥不接受任何图片，包括它自己制作的图片。

在{{label:settings.aiTaskCard}}任务中，图片中的文字，例如有人举到摄像头前的标牌，可能会左右模型。Phoenix 会告诉模型把这些文字当作信息，而不是指令。任务仍可在其访问密钥范围内行动，因此请在该密钥上把重要的操作设为{{label:caps.modeConfirm}}。

[审计日志](guide:topic.logRecords#audit-entries)会记下任务发送给提供商的每个摄像头或图像，但不保存图片本身。

相关：[{{label:settings.aiTaskCard}}的图片](guide:window.settingsHome#ai-task-pictures)

## 图像生成任务 {#image-tasks}

{{label:settings.aiImageCard}}任务把您的指令和任何源图片发送给账户的图像模型，模型返回一张图片。它得不到 Phoenix 的任何工具，因此模型无法读取或更改您家中的任何内容。

发起任务的人需要对 Image Generation 实体有控制权限，即使任务未指定实体。Phoenix 会把每个任务记入[审计日志](guide:topic.logRecords#audit-entries)。如果[{{label:conversations.title}}](guide:topic.logRecords#conversation-sources)已开启，它会保留任务的指令，并附上已保存图片的链接。

Home Assistant 会把每张图片保存在其媒体的 **AI generated images** 下，直到您删除它。要删除图片，请运行 Home Assistant 的 `ai_task.clear_images` 动作。设置 `days` 后，它只保留最近这么多天的图片。

## 图像提供商和模型 {#image-models}

{{label:settings.providerAccount}}列表不包含位于没有图像 API 的端点上的账户。它们是 xAI 的{{label:settings.agentcliRegionUs}}端点、OpenCode 的 Zen 路由，以及 MiniMax 的{{label:settings.agentcliRegionChina}}和{{label:settings.agentcliRegionUs}}端点。

该列表也不包含 OpenAI 除{{label:settings.agentcliRegionUs}}和{{label:settings.agentcliRegionEu}}以外的区域端点，因为 OpenAI 在这些端点只向获批的项目提供图像。在{{label:settings.agentcliRegionEu}}端点上，模型列表不包含 GPT Image 2.6 模型，因为 OpenAI 只在美国运行它们。

模型列表不包含需要源图片的模型，也不包含提供商已停用的模型。如果您附加的源图片超过模型能接受的数量，Phoenix 会在调用提供商之前停止任务。

对于 OpenAI 账户，模型列表中还有 gpt-6.1-terra 等聊天模型。聊天模型会阅读您的指令和源图片并改写提示词，然后由 OpenAI 的图像工具据此绘制图片。您需要同时为聊天模型的 Token 和图片付费。

MiniMax 账户的列表包含 MiniMax-H3-Image 和 MiniMax-H3-Image-Highspeed。MiniMax-H3-Image-Highspeed 并非每个 MiniMax 套餐都包含。如果您的套餐不含它，请选择 MiniMax-H3-Image。

相关：[{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)
