---
{ "id": "topic.configurationHistory", "title": "{{label:shell.tabChanges}}记录的内容", "parent": "workspace.changes", "order": 10, "keywords": ["历史", "版本", "保留", "撤销", "恢复"], "sectionKeywords": { "restore": ["撤销", "还原", "重建"], "not-recorded": ["缺失", "仪表盘资源", "日历"], "recovery": ["安全副本", "restore_configuration"], "pro": ["Pro", "文件", "YAML", "ESPHome", "configuration.yaml"] } }
---
智能体的写入成功后，Phoenix 会记录一次更改，包含更改前后的项目。Phoenix 也会以同样方式记录您在{{label:shell.tabApprovals}}中批准的更改。您拒绝的请求不会记录任何内容。

## 记录什么 {#recorded}

- 自动化、脚本和场景
- 辅助元素，包括地点、NFC 标签和人员，以及基于集成的辅助元素的设置
- 仪表盘布局和能源仪表盘
- 蓝图
- 实体和设备注册表编辑、集成名称和选项，以及对子条目的更改，例如 AI 智能体的名称或设置
- Zigbee 设备的设置、绑定、上报和群组
- 区域、楼层、标签和类别
- 统计数据修复
- 从此面板进行的还原，记录为回滚

## 不记录什么 {#not-recorded}

在 Phoenix 之外、Home Assistant 本身所做的更改不会被记录。针对设备的操作、日历事件、待办事项、仪表盘列表或仪表盘资源也不会被记录。

已移除的待办事项无法找回，因此批准移除时请核对这些事项。

有些记录无法还原，只显示发生了什么，例如 Zigbee 更改，或移除设备或集成。

## 保留多久 {#retention}

Phoenix 会保留每个项目最新的 20 次更改，重启后仍在，没有时间限制。如果 Phoenix 无法保存某条记录（例如磁盘已满），智能体的回复会提醒您。重启后，这条记录可能会丢失。要清除所有记录，请使用[{{label:settings.dataCard}}](guide:window.settingsSafety#wipe-core)中的 **{{label:settings.wipeCoreLabel}}**。

记录会保存配置当时的样子，因此还原可以把它放回去。只有管理员可以看到它们。

## 还原可以放回什么 {#restore}

- 自动化、脚本、场景、辅助元素和蓝图：Phoenix 会放回所选版本，或按原始 ID 重新创建已删除的项目。在基于集成的辅助元素中，只有已删除的模板辅助元素能够找回。
- 仪表盘：Phoenix 会放回布局，但不会重新创建已删除的仪表盘。
- 实体和设备：它们的名称、区域、标签及类似的注册表细节。已删除的实体无法重新创建。
- 区域、楼层、标签和类别：仅在同一项目仍然存在时。
- 能源仪表盘：其整个配置。
- 统计数据：总和或单位会被改回。如果现在没有统计数据使用它的 ID，已删除的统计数据会从其安全副本还原。

还原辅助元素通常会整体替换它，因此那次更改之后添加的字段会被移除。使用了 `!secret`、`!include` 或类似标签的自动化、脚本或场景无法还原。超过 100,000 字节的蓝图也无法还原。

## 安全副本 {#recovery}

在某些写入之前，Phoenix 还会保留一份安全副本，与{{label:shell.tabChanges}}分开。这类写入包括更改仪表盘、仪表盘资源、蓝图、辅助元素、能源仪表盘或统计数据。如果写入可能未完成，Phoenix 会在{{label:shell.tabApprovals}}中询问是否放回副本。**{{label:settings.wipeCoreLabel}}** 会保留安全副本。

如果安全副本的时间早于某个仪表盘、仪表盘资源或蓝图的创建时间，还原该副本会删除这个项目。审核会说明这一点，Phoenix 也会先为该项目保存一份安全副本，包括仪表盘的视图。

如果更改的安全副本会含有机密，或仪表盘布局嵌套超过 100 层，Phoenix 会拒绝该更改。对于仪表盘，发给智能体的消息会指出布局中的位置。`max_tokens` 或 `session` 标签等普通卡片设置不算机密。

Phoenix 每 30 秒以及启动时检查未完成的写入。它最多保留 256 份安全副本，每份最大 1 MiB。已处理的副本保留 30 天，每个项目最多 20 份。

## Pro 中的文件和 YAML {{pro}} {#pro}

Phoenix MCP Pro 还会记录对 `www`、`themes` 和 `custom_templates` 文件夹中文本文件的写入、对 YAML 配置的写入，以及对 ESPHome 设备文件的写入。您可以像其他记录一样，从{{label:shell.tabChanges}}中还原它们，但超过 100,000 字节的文件除外。

Pro 在写入文本文件或 YAML 配置之前，还会保留一份安全副本。

如果您切换回 Marketplace 发行版，{{label:shell.tabChanges}}会把这些记录保留为仅供查看的历史。从记录中复制您需要的文本，然后手动应用。
