---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["证据", "电池图表", "修复"], "sectionKeywords": { "step": ["上一条", "下一条", "记录"], "evidence": ["详细信息", "电池图表", "剩余天数", "虚线", "图表", "读数", "离线", "每小时状态"], "judgement": ["判断", "可能正常", "需要处理", "推翻", "理由"], "actions": ["工具栏", "跟进", "询问", "忽略", "重新检查", "打开", "审阅", "删除", "建议的区域", "分组"] } }
---
此窗口显示单个发现：哪里出了问题、从何时开始，以及该如何处理。

左侧显示发现涉及的对象、判断、问题，以及“{{label:health.sectionTodo}}”和“{{label:health.sectionWhy}}”两个部分。“{{label:health.sectionEvidence}}”部分在右侧；窗口较窄时，它会移到其余内容下方。

要让一侧更宽，拖动两侧之间的分隔线，或聚焦分隔线后按左右方向键。每一侧至少保留四分之一宽度。工作区会为每个发现保留分隔线的位置，直到你选择 **{{label:workspace.restoreOriginal}}**，它会把分隔线放回中间。

对于包含多个发现的行，窗口会在证据的位置列出这些发现。选择某个发现的名称即可打开它。

相关：[维护检查](guide:topic.healthChecks)、[无线网络检查](guide:topic.healthRadio)、[安全检查](guide:topic.healthSecurity)

## 证据 {#evidence}

根据问题的不同，你会看到一段日志摘录、待处理更新的版本和发行说明，或集成失败的原因及其背后的设备。如果 Home Assistant 有翻译，原因会用你的语言显示。如果 Home Assistant 指明了它的某个修复所属的集成，你也会看到该集成。

日志摘录、崩溃详情和修复文字会完整显示，包括文件路径。智能体和 AI 模型拿到的是一份副本，Phoenix 会把其中每个路径替换为 `<redacted-path>` 之类的占位符。

报告问题（例如故障或错误）的设备，很少会说得更多。它的发现会显示所属集成以及该设备的其他读数，这些读数往往能说明原因。

对于崩溃，你会看到 Home Assistant 何时崩溃以及崩溃发生在其代码的哪个位置。Home Assistant 会一直保留崩溃报告，直到你删除它们，所以在你删除之前，旧的崩溃会一直是一项发现。

选择实体 ID 可在 Home Assistant 中打开其设置，选择其复制按钮可复制它。日志摘录中提到的设备会打开其设备页面。

电池发现会以图表显示过去 90 天的电量，并用一条虚线标出其趋势到达[{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds)所设电量的位置。

其他一些发现也有图表：

- 读数卡住或超出常见范围时，图表会显示传感器过去 14 天的读数。对于超出范围的读数，图表还会标出这类传感器常见范围的最低值和最高值。
- 掉线和离线设备会显示过去 14 天，每天一行。设备每次离线都有一个标记，因此每晚同一时间的掉线会上下对齐。
- 对于掉线，发现只统计扫描前 7 天内持续 30 分钟或更短的掉线，图表会突出显示这些掉线。
- 占满数据库的实体会以图表显示它在过去 7 天每小时记录了多少条状态。

要查看某个点的数值，请将鼠标悬停在图表上，或聚焦图表后使用方向键。要一次查看所有数值，请选择 **{{label:health.chartTable}}**。

## 审阅 {#judgement}

如果[审阅](guide:window.healthSummary#review)判断该发现确有问题，顶部一行会显示“{{label:health.verdictReal}}”。如果审阅改变了严重程度，你看到的就是审阅给出的严重程度。

判断为“{{label:health.verdictExpected}}”时，它会取代严重程度；判断为“{{label:health.verdictUnsure}}”时，它会显示在严重程度旁边。如果审阅给出了理由，“{{label:health.sectionWhy}}”部分会显示它。

对于许多问题，“{{label:health.sectionWhy}}”部分还会说明它们通常由什么引起，或者为什么重要。判断为“{{label:health.verdictExpected}}”时，它会省略这部分，只显示审阅给出的理由。

审阅从不判断安全发现。

如果判断为“{{label:health.verdictExpected}}”，“{{label:health.sectionTodo}}”部分会说明目前无需操作，并给出问题持续发生时应采取的步骤。

审阅也可能指出几个发现共有的原因。在[摘要](guide:window.healthSummary#review)中，该原因会作为标题，列在它所解释的那组发现上方。只有当审阅没有给该发现单独的理由时，“{{label:health.sectionWhy}}”部分才会显示这个共同原因。

审阅可能会出错。如果它把真正的问题判断为“{{label:health.verdictExpected}}”，请选择 **{{label:health.markReal}}**，这也会恢复规则给出的严重程度。如果它标记的是你家中正常的情况，请选择 **{{label:health.markFine}}**。只有判断为“{{label:health.verdictExpected}}”时，工具栏才会显示 **{{label:health.markReal}}**；其他判断都显示 **{{label:health.markFine}}**。

你的判断会为所有管理员取代审阅的判断，并在该发现存在期间一直有效。只要你的判断还在，之后的审阅都会跳过这个发现。

一个发现只保留一位管理员的判断，以最后设定的人为准。如果你同意审阅的结果，请选择 **{{label:health.useReviewerVerdict}}**，移除该判断并重新显示审阅的判断。只有发现带有管理员判断时，这个按钮才会出现。

## 在发现之间切换 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 会按 **{{label:health.findings}}** 当前显示的顺序移动，包括展开的分组中的各行。

## 操作 {#actions}

窗口顶部的工具栏显示适用于此发现的操作。对于包含多个发现的一行，其操作会一次应用于所有这些发现。

- 选择 **{{label:health.toolAsk}}**，让健康检查智能体提出修复方案供你批准；如果 Phoenix 没有修复方式，则由它解释该发现。对于 MESA 禁止的设备，智能体看不到该发现，请自行修复。
- 要自己修复，请选择 **{{label:health.toolOpenInHa}}**。对于 Phoenix 自己的访问密钥，**{{label:health.viewAccessKey}}** 会在{{label:shell.tabAccessKeys}}中打开该密钥。
- 自己修复之后，选择 **{{label:health.checkAgain}}** 再次扫描此发现所在的类别。如果健康检查访问已关闭，它会先请你开启。
- 修复加入队列后，**{{label:health.reviewApproval}}** 会在{{label:shell.tabApprovals}}中打开它的请求。
- 你批准后，**{{label:health.removeOne}}** 会删除集成已不再提供的实体，或未使用的辅助元素或脚本。Phoenix 无法恢复已删除的残留实体。**{{label:health.removeAllName}}** 会删除一组残留实体，每 500 个使用一次审批。
- 对于没有区域的设备，**{{label:health.setSuggestedAreasName}}** 按名称把设备移到对应区域，每 100 个一次审批。名称未指向区域或指向多个区域时，请自己设置区域，或询问智能体。
- **{{label:health.ignore}}** 会按你选择的时长为所有管理员隐藏该发现。**{{label:health.ignoreUntilChanged}}** 会在问题变化时让它回来，**{{label:health.ignoreAlways}}** 会一直隐藏它，直到你在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中重新显示它。

紧急停止开关开启时，{{label:health.toolAsk}}、{{label:health.checkAgain}}和各项修复都不可用，但你仍然可以忽略发现和更改判断。更新的发行说明也不会显示。

已批准的修复运行后，Phoenix 会再次检查该发现，只有问题消失后才显示“{{label:health.statusFixed}}”。固件更新后，Phoenix 最多等待 10 分钟，让设备以新版本重新上线。
