---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["依据", "证据", "电池图表", "修复"], "sectionKeywords": { "step": ["上一条", "下一条", "记录"], "evidence": ["详细信息", "图表", "日志摘录", "崩溃"], "judgement": ["判断", "可能正常", "需要处理", "推翻"], "actions": ["工具栏", "跟进", "询问", "忽略", "重新检查", "打开", "审阅", "删除", "建议的区域", "分组"] } }
---
此窗口显示单个发现：哪里出了问题、从何时开始，以及该如何处理。

左侧显示发现涉及的对象、判断、问题，以及“{{label:health.sectionTodo}}”和“{{label:health.sectionWhy}}”两个部分。“{{label:health.sectionEvidence}}”部分在右侧；窗口较窄时，它会移到其余内容下方。

要让一侧更宽，拖动两侧之间的分隔线，或聚焦分隔线后按左右方向键。每一侧至少保留四分之一宽度。工作区会为每个发现保留分隔线的位置，直到您选择 **{{label:workspace.restoreOriginal}}**，它会把分隔线放回中间。

对于包含多个发现的行，窗口会在依据的位置列出这些发现。选择某个发现的名称即可打开它。

相关：[维护检查](guide:topic.healthChecks)、[无线网络检查](guide:topic.healthRadio)、[安全检查](guide:topic.healthSecurity)

## 依据 {#evidence}

根据问题的不同，您会看到一段日志摘录、待安装更新的版本和发行说明，或集成失败的原因及其背后的设备。如果 Home Assistant 有翻译，原因会用您的语言显示。如果 Home Assistant 指明了它的某个修复项所属的集成，您也会看到该集成。

日志摘录、崩溃详情和修复项文字会完整显示，包括文件路径。智能体和 AI 模型拿到的是一份副本，Phoenix 会把其中每个路径替换为 `<redacted-path>` 之类的占位符。

报告问题（例如故障或错误）的设备，很少会说得更多。它的发现会显示所属集成以及该设备的其他读数，这些读数往往能说明原因。

对于崩溃，您会看到 Home Assistant 何时崩溃以及崩溃发生在其代码的哪个位置。Home Assistant 会一直保留崩溃报告，直到您删除它们，所以在您删除之前，旧的崩溃会一直是一项发现。

选择实体 ID 可在 Home Assistant 中打开其设置，选择其复制按钮可复制它。选择日志摘录中提到的设备，可打开其设备页面。

有些发现带有图表，例如电池发现或读数卡住的发现。要查看某个点的数值，请将鼠标悬停在图表上，或聚焦图表后使用方向键。要一次查看所有数值，请选择 **{{label:health.chartTable}}**。

相关：[发现图表](guide:topic.healthCharts)

## 审阅 {#judgement}

如果[审阅](guide:topic.healthReview#verdicts)判断了该发现，顶部一行会显示它的判断，“{{label:health.sectionWhy}}”部分会显示它给出的理由。

审阅可能会出错。如果它把真正的问题判断为“{{label:health.verdictExpected}}”，请选择 **{{label:health.markReal}}**，这也会把严重程度改回规则给出的级别。如果它标记的是您家中正常的情况，请选择 **{{label:health.markFine}}**。只有判断为“{{label:health.verdictExpected}}”时，工具栏才会显示 **{{label:health.markReal}}**。其他判断都显示 **{{label:health.markFine}}**。

如果您同意审阅的结果，请选择 **{{label:health.useReviewerVerdict}}**，移除管理员的判断并重新显示审阅的判断。审阅会跳过带有管理员判断的发现。如果在设有该判断期间运行过扫描，该发现在下次审阅之前不会显示任何判断。只有发现带有管理员判断时，这个按钮才会出现。

相关：[发现的判断](guide:topic.healthVerdicts)

## 在发现之间切换 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 会按 **{{label:health.findings}}** 当前显示的顺序移动，包括展开的分组中的各行。

## 操作 {#actions}

工具栏显示适用于此发现的操作。对于包含多个发现的一行，其操作会一次应用于所有这些发现。

- 选择 **{{label:health.toolAsk}}**，让健康检查智能体提出修复方案供您批准。如果 Phoenix 没有修复方式，智能体会改为解释该发现。
- 如果护栏隐藏了某个设备，智能体就看不到它，请自行修复该发现。
- 对于某些单个发现，工具栏会显示该修复自己的按钮，例如 **{{label:health.rebuildRoutes}}**，而不是 **{{label:health.toolAsk}}**。选择它即可把修复加入队列。
- 当修复需要替换缺失的对象时，请选择 **{{label:health.chooseReplacement}}**，选择要改用的实体，再选择 **{{label:health.replace}}** 将修复加入队列。
- 要自己修复，请选择 **{{label:health.toolOpenInHa}}**。如果发现与 Phoenix 自己的某个访问密钥有关，请改为选择 **{{label:health.viewAccessKey}}**，并在{{label:shell.tabAccessKeys}}中修复该密钥。
- 自己修复之后，选择 **{{label:health.checkAgain}}** 再次扫描此发现所在的类别。如果健康访问已关闭，Phoenix 会先请您开启。
- 修复加入队列后，**{{label:health.reviewApproval}}** 会在{{label:shell.tabApprovals}}中打开它的请求。
- 您批准后，**{{label:health.removeOne}}** 会删除未使用的辅助元素或脚本、没有实体的设备，或集成已不再提供的遗留实体。Phoenix 无法找回已移除的设备或遗留实体。
- 在 Phoenix MCP Pro 中，**{{label:health.removeOne}}** 还会删除您手动安装且未使用的自定义集成。Phoenix 无法找回它。
- **{{label:health.removeAllName}}** 会删除一组遗留实体，每 500 个使用一次审批。
- 对于没有区域的设备，**{{label:health.setSuggestedAreasName}}** 按名称把设备移到对应区域，每 100 个一次审批。名称未指向区域或指向多个区域时，请自己设置区域，或询问智能体。
- **{{label:health.ignore}}** 会按您选择的时长为所有管理员隐藏该发现。**{{label:health.ignoreUntilChanged}}** 会在问题变化时让它回来，**{{label:health.ignoreAlways}}** 会一直隐藏它，直到您在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中重新显示它。

用修复自己的按钮把修复加入队列时，{{label:agentchat.title}} 会打开该修复，而不询问任何模型。请在那里批准或拒绝它，就像处理 **{{label:health.toolAsk}}** 得到的修复一样。如果您离开聊天，该修复仍会等待。如果 Phoenix 无法把修复加入队列，例如因为护栏拒绝了它，{{label:agentchat.title}} 会告诉您原因。

紧急停止开关开启时，{{label:health.toolAsk}}、{{label:health.checkAgain}}和各项修复都不可用，但您仍然可以忽略发现和更改判断。更新的发行说明也不会显示。

已批准的修复运行后，Phoenix 会再次检查该发现，只有问题消失后才显示“{{label:health.statusFixed}}”。固件更新后，Phoenix 最多等待 10 分钟，让设备以新版本重新上线。
