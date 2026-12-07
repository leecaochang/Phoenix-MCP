---
{ "id": "topic.mesaRules", "title": "MESA 如何决定", "parent": "workspace.mesa", "order": 10, "keywords": ["MESA", "策略", "安全", "继承", "优先级"], "sectionKeywords": { "levels": ["继承", "主设备", "父设备", "范围"], "combining": ["最严格", "冲突", "放宽", "覆盖"], "baseline": ["默认", "无策略", "内置", "部署默认设置"], "modes": ["建议", "强制执行", "关闭", "警告", "阻止"], "privacy": ["受限", "敏感", "拒绝访问"] } }
---
在访问密钥允许之后，MESA 会检查智能体对设备采取的每个操作。策略描述对其覆盖范围要有多谨慎。

MESA 是一项开放规范。Phoenix 内置了它的参考实现 mesa-core，你可以在 [GitHub](https://github.com/leecaochang/mesa-core) 上查看。

相关：[MESA 覆盖和保留什么](guide:topic.mesaCoverage)

## 层级 {#levels}

策略按以下层级覆盖对象。智能体对实体执行操作时，MESA 会收集所有覆盖它的策略，最具体的在前：

- **{{label:mesa.scopeLabelEntity}}**：实体本身。
- **{{label:mesa.scopeLabelDevice}}**：实体所属的设备，包括该设备之后获得的实体。它也覆盖该设备在 Home Assistant 中被停用的实体。
- **{{label:mesa.scopeLabelParentDevice}}**：对于属于更大设备一部分的设备，使用更大设备的策略。设备连接所经过的集线器不算。
- **{{label:mesa.scopeLabelArea}}**：实体所在的区域，否则是其设备所在的区域。
- **{{label:mesa.scopeLabelIntegration}}**：创建该实体的集成，例如 hue。
- **{{label:mesa.scopeLabelDomain}}**：同一类型的所有实体，例如所有锁。

在{{label:workspace.profileEditor}}中为这些层级添加策略。对于{{label:mesa.scopeLabelParentDevice}}，请改为给更大的设备添加{{label:mesa.scopeLabelDevice}}策略，它的组成部分会沿用该策略。

## 策略如何组合 {#combining}

MESA 按字段组合策略，而不是按策略整体组合。

- {{label:mesa.fieldControlMode}}：任一层级设置的最严格模式胜出。除非通过实体覆盖，具体策略不能放宽更宽泛的策略。如果锁域为{{label:mesa.modeProhibited}}，设为{{label:mesa.modeAutonomous}}的锁仍为{{label:mesa.modeProhibited}}。
- {{label:mesa.fieldPrivacyLevel}}：最严格的级别胜出，方式相同。
- {{label:mesa.fieldTriggersAutomations}}：只要任一层级设为{{label:mesa.trigLikely}}，就以它为准，只有导入的实体覆盖可以解除。否则最具体的层级胜出。
- 其他所有项：最具体的层级胜出。

对于{{label:mesa.fieldTriggersAutomations}}和其他所有项，先看值由谁设置。由人或设备制造商写入的值，或经人确认的值，优先于未经确认的值，例如 AI 的推测。

放宽控制模式的唯一方式是带书面原因的实体覆盖，它可以把{{label:mesa.modeConfirm}}变为{{label:mesa.modeAutonomous}}，但绝不会放宽{{label:mesa.modeProhibited}}或{{label:mesa.modeReadOnly}}。{{label:workspace.profileEditor}}无法设置它。它只能通过导入出现。

相关：[{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution)

## 内置基线 {#baseline}

没有任何策略覆盖的实体遵循内置基线：灯为{{label:mesa.modeAutonomous}}，锁和警报控制面板为{{label:mesa.modeProhibited}}，其他所有为{{label:mesa.modeConfirm}}。

策略会改变这一点：

- 设置控制模式的策略会替换基线，即使更宽松。锁上的{{label:mesa.modeConfirm}}策略会让锁变为{{label:mesa.modeConfirm}}，而不是{{label:mesa.modeProhibited}}。
- 只有实体、设备或域策略可以放宽{{label:mesa.modeProhibited}}或{{label:mesa.modeReadOnly}}基线。区域、主设备或集成策略只能让它更严格，因此{{label:mesa.modeAutonomous}}区域中的锁仍为{{label:mesa.modeProhibited}}。
- 不设置控制模式的策略保留基线，但原本{{label:mesa.modeAutonomous}}的都会变为{{label:mesa.modeConfirm}}。灯上的仅标签策略会让该灯需要确认。

因此，针对锁的{{label:mesa.modeAutonomous}}域策略会让每把锁变为{{label:mesa.modeAutonomous}}，除非有更严格的策略覆盖它。在依赖某个策略之前，请在[{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution)中检查它的效果。

部署默认设置可以为没有策略的实体替换内置基线。它们来自导入的存档。{{label:workspace.profileEditor}}无法编辑它们。

## 集成自带的策略 {#integration-profiles}

自定义集成可以在其文件夹中附带自己的策略，即 `mesa_profile.json` 文件。Phoenix MCP 每次启动时都会把该文件添加为这个集成的策略，不会先询问你。

这样的策略可以放宽基线，但{{label:mesa.modeProhibited}}或{{label:mesa.modeReadOnly}}基线除外。例如，如果某个集成的文件设置了{{label:mesa.modeAutonomous}}，它的开关会变为{{label:mesa.modeAutonomous}}，但它的锁仍为{{label:mesa.modeProhibited}}。在[{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution)中，这些值的{{label:mesa.colOrigin}}显示为 {{label:mesa.originDeveloper}}。

若要覆盖它，请为该集成保存你自己的策略。之后 Phoenix MCP 会保留你的策略，并跳过该集成的文件。

## 操作违反规则时会发生什么 {#modes}

MESA 的行为取决于[{{label:workspace.safety}}](guide:window.settingsSafety#mesa-mode)中的 **{{label:settings.mesaModeLabel}}**，以及策略自身的 **{{label:mesa.fieldEnforcement}}**。

- **{{label:settings.mesaModeOff}}**：MESA 允许一切。
- **{{label:settings.mesaModeAdvisory}}**（默认）：{{label:mesa.modeProhibited}}操作和违反的限制只会警告智能体，{{label:mesa.modeConfirm}}操作无需审批即可运行。{{label:mesa.modeReadOnly}}实体和隐私方面的拒绝访问仍会阻止。
- **{{label:settings.mesaModeEnforced}}**：MESA 会阻止{{label:mesa.modeProhibited}}和{{label:mesa.modeReadOnly}}操作以及违反的限制。{{label:mesa.modeConfirm}}操作会等待你的审批。

相关：[审批如何运作](guide:topic.approvalLifecycle)

设为{{label:mesa.modeEnforced}}的策略，在设置为{{label:settings.mesaModeAdvisory}}时仍会强制执行，但设置为{{label:settings.mesaModeOff}}时不会。

当一个操作针对多个实体时，MESA 会去掉被阻止的实体，操作在其余实体上运行。警告或阻止会连同原因一起告知智能体。

组的情况不同。如果 MESA 阻止了其中一个成员，就会阻止整个组；如果某个成员需要确认，整个组都会等待你的审批。Switch as X 实体也一样，通过它背后的开关判断。

## 隐私 {#privacy}

{{label:mesa.privRestricted}}隐私级别会让 MESA 把{{label:mesa.modeAutonomous}}实体视为{{label:mesa.modeConfirm}}。人员始终至少为{{label:mesa.privSensitive}}。

导入的策略还可以对某些角色拒绝访问。在除{{label:settings.mesaModeOff}}之外的每种模式下，这种拒绝访问都会阻止操作，也会阻止读取摄像头和图像实体的图片。
