---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["问题", "列表", "严重程度"], "sectionKeywords": { "list": ["严重程度", "高", "中", "低", "分组"], "filters": ["搜索", "部分"], "ask": ["智能体", "修复", "选择"] } }
---
上次扫描发现的每个问题，最严重的排在最前。选择一个即可在 [{{label:health.detailsTitle}}](guide:window.healthDetails) 中查看。

## 列表 {#list}

严重程度取决于问题多快会造成故障以及影响范围。按默认[阈值](guide:window.settingsHealth#thresholds)，两周内耗尽的电池即使在 40% 也是“{{label:health.severityHigh}}”。电量 15% 但几乎不下降的电池是“{{label:health.severityLow}}”。

当报告同一问题的发现超过八个时（例如许多统计数据），它们会合并为一行。选择该行即可查看全部。

被[审阅](guide:window.healthSummary#review)判断为对这个家来说正常的发现（例如过季后拔掉的装饰灯）会合并为末尾的一行 **{{label:health.verdictExpected}}**。它们仍留在列表中，但严重程度计数和工具栏徽章不计入它们。选择该行即可查看每一个及其理由。

原因相同的问题合并为一个发现。当集线器或集成停止工作时，它的发现会列出其背后的设备。

## 筛选 {#filters}

只显示一个部分或一种严重程度，或按名称、问题或区域搜索。被忽略的发现会离开列表，并显示在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中。

从工具栏可以打开 [{{label:health.ignoredTitle}}](guide:window.healthIgnored)、[{{label:health.exclusionsTitle}}](guide:window.healthExclusions) 和 [{{label:settings.healthLabel}}](guide:window.settingsHealth) 设置。你忽略某个发现后，工具栏会显示 {{label:health.ignoredTitle}}。

## 询问智能体 {#ask}

要一次询问多个发现，请用 **{{label:health.selectMany}}** 显示复选框，并选择你要询问的发现。然后选择 **{{label:health.askSelectedName}}**。

{{label:shell.agentChat}} 会打开，并把所选发现发送给健康检查智能体。智能体会解释每个发现，并为有修复方式的发现提出修复。每项修复都在 [{{label:shell.tabApprovals}}](guide:workspace.approvals) 中等待你的批准，一起提出的修复会组成[一个计划](guide:window.review#health-plan)。
