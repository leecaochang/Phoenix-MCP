---
{ "id": "topic.healthAgentChat", "title": "{{label:agentchat.title}} 的健康模式", "parent": "workspace.health", "order": 9, "keywords": ["健康模式", "健康检查智能体", "询问智能体", "聊天"], "sectionKeywords": { "connection": ["账户", "模型", "健康检查模型", "连接行"], "leaving": ["离开", "重新加载", "取消修复", "新对话"], "answers": ["计划", "已排队的修复", "风格", "详细程度", "批准", "拒绝"] } }
---
在[健康工作区](guide:workspace.health)中选择 **{{label:health.toolAsk}}**，即可把发现交给 {{label:agentchat.title}} 中的健康检查智能体，每次都会开始新的对话。它使用你的[健康检查访问](guide:window.healthSummary#access)而不是所选的访问密钥，并使用[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model)中设置的模型。

相关：[{{label:agentchat.title}}](guide:window.agentChat#health)

## 健康模式下的连接 {#connection}

健康模式下，连接行会显示 {{label:agentchat.healthCheckup}}，以及智能体使用的账户和模型。如果你在连接字段中更改账户或模型，[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) 设置也会随之更改。

## 离开健康模式 {#leaving}

选择 **{{label:agentchat.healthLeave}}** 时，Phoenix 会取消本次对话中仍在等待你决定的修复，因为已没有智能体能回应你的决定。离开不会结束你的健康检查访问，之前通过 {{label:health.toolAsk}} 排队的修复会继续等待，直到有人作出决定或访问结束。

在你离开或健康检查访问结束之前，重新加载页面后聊天会保持健康模式和原来的对话。访问权限结束或被替换后，聊天会返回普通模式并开始新的对话。

重新加载页面后，或其他标签页做出更改后，{{label:agentchat.title}} 会先核对你的访问权限以及健康检查账户和模型，然后才发送内容。如果无法核对，它会保留对话，并告诉你什么都没有发送。

## 智能体如何回答 {#answers}

在健康模式下，智能体会用平实的语言说明。它使用“{{label:settings.styleDirect}}”风格和“{{label:settings.detailBalanced}}”详细程度，不受你在 [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style) 中的选择影响。

在健康模式下，智能体不会等待你对大多数修复的决定。它把一次回答中的修复一起排队，组成[一个计划](guide:window.review#health-plan)。这些修复会在{{label:shell.tabApprovals}}中等待，直到你作出决定或离开健康模式。从不加入计划的修复（例如固件更新）与其他[聊天中的审批](guide:window.agentChat#approvals)一样处理。

你批准或拒绝已排队的修复后，智能体会在聊天中回复你的决定。
