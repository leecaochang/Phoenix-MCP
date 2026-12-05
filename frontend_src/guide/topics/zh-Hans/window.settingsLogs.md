---
{ "id": "window.settingsLogs", "title": "{{label:workspace.logsNotifications}}", "parent": "workspace.settings", "order": 5, "keywords": ["日志记录", "记录"], "sectionKeywords": { "audit-log": ["审计"], "log-max-entries": ["保留"], "conversation-log": ["历史", "保留"], "privacy": ["隐去"], "log-client-ip": ["IP 地址"], "notifications": ["通知", "提醒"], "debug-capture-all": ["调试", "集成日志", "Pro"] } }
---
选择 Phoenix 记录什么、保留多久，以及 Home Assistant 何时通知你。此窗口也可以从{{label:workspace.logs}}工作区中的 **{{label:logs.logSettings}}** 打开。

## {{label:shell.tabAudit}} {#audit-log}

审计日志记录智能体通过 Phoenix 做了什么，以及管理员更改了什么，并记录各自的结果。

相关：[日志记录的内容](guide:topic.logRecords)

### {{label:settings.logEnableLabel}} {#log-enable}

两种日志的总开关。关闭它会停止写入新条目，其他日志设置也会灰显。默认开启。

Phoenix 的传感器会继续计数，通知仍会到达。

### {{label:settings.logAllowedLabel}} {#log-allowed}

记录被执行的操作。默认开启。

### {{label:settings.logDeniedLabel}} {#log-denied}

记录被拒绝、格式错误、不受支持或指向不存在内容的请求。MESA 阻止也计在这里。默认开启。

### {{label:settings.logRateLimitedLabel}} {#log-rate-limited}

记录因密钥发送过多而被拒绝的请求。默认开启。

这三个开关只影响新条目。已有条目保持不变。

**{{label:settings.logEnableLabel}}** 开启时，Phoenix 始终会记录等待审批的请求、你的审批决定，以及在更改可能已运行时中断的请求。

每个密钥每分钟的前 30 个格式错误、不受支持或超出速率限制的请求各有一条条目。该分钟内其余的此类请求共用一条条目，并在其负载中计数。

被权限或 MESA 拒绝的请求，以及指向不存在内容的请求，从不共用条目。可能已运行的写入也是如此。

### {{label:settings.flushIntervalLabel}} {#log-flush}

审计日志保存到磁盘的频率：每 5、10、15（默认）、30 或 60 分钟，或从不。Home Assistant 停止或 Phoenix 重新加载时也会保存。

### {{label:settings.maxLogEntriesLabel}} {#log-max-entries}

审计日志保留多少条目：100、1,000、5,000 或 10,000（默认）。降低它会立即移除最旧的条目。磁盘上的副本会在下次保存时缩小。

Phoenix 把审批决定和结果以及管理员条目保存在一个大小相同的单独列表中。智能体的请求不会将它们挤出。等待审批的请求及其过期，与该密钥的其他请求保存在一起。

## {{label:conversations.title}} {#conversation-log}

**{{label:conversations.enable}}** 会保留智能体说了什么、做了什么：{{label:agentchat.title}} 和语音对话、{{label:settings.aiTaskCard}}，以及 MCP 客户端、Assist 和{{label:personas.home_companion.label}}的工具调用。在{{label:workspace.logs}}工作区中查看。默认关闭。关闭它会保留已记录的内容。

只有[{{label:settings.logEnableLabel}}](guide:#log-enable)开启时才会记录。

三个限制控制保留多少内容。每个限制在你更改后片刻保存。日志超过限制时，最旧的对话会先被移除。

### {{label:conversations.limit.entries}} {#conversation-entries}

保留多少个对话：1 到 2,000（默认 100）。

### {{label:conversations.limit.days}} {#conversation-days}

对话保留多少天：1 到 365（默认 7）。

### {{label:conversations.limit.mb}} {#conversation-size}

日志可以占用多少空间：1 到 250 MB（默认 25）。当前使用的空间显示在限制下方。日志较大时，Home Assistant 启动时加载它所需的时间更长，内存占用也可能达到日志大小的约两倍。

## {{label:settings.privacySection}} {#privacy}

选择日志显示关于你家和使用 Phoenix 的人的哪些信息。

### {{label:settings.logEntityIdsLabel}} {#log-entity-ids}

关闭时，审计日志的 {{label:audit.rowResource}} 列显示 [redacted]，{{label:conversations.title}}会省略说了什么和做了什么。默认开启。

此时审计日志的负载只保留工具调用参数的名称，不保留它们的值。负载中的其他文本（例如审批原因）仍可能提到实体。已记录的对话内容会在 Phoenix 下次启动时移除。

### {{label:settings.logClientIpLabel}} {#log-client-ip}

关闭时，两种日志都会隐藏调用方的 IP 地址。默认开启。写入工具调用参数中的地址会留在审计负载中。{{label:agentchat.title}}、语音、Assist、{{label:settings.aiTaskCard}}、{{label:personas.home_companion.label}}和{{label:settings.healthLabel}}仍会按名称显示。

## {{label:settings.debugCaptureSection}} {#debug-capture}

### {{label:settings.debugCaptureAllLabel}} {{pro}} {#debug-capture-all}
保留每个集成的信息和调试日志记录，包括你自己开启的调试日志。仅在 [Phoenix MCP Pro](guide:topic.pro) 中提供。默认关闭。

只有当[{{label:caps.cap_debug_read.label}}](guide:window.capabilities#debug-read)设为{{label:caps.modeAllow}}时，智能体才能读取这些记录。Phoenix 会从每条记录中移除密码和其他机密。密钥只能看到它可以访问的集成的记录。

调试日志仍可能透露其他客户端的请求和设备。只对你信任、可以看到这些内容的密钥允许它。

Phoenix 总共保留最新的 1,000 条记录，其中包括每个密钥为它调高级别的集成保留的记录。繁忙的集成可能会更早把某个密钥的记录挤出。关闭此设置会删除仅由此设置保留的记录。

## {{label:settings.haNotifications}} {#notifications}

Phoenix 可以发送 Home Assistant 通知，它们会出现在 Home Assistant 侧边栏中。

### {{label:settings.notifyApprovalLabel}} {#notify-approval}

为每个等待你批准的请求发送一条带链接的通知。你做出决定后它会消失。默认开启。工具栏上的{{label:shell.tabApprovals}}计数无论如何都会显示。

### {{label:settings.notifyRateLimitLabel}} {#notify-rate-limit}

当访问密钥发送请求的速度超过其限制时通知你。默认关闭。每个密钥有一条通知，每分钟最多更新一次。
