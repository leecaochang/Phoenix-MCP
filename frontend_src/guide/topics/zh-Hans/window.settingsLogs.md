---
{ "id": "window.settingsLogs", "title": "{{label:workspace.logsNotifications}}", "parent": "workspace.settings", "order": 5, "keywords": ["日志记录", "记录"], "sectionKeywords": { "audit-log": ["审计"], "log-max-entries": ["保留"], "conversation-log": ["历史", "保留"], "privacy": ["隐去"], "log-client-ip": ["IP 地址"], "notifications": ["通知", "提醒"], "debug-capture-all": ["调试", "集成日志", "Pro"] } }
---
选择 Phoenix 记录什么、保留多久，以及 Home Assistant 何时通知您。此窗口也可以从{{label:workspace.logs}}工作区中的 **{{label:logs.logSettings}}** 打开。

## {{label:shell.tabAudit}} {#audit-log}

审计日志记录智能体通过 Phoenix 做了什么，以及管理员更改了什么，并记录各自的结果。

相关：[日志记录的内容](guide:topic.logRecords)

### {{label:settings.logEnableLabel}} {#log-enable}

两种日志的总开关。禁用它会停止写入新条目，其他审计日志设置、{{label:conversations.title}}设置、{{label:settings.logEntityIdsLabel}}和{{label:settings.logClientIpLabel}}也会灰显。默认开启。

Phoenix 的传感器会继续计数，通知仍会到达。

### {{label:settings.logAllowedLabel}} {#log-allowed}

记录被执行的操作。默认开启。

### {{label:settings.logDeniedLabel}} {#log-denied}

记录被拒绝、格式错误、不受支持或指向不存在内容的请求。被护栏拒绝的请求也计在这里。默认开启。

### {{label:settings.logRateLimitedLabel}} {#log-rate-limited}

记录因密钥发送过多而被拒绝的请求。默认开启。

这三个开关只影响新条目。

日志记录启用时，Phoenix 始终会记录等待审批的请求、您的审批决定，以及在更改可能已运行时中断的请求。

### {{label:settings.flushIntervalLabel}} {#log-flush}

审计日志保存到磁盘的频率：每 5、10、15（默认）、30 或 60 分钟，或从不。Home Assistant 停止或 Phoenix 重新加载时也会保存。

### {{label:settings.maxLogEntriesLabel}} {#log-max-entries}

审计日志保留多少条目：100、1,000、5,000 或 10,000（默认）。降低它会立即移除最旧的条目。磁盘上的副本会在下次保存时缩小。

## {{label:conversations.title}} {#conversation-log}

**{{label:conversations.enable}}** 会保留智能体说了什么、做了什么的记录。它涵盖 {{label:agentchat.title}} 和语音对话、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:settings.aiDecisionsHeading}}，以及{{label:settings.healthLabel}}向模型提出的问题。它还涵盖 MCP 客户端、语音助手和 {{label:personas.home_companion.label}} 的工具调用。在{{label:workspace.logs}}工作区中查看。默认关闭。禁用它会保留已记录的内容。

只有[日志记录启用](guide:#log-enable)时才会记录。

三个限制控制保留多少内容。每个限制在您更改后会自动保存。日志超过限制时，Phoenix 会先移除最旧的条目。

### {{label:conversations.limit.entries}} {#conversation-entries}

保留多少个条目：1 到 2,000（默认 100）。聊天的每个轮次是一个条目，来自 MCP 客户端或语音助手的每次工具调用也是一个条目。

### {{label:conversations.limit.days}} {#conversation-days}

条目保留多少天：1 到 365（默认 7）。

### {{label:conversations.limit.mb}} {#conversation-size}

日志可以占用多少空间：1 到 250 MB（默认 25）。当前使用的空间显示在限制下方。日志较大时，Home Assistant 启动时加载它所需的时间更长。

## {{label:settings.privacySection}} {#privacy}

选择日志显示关于您家和使用 Phoenix 的人的哪些信息。

### {{label:settings.logEntityIdsLabel}} {#log-entity-ids}

禁用时，审计日志的 {{label:audit.rowResource}} 列显示 [redacted]，{{label:conversations.title}}会省略说了什么和做了什么。默认开启。

此时审计日志的负载只保留工具调用参数的名称，不保留它们的值。负载中的其他文本（例如审批原因）仍可能提到实体。已记录的对话内容会在 Phoenix 下次启动时移除。

### {{label:settings.logClientIpLabel}} {#log-client-ip}

禁用时，审计日志会隐藏调用方的 IP 地址，{{label:conversations.title}}会隐藏它记录的所有 IP 地址。默认开启。写入工具调用参数中的地址会留在审计负载中。{{label:agentchat.title}}、语音、语音助手、{{label:settings.aiTaskCard}}、{{label:personas.home_companion.label}} 和{{label:settings.healthLabel}}仍会按名称显示。

### {{label:settings.debugCaptureAllLabel}} {{pro}} {#debug-capture-all}

保留除 Phoenix MCP 以外每个集成的信息和调试日志记录，包括您自己启用的调试日志。默认关闭。

只有当[{{label:caps.cap_debug_read.label}}](guide:window.capabilities#debug-read)设为{{label:caps.modeAllow}}时，智能体才能读取这些记录，而且只能读取其密钥可以访问的集成的记录。Phoenix 会从每条记录中移除它能识别出的密码和其他机密。

调试日志仍可能透露其他客户端的请求和设备。只为您信任、可以看到这些内容的密钥把{{label:caps.cap_debug_read.label}}设为{{label:caps.modeAllow}}。

此设置单独保留自己最新的 1,000 条记录，与密钥调高某个集成的日志级别后保留的记录分开。它的记录从不会把密钥的记录挤出。禁用此设置会删除仅由它保留的记录。

## {{label:settings.haNotifications}} {#notifications}

Phoenix 可以发送出现在 Home Assistant 侧边栏中的通知。

### {{label:settings.notifyApprovalLabel}} {#notify-approval}

为每个等待您的审批的请求发送一条带链接的通知。您做出决定后它会消失。默认开启。工具栏上的{{label:shell.tabApprovals}}计数无论如何都会显示。

### {{label:settings.notifyRateLimitLabel}} {#notify-rate-limit}

当访问密钥发送请求的速度超过其限制时通知您。默认关闭。每个密钥有一条通知，每分钟最多更新一次。
