---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["授权", "同意", "扫描"], "sectionKeywords": { "access": ["一小时", "延长", "结束", "同意"], "scan": ["取消", "进度"], "results": ["摘要", "覆盖范围", "发送的内容"] } }
---
你的健康访问权限、扫描，以及上次扫描发现内容的简短说明。

## 健康访问权限 {#access}

健康代理需要健康访问权限才能读取家中信息并提出修复方案。选择 **{{label:health.accessStart}}**，并同意它允许的操作：

- 它读取每个设备和实体，MESA 禁止的除外。
- 它只为修复扫描发现的问题而更改内容，并且只在你批准该更改之后。
- 它持续一小时。**{{label:health.accessExtend}}** 增加一小时，最多到你同意后的八小时；**{{label:health.accessEnd}}** 会将其停止。

访问权限只属于你。其他管理员各自开始自己的访问权限。当你不再是管理员时，它就会结束；在时间用完之前，它在 Home Assistant 重启后依然有效。结束时，它仍在等待批准的所有更改都会被取消。

## 扫描 {#scan}

**{{label:health.scanStart}}** 按部分逐一检查整个家，并显示每个部分的进度。**{{label:health.scanCancel}}** 会将其停止。已完成的部分保留新结果，其余部分保留之前的结果。整个家同一时间只运行一次扫描。

扫描只读取。在大多数家中只需几秒钟。

## 结果 {#results}

计数显示每种严重程度有多少未处理的发现。如果你在 Agent Chat 中使用 AI 模型，它会在扫描后写一段简短摘要。**{{label:health.whatWasSent}}** 准确显示模型收到的内容：问题类型、计数和名称，绝不包含实体 ID 或日志文本。

覆盖范围列表显示每个部分检查了什么，以及哪些部分被关闭、超时或被跳过。
