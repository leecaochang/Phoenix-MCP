---
{ "id": "window.settingsChat", "title": "{{label:settings.agentcliCard}}", "parent": "workspace.settings", "order": 2, "keywords": ["聊天"], "sectionKeywords": { "chat-global": ["Shift+A", "快捷键", "键盘"], "chat-memory": ["历史", "记忆", "上下文"], "chat-steps": ["步骤", "工具调用"], "chat-style": ["语气", "风格"] } }
---
{{label:agentchat.title}}（Phoenix 自己的聊天窗口）的设置。请在聊天窗口本身选择访问密钥、账户和模型。

## {{label:routing.enableChat}} {#chat-commands}

在不使用您的 AI 模型的情况下执行简单命令，例如开灯。Phoenix 使用 Home Assistant 自己的句子匹配，适用于所有已安装的语音助手语言。默认关闭。

如果正在使用决策提供商，它会处理句子匹配遗漏的命令。其他所有内容照常交给您的 AI 模型。

这不适用于 {{label:personas.home_companion.label}} 密钥、健康模式的聊天，也不适用于非纯文本消息。

相关：[{{label:routing.providerSection}}](guide:window.settingsProviders#decision-provider)、[命令如何路由](guide:topic.commandRouting)

## {{label:settings.agentcliGlobalLabel}} {#chat-global}

让 {{label:agentchat.title}} 可以在任何 Home Assistant 页面打开，而不只是此面板。按 Shift+A 显示或隐藏它。默认开启。

Shift+A 需要您的 Home Assistant 个人资料中开启键盘快捷键。在此面板中，即使该设置关闭，Shift+A 仍然有效。

更改会在页面下次完整加载时生效。{{label:settings.killSwitchCard}}会在所有地方关闭 {{label:agentchat.title}}。

## {{label:settings.agentcliMemoryLabel}} {#chat-memory}

Phoenix 随每条新消息发送的较早对话量，以字符计：0 到 960,000（默认 200,000）。您的新消息也计入其中。

工具结果同样计入，而且通常占比最大。Phoenix 会整体丢弃较早的轮次，从最早的开始。设为 0 时，它不发送较早的轮次。

基本拉丁字符以外的字符（例如中文）每个按六个计算。

更多记忆会给模型更多上下文，但每条消息的费用也更高。上下文窗口较小的模型（例如在本地运行的模型）需要更低的值。

相关：[长消息](guide:window.agentChat#memory-warning)

## {{label:settings.agentcliStepsLabel}} {#chat-steps}

模型针对一条消息可以执行的最大工具步骤数：3 到 100（默认 20）。修复格式错误工具调用所用的步骤也计入。在 {{label:agentchat.title}} 中，您批准或拒绝请求后，计数会重新开始。

达到限制时，{{label:agentchat.title}} 会询问是否继续。{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}使用相同的限制，但会直接停止，不询问。

## {{label:settings.conversationStyle}} {#chat-style}

回复的语气。这只改变措辞，不改变 Phoenix 的行为。默认是 {{label:settings.styleDirect}}。

| 风格 | 效果 | 示例 |
|---|---|---|
| {{label:settings.styleDirect}} | 先给结果，没有问候语或结束语。 | 厨房灯已打开。 |
| {{label:settings.styleWarm}} | 直接对您说话，回应您的请求，并以一句友好的话结尾。 | 都办好了，我已经帮您打开厨房灯。祝您晚上愉快！ |
| {{label:settings.styleCalmGuide}} | 用简单的词语和编号步骤。解释术语，并说明接下来会发生什么。 | 厨房灯现在开着。如果想再关掉，直接告诉我就行。 |
| {{label:settings.styleLively}} | 轻快，用词生动，在无关紧要时来一句俏皮话。 | 灯亮啦！厨房正式开张营业。 |
| {{label:settings.styleTechnical}} | 实体 ID、动作名称、属性和单位。 | light.kitchen：通过 light.turn_on 从 off 变为 on，brightness 255。 |
| {{label:settings.styleExplanatory}} | 完成任务后，说明其中的原理，以及您如何自己操作。 | 厨房灯已打开。工作原理：我对厨房区域的两盏灯运行了 light.turn_on。 |

{{label:settings.styleEnglishOnly}} 下的风格会扮演一个角色，例如 {{label:settings.stylePirate}}、{{label:settings.styleNoirDetective}} 或 {{label:settings.styleStarshipComputer}}。无论详细程度如何，角色都会在整条回复中保持腔调。角色只适用于英语。用其他语言回复时，会改用 {{label:settings.styleDirect}}。

遇到失败、审批、安全问题和破坏性操作时，每种风格都不开玩笑，也不用角色腔调。数字、名称以及某件事是否已发生，都保持准确。

选择 {{label:settings.detailConcise}} 时，回复最多三句短句，因此风格主要体现在用词上。回复与风格的贴合程度也取决于您的 AI 模型。

## {{label:settings.detailLevel}} {#chat-detail}

回复说多少内容：{{label:settings.detailConcise}}（默认）、{{label:settings.detailBalanced}} 或 {{label:settings.detailDetailed}}。

## {{label:settings.homeFocused}} {#chat-home-focused}

要求模型只谈论您的家，并拒绝其他话题。默认关闭。

这是偏好，不是安全控制：模型是被要求，而不是被强制。它的访问密钥决定它实际能做什么。

相关：[{{label:shell.tabAccessKeys}}](guide:workspace.accessKeys)

## {{label:routingStats.title}} {#chat-statistics}

**{{label:routingStats.show}}** 会打开一个窗口，统计 {{label:agentchat.title}} 的消息如何处理：由句子匹配、决策提供商还是您的 AI 模型。

相关：[阅读统计](guide:topic.routingStatistics)
