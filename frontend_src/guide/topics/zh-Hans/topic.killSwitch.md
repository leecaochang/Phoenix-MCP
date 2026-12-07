---
{ "id": "topic.killSwitch", "title": "紧急停止开关会停止什么", "parent": "window.settingsSafety", "order": 1, "keywords": ["紧急", "停止", "禁用", "503", "恐慌"] }
---
紧急停止开关会切断 AI 通过 Phoenix 接触你家的所有途径。它不会撤销已经发生的操作。

## 什么会停止 {#stops}

- 通过 MCP 连接的外部应用会被拒绝。已在运行的请求会在下一次检查时停止。
- {{label:agentchat.title}} 会关闭，开关开启期间你无法再次打开它。
- 正在运行的 Agent Chat、语音智能体或{{label:settings.aiTaskCard}}对话不会再向其 AI 模型发送任何内容。仍在接收中的语音智能体或{{label:settings.aiTaskCard}}回复会在一秒内停止。
- {{label:settings.voiceCard}}只会回复它不可用。
- Phoenix MCP Data Generation 和 Phoenix MCP Image Generation 实体会变为不可用。
- Assist 工具提供商不再提供任何工具。
- 批准等待中的请求会改为取消它。配置恢复审核是例外：它仍会运行。
- 通过 OAuth 登录的应用会暂停，且任何应用都无法发起新的登录。开关关闭后，已批准的登录会恢复工作。
- 开放中的登录时段和等待批准的登录会被丢弃，因此正在登录的应用之后需要重新开始。
- Phoenix 会取消正在运行的健康扫描，结束所有健康检查访问，并取消仍在等待批准的健康修复。
- 在健康检查中，你无法开始扫描，也无法开启或延长健康检查访问。使用 **{{label:health.toolAsk}}**、重新检查发现、将修复加入审批队列也都不可用。
- 更新的发行说明不会显示。你仍然可以查看和忘记{{label:health.placesTitle}}。
- 健康检查不会进行任何外部查询，你的决策提供商也不会审查任何待处理的更新。

## 什么继续工作 {#keeps}

此面板继续工作，以便你查看发生了什么并重新关闭开关。你仍然可以在{{label:shell.tabChanges}}中还原更改、编辑 MESA 策略，以及查看并移除已登录到某个密钥的应用。{{label:settings.injectLabel}}也会继续工作。

在健康工作区中，你仍然可以阅读上次的结果、忽略发现、更改[{{label:health.scopeTitle}}](guide:window.healthScope)和健康检查设置，以及清除结果。

## 重启之后 {#restart}

如果 Home Assistant 启动时开关处于开启状态，只要关闭开关，外部应用和 {{label:agentchat.title}} 就会恢复工作，无需再次重启。

相关：[紧急停止开关](guide:window.settingsSafety#kill-switch)
