---
{ "id": "window.logDetails", "title": "{{label:workspace.logDetails}}", "parent": "workspace.logs", "order": 3, "keywords": ["条目", "记录", "负载", "转录"], "sectionKeywords": { "step": ["上一个", "下一个", "查看对话", "请求 ID"], "audit-entry": ["负载", "请求 ID", "参数"], "conversation": ["轮次", "复制", "原始数据", "技术细节", "工具结果"] } }
---
您在[{{label:shell.tabAudit}}](guide:window.auditLog)或[{{label:conversations.title}}](guide:window.conversationLog)中选择的记录，完整显示。

## 在记录间切换 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 会按日志当前显示的顺序移动。它们也会到达之后才出现的条目，并在您重新排序日志时跟随新的顺序。

当审计条目的请求属于某个对话时，这两个按钮旁边会出现 **{{label:audit.viewConversation}}**。选择它即可在此窗口中打开该对话。如果[{{label:conversations.title}}](guide:window.conversationLog)已经加载了该对话的行，Phoenix 也会在那里高亮显示该行。

## 审计条目 {#audit-entry}

您会看到条目的各项字段，包括其{{label:audit.rowRequestId}}。工具调用还会显示其{{label:audit.rowPayload}}：工具的名称和参数，其中密码、令牌、密钥以及警报和门锁的密码会被隐藏。过长的负载会被截断。选择{{label:audit.rowPayload}}框中的 **{{label:conversations.copy}}**，可复制保存时的负载。

对于您在面板中的更改，{{label:audit.rowPayload}}显示[您更改了什么](guide:topic.logRecords#admin-entries)。

如果访问密钥此后被重命名，它的旧名称会显示在当前名称后的括号中。

应用通过 OAuth 登录发出的请求会显示{{label:audit.rowOAuthApp}}：先是应用自称的名称，然后是它登录时使用的地址。只有地址经过核实，请以地址为准。

由 Phoenix 的 AI 模型发出的请求会显示其{{label:conversations.providerLabel}}和{{label:conversations.modelLabel}}。这类请求来自 {{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:personas.home_companion.label}} 和决策提供商。如果请求曾等待审批，记录审批结果的条目也会显示同一个模型。

## 对话 {#conversation}

标题会概括对话：来自哪里、何时，以及包含多少轮次、工具调用和更改。其后是各个轮次，最早的在前，每次 25 个。

每个轮次显示询问的内容、每次工具调用及其结果、带更改前后内容的更改，以及回复。长文本会被折叠。**{{label:conversations.copy}}** 会复制一段文本。

**{{label:conversations.details}}** 和 **{{label:conversations.technical}}** 会以易读的布局显示记录，崩溃转储或日志消息会保留换行。在这两个视图中，**{{label:conversations.copy}}** 会按保存时的样子复制记录。
