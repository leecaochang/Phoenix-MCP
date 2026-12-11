---
{ "id": "window.keySettings", "title": "{{label:workspace.keySettings}}", "parent": "workspace.accessKeys", "order": 6, "sectionKeywords": { "guidance": ["备注", "指令", "提示词"], "announce-all": ["工具列表", "排查"], "inline-wait": ["审批", "超时", "待处理"], "assist-exposure": ["公开", "直通模式"], "oauth-sign-in": ["OAuth", "ChatGPT", "Claude", "连接器", "登录", "手机应用"], "oauth-allow-new": ["倒计时", "登录时段", "10 分钟", "停止"], "oauth-sign-ins": ["已登录的应用", "退出登录", "移除应用"], "rate-limiting": ["速率限制", "限流", "每分钟请求数"] } }
---
所选密钥的更多设置，分布在三个标签页上。**{{label:accessKeys.cardGuidance}}** 保存给其智能体的备注。**{{label:accessKeys.cardAgentBehavior}}** 设置其工具如何提供、请求等待审批多久，以及速率限制。**{{label:accessKeys.tabOAuth}}** 让应用用此密钥登录。

## {{label:accessKeys.cardGuidance}} {#guidance}

Phoenix 会把这些备注添加到使用此密钥的每个智能体的指令中，例如房间和设备的名称，或谁使用该智能体。最多 2,000 个字符。选择 **{{label:common.save}}** 以保留它们，或选择 **{{label:accessKeys.notesDiscard}}**。

指引只是建议。它绝不授予访问权限，智能体可能忽略它。智能体及其模型提供商会收到它，因此绝不要在这里填写密码或其他机密。

当您更改它时，已连接的智能体会在下一次工具结果中收到新指引。Phoenix 会隐藏密钥无法看到的实体 ID，并移除看起来像机密的文本。

## {{label:accessKeys.cardAgentBehavior}} {#agent-behavior}

### {{label:accessKeys.announceAllLabel}} {#announce-all}

仅在排查智能体为何找不到某个工具时启用。启用后智能体会看到所有 Phoenix 工具，这会消耗更多 Token，并导致调用失败，因为对此密钥无法使用的工具的调用仍会被拒绝。默认关闭。

### {{label:accessKeys.inlineWaitLabel}} {#inline-wait}

需要审批的请求在应用收到“待处理”答复之前，等待您决定的时间：关闭（默认），或 30 到 180 秒。关闭时，应用会立即得知请求正在{{label:shell.tabApprovals}}中等待。

这仅适用于外部应用，不适用于 {{label:personas.home_companion.label}} 密钥。{{label:shell.agentChat}} 最多等待您的决定 15 分钟。{{label:settings.voiceCard}}、语音助手和{{label:settings.aiTaskCard}}会报告更改正在等待审批，然后继续。如果密钥已有请求在等待，来自外部应用的新请求不会等待。

### {{label:accessKeys.assistExposureLabel}} {#assist-exposure}

把直通密钥限制为 Home Assistant 中向语音助手公开的实体。默认关闭。它只对直通密钥显示；限定范围的密钥改用{{label:accessKeys.permissionsTree}}。

## {{label:accessKeys.cardRateLimiting}} {#rate-limiting}

速率限制仅适用于外部应用，因此 {{label:shell.agentChat}}、{{label:settings.voiceCard}}、语音助手、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}从不受限制。每个字段在您离开时保存。

### {{label:accessKeys.rateRequestsLabel}} {#rate-requests}

密钥在任意一分钟内可以发出的最大请求数。设为 0 可禁用速率限制。新密钥从 60 开始。

### {{label:accessKeys.rateBurstLabel}} {#rate-burst}

任意一秒内的最大请求数，新密钥从 10 开始。设为 0 表示不限制每秒请求数。

{{label:accessKeys.rateRequestsShort}}为 0 时，此字段显示为灰色。确认新连接或关闭连接的消息只计入每分钟限制。

## {{label:accessKeys.tabOAuth}} {#oauth-sign-in}

让只接受服务器地址的应用（例如 ChatGPT、Claude 及其手机应用）使用此密钥，而无需您把密钥粘贴到任何地方。默认关闭。发送密钥的智能体无论如何都会继续工作。

当您启用 **{{label:oauth.switchLabel}}** 时，Phoenix 会显示“{{label:oauth.address}}”。在应用中用该地址添加一个自定义连接器，客户端 ID 留空。应用会打开 Home Assistant，您在那里批准此次登录。

应用需要能从互联网通过 HTTPS 访问 Home Assistant。如果 Home Assistant 没有 HTTPS 地址，Phoenix 会说明这一点，并且不会启用登录。如果您通过未加密的 HTTP 打开了 Phoenix，同样无法启用 OAuth 登录。请通过 Phoenix 链接到的 HTTPS 地址打开它，再在那里设置和批准登录。

通过未加密的 HTTP 也可以禁用 OAuth 登录。禁用它会让通过 OAuth 使用此密钥的每个应用退出登录，轮换或吊销密钥也一样。紧急停止开关会暂停已登录的应用，直到您关闭该开关。

相关：[通过 OAuth 登录的应用](guide:topic.connecting#oauth)

### {{label:oauth.allowNew}} {#oauth-allow-new}

应用只能在您允许后的 10 分钟内发起登录。启用 OAuth 登录时，就会开始第一个 10 分钟。倒计时会显示剩余时间。

批准一次登录会结束登录时段，Phoenix 会显示哪个应用已登录。选择 **{{label:oauth.stopWindow}}** 可提前结束它。在连接另一个应用之前，或当应用要求您重新登录时，请选择 **{{label:oauth.allowNew}}**。在没有开放登录时段时到达的登录链接不会起作用。

### {{label:oauth.signInsTitle}} {#oauth-sign-ins}

为此密钥批准的应用，以及每个应用的返回地址和最后使用时间。已登录的应用会在密钥有效期内一直保持登录。选择 **{{label:oauth.remove}}**，然后选择 **{{label:common.confirm}}**，可让您不再使用的应用退出登录；选择其他任何地方会取消。一个密钥最多可有 10 个已登录的应用。

在应用自己那边删除它或断开连接，并不总会通知 Phoenix。通知了 Phoenix 的应用会离开此列表，其余的会一直留在这里，直到您移除它们。最后使用时间能看出哪些应用已经停止使用。
