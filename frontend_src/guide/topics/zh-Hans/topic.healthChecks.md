---
{ "id": "topic.healthChecks", "title": "维护检查", "parent": "workspace.health", "order": 10, "keywords": ["发现类型", "检查"], "sectionKeywords": { "updates": ["发行说明", "未读取", "外部查询", "OSV", "漏洞", "不兼容变更", "破坏性更新", "补丁版本"], "broken-references": ["失效的引用", "不存在的实体", "自定义卡片"], "control-paths": ["控制来源", "自动化", "冲突", "相互抵消"], "tidy-ups": ["整理", "没有区域", "设备类别", "未使用的辅助元素", "未使用的脚本"], "batteries": ["电池", "虚线", "耗电", "耗尽电量"] } }
---
大多数发现都会说明哪里出了问题以及如何修复。有关更新、失效的引用、控制路径、整理和电池的发现，需要了解更多背景后再处理。

## {{label:health.sectionUpdates}} {#updates}

设置了[决策账户](guide:window.settingsProviders#decision-provider)时，Phoenix 会读取待处理更新的发行说明，并把可能造成破坏的更新列为“{{label:health.severityHigh}}”。如果 Phoenix 无法读取某个更新的发行说明（例如关闭“{{label:health.sectionOutside}}”时的 Home Assistant Core），发现会说明这一点。请在安装更新前自己阅读发行说明。

开启[{{label:health.sectionOutside}}](guide:window.settingsHealth#sections)后，Phoenix 会在 Home Assistant 网站上读取 Home Assistant Core 的发行说明，并列出影响你所用集成的不兼容变更。如果找到任何不兼容变更，该更新列为“{{label:health.severityHigh}}”。你正在运行的版本的补丁版本只包含错误修复，因此 Phoenix 不会为它列出不兼容变更。

开启“{{label:health.sectionOutside}}”后，Phoenix 还会检查自定义集成所用的软件包是否有已知漏洞，并指出修复它们的版本。

## {{label:health.sectionReferences}} {#broken-references}

如果自动化、仪表板卡片或其他任何东西引用了已不存在的实体，该发现会列出这些不存在的实体。它还会列出仍存在的相似实体；对于仪表板，还会列出卡片路径。如果有多个相似实体符合，或一个都不符合，智能体会询问你要使用哪个。

Phoenix 无法确定自定义卡片中的引用是否失效，因为自定义卡片的字段不一定是实体 ID。

## {{label:health.sectionControl}} {#control-paths}

当驱动同一实体的多个自动化相互抵消或相互重复时，就会出现这个发现。它会列出驱动该实体的每个自动化，以及你自己运行时会驱动它的场景和脚本。

对每一项，发现都会显示它做什么、何时运行，以及它经过的场景、脚本或目标。请在这些自动化、场景或脚本中修复问题。

## {{label:health.sectionTidy}} {#tidy-ups}

每个整理类发现都会写明修复它的那一项更改。

如果设备没有区域，Home Assistant 的区域命令、卡片和语音请求就会遗漏它。智能体会把它移到其名称暗示的区域，或询问你要使用哪个区域。

如果传感器有单位但没有设备类别，Home Assistant 就无法以其他单位显示它的数值。智能体会设置该单位允许的设备类别之一，不更改其他任何内容。

你创建的辅助元素或脚本在同时满足以下所有条件时，算作未使用：

- 创建已超过 30 天
- Home Assistant 中没有任何东西引用它
- Assist 不能使用它
- 在[{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds)设定的天数内没有变化或运行

如果历史记录比这更短，Phoenix 会查看历史记录所及的全部范围，但至少需要一周的历史记录。

要删除未使用的辅助元素或脚本，请选择 **{{label:health.removeOne}}** 并批准请求。如果 Home Assistant 之外有东西在用它，请改为选择 **{{label:health.ignore}}**。

## {{label:health.sectionBatteries}} {#batteries}

如果电池开始更快耗电，其图表上的虚线只按最近一周的读数绘制。

会充电再放电的电池没有虚线。以大幅阶梯方式报告的电池，只有在电量从不上升时才有虚线。

相关：[{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)
