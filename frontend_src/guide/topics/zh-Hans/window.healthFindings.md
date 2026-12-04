---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["问题", "列表", "严重程度"], "sectionKeywords": {"export": ["CSV", "电子表格", "Excel", "下载", "保存"],  "list": ["严重程度", "高", "中", "低", "分组", "展开"], "load-more": ["更多行", "100"], "filters": ["搜索", "类别"], "ask": ["智能体", "修复", "选择"] } }
---
此窗口列出上次扫描发现的问题，最严重的排在最前。选择一个即可在 [{{label:health.detailsTitle}}](guide:window.healthDetails) 中查看。

## 列表 {#list}

严重程度取决于问题多快会造成故障以及影响范围。按默认[阈值](guide:window.settingsHealth#thresholds)，两周内耗尽的电池即使在 40% 也是“{{label:health.severityHigh}}”。电量 15% 但几乎不下降的电池是“{{label:health.severityLow}}”。

当报告同一问题的发现超过八个时（例如实体已不再记录的统计数据），它们会合并为一行。选择该行即可一次对它们全部执行操作，或展开该行，让每个发现各占一行显示。

被[审阅](guide:window.healthSummary#review)判断为对这个家来说正常的发现（例如过季后拔掉的装饰灯）会合并为末尾的一行 **{{label:health.verdictExpected}}**。它们仍留在列表中，但严重程度计数和工具栏徽章不计入它们。展开该行并选择一个发现，即可查看其理由。

原因相同的问题合并为一个发现。当集线器或集成停止工作时，它的发现会列出其背后的设备。

## {{label:common.loadMore}} {#load-more}

列表每次显示 100 行，一行折叠多个发现时只算一行。选择 **{{label:common.loadMore}}** 可再显示 100 行。排序和 **{{label:health.exportFindings}}** 仍涵盖所有发现，包括尚未显示的。

## 筛选 {#filters}

按类别或严重程度筛选列表，或只显示“{{label:health.verdictExpected}}”的发现。按名称、问题或区域搜索。被忽略的发现会离开列表，并显示在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中。

从工具栏可以打开 [{{label:health.ignoredTitle}}](guide:window.healthIgnored)、[{{label:health.scopeTitle}}](guide:window.healthScope) 和 [{{label:settings.healthLabel}}](guide:window.settingsHealth) 设置。你忽略某个发现后，工具栏会显示 {{label:health.ignoredTitle}}。

## {{label:health.exportFindings}} {#export}

把列表保存为 CSV 文件，每个发现占一行，包括折叠在同一行中的发现。要选择放入哪些发现，请先筛选列表。

文件把最严重的发现排在最前，“{{label:health.verdictExpected}}”的发现排在最后，各列为{{label:health.exportColId}}、{{label:health.colItem}}、{{label:health.colSection}}、{{label:health.colSeverity}}、{{label:health.exportColVerdict}}、{{label:health.exportColSince}}、{{label:health.colProblem}}、{{label:health.exportColAction}}、{{label:health.colArea}}和{{label:health.colStatus}}。文件不包含[{{label:health.detailsTitle}}](guide:window.healthDetails)中显示的证据。

如果列表中有安全检查的发现，Phoenix 会询问是否把它们放入文件。如果你打算分享文件，请选择“{{label:health.exportExclude}}”。

Excel 可以直接打开该文件。如果你的 Home Assistant 数字格式使用小数逗号（例如德语或法语），文件会按 Excel 的要求用分号分隔各列。

## 询问智能体 {#ask}

要让健康检查智能体查看某个发现，请先选择它，然后在 [{{label:health.detailsTitle}}](guide:window.healthDetails#actions) 中选择 **{{label:health.toolAsk}}**。对于包含多个同类发现的行，智能体会一次收到全部发现。

{{label:shell.agentChat}} 会打开，并把这些发现发送给健康检查智能体。智能体会解释每个发现，并为有修复方式的发现提出修复。每项修复都在 [{{label:shell.tabApprovals}}](guide:workspace.approvals) 中等待你的批准，一起提出的修复会组成[一个计划](guide:window.review#health-plan)。
