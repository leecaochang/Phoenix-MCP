---
{ "id": "topic.logRecords", "title": "日志记录的内容", "parent": "workspace.logs", "order": 10, "keywords": ["审计", "历史", "保留", "隐私", "隐去"], "sectionKeywords": { "audit-entries": ["工具调用", "管理", "审批", "护栏"], "admin-entries": ["旧值", "新值", "更改", "omitted", "创建", "删除"], "not-audited": ["缺失", "401", "未授权"], "outcomes": ["已允许", "已拒绝访问", "速率受限", "待审批", "无效请求", "未找到", "未实现", "已取消", "结果未知"], "audit-keeping": ["保留", "存储", "磁盘", "清除"], "conversation-sources": ["Agent Chat", "语音", "AI 任务", "数据生成", "图像生成", "语音助手", "Assist", "MCP 客户端", "Home Companion", "健康检查"], "conversation-contents": ["工具结果", "提供商", "模型", "机密", "代码"], "conversation-keeping": ["保留", "存储", "限制"], "linked": ["请求 ID", "审批 ID"] } }
---
Phoenix 保留两种日志。审计日志是操作及其结果的简短记录。启用{{label:conversations.title}}后，它会保留智能体说过和做过的事情。

## 什么构成审计条目 {#audit-entries}

