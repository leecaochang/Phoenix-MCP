---
{ "id": "window.guardrails", "title": "{{label:workspace.guardrails}}", "parent": "workspace.guardrails", "order": 1, "keywords": ["护栏", "全局规则", "继承", "允许", "确认", "只读", "隐藏"], "sectionKeywords": { "rules": ["继承", "允许", "确认", "只读", "隐藏", "I A C R H"], "which-rule": ["最具体", "域", "区域", "集成", "设备", "实体"], "group-by": ["筛选", "分组", "域", "区域", "集成"], "search": ["筛选", "搜索"], "tree": ["行", "继承自"], "unreadable": ["规则文件", "护栏文件", "修复"] }, "covers": ["frontend_src/views/GuardrailsView.tsx", "frontend_src/components/RuleSelector.tsx", "custom_components/phoenix_mcp/rules.py", "custom_components/phoenix_mcp/rules_gate.py", "custom_components/phoenix_mcp/stored_steps.py"] }
---
设置每个智能体对某个域、区域、集成、设备或实体能做什么。每次更改都会立即保存，并适用于每个访问密钥，包括直通密钥。

## 护栏 {#rules}

每行有五个按钮：

- **{{label:rules.modeInherit}}**：自己没有护栏。该行遵循更宽泛的护栏，详见[适用哪条护栏](guide:#which-rule)。
- **{{label:rules.modeAllow}}**：智能体可以更改它，即使更宽泛的护栏更严格。访问密钥仍决定智能体能否触及它。
- **{{label:rules.modeConfirm}}**：发给它的命令会在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待，直到您批准。删除、启用或禁用它，或更改其实体 ID，也会等待。更改实体的名称、图标或标签则不用等待。
- **{{label:rules.modeReadOnly}}**：智能体可以读取它，但不能更改它。
- **{{label:rules.modeHide}}**：智能体看不到它，也不能更改它。它不会出现在搜索或列表中，智能体也无法读取摄像头的图像。

再次选择当前按钮，即可回到{{label:rules.modeInherit}}。在多行上拖动，可一次设置多行。

使用键盘时，一行的按钮只占一个 Tab 位置。用方向键在按钮之间移动，按 Enter 或空格键设置当前所在的按钮。

## 适用哪条护栏 {#which-rule}

实体遵循为它设置的最具体的护栏。Phoenix 按以下顺序查找，找到第一条护栏就停止：

1. 该实体。
2. 它的设备，然后是该设备所属的主设备。
3. 它的区域。没有自己区域的实体使用其设备的区域。
4. 提供它的集成。
5. 它的域，例如 light 或 lock。

任何层级都没有护栏的实体是允许的。

Home Assistant 的“更改开关的设备类型”辅助元素可以改变开关的类型。它可以变成灯、风扇、门锁、卷帘、警报器或阀门，原来的开关仍会保留。如果新实体的护栏更严格，开关也会遵循它。如需例外，请为开关本身设置护栏。

控制其他实体的实体还受这些实体的护栏约束。例如，隐藏某个开关后，智能体就不能使用会打开它的模板风扇。这适用于：

- 群组，以及由开关转换而来的实体
- 模板实体、通用恒温器、通用恒湿器和通用媒体播放器
- 控制开关的 YAML 灯，以及 Flux 开关
- 会运行动作的 Wake on LAN 开关和 Panasonic Viera 电视
- Home Assistant 通过红外或无线电发射器实体控制的设备

如果仍想让智能体使用其中某一项，请为它设置{{label:rules.modeAllow}}。这对群组或由开关转换而来的实体无效，请改为更改它所控制对象的护栏。

智能体启动场景、脚本或自动化时，Phoenix 会检查该项自己的护栏，以及它的步骤所作用的所有对象的护栏。这包括这些步骤启动的脚本和场景。

其中任何一个设为{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}，Phoenix 就拒绝启动。任何一个设为{{label:rules.modeConfirm}}，或 Phoenix 读不到步骤时，启动会等待您的审批。

更改或删除场景、脚本或自动化时，适用它自己的护栏。如果场景包含设为{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}的实体，Phoenix 还会拒绝更改或删除该场景。

智能体保存脚本或自动化时，Phoenix 以同样的方式检查这次更改为其步骤添加的内容。

如果目标是模板或 `all`，Home Assistant 要到动作运行时才确定目标，Phoenix 无法检查。保存添加或更改了这类动作的脚本或自动化时，需要您的审批。智能体之后启动该脚本或自动化时，Phoenix 不会检查这个目标。

触发器或计划运行自动化时没有智能体参与，因此护栏不适用。

智能体保存蓝图时，护栏也不适用。智能体保存或启动由该蓝图创建的自动化或脚本时，Phoenix 才会检查蓝图的步骤。蓝图被编辑后，已在使用它的自动化会由自己的触发器运行新步骤，而不经过这项检查。要审核每次编辑，请把[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)设为{{label:caps.modeConfirm}}。

例如，把“车库”区域设为{{label:rules.modeConfirm}}，把车库灯设为{{label:rules.modeAllow}}。这样，除这盏灯外，车库里的一切都需要您的审批。

把实体或设备移到另一个区域，可能改变它的护栏。如果移动会让实体得到更宽松的护栏，Phoenix 会对这次移动应用实体当前的护栏。智能体无法把灯移出{{label:rules.modeReadOnly}}区域，把灯移出{{label:rules.modeConfirm}}区域则需要您的审批。

如果您重命名实体，它的护栏会跟着它。如果您删除实体后又用同一实体 ID 重新添加，它的护栏会适用于新实体。如果它的 ID 变了，请重新设置护栏。[安全检查](guide:topic.healthSecurity#checks)会报告不再适用于任何内容的护栏。

智能体通过没有实体的动作发送通知时，例如手机的通知动作，适用 notify 域上的护栏。

如果有任何护栏设为{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}，直通密钥就不能创建区域、楼层、标签或类别。它也不能更改没有实体的集成、设备、区域或楼层，以及没有任何内容使用的标签或类别。

对设备的更改，例如重命名它或更改 Zigbee 设置，Phoenix 会把它当作整体，对照该设备的每个实体检查。没有实体的设备，对它的更改无法等待审批，因此除{{label:rules.modeAllow}}外，任何护栏下 Phoenix 都会拒绝。

## {{label:selectBy.menu}} {#group-by}

用 **{{label:selectBy.menu}}** 按域、区域或集成给列表分组。每个分组行为该域、区域或集成设置护栏，它的设备和实体列在其下。要只看一个分组，请在 **{{label:selectBy.menu}}** 旁边的列表中选择它。**{{label:selectBy.reset}}** 会重新按域分组并显示所有分组。

按域分组时，设备会出现在它有实体的每个域下，只显示该域的实体。没有区域或集成的实体列在 **{{label:rules.noArea}}** 或 **{{label:rules.noIntegration}}** 下。这些分组没有自己的护栏。

如果某个域、区域或集成设有护栏，但列表中没有它的设备或实体，它仍有自己的一行。用这一行更改或移除该护栏。

## 查找 {#search}

在筛选框中输入文字，按名称或 ID 查找分组、设备或实体。匹配不区分大小写和重音，也忽略空格、点、下划线和连字符。筛选只改变显示的内容。

## 列表 {#tree}

选择分组或设备，显示其中的内容。每个名称后的文字显示适用于该行的护栏。自己没有护栏的行会说明护栏来自哪里，例如：“确认”，继承自域 lock。

同样的行也可以在 Home Assistant 自己的页面中设置。参见[{{label:settings.injectLabel}}](guide:window.settingsGeneral#inject)。

## Phoenix 无法读取护栏时 {#unreadable}

如果 Phoenix 无法读取护栏文件，列表上方会显示横幅，[{{label:attention.title}}](guide:window.attention)中也会出现一项。在您修复文件之前，所有实体对智能体都保持隐藏，期间您也无法更改护栏。请查看 Home Assistant 日志了解原因。要清空护栏重新开始，请使用[{{label:settings.wipeRulesLabel}}](guide:window.settingsSafety#wipe-rules)。

相关：[权限如何判定](guide:topic.permissionResolution)、[规则端点](guide:topic.adminApiRules)
