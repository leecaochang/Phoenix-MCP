---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["健康", "检查", "扫描", "模型", "阈值", "类别", "安全", "安全检查"], "sectionKeywords": { "health": ["关闭", "健康工作区"], "health-model": ["账户", "模型", "提供商", "健康检查智能体", "摘要", "审阅"], "thresholds": ["电池", "离线", "闲置", "数据库"], "sections": ["关闭某个类别", "外部查询", "OSV"], "places": ["常用登录地点", "忘记", "登录地址"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
启用或禁用{{label:settings.healthLabel}}，并选择它的模型、阈值和要扫描的类别。所有管理员共享这些设置，对阈值和类别的更改从下一次扫描开始生效。

## {{label:settings.healthEnableLabel}} {#health}

显示[健康工作区](guide:workspace.health)。默认开启。

禁用后会隐藏该工作区，停止正在运行的扫描，并结束每位管理员的健康访问。上次的报告、被忽略的发现和这些设置会保留，供您再次启用时使用。

## {{label:health.securityEnableLabel}} {#security}

让每次扫描都包含[安全检查](guide:topic.healthSecurity#checks)。默认开启。

它检查谁能登录 Home Assistant、从哪里登录，以及能通过什么方式访问它。它还会检查您的应用，以及取代 Home Assistant 部分功能的自定义集成。

如果机密写在文件中，发现会向您显示原样写出的那一行。智能体只看到机密所在的位置，从不看到它的值。

在 **{{label:health.setSections}}** 中的“{{label:health.securityTitle}}”下启用或禁用它的各个类别。禁用此开关会跳过这些类别，并隐藏“{{label:health.placesTitle}}”。

AI 模型可以解释这些发现，但从不审阅它们，也不会把它们写进扫描摘要。

云端的 AI 模型看不到 IP 地址，也看不到人员、访问密钥、令牌和自动化的名称，但能看到文件名和应用名称。家中服务器上的模型也能看到 IP 地址和这些名称。

## 模型 {#health-model}

在 **{{label:health.setAccount}}** 中选择 AI 提供商账户。健康检查智能体在{{label:shell.agentChat}}中使用它，Phoenix 也用它来[审阅](guide:topic.healthReview)并总结每次扫描。**{{label:health.setAccountChat}}**（默认）跟随{{label:shell.agentChat}}使用的账户和模型。选择其他账户时，请在 **{{label:health.setModel}}** 中选择它的模型。

审阅会在每个请求中发送许多发现，并要求对每个发现或每组类似的发现给出判断。请选择能处理长请求和长回答的模型。

## 阈值 {#thresholds}

“{{label:health.sectionBatteries}}”下：

- **{{label:health.setBatteryHigh}}**：1 至 365（默认 14）
- **{{label:health.setBatteryMedium}}**：1 至 730（默认 60）
- **{{label:health.setBatteryEmpty}}**：0 至 50（默认 10）

“{{label:health.setChecksTitle}}”下：

- **{{label:health.setOfflineGrace}}**：5 至 10,080（默认 60）。电池设备在两次报告之间会休眠，因此时间延长为四倍。
- **{{label:health.setAutomationIdle}}**：自动化、脚本或辅助元素[未使用](guide:topic.healthChecks#tidy-ups)达到这么久时，扫描会报告它。0 至 3,650（默认 90）。设为 0 即禁用此检查。
- **{{label:health.setDatabaseWindow}}**：如果某个实体在这段时间内平均每天向 Home Assistant 的[数据库](guide:topic.healthChecks#database)写入 1,000 行或更多，扫描会报告它。**{{label:health.setDatabaseWindowDay}}**（默认）或 **{{label:health.setDatabaseWindowWeek}}**。

## 类别 {#sections}

要在每次扫描中跳过某个类别，请在 **{{label:health.setSections}}** 中关闭它的开关。{{label:health.coverage}} 随后会把它显示为“{{label:health.coverageOff}}”。

除了调用您的 AI 提供商账户之外，扫描只在 {{label:health.sectionOutside}} 类别中联系家外的服务，该类别默认关闭。该类别把自定义集成所用软件包的名称和版本发送给 OSV（一个公开的已知漏洞数据库）。

它还会读取 Home Assistant 网站上的发行说明，看更新是否会破坏您使用的集成。为检查您手动安装的自定义集成，它会从 GitHub 下载 HACS 已移除存储库列表。这两个请求都不发送任何关于您家的信息。

另有两个类别会向 Home Assistant 获取它可能从家外取得的信息。对于“{{label:health.sectionUpdates}}”，Phoenix 会获取每个待安装更新的发行说明，Home Assistant 可能会从 GitHub 或更新的发布者那里下载。对于“{{label:health.sectionSystem}}”，Phoenix 会获取您的备份列表，Home Assistant 会读取每个备份位置（例如 Home Assistant Cloud）来生成该列表。

当 {{label:health.sectionOutside}} 和安全检查都启用时，Phoenix 最多每月下载一次 DB-IP 的位置数据。如果下载失败，Phoenix 会在第二天重试。它只在扫描或 {{label:health.placesTitle}} 列表有地址需要查询时才下载。

它在家中用这份副本查询这些地址，因此没有任何地址离开您的网络。

相关：[Phoenix 安装和连接的内容](guide:topic.footprint#contacts)

## {{label:health.placesTitle}} {#places}

启用安全检查后，Phoenix 会记住每位用户登录所用的公网地址，某个地址 90 天未见使用后就会忘记它。首次扫描记下正在使用的地址之后，安全检查会把来自其他任何公网地址的登录报告为新地点。

要更改列表顺序，请选择某个列标题。

启用 {{label:health.sectionOutside}} 后，每个地址都会显示所在国家和网络所有者。选择 **{{label:health.placesForget}}** 删除一个地址，并在它询问时确认。如果某个会话仍在使用已忘记的地址，下一次扫描会把它报告为新地点。

**{{label:health.placesForgetAll}}** 删除所有地址，下一次扫描会重新学习它们而不报告任何一个。忘记地址不需要审批，因为它只改变 Phoenix 自己的记录。
