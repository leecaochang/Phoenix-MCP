---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["授权", "同意", "扫描"], "sectionKeywords": { "access": ["一小时", "延长", "结束", "同意", "重新开启"], "scan": ["取消", "进度", "重新扫描", "扫描失败", "百分比", "速率限制"], "results": ["摘要", "覆盖范围", "发送的内容", "发送给 AI 模型"], "language": ["翻译", "显示原文", "语言"], "review": ["共同原因", "多个发现背后的原因", "审阅模型", "未审阅"] } }
---
您的健康访问、扫描，以及上次扫描发现内容的简短说明。

## 健康访问 {#access}

健康检查智能体需要健康访问才能读取家中信息并提出修复方案。如果健康访问已关闭，扫描、**{{label:health.toolAsk}}** 或其他需要它的操作会先打开一个对话框，显示健康访问允许做什么。

在对话框中同意后，Phoenix 会开启健康访问，然后执行您要求的操作。

健康访问开启期间，所有需要它的操作都会直接进行，不显示对话框。**{{label:health.toolAsk}}** 会打开 {{label:shell.agentChat}}，请健康检查智能体查看这个发现。

如果健康访问将在五分钟内结束，**{{label:health.toolAsk}}** 会先打开对话框，以免智能体回答到一半被中断。您同意后，Phoenix 会把健康访问延长一小时；如果已达到八小时，则重新开启。

健康访问持续一小时。健康访问开启期间，工具栏上的 **{{label:health.accessExtend}}** 会增加一小时，最多到您同意后的八小时。**{{label:health.accessEnd}}** 会结束它。访问结束后，**{{label:health.accessReopen}}** 会再开启一小时，但不会重新扫描。

相关：[健康访问如何运作](guide:topic.healthAccess)

## 扫描 {#scan}

第一次扫描前，请选择 **{{label:health.scanStart}}**。如果尚未设置 AI 提供商账户，窗口会改为请您添加一个，因为每次扫描都需要 AI 模型。之后，请选择工具栏上的 **{{label:health.rescan}}**。

扫描会按类别逐一检查整个家，并在一颗跳动的心下方显示每个类别的进度。选择这颗心即可取消扫描。整个家同一时间只运行一次扫描。

健康模型审阅发现时，这颗心会显示“{{label:health.analyzing}}”以及审阅的进度。审阅通常需要几分钟，在家里运行的模型服务器上会久得多。

只有完成的扫描才会替换结果。如果您取消扫描、AI 模型调用失败或健康访问结束，之前的结果会重新显示，“{{label:health.scanFailedLabel}}”会说明原因。取消或模型调用失败也会结束您的健康访问。遇到临时故障（例如速率限制）时，Phoenix 会再尝试一次模型请求。

扫描只读取。每个类别最多有 90 秒完成。

## 结果 {#results}

磁贴显示每种严重程度各有多少未处理的发现，以及有多少为“{{label:health.verdictExpected}}”。选择某个磁贴，可在“{{label:health.findings}}”中只显示这些发现；再次选择则显示全部。

在“{{label:health.summaryHeading}}”下，健康模型会列出最重要的“{{label:health.severityHigh}}”和“{{label:health.severityMedium}}”问题，然后列出最多五项“{{label:health.noteworthy}}”要做的事。图标显示每一项涉及的内容，例如某个集成的标志或某个自动化。最后一项说明上次扫描中有多少问题已经消失。

展开 **{{label:health.coverage}}** 可查看每个类别检查了多少项。“{{label:health.coverageOff}}”和“{{label:health.coverageSkipped}}”表示这次扫描没有检查该类别，因此没有发现。“{{label:health.coverageTimedOut}}”表示该类别保留之前的发现，每个都标为“{{label:health.statusNotScanned}}”。

“{{label:health.coverageFailed}}”表示该类别遇到了错误，这次没有发现。

展开 **{{label:health.sentTitle}}** 可查看 Phoenix 发送给 AI 模型的确切内容。“{{label:health.sentSummary}}”下包含问题类型、计数、名称和审阅给出的一句话理由，但不包含依据或日志摘录。名称或理由中可能含有实体 ID。

“{{label:health.sentReview}}”下包含名称、区域、依据和日志摘录，其中每个电子邮件地址都替换为“[email]”。它还包含可能解释问题的近期事件，例如 Home Assistant 何时启动、会重启或重新加载其某个部分的自动化，以及其日志中的问题。Phoenix 从不发送有关护栏隐藏的设备的发现。

对于云端模型，Phoenix 会把日志摘录中的 IP 地址和登录失败的主机名替换为占位符，例如 `<public-address>`。

**{{label:health.clearResults}}** 会删除上次扫描的结果和每位管理员的判断，但保留已忽略的发现、排除项和设置。Phoenix 会取消仍在等待审批的修复。在下次扫描之前，健康检查智能体没有可修复的发现。下次扫描不会把任何发现标为“{{label:health.statusNew}}”，因为没有可以比较的结果。

## 审阅 {#review}

扫描结束后，健康模型会审阅这些发现。请在[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model)中选择该模型。如果它的账户已不存在，审阅会使用 {{label:shell.agentChat}} 的模型。

一个原因能解释多个发现时，模型会在“{{label:health.causesTitle}}”下指出它。例如，一台网络存储离线后，它的备份和硬盘传感器也随之出问题。展开原因下方的数量即可列出它涵盖的发现。选择某个名称可打开该项在 Home Assistant 中的页面，选择它的复制按钮可复制其 ID。

如果有发现未被审阅，窗口会显示有多少个。如果没有模型审阅这些发现，窗口会说明只按扫描规则排序。

相关：[健康检查审阅如何运作](guide:topic.healthReview)

## 语言 {#language}

健康模型用扫描开始时面板显示的语言写审阅的原因、成因和摘要。设备、自动化等项目的名称保持 Home Assistant 显示的样子。

如果之后把面板切换到另一种语言，此窗口会说明审阅使用的语言。要用面板的语言阅读审阅，请选择工具栏上的**翻译为**。

翻译需要健康访问，审阅的文字会发送给健康模型。Phoenix 会核对每条译文是否保留了原文的数字、实体 ID 和项目名称。未通过核对的说明保持原来的语言，窗口会说明有几条未通过。

在下次扫描前，所有用译文语言阅读审阅的人看到的是同一份译文。选择工具栏上的 **{{label:health.showOriginal}}** 显示原文。再选择一次显示译文。
