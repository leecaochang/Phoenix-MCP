---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["健康", "检查", "扫描", "模型", "阈值", "部分"], "sectionKeywords": { "health": ["关闭", "健康工作区"], "health-model": ["账户", "模型", "提供商", "健康代理", "摘要", "审阅"], "thresholds": ["电池", "离线", "闲置", "数据库"], "sections": ["关闭某个部分"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
开启或关闭健康检查，选择它使用的模型，并设置它排序所用的阈值。所有管理员共享这些设置。更改从下一次扫描开始生效。

## {{label:settings.healthEnableLabel}} {#health}

显示[健康工作区](guide:workspace.health)。默认开启。

关闭后会隐藏该工作区，停止正在运行的扫描，并结束每位管理员的健康访问权限。上次的报告、被忽略的发现和这些设置会保留，供你再次开启时使用。

## {{label:health.securityEnableLabel}} {#security}

让每次扫描都包含安全检查。它检查谁能从哪里登录 Home Assistant、有什么变化，以及它能通过什么方式访问。它还会找出写在文件中的秘密，并检查 Phoenix 自身的访问。默认开启。它的部分列在 **{{label:health.setSections}}** 中的 **{{label:health.securityTitle}}** 下。

它的发现只做解释，从不由 AI 模型判断。云端的 AI 模型看到的版本隐藏了名称和地址；家中服务器上的模型看到原样。

## 模型 {#health-model}

**{{label:health.setAccount}}** 和 **{{label:health.setModel}}** 选择健康代理在 Agent Chat 中使用的 AI 账户，以及[审阅](guide:window.healthSummary#review)并总结每次扫描的账户。默认的 **{{label:health.setAccountChat}}** 使用 Agent Chat 当前设置的账户和模型。

请选择能处理长回答的账户：代理会一次读取许多发现。

## 阈值 {#thresholds}

**{{label:health.sectionBatteries}}** 下：

- **{{label:health.setBatteryHigh}}**：1 至 365（默认 14）。
- **{{label:health.setBatteryMedium}}**：1 至 730（默认 60）。
- **{{label:health.setBatteryEmpty}}**：0 至 50（默认 10）。

**{{label:health.setChecksTitle}}** 下：

- **{{label:health.setOfflineGrace}}**：5 至 10080（默认 60）。电池设备在两次报告之间会休眠，因此时间延长为四倍。
- **{{label:health.setAutomationIdle}}**：0 至 3650（默认 90）。设为 0 即关闭此检查。
- **{{label:health.setDatabaseWindow}}**：1 天（默认）或 7 天。

## 部分 {#sections}

展开 **{{label:health.setSections}}** 即可看到每个部分的开关。关闭某个部分后，每次扫描都会跳过它。它在覆盖范围列表中显示为已关闭。

**{{label:health.sectionOutside}}** 是唯一会联系家外服务的部分，因此在你开启之前保持关闭。它把自定义集成所用软件包的名称和版本发送给 OSV（一个公开的已知漏洞数据库）。它还会从 Home Assistant 网站读取发行说明，不发送任何关于你家的信息。

开启安全检查时，它还会每月下载一次 DB-IP 的免费位置数据。登录地址在家中查询，因此没有任何地址离开你的网络。

## {{label:health.placesTitle}} {#places}

开启安全检查后，这里列出每位用户最近 90 天登录过的公网地址。来自其他公网地址的登录会被报告为新地点。

**{{label:health.placesForget}}** 删除一个地址，**{{label:health.placesForgetUser}}** 删除一位用户的全部地址。来自已忘记地址的登录会在下一次检查时再次被报告。**{{label:health.placesForgetAll}}** 删除所有地址，下一次检查会重新学习它们而不报告。只会改变 Phoenix 自己的记录，因此不需要审批。
