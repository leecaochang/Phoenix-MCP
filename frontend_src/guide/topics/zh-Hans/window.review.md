---
{ "id": "window.review", "title": "{{label:workspace.review}}", "parent": "workspace.approvals", "order": 2, "keywords": ["差异", "比较", "决定"], "sectionKeywords": { "health-plan": ["计划", "健康检查", "多项修复", "开关"], "value": ["密码", "机密", "输入值"], "reject": ["原因", "拒绝请求"], "change": ["更改前", "更改后", "预览", "代码编辑器", "并排", "使用方", "关联", "删除"] } }
---
查看所选请求会更改什么，以便您做出决定。已决定的请求会保留在{{label:workspace.review}}中，并显示其结果。

## 剩余时间 {#context}

标题上方显示提出请求的访问密钥。标题下方的框显示请求的状态；对于待处理请求，还显示过期前的剩余时间以及批准后会发生什么。请求处理后，框中说明请求的结果。

已过期的请求无法批准，因此只提供 **{{label:approvals.reject}}**，它会把请求以已过期状态关闭。

## {{label:approvals.approve}} {#approve}

立即运行请求，不再询问。Phoenix 会先检查它是否仍被允许：密钥以及请求背后的登录必须仍然有效，其能力不能设为{{label:caps.modeDeny}}，紧急停止开关必须关闭。如果某项检查未通过，请求会在不运行的情况下关闭。

如果操作失败，请求会以失败结束，您也无法再次批准它。如果您仍然想要该更改，请让智能体重试。

对设备的操作无法撤销。要撤销大多数配置更改，请从[{{label:shell.tabChanges}}](guide:topic.configurationHistory#restore)还原早期版本。

相关：[您批准后会发生什么](guide:topic.approvalLifecycle#approve)

### 需要输入值的请求 {{pro}} {#value}

有些请求需要一个智能体永远看不到的值，例如密码。在框中输入它，然后选择 **{{label:approvals.approve}}**。Phoenix 不会保留这个值，因此新的请求会再次要求输入。

需要输入值的请求只能在此窗口中单独批准。您不能把它加入批量操作，也不能从 [{{label:agentchat.title}}](guide:window.agentChat#approvals) 批准它。

## {{label:approvals.reject}} {#reject}

拒绝请求。**{{label:approvals.reject}}** 会在{{label:approvals.approve}}和{{label:approvals.reject}}按钮的位置打开一个用于填写可选原因的框。智能体会收到该原因，并可以据此调整下一次提议。按 Enter 或选择 **{{label:approvals.confirmReject}}** 拒绝，或选择 **{{label:common.cancel}}** 退出。

如果您在 {{label:agentchat.title}} 中为此请求选择 **{{label:agentchat.reject}}**，Phoenix 会发送您在这里输入的原因。

## 健康检查计划 {#health-plan}

当健康检查智能体在一次回答中提出多项修复时，{{label:workspace.review}}在左侧显示所选的修复，在右侧显示整个计划。拖动分隔线，可以给任一侧更多空间。窗口较窄时，计划显示在修复下方。

关闭不需要的修复旁边的开关，然后选择计划顶部的 **{{label:approvals.planApproveName}}**。保持开启的修复会逐一执行，其中一项失败不会阻止其余各项。已关闭的修复会以“{{label:approvals.planLeftOut}}”为理由被拒绝。

有些修复从不加入计划，例如固件更新或重启。它们各自作为单独的请求等待。

## 更改 {#change}

更改的显示方式取决于请求做什么：

- 配置和 YAML：{{label:common.before}} 和 {{label:common.after}} 并排显示。在 **{{label:changes.lineViewShort}}** 和 **{{label:changes.codeEditorShort}}** 之间切换，或把两侧上下堆叠。在 Pro 中，{{label:common.after}} 还会显示 YAML 更改新加载的每个文件。
- 仪表盘、卡片和能源仪表盘：**{{label:common.diff}}** 或 **{{label:common.preview}}**。**{{label:common.preview}}** 会以您的权限运行卡片，但您无法点击卡片。请求会以您上次选择的视图打开，首次为 **{{label:common.preview}}**。
- 更改一张卡片，即使它嵌在其他卡片深处：**{{label:common.preview}}** 会绘制整张外层卡片，并提供 **{{label:common.before}}** 和 **{{label:common.after}}**。
- 更改多张卡片：在一排按钮中选择要查看的卡片。如果预览遗漏了任何更改，会有说明提示，**{{label:common.diff}}** 会显示这些更改。
- 对设备的操作：操作、其目标，以及护栏允许、暂缓或拒绝的内容。
- 删除、重命名、辅助元素、集成等系统操作：请求为何需要您的审批，以及将发生什么。还会列出使用该项目的内容和提及它的 Phoenix 设置。展开 **{{label:approvals.previewAllDetails}}** 查看全部。
- 对多个实体做同一项注册表更改：每个实体的更改前后，以及暂缓它的任何护栏的判断。批准时，Phoenix 会再次检查每个实体，跳过不再通过的实体。
- 删除待办事项：每个事项及其状态，并提示删除后无法找回。

护栏检查过的请求会把判断折叠成一行，例如 **{{label:approvals.rulesFold}}: {{label:approvals.rulesAllowed}}**。展开即可查看原因。

仪表盘更改送到您这里之前，Phoenix 会测试其中的新模板。如果某个模板运行太久或超出限制，或测试本身失败，Phoenix 会拒绝该更改。预览从不绘制含 Jinja 模板的卡片，而是以文本显示其配置。

Phoenix 会在此浏览器中记住您的选择：{{label:changes.codeEditorShort}} 还是 {{label:changes.lineViewShort}}，两侧是否上下堆叠，以及 {{label:common.diff}} 还是 {{label:common.preview}}。{{label:shell.tabChanges}}使用相同的选择。

## 在请求间切换 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 可在不离开{{label:workspace.review}}的情况下在列表中移动。
