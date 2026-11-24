---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["授权", "同意", "扫描"], "sectionKeywords": { "access": ["一小时", "延长", "结束", "同意"], "scan": ["取消", "进度"], "results": ["摘要", "覆盖范围", "发送的内容", "发送给 AI 模型"], "review": ["可能正常", "判断", "共同原因", "多个发现背后的原因", "决策模型", "审阅模型", "控制路径", "冲突", "重复"] } }
---
你的健康检查访问、扫描，以及上次扫描发现内容的简短说明。

## 健康检查访问 {#access}

健康检查智能体需要健康检查访问才能读取家中信息并提出修复方案。你的访问权限关闭时，**{{label:health.scanStart}}** 和 **{{label:health.askAgent}}** 会先请你用 **{{label:health.consentAgree}}** 开启它。

智能体只能修复当前扫描的发现，并且只用每个发现自己的修复方式，每项修复都会等待你的批准。如果不想让扫描接触用户、登录会话、令牌、YAML 文件和 Phoenix 自身的密钥，请在[{{label:settings.healthLabel}}](guide:window.settingsHealth#security)中关闭安全检查。

健康检查访问持续一小时。**{{label:health.accessExtend}}** 增加一小时，最多到你同意后的八小时；**{{label:health.accessEnd}}** 会将其停止。如果你在临近结束时才批准某项修复，Phoenix 会取消它，而不是运行它。

只有你能使用你的健康检查访问，其他管理员各自开始自己的访问权限。如果你不再是管理员，它会提前结束，但 Home Assistant 重启不会结束它。它结束时，Phoenix 会取消它仍在等待批准的修复。

## 扫描 {#scan}

**{{label:health.scanStart}}** 按部分逐一检查整个家，并显示每个部分的进度。**{{label:health.scanCancel}}** 会将其停止。已完成的部分保留新结果，其余部分保留之前的结果。整个家同一时间只运行一次扫描。

健康模型审阅发现时，窗口会显示“{{label:health.analyzing}}”。之后结果会取代进度。

扫描只读取。每个部分最多有 90 秒完成。

## 结果 {#results}

计数显示每种严重程度各有多少未处理的发现，以及有多少为“{{label:health.verdictExpected}}”。扫描后，健康模型会写一段简短摘要，显示在计数下方的“{{label:health.summaryHeading}}”下。

展开 **{{label:health.coverage}}** 可查看每个部分检查了多少项。显示为“{{label:health.coverageOff}}”或“{{label:health.coverageSkipped}}”的部分这次没有任何发现。显示为“{{label:health.coverageTimedOut}}”的部分保留之前的发现，并标为“{{label:health.statusNotScanned}}”。

展开 **{{label:health.sentTitle}}** 可查看 Phoenix 发送给 AI 模型的确切内容。“{{label:health.sentSummary}}”下包含问题类型、计数和名称，但绝不包含实体 ID 或日志文本。“{{label:health.sentReview}}”下包含名称、区域、证据和日志摘录，其中每个电子邮件地址都替换为“[email]”。Phoenix 从不发送有关 MESA 禁止的设备的发现。

**{{label:health.clearResults}}** 会为所有管理员删除上次扫描的结果，但保留已忽略的发现、排除项和设置。Phoenix 会取消仍在等待批准的修复；在下次扫描之前，健康检查智能体没有可修复的发现。下次扫描不会把任何发现标为“{{label:health.statusNew}}”，因为没有可以比较的结果。

## 审阅 {#review}

扫描结束后，健康模型会审阅这些发现。请在[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model)中选择该模型。扫描规则只能看出某个读数对房间来说不可能，但模型能看出它来自烤箱。

对每个发现，模型会给出一句理由和一个判断：“{{label:health.verdictReal}}”、对这个家来说“{{label:health.verdictExpected}}”，或“{{label:health.verdictUnsure}}”。它也可以调高或调低严重程度。

同一类的发现很多时，模型会根据几个示例一起审阅，就像“{{label:health.findings}}”窗口折叠它们一样。“{{label:health.severityHigh}}”发现，以及有关安全设备（例如烟雾传感器和门锁）的发现，它总是逐个审阅。

列表很长时，Phoenix 会最多分成四个请求同时发送。放不下的发现保持未审阅，窗口会显示有多少个。

一个原因能解释多个发现时，模型会在“{{label:health.causesTitle}}”下指出它。例如，一台网络存储离线后，它的备份和硬盘传感器也随之出问题。展开原因下方的数量即可列出它涵盖的发现。

如果[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model)和 {{label:shell.agentChat}} 都没有 AI 模型，[决策提供商](guide:window.settingsProviders#decision-provider)会给出不带理由的判断。如果也没有决策提供商，就只按扫描规则排序，窗口会说明这一点。

审阅还会读取自动化驱动每个设备的方式：直接控制、通过场景或脚本，或者按区域、楼层、标签或设备。

当多个自动化在同一设备上相互抵消，或在同一时间重复同一操作时，它会报告一个“{{label:health.sectionControl}}”发现。例如，日落时把同一盏灯开了又关的自动化属于冲突，而一个时间开、另一个时间关属于正常。没有 AI 模型时，“{{label:health.coverage}}”会把此部分显示为“{{label:health.coverageSkipped}}”。

你自己从仪表板或用语音运行的场景和脚本也会计入。如果某个自动化在不久后反复撤销它们，例如每隔几分钟或有人移动时，就属于冲突。在固定就寝时间关闭设备的自动化不算。
