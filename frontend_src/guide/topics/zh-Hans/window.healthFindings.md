---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["问题", "列表", "严重程度"], "sectionKeywords": { "list": ["严重程度", "高", "中", "低", "分组"], "filters": ["搜索", "部分"], "ask": ["代理", "修复", "选择"] } }
---
上次扫描发现的每个问题，最严重的排在最前。选择一个即可在 [{{label:health.detailsTitle}}](guide:window.healthDetails) 中查看。

## 列表 {#list}

严重程度取决于问题多快会造成故障以及影响范围，而不是单纯的数值。两周内耗尽的电池即使在 40% 也是高，而电量 15% 但几乎不下降的电池是低。

当同一类型的发现超过八个时，例如许多统计信息有相同的问题，它们会合并为一行。选择该行即可查看全部。

被[审阅](guide:window.healthSummary#review)判断为对这个家来说正常的发现（例如过季后拔掉的装饰灯）会合并为末尾的一行 **{{label:health.verdictExpected}}**。它们仍会列出，但不计入计数和工具栏徽章。选择该行即可查看每一个及其理由。

原因相同的问题合并为一个发现。当集线器或集成停止工作时，它的发现会列出其背后的设备，而不是每个设备一个发现。

## 筛选 {#filters}

只显示一个部分或一种严重程度，或按名称、问题或区域搜索。被忽略的发现会离开列表；可在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中查看。

工具栏还可以在工作区上方打开 [{{label:health.ignoredTitle}}](guide:window.healthIgnored)、[{{label:health.exclusionsTitle}}](guide:window.healthExclusions) 和 [{{label:settings.healthLabel}}](guide:window.settingsHealth) 设置。

## 询问代理 {#ask}

选择 **{{label:health.selectMany}}**，勾选发现，然后将它们发送给 Agent Chat 中的健康代理。代理读取每个发现，加以解释，并提出它能做的修复。每项修复都在 [{{label:shell.tabApprovals}}](guide:workspace.approvals) 中等待你的批准，一起提出的修复会组成[一个计划](guide:window.review#health-plan)。
