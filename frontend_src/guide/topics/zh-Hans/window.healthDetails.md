---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["证据", "电池图表", "修复"], "sectionKeywords": { "evidence": ["详细信息", "电池图表", "剩余天数", "虚线"], "judgement": ["判断", "可能正常", "需要处理", "推翻", "理由"], "actions": ["询问", "忽略", "重新检查", "打开", "审阅", "删除", "建议的区域"] } }
---
此窗口显示单个发现：哪里出了问题、从何时开始，以及该如何处理。

相关：[维护检查](guide:topic.healthChecks)、[无线网络检查](guide:topic.healthRadio)、[安全检查](guide:topic.healthSecurity)

## 证据 {#evidence}

根据问题的不同，你会看到失败集成背后的设备、一段日志摘录，或待处理更新的版本。

电池发现会以图表显示过去 90 天的电量，并用一条虚线标出其趋势到达[{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds)所设电量的位置。要查看某一天的电量，请将鼠标悬停在图表上，或聚焦图表后使用方向键。

## 审阅 {#judgement}

你会看到[审阅](guide:window.healthSummary#review)的判断，以及模型给出的理由（如果有）。如果审阅改变了严重程度，你还会看到扫描规则给出的严重程度。审阅会指出该发现与其他发现的共同原因，并且从不判断安全发现。

如果你不同意审阅的结果，请选择 **{{label:health.markFine}}** 或 **{{label:health.markReal}}**。你的判断会为所有管理员取代审阅的判断，**{{label:health.markReal}}** 还会恢复规则给出的严重程度。它在该发现存在期间一直有效；只要它还在，模型就不会再审阅这个发现。

一个发现只保留一位管理员的判断，以最后设定的人为准。要回到审阅的判断，请选择 **{{label:health.useReviewerVerdict}}**，即使判断是其他管理员设定的，也会被移除。

## 操作 {#actions}

- 选择 **{{label:health.askAgent}}**，让健康检查智能体提出修复方案供你批准。如果 Phoenix 没有修复方式，按钮会显示为 **{{label:health.askExplain}}**。对于 MESA 禁止的设备，智能体看不到该发现，请自行修复。
- 要自己修复该项目，请选择 **{{label:health.openInHa}}**。
- 自己修复之后，选择 **{{label:health.checkAgain}}** 再次扫描此发现所在的部分。需要你的健康检查访问。
- 修复加入队列后，**{{label:health.reviewApproval}}** 会在{{label:shell.tabApprovals}}中打开它的请求。
- 你批准后，**{{label:health.removeOne}}** 会删除集成已不再提供的实体，或未使用的辅助元素或脚本。Phoenix 无法恢复已删除的残留实体。对于一组残留实体，**{{label:health.removeAllName}}** 会在一次审批中把它们全部删除。
- 对于没有区域的设备，**{{label:health.setSuggestedAreasName}}** 会在一次审批中把每个设备移到其名称所指的那个区域。如果名称没有指向区域或指向多个区域，请自己设置该设备的区域，或询问智能体。
- **{{label:health.ignore}}** 会按你选择的时长为所有管理员隐藏该发现。**{{label:health.ignoreUntilChanged}}** 会在问题变化时让它回来，**{{label:health.ignoreAlways}}** 会一直隐藏它，直到你在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中重新显示它。

已批准的修复运行后，Phoenix 会再次检查该发现，只有问题消失后才显示“{{label:health.statusFixed}}”。固件更新后，Phoenix 最多等待 10 分钟，让设备以新版本重新上线。