- 智能体操作：来自 MCP 客户端、{{label:shell.agentChat}}、{{label:settings.voiceCard}}、语音助手、{{label:settings.aiTaskCard}}或 {{label:personas.home_companion.label}} 的每次工具调用。条目包含工具名称和参数，绝不包含其结果。
- Phoenix 的 AI 模型：来自 {{label:shell.agentChat}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:personas.home_companion.label}} 或决策提供商的操作，还会在 [{{label:workspace.logDetails}}](guide:window.logDetails#audit-entry) 中写明发出请求的提供商和模型。
- 其他 MCP 请求：列出工具、开始和结束会话，以及密钥无权发出的请求。如果应用在更改期间断开连接，名为 `request/cancelled` 的条目会记录这一情况。
- “评估”动作：每次 `ai_task/evaluate` 调用和拒绝，记在{{label:settings.aiDecisionsHeading}}所用的访问密钥名下。条目包含拒绝原因，绝不包含问题或数据。
- 图像生成：每次 `ai_task/generate_image` 任务和拒绝，记在{{label:settings.aiImageCard}}所用的访问密钥名下。每个条目都会记下任务发送的摄像头和图像，但既不包含指令，也不包含图片。
- {{label:settings.aiTaskCard}}的图片：`ai_task/generate_data` 条目记下任务发送给提供商的摄像头和图像，或被 Phoenix 拒绝发送的摄像头和图像。条目不包含它们本身。
- OAuth 登录：应用完成的每次登录，以及每个被拒绝且属于某个密钥的授权码或令牌。已登录应用的请求所写入的任何条目，都会在[{{label:workspace.logDetails}}](guide:window.logDetails#audit-entry)中注明该应用。
- {{label:settings.healthLabel}}：每次扫描一条 `health/scan` 条目，**{{label:health.checkAgain}}** 每检查一个已启用的部分一条 `health/check` 条目。两者统计发现数和检查项数，不写出实体。扫描调用的工具各有条目。
- 审批：每个进入审批队列的请求，以及它的后续结果：已批准、已执行、已拒绝、已取消或失败。取消会注明原因，例如密钥已轮换或登录已移除。
- 您在面板中的更改：访问密钥、权限、设置、护栏、还原、清除、健康扫描等管理员操作。显示为管理员而非密钥，并显示[您更改了什么](guide:#admin-entries)。

## 您的更改显示什么 {#admin-entries}

您自己的更改在条目负载中显示的内容取决于您做了什么：

- 更改会列出每个变化的值及其旧值和新值。列表显示您添加和移除的项。您发送但未变化的值不会列出。
- 您创建或删除的对象显示其 ID 和名称，因此删除后条目仍能指明它。
- 操作（如轮换密钥、开始扫描或批准登录）显示它作用于什么以及您的选择。
- 较大的更改（如整个权限树）显示条目能容纳的更改，其余的数量记在 `omitted` 中。

密钥的机密值、AI 提供商的 API 密钥和授权码绝不会出现在这些条目中。

即使设置更改禁用了审计日志，Phoenix 也会记录它。

## 什么不被记录 {#not-audited}

Phoenix 不记录以下内容：

- 没有有效访问密钥的请求
- Phoenix 启动期间或被紧急停止开关停止期间的请求
- 不调用任何工具的聊天或语音轮次
- 大多数面板读取
- 应用为已有登录续期的令牌
- 您的[日志设置](guide:window.settingsLogs#audit-log)排除的条目

启用[{{label:conversations.title}}](guide:window.settingsLogs#conversation-log)以查看对话本身。

## 结果 {#outcomes}

- {{label:audit.outcomeAllowed}}：已执行。
- {{label:audit.outcomeDenied}}：权限、能力或护栏拒绝了请求，或其审批已过期、失败、被拒绝或被取消。
- {{label:audit.outcomePendingApproval}}：在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待您的审批。
- {{label:audit.outcomeRateLimited}}：密钥发送了过多请求。如果这在预期之内，请在[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)中提高它的限制。
- {{label:audit.outcomeInvalidRequest}}、{{label:audit.outcomeNotFound}}和{{label:audit.outcomeNotImplemented}}：请求格式错误、指向不存在的对象，或要求 Phoenix 不支持的操作。Phoenix 无法确认的更改也记为{{label:audit.outcomeInvalidRequest}}，尽管它可能已经生效。请在 Home Assistant 中检查。
- {{label:audit.outcomeCancelled}}和{{label:audit.outcomeUnknown}}：请求完成之前，应用已离开或失去权限。{{label:audit.outcomeCancelled}}表示没有任何操作到达您的家。{{label:audit.outcomeUnknown}}表示更改可能已运行，请在 Home Assistant 中检查。

记录哪些结果由[审计日志设置](guide:window.settingsLogs#audit-log)决定。

## 审计条目保留多久 {#audit-keeping}

审计日志默认保留最新的 10,000 条条目，并每 15 分钟以及 Home Assistant 停止时保存到磁盘。可在[{{label:workspace.logsNotifications}}](guide:window.settingsLogs#log-max-entries)中更改这两项。

审批决定和结果，以及您在面板中所做的更改，单独保留，数量上限相同。来自智能体的请求不会将它们挤出。等待审批的请求及其过期，与该智能体的其他请求保存在一起。

对于每个密钥，格式错误、不受支持或超出速率限制的请求，每分钟只有前 30 个各有一条条目。该分钟内其余的此类请求共用一条条目，按结果分别计数。被权限拒绝的请求、指向不存在内容的请求以及可能已运行的更改从不这样合并。

面板中没有只清除审计日志的按钮，移除 Phoenix 也会保留它。要清除它，请在[{{label:workspace.safety}}](guide:window.settingsSafety#wipe-core)中选中 **{{label:settings.wipeCoreLabel}}** 后清除 Phoenix 的数据。

## {{label:conversations.title}}记录什么 {#conversation-sources}

- {{label:shell.agentChat}}、{{label:settings.voiceCard}}和 {{label:settings.aiTaskCard}}：每个轮次，包含您的话、回复以及每次工具调用。
- {{label:settings.aiImageCard}}：每个任务的指令、它发送的摄像头和图像、模型改写后的提示词，以及图片的类型和大小。
- MCP 客户端、语音助手和 {{label:personas.home_companion.label}}：每次工具调用及其结果。Phoenix 看不到用户输入的内容，因此没有提示词。
- {{label:conversations.source.health}}：检查每次询问模型时，Phoenix 发送的内容和模型的回答。检查自己进行的工具调用只记在审计日志中。

图像任务完成后不久，它的条目会链接到已保存的图片。条目会显示小预览和该图片在 Home Assistant 媒体面板中的位置。如果您删除了该图片，预览会显示它已被删除。

轮次内完成的工作，例如之后执行的已批准操作，会加入该轮次。同一聊天中的 {{label:shell.agentChat}} 轮次会归为一组。

## 对话包含什么 {#conversation-contents}

对话包含每次工具调用及其结果、带更改前后内容的更改、审批、错误，以及请求经过的路由。来自 {{label:shell.agentChat}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和{{label:conversations.source.health}}的条目还会注明 AI 提供商和模型。

工具结果通常按 AI 收到的样子记录。如果发起调用的访问密钥无法读取某个实体，结果中该实体显示为 `<redacted-entity>`。审批按{{label:shell.tabApprovals}}中显示的样子记录，会写出每个实体。禁用[{{label:settings.logEntityIdsLabel}}](guide:window.settingsLogs#log-entity-ids)后，Phoenix 不记录对话内容。

有些工具会向 AI 隐藏某些值，例如 YAML 配置中的密码、日志行中的机密、崩溃日志中的文件路径，以及自动化运行的 webhook ID。

工具隐藏某个值时，条目会保留两个版本。**{{label:conversations.toolResult}}** 显示工具隐藏任何内容之前的结果。其下的 **{{label:conversations.agentCopy}}** 显示 AI 收到的内容。

只有管理员能打开此日志。它按原样保留密码，包括警报和门锁的密码。保存之前，Phoenix 会隐藏用于登录的内容，例如 Phoenix 访问密钥、访问令牌、登录标头、AI 提供商的 API 密钥和私钥。禁用[{{label:settings.logClientIpLabel}}](guide:window.settingsLogs#log-client-ip)时，它还会隐藏 IP 地址。

Phoenix 只记录包含了图像或文件，不会存储它们。Phoenix 给 AI 的指令也不会被记录，所以发给 AI 提供商的请求只显示您的消息。Token 用量进入路由统计。

## 对话保留多久 {#conversation-keeping}

默认保留最新的 100 个条目，总量最多 25 MB，最长 7 天。聊天的每个轮次是一个条目，来自 MCP 客户端或语音助手的每次工具调用也是一个条目。在[{{label:workspace.logsNotifications}}](guide:window.settingsLogs#conversation-log)中更改限制。过大的条目会保留其结果，但丢弃部分细节。

Phoenix 大约每 30 秒保存一次新对话。崩溃或断电可能会丢失最后 30 秒的内容。

使用{{label:conversations.title}}窗口中的 **{{label:conversations.clear}}** 清除日志。核心数据清除也会清除它。

## 在两种日志中找到同一个请求 {#linked}

两种日志对工具调用使用相同的请求 ID，对审批也使用相同的 ID。{{label:settings.aiImageCard}}任务、“评估”动作以及{{label:settings.aiTaskCard}}任务发送的图片也是如此。在审计日志中按 **{{label:audit.rowRequestId}}** 或 **{{label:audit.rowResource}}** 筛选，或在{{label:conversations.title}}中搜索该 ID。

Phoenix 执行或取消审批时，会把它记录在提出该审批的请求 ID 下。即使隐藏了实体名称，审批条目也会包含审批的 ID。
