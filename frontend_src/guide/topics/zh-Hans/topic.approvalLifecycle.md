---
{ "id": "topic.approvalLifecycle", "title": "审批如何运作", "parent": "workspace.approvals", "order": 10, "keywords": ["确认", "生命周期", "过期", "pending_approval", "wait_for_approval"], "sectionKeywords": { "agent": ["同步等待审批", "wait_for_approval", "语音", "assist"], "expiry": ["过期", "超时", "一小时"], "history": ["保留", "保留期"] } }
---
Phoenix 会暂缓需要审批的请求，直到您做出决定或请求过期。它还会告诉智能体请求的状态。

## 哪些请求需要等待 {#held}

设为{{label:caps.modeConfirm}}的能力会暂缓它涵盖的更改。同一能力涵盖的读取会直接运行。

设为{{label:rules.modeConfirm}}的[护栏](guide:workspace.guardrails)会暂缓发给该项的命令，以及删除该项之类的更改。如果某项能力也暂缓了同一请求，一次审批同时覆盖两者。如果某项更改没有可关联审批的实体，护栏会拒绝它。配置恢复在放回[安全副本](guide:topic.configurationHistory#recovery)之前，也会在{{label:shell.tabApprovals}}中征求您的同意。

相关：[拒绝访问、允许和确认](guide:window.capabilities#modes)

## 智能体会被告知什么 {#agent}

- 外部应用会立即得知请求正在等待，之后可以询问结果。使用[同步等待审批](guide:window.keySettings#inline-wait)时，应用会先等待您的决定，最长等到所设的时间。
- 对于其 AI 模型做出的更改，{{label:agentchat.title}} 最多等待 15 分钟以获取您的决定。如果到时仍无决定，或聊天先结束，请求会被取消。
- 对于 Phoenix 不使用您的 AI 模型就执行的[简单命令](guide:topic.commandRouting)，或 {{label:personas.home_companion.label}} 请求，{{label:agentchat.title}} 不会等待您的决定。它会显示该请求（请求在{{label:shell.tabApprovals}}中等待），然后结束回复。
- 在健康模式下，对于加入[健康检查计划](guide:window.review#health-plan)的修复，{{label:agentchat.title}} 不会等待您的决定。该计划在{{label:shell.tabApprovals}}中等待。
- {{label:settings.voiceCard}}、语音助手和{{label:settings.aiTaskCard}}不会等待：它们会报告更改正在等待审批，然后继续。之后您批准时，更改仍会执行。
- 请求等待时，Phoenix 还会告诉智能体操作、需要审批的原因，以及{{label:workspace.review}}窗口列出哪些类别的详情。智能体不会得知详情本身，例如哪些自动化使用该目标。

## 请求等待多久 {#expiry}

待处理的请求会在一小时后过期。过期后，{{label:workspace.review}}只提供**{{label:approvals.rejectExpired}}**，它会把请求以已过期状态关闭。Phoenix 也会在五分钟内自行关闭该请求。

每个访问密钥最多可同时有 100 个待处理请求。其中，一位 Home Assistant 用户通过{{label:settings.voiceCard}}、语音助手或{{label:settings.aiTaskCard}}最多可有 10 个。如果该用户再次提出已在等待的同一请求，Phoenix 不会新增请求。来自应用或 {{label:agentchat.title}} 的两个相同请求则会分开保留。

## 您批准后会发生什么 {#approve}

Phoenix 会在运行前再次检查请求：

- 已过期的请求会以已过期状态关闭。
- 如果访问密钥已被吊销或已过期，请求会被取消。
- 如果应用或 {{label:agentchat.title}} 发出请求之后密钥已轮换，请求会被取消。
- 如果请求来自登录已结束的应用，请求会被取消。
- 如果其能力现在为{{label:caps.modeDeny}}，请求会在不运行的情况下失败。
- 如果紧急停止开关已打开，请求会被取消，配置恢复审核除外。

这些检查通过后，Phoenix 会记录您的决定，并在运行任何内容之前再次检查每个操作的目标、权限和护栏。如果请求针对的设备在此期间发生了变化，Phoenix 会拒绝请求，智能体必须重新提出请求。

如果您审核的内容此后发生了变化，Phoenix 同样会拒绝更改。例如，编辑或删除自动化、脚本、场景或蓝图，以及编辑仪表盘，都是如此。

可能有人在 Home Assistant 中编辑了该项，或另一项审批移动了仪表盘的卡片。Phoenix 不会覆盖任何内容，智能体必须重新提出请求。

请求影响的内容可能比它指定的多，例如作用于整个设备的原始命令。请求会把其余实体列为 `also_reaches`，这些实体也算作目标。

## 它可能如何结束 {#outcomes}

- 已批准：它已运行，结果已保存。
- 失败：它在最后一次检查时被拒绝，或操作返回了错误。您无法再次批准它。
- 已中断：它在运行时停止，或 Phoenix 无法确认结果，因此可能已部分生效。请自行检查结果。

如果 Phoenix 无法记录您的决定，或找不到要运行的操作，就不会运行任何内容，请求会保持待处理，您可以再次批准。

## 拒绝 {#reject}

如果您要求修改，智能体会收到您的消息并重新提议。您要求修改的请求随后显示为 {{label:approvals.statusModification}}。如果您拒绝请求，Phoenix 会让智能体询问您如何继续。如果您拒绝配置恢复，当前配置保持不变。

## 什么会提前结束请求 {#cancelled}

重启 Home Assistant 或删除核心数据会取消所有待处理的请求。重新加载 Phoenix 则不会，已在运行的已批准操作也会继续，重新加载或关闭页面时也一样。吊销访问密钥或密钥过期时，Phoenix 会取消该密钥的待处理请求。

轮换密钥会让通过 OAuth 使用它的每个应用退出登录。它还会取消应用和 {{label:agentchat.title}} 用该密钥发出的请求，但不会取消来自{{label:settings.voiceCard}}、语音助手或{{label:settings.aiTaskCard}}的请求。

移除某个应用的登录，或为该密钥禁用 OAuth 登录，会取消该应用发出的请求，包括应用仍在等待的请求。应用自行退出登录，或某个令牌被使用两次而结束登录时，也是如此。直接用访问密钥发出的请求会保留。

健康访问结束，或您禁用“{{label:settings.healthLabel}}”时，Phoenix 会取消健康检查的请求。之后的扫描不再发现该请求要修复的问题时，请求也会被取消。

如果您在健康访问剩余不足两分钟时批准健康检查请求，Phoenix 会取消它，不运行任何内容。

绘制 Zigbee 或 Matter 网络图或重新加载集成需要剩余 7 分钟，启用 Zigbee2MQTT 的离线报告需要剩余 5 分钟。Z-Wave 修复、重新问询设备或来自“{{label:health.sectionRepairs}}”的修复需要剩余 4 分钟。

## 通知 {#notify}

启用 **{{label:settings.notifyApprovalLabel}}** 后，每个请求都会产生一条链接到它的 Home Assistant 通知，请求决定后通知会消失。

相关：[Home Assistant 通知](guide:window.settingsLogs#notify-approval)

## 历史 {#history}

已决定的请求保留七天，最多保留最新的 500 个。它们的参数、更改和结果会在决定后约一小时被清除。已中断的请求会留在列表中，以便您查看发生了什么，但其参数、更改和结果也会在七天后清除。
