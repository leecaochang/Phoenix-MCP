---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["授权", "同意", "扫描"], "sectionKeywords": { "access": ["一小时", "延长", "结束", "同意"], "scan": ["取消", "进度"], "results": ["摘要", "覆盖范围", "发送的内容", "发送给 AI 模型"], "review": ["可能正常", "判断", "共同原因", "多个发现背后的原因", "决策模型", "审阅模型"] } }
---
你的健康检查访问、扫描，以及上次扫描发现内容的简短说明。

## 健康检查访问 {#access}

健康检查智能体需要健康检查访问才能读取家中信息并提出修复方案。如果健康检查访问已关闭，扫描、**{{label:health.toolAsk}}** 或其他需要它的操作会先打开一个对话框，显示健康检查访问允许做什么。

在对话框中同意后，Phoenix 会开启健康检查访问，然后执行你要求的操作。

健康检查访问开启期间，所有需要它的操作都会直接进行，不显示对话框。**{{label:health.toolAsk}}** 会打开 {{label:shell.agentChat}}，请健康检查智能体查看这个发现。

智能体只能修复当前扫描的发现，并且只用每个发现自己的修复方式，每项修复都会等待你的批准。

安全检查会读取用户、登录会话、令牌和 Phoenix 自身的密钥。如果不想让扫描接触这些内容，请在[{{label:settings.healthLabel}}](guide:window.settingsHealth#security)中关闭它。“{{label:health.sectionTidy}}”类别仍会读取你的 YAML 文件，以找出没有任何地方使用的辅助元素和脚本。

健康检查访问持续一小时。访问进行期间，工具栏上的 **{{label:health.accessExtend}}** 会增加一小时，最多到你同意后的八小时。**{{label:health.accessEnd}}** 会结束它。访问结束后，**{{label:health.accessReopen}}** 会再开启一小时，但不会重新扫描。

修复至少需要剩余 2 分钟的健康检查访问，较慢的修复需要更多时间。如果你在剩余时间更少时批准修复，Phoenix 会取消它，而不是运行它。

只有你能使用你的健康检查访问，其他管理员各自开始自己的访问权限。如果你不再是管理员，它会提前结束，但 Home Assistant 重启不会结束它。它结束时，Phoenix 会取消它仍在等待批准的修复。

[{{label:settings.killSwitchCard}}](guide:topic.killSwitch)开启时，你无法扫描、重新开启或延长健康检查访问、使用 **{{label:health.toolAsk}}**、重新检查发现或将修复加入审批队列。开启该开关会停止正在运行的扫描，并结束所有健康检查访问。

## 扫描 {#scan}

第一次扫描前，请选择 **{{label:health.scanStart}}**。如果尚未设置 AI 提供商账户，窗口会改为请你添加一个，因为每次扫描都需要 AI 模型。之后，请选择工具栏上的 **{{label:health.rescan}}**。

扫描会按类别逐一检查整个家，并在一颗跳动的心下方显示每个类别的进度。选择这颗心即可取消扫描。整个家同一时间只运行一次扫描。

健康模型审阅发现时，这颗心会显示“{{label:health.analyzing}}”以及审阅的进度。Phoenix 根据同一模型上次所用的时间来估算进度。审阅通常需要几分钟，在家里运行的模型服务器上会久得多。

只有完成的扫描才会替换结果。如果你取消扫描、AI 模型调用失败或健康检查访问结束，之前的结果会恢复，“{{label:health.scanFailedLabel}}”会说明原因。取消或模型调用失败也会结束你的健康检查访问。遇到临时故障（例如速率限制）时，Phoenix 会再尝试一次模型请求。

扫描只读取。每个类别最多有 90 秒完成。

## 结果 {#results}

磁贴显示每种严重程度各有多少未处理的发现，以及有多少为“{{label:health.verdictExpected}}”。选择某个磁贴，可在“{{label:health.findings}}”中只显示这些发现；再次选择则显示全部。

在“{{label:health.summaryHeading}}”下，健康模型会列出最重要的“{{label:health.severityHigh}}”和“{{label:health.severityMedium}}”问题，然后列出最多五项“{{label:health.noteworthy}}”要做的事。图标显示每一项涉及的内容，例如某个集成的标志或某个自动化。最后一项说明上次扫描中有多少问题已经消失。

展开 **{{label:health.coverage}}** 可查看每个类别检查了多少项。显示为“{{label:health.coverageOff}}”或“{{label:health.coverageSkipped}}”的类别这次没有检查，也没有发现。显示为“{{label:health.coverageTimedOut}}”的类别保留之前的发现，并标为“{{label:health.statusNotScanned}}”。

显示为“{{label:health.coverageFailed}}”的类别遇到了错误，这次没有发现。

展开 **{{label:health.sentTitle}}** 可查看 Phoenix 发送给 AI 模型的确切内容。“{{label:health.sentSummary}}”下包含问题类型、计数、名称和审阅给出的一句话理由，但不包含证据或日志摘录。名称或理由中可能含有实体 ID。

“{{label:health.sentReview}}”下包含名称、区域、证据和日志摘录，其中每个电子邮件地址都替换为“[email]”。Phoenix 从不发送有关 MESA 禁止的设备的发现。

对于云端模型，Phoenix 会把日志摘录中的 IP 地址和登录失败的主机名替换为占位符，例如 `<public-address>`。

**{{label:health.clearResults}}** 会为所有管理员删除上次扫描的结果，但保留已忽略的发现、排除项和设置。Phoenix 会取消仍在等待批准的修复；在下次扫描之前，健康检查智能体没有可修复的发现。下次扫描不会把任何发现标为“{{label:health.statusNew}}”，因为没有可以比较的结果。

## 审阅 {#review}

扫描结束后，健康模型会审阅这些发现。请在[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model)中选择该模型。如果它的账户已不存在，审阅会使用 {{label:shell.agentChat}} 的模型。扫描规则只能看出某个读数对房间来说不可能，但模型能看出它来自烤箱。

对每个发现，模型会给出一句理由和一个判断：“{{label:health.verdictReal}}”、对这个家来说“{{label:health.verdictExpected}}”，或“{{label:health.verdictUnsure}}”。它也可以调高或调低严重程度。

同一类的发现很多时，模型会根据几个示例一起审阅，就像“{{label:health.findings}}”窗口折叠它们一样。“{{label:health.severityHigh}}”发现，以及有关安全设备（例如烟雾传感器和门锁）的发现，它总是逐个审阅。

列表很长时，Phoenix 会最多分成四个请求同时发送。放不下的发现保持未审阅，窗口会显示有多少个。

一个原因能解释多个发现时，模型会在“{{label:health.causesTitle}}”下指出它。例如，一台网络存储离线后，它的备份和硬盘传感器也随之出问题。展开原因下方的数量即可列出它涵盖的发现。选择某个名称可打开该项在 Home Assistant 中的页面，选择它的复制按钮可复制其 ID。

如果 Phoenix 无法读取健康模型的审阅，[决策提供商](guide:window.settingsProviders#decision-provider)会为最多 30 个发现给出不带理由的判断，最严重的优先。如果也没有决策提供商，就只按扫描规则排序，窗口会说明这一点。

审阅还会把相互抵消或相互重复的自动化报告为[“{{label:health.sectionControl}}”发现](guide:topic.healthChecks#control-paths)。如果 Phoenix 无法读取模型的回答，“{{label:health.coverage}}”会把“{{label:health.sectionControl}}”显示为“{{label:health.coverageSkipped}}”。

## 语言 {#language}

Health 模型用扫描开始时面板显示的语言写审阅的原因、成因和摘要。设备、自动化等项目的名称保持 Home Assistant 显示的样子。

如果之后把面板切换到另一种语言，此窗口会说明审阅使用的语言。要用面板的语言阅读审阅，请选择工具栏上的**翻译为**。

翻译需要 Health 访问权限，审阅的文字会发送给 Health 模型。Phoenix 会核对每条译文是否保留了原文的数字、实体 ID 和项目名称。未通过核对的说明保持原来的语言，窗口会说明有几条未通过。

在下次扫描前，所有用译文语言阅读审阅的人看到的是同一份译文。选择工具栏上的 **{{label:health.showOriginal}}** 显示原文。再选择一次显示译文。
