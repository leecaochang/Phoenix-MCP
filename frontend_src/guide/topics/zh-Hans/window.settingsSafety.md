---
{ "id": "window.settingsSafety", "title": "{{label:workspace.safety}}", "parent": "workspace.settings", "order": 4, "sectionKeywords": { "kill-switch": ["紧急", "停止", "禁用"], "data-management": ["清除", "删除", "重置", "擦除"] } }
---
在紧急情况下停止 Phoenix、删除它的数据，或在更换发行版时保留它的设置。

## {{label:settings.killSwitchCard}} {#kill-switch}

**{{label:settings.killSwitchDisableLabel}}** 会立即切断 AI 通过 Phoenix 接触您家的所有途径，无需确认。关闭它即可恢复访问。无需重启。

开启时，工具栏上的警告按钮会引导您回到此开关。

相关：[紧急停止开关会停止什么](guide:topic.killSwitch)

## {{label:settings.dataCard}} {#data-management}

删除 Phoenix 的数据。选择要删除的数据，然后选择 **{{label:settings.wipeSubmit}}**。接着输入 `WIPE` 确认。之后页面会重新加载。

清除无法撤销。如果清除包含 **{{label:settings.wipeCoreLabel}}**，有已批准请求仍在运行时，Phoenix 会拒绝它。

### {{label:settings.wipeCoreLabel}} {#wipe-core}

删除所有访问密钥、待处理审批和实体提示，并把所有设置重置为默认值。此选项默认开启。它还会关闭紧急停止开关。

它还会删除审计日志、{{label:conversations.title}}、变更历史、路由统计和速率限制计数。它还会移除 Phoenix 创建的语音助手，除非它是 Home Assistant 唯一的助手。{{label:agentchat.title}}对话也会被删除，但仅限此浏览器。

它会让每个通过 OAuth 使用 Phoenix 的应用退出登录，停止正在运行的{{label:settings.healthLabel}}扫描，并清除{{label:attention.title}}中已中断的智能体操作。结果未知的日历更改仍会列在那里。

{{label:settings.healthLabel}}会失去它的设置、结果、排除项、已忽略的发现和{{label:health.placesTitle}}。每小时决策请求上限的计数会重置，智能体限时调高的日志级别也会立即恢复为原先的级别。

它会保留安全副本、日历更改记录、仪表盘资源记录，以及安全检查下载的位置数据。要移除它们，请参阅[完全移除 Phoenix](guide:topic.security#removing)。

### {{label:settings.wipeProvidersLabel}} {#wipe-providers}

删除所有 AI 和决策提供商账户及其密钥。{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和命令路由会失去账户，{{label:settings.aiDecisionsHeading}}也会禁用。Phoenix 还会移除它创建的语音助手，除非它是 Home Assistant 唯一的助手。此选项默认开启。

### {{label:settings.wipeRulesLabel}} {#wipe-rules}

删除所有层级的每条护栏。锁和警报控制面板的初始护栏不会恢复，因此之后不会有任何护栏适用。它还会替换 Phoenix 无法读取的护栏文件。默认关闭。

## {{label:settings.keepCard}} {#keep-settings}

更换发行版之前请选择 **{{label:settings.keepSubmit}}**，这样就不必重新设置 Phoenix。移除 Phoenix 时，它会保留您的访问密钥、登录和设置。

输入 `KEEP` 以确认。它适用于接下来一天内的一次移除，此窗口会显示这一天何时结束。要恢复为删除访问密钥、登录和设置，请选择 **{{label:settings.keepCancel}}**。

{{label:settings.keepProvidersLabel}}会同时保留您的 AI 提供商账户及其 API 密钥。默认开启。选择 **{{label:settings.keepSubmit}}** 之后无法更改，因此请先设置。

相关：[更换 Phoenix 发行版](guide:topic.pro#change-editions)
