---
{ "id": "window.mesaEditor", "title": "{{label:workspace.profileEditor}}", "parent": "workspace.mesa", "order": 2, "keywords": ["MESA", "编辑策略"], "sectionKeywords": { "target": ["实体", "设备", "区域", "集成", "域"], "tags": ["语义标签", "能力标签"], "control-mode": ["自主", "确认", "只读", "禁止", "未设置", "审批"], "enforcement": ["建议", "强制执行"], "triggers-automations": ["可能", "触发校验"], "effect": ["可撤销", "撤销代价", "副作用范围"], "privacy-level": ["公开", "普通", "敏感", "受限"], "save": ["放弃", "未保存"], "effective-resolution": ["继承", "来源", "来自", "解析告警"], "from-home-assistant": ["对话框", "上下文", "加号按钮"] } }
---
你在[{{label:workspace.mesaProfiles}}](guide:window.mesaProfiles)中选择的策略，或一个新策略。顶部一行说明它是什么类型的策略并给出其 ID，标题写明它覆盖什么。

## 覆盖范围 {#target}

对于新策略，从列表中选择它覆盖的内容。输入名称或 ID 的一部分可缩小列表，大小写和重音符号不影响匹配。已经有此类策略的目标不会提供。策略保存后，其目标无法更改。

## {{label:mesa.semanticTags}} {#tags}

标准的 MESA 标签，告诉智能体设备是什么、能做什么，例如门锁或加热器。标签不会改变智能体可以做什么。最多添加 6 个。**{{label:mesa.showSuggestions}}** 会列出适合该域的标签。

## {{label:mesa.fieldControlMode}} {#control-mode}

智能体可以如何更改策略覆盖的内容：

- **{{label:mesa.modeAutonomous}}**：用于你信任智能体自行更改的内容。如果{{label:mesa.fieldPrivacyLevel}}为 {{label:mesa.privRestricted}}，MESA 会把它们的操作视为 {{label:mesa.modeConfirm}}。
- **{{label:mesa.modeConfirm}}**：用它亲自审批每个操作。只有在 MESA 强制执行时，操作才会等待你的审批。
- **{{label:mesa.modeReadOnly}}**：即使 MESA 处于 {{label:settings.mesaModeAdvisory}} 模式，也会阻止更改。只有 {{label:settings.mesaModeOff}} 会解除阻止。
- **{{label:mesa.modeProhibited}}**：用于智能体绝不能碰的内容。MESA 强制执行时会阻止对它的操作，在 {{label:settings.mesaModeAdvisory}} 模式下只会警告智能体。
- **{{label:mesa.unset}}**：策略不做决定。由其他策略或内置基线决定，[{{label:workspace.mesaProfiles}}](guide:window.mesaProfiles)中会显示 {{label:mesa.modeInherited}}。

新建的实体策略从实体当前的模式开始。其他新策略从 {{label:mesa.unset}} 开始。

设置模式会替换内置基线，即使模式更宽松。例如，设为 {{label:mesa.modeConfirm}} 的锁域策略会让每把锁变为 {{label:mesa.modeConfirm}}，而不是 {{label:mesa.modeProhibited}}。

相关：[策略如何组合](guide:topic.mesaRules#combining)、[内置基线](guide:topic.mesaRules#baseline)

## {{label:mesa.fieldEnforcement}} {#enforcement}

要在设置中的 **{{label:settings.mesaModeLabel}}** 保持为 {{label:settings.mesaModeAdvisory}} 时让一个设备严格，请将此项设为 **{{label:mesa.modeEnforced}}**。设置为 {{label:settings.mesaModeOff}} 时，不会强制执行任何内容。

**{{label:mesa.modeAdvisory}}**（默认）交由设置决定。更宽泛且设为 {{label:mesa.modeEnforced}} 的策略仍然适用。

相关：[操作违反规则时会发生什么](guide:topic.mesaRules#modes)

## {{label:mesa.fieldTriggersAutomations}} {#triggers-automations}

更改此项是否可能启动自动化。MESA 会用此项检查你的自动化。选择 **{{label:mesa.trigNone}}** 后，如果某个自动化的触发器或条件仍在使用它覆盖的内容，会在[{{label:workspace.advisory}}](guide:window.mesaAdvisory#validation)中显示一条提示。默认为 {{label:mesa.trigUnknown}}。

## 描述效果 {#effect}

**{{label:mesa.fieldReversible}}**、**{{label:mesa.fieldReversibilityCost}}** 和 **{{label:mesa.fieldSideEffectScope}}** 告诉智能体更改是否可以撤销、撤销的代价，以及效果影响的范围。它们为智能体提供信息，但不会阻止任何操作。每项默认都是 {{label:mesa.unset}}。

## {{label:mesa.fieldPrivacyLevel}} {#privacy-level}

此策略向智能体公开的数据有多敏感。默认为 {{label:mesa.privNormal}}。对高度私密或涉及安全的设备，请选择 **{{label:mesa.privRestricted}}**。MESA 会把这些操作视为 {{label:mesa.modeConfirm}}，即使是 {{label:mesa.modeAutonomous}} 策略也一样。

相关：[隐私](guide:topic.mesaRules#privacy)

## 保存 {#save}

选择 **{{label:mesa.save}}** 可立即应用策略。对于已有策略，在你更改内容之前，**{{label:mesa.save}}** 不可用。

更改内容后，**{{label:mesa.discardChanges}}** 会把表单恢复为已保存或建议的状态。对于通过 **{{label:mesa.addProfile}}** 新建的策略，它会关闭表单且不保存。在列表中选择另一条策略也会替换表单，因此未保存的更改会丢失。

保存会用表单显示的内容替换整个策略。表单不显示的字段，例如导入的声明限制或时间窗口，会被移除。供应商策略会变为你自己的策略。

相关：[{{label:workspace.profileEditor}}无法设置什么](guide:topic.mesaCoverage#not-in-editor)

### 触发警告 {#save-warnings}

保存实体策略后，Phoenix 会用它对自动化进行检查。如果发现问题，策略仍会保存，警告会列在表单下方。选择 **{{label:mesa.dismiss}}** 可关闭它们。

### {{label:mesa.delete}} {#delete}

在你确认后移除策略，且无法撤销。它覆盖的内容随后遵循其他策略，或内置基线。

集成自己的供应商策略会在 Home Assistant 下次启动时恢复，除非你已为该集成保存了自己的策略。

建议的策略尚未保存，因此显示 **{{label:mesa.dismiss}}** 而不是 **{{label:mesa.delete}}**。它会对所有管理员隐藏该[建议](guide:window.mesaSuggestions#dismiss)，并关闭表单。

## {{label:mesa.effectiveResolution}} {#effective-resolution}

对于已保存的实体策略，这是合并所有层级后 MESA 使用的值。当某项设置的表现与策略不符时，请查看它。{{label:mesa.colFrom}} 注明每个值来自哪个层级。{{label:mesa.colOrigin}} 说明由谁写入：{{label:mesa.originUser}}表示你，{{label:mesa.originDeveloper}}表示集成供应商策略。

当有规则未能按原样生效时（例如 MESA 忽略了某个覆盖），会出现 {{label:mesa.resolutionWarnings}}。这些警告为英文。

## 来自 Home Assistant 的页面 {#from-home-assistant}

开启[{{label:settings.injectLabel}}](guide:window.settingsGeneral#inject)后，可以从 Home Assistant 自己的页面打开这个编辑器。它以对话框形式打开，针对你正在查看的实体、设备、区域或集成。**{{label:mesa.cancel}}** 会先询问，再丢弃你的更改。
