---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["证据", "电池图表", "修复"], "sectionKeywords": { "step": ["上一条", "下一条", "记录"], "evidence": ["详细信息", "电池图表", "剩余天数", "虚线", "图表", "读数", "离线", "每小时状态"], "judgement": ["判断", "可能正常", "需要处理", "推翻", "理由"], "actions": ["工具栏", "询问", "忽略", "重新检查", "打开", "审阅", "删除", "建议的区域", "分组"] } }
---
此窗口显示单个发现：哪里出了问题、从何时开始，以及该如何处理。

相关：[维护检查](guide:topic.healthChecks)、[无线网络检查](guide:topic.healthRadio)、[安全检查](guide:topic.healthSecurity)

## 证据 {#evidence}

根据问题的不同，你会看到一段日志摘录、待处理更新的版本和发行说明，或集成失败的原因及其背后的设备。如果 Home Assistant 有翻译，原因会用你的语言显示。如果 Home Assistant 指明了它的某个修复所属的集成，你也会看到该集成。

如果问题的原因或风险不明显，发现还会说明它通常为什么发生，或者为什么重要。

报告问题的传感器很少说明问题是什么。它的发现会显示所属集成以及该设备的其他读数，这些读数往往能说明原因。

对于崩溃，你会看到 Home Assistant 何时崩溃以及崩溃发生在其代码的哪个位置。Home Assistant 会一直保留崩溃报告，直到你删除它们，所以在你删除之前，旧的崩溃会一直是一项发现。

该发现背后的读数和设置值（例如链路质量或登录封禁阈值）收在 **{{label:health.evidenceDetails}}** 下，选择它才会显示。

选择实体 ID 可在 Home Assistant 中打开其设置，选择其复制按钮可复制它。日志摘录中提到的设备会打开其设备页面。

电池发现会以图表显示过去 90 天的电量，并用一条虚线标出其趋势到达[{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds)所设电量的位置。

其他一些发现也有图表：

- 读数卡住或不可能的读数会以图表显示传感器过去 14 天的读数。对于不可能的读数，图表还会标出这类传感器可能的最低值和最高值。
- 掉线和离线设备会显示过去 14 天，每天一行。设备每次离线都有一个标记，因此每晚同一时间的掉线会上下对齐。
- 占满数据库的实体会以图表显示它在过去 7 天每小时记录了多少条状态。

要查看某个点的数值，请将鼠标悬停在图表上，或聚焦图表后使用方向键。要一次查看所有数值，请选择 **{{label:health.chartTable}}**。

## 审阅 {#judgement}

你会看到[审阅](guide:window.healthSummary#review)的判断，以及模型给出的理由（如果有）。如果审阅改变了严重程度，窗口顶部显示的就是审阅给出的严重程度。审阅从不判断安全发现。

如果该发现与其他发现有共同原因，你会看到该原因而不是理由。在[摘要](guide:window.healthSummary#review)中，该原因会作为标题，列在它所解释的那组发现上方。

如果你不同意审阅的结果，请选择 **{{label:health.markFine}}** 或 **{{label:health.markReal}}**。你的判断会为所有管理员取代审阅的判断，**{{label:health.markReal}}** 还会恢复规则给出的严重程度。它在该发现存在期间一直有效；只要它还在，模型就不会再审阅这个发现。

一个发现只保留一位管理员的判断，以最后设定的人为准。要回到审阅的判断，请选择 **{{label:health.useReviewerVerdict}}**，即使判断是其他管理员设定的，也会被移除。

## 在发现之间切换 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 会按 **{{label:health.findings}}** 当前显示的顺序移动，包括展开的分组中的各行。

## 操作 {#actions}

窗口顶部的工具栏显示适用于此发现的操作。对于包含多个发现的一行，其操作会一次应用于所有这些发现。

- 选择 **{{label:health.toolAsk}}**，让健康检查智能体提出修复方案供你批准；如果 Phoenix 没有修复方式，则由它解释该发现。对于 MESA 禁止的设备，智能体看不到该发现，请自行修复。
- 要自己修复，请选择 **{{label:health.toolOpenInHa}}**。对于 Phoenix 自己的访问密钥，**{{label:health.viewAccessKey}}** 会在{{label:shell.tabAccessKeys}}中打开该密钥。
- 自己修复之后，选择 **{{label:health.checkAgain}}** 再次扫描此发现所在的类别。需要你的健康检查访问。
- 修复加入队列后，**{{label:health.reviewApproval}}** 会在{{label:shell.tabApprovals}}中打开它的请求。
- 你批准后，**{{label:health.removeOne}}** 会删除集成已不再提供的实体，或未使用的辅助元素或脚本。Phoenix 无法恢复已删除的残留实体。对于一组残留实体，**{{label:health.removeAllName}}** 会在一次审批中把它们全部删除。
- 对于没有区域的设备，**{{label:health.setSuggestedAreasName}}** 会在一次审批中把每个设备移到其名称所指的那个区域。如果名称没有指向区域或指向多个区域，请自己设置该设备的区域，或询问智能体。
- **{{label:health.ignore}}** 会按你选择的时长为所有管理员隐藏该发现。**{{label:health.ignoreUntilChanged}}** 会在问题变化时让它回来，**{{label:health.ignoreAlways}}** 会一直隐藏它，直到你在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中重新显示它。

已批准的修复运行后，Phoenix 会再次检查该发现，只有问题消失后才显示“{{label:health.statusFixed}}”。固件更新后，Phoenix 最多等待 10 分钟，让设备以新版本重新上线。
