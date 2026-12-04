---
{ "id": "topic.mesaRules", "title": "MESA 如何决定", "parent": "workspace.mesa", "order": 10, "keywords": ["MESA", "策略", "安全", "继承", "优先级"], "sectionKeywords": { "levels": ["继承", "主设备", "父设备", "范围"], "combining": ["最严格", "冲突", "放宽", "覆盖"], "baseline": ["默认", "无策略", "内置", "部署默认设置"], "modes": ["建议", "强制执行", "关闭", "警告", "阻止"], "privacy": ["受限", "敏感", "拒绝访问"], "coverage": ["读取", "摄像头", "自动化", "直通模式"], "not-in-editor": ["声明限制", "时间约束", "时间窗口", "访问角色", "仅导入"] } }
---
在访问密钥允许之后，MESA 会检查智能体对设备采取的每个操作。策略描述对其覆盖范围要有多谨慎。

MESA 是一项开放规范。Phoenix 内置了它的参考实现 mesa-core，你可以在 [GitHub](https://github.com/leecaochang/mesa-core) 上查看。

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

- {{label:mesa.fieldControlMode}}：任一层级设置的最严格模式胜出。具体策略不能放宽更宽泛的策略，因此{{label:mesa.modeProhibited}}的锁域下的{{label:mesa.modeAutonomous}}锁实体仍为{{label:mesa.modeProhibited}}。实体覆盖是唯一的例外。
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

MESA 的行为取决于[设置](guide:window.settingsSafety#mesa-mode)中的 **{{label:settings.mesaModeLabel}}**，以及策略自身的 **{{label:mesa.fieldEnforcement}}**。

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

## MESA 覆盖什么 {#coverage}

MESA 对每个来源的处理都相同：MCP 客户端、Agent Chat、语音智能体、Assist、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}。它也适用于直通访问密钥。

它会检查：

- 设备操作，无论智能体使用哪种命令。
- 重命名、启用、停用和移除实体与设备，以及把它们移出设有策略的区域，或移入会放宽它们的区域。
- 集成和辅助元素更改、区域和楼层。
- 日历和待办事项更改，以及通知。
- Zigbee 设备更改、原始 Z-Wave 和 ISY 命令、`update.install`、ESPHome 固件安装和 ESPHome 设备操作。设备及其子设备的每个实体都必须通过检查。
- Phoenix 无法确定对应设备的 ESPHome 文件。在{{label:settings.mesaModeAdvisory}}下只会警告；只要已设置任何 ESPHome 设备，在{{label:settings.mesaModeEnforced}}下就会拒绝。

Phoenix 无法确定名称来自包或替换变量的文件，以及 Device Builder 未列出的新文件所属的设备。

它不会检查：

- 对自动化、脚本、蓝图、场景、仪表盘、仪表盘资源、标签、类别或能源设置的更改。
- 备份、重启、YAML 重新加载和日志级别。
- ESPHome 构建，以及向新设备开放 Zigbee 网络。

MESA 不检查状态读取，但会检查对摄像头和图像实体图片的读取。自动化和脚本在 Home Assistant 内部运行，因此它们的操作不会被再次检查。要控制智能体何时启动自动化或脚本，请为它们设置自己的策略。

## 重命名和移动 {#renames}

当你在 Home Assistant 中重命名实体时，它的策略会立即跟随。如果当时 Phoenix 没有运行，策略会在 Phoenix 下次启动或重新加载时跟随。

如果新 ID 已有策略，Phoenix 会保留两者。新 ID 采用两者中较严格的控制模式、执行方式和隐私设置，以及两者的全部限制，另一个策略显示为孤立策略，供你查看。智能体的重命名也一样，MESA 会先检查重命名本身。

把对象移出设有策略的区域算作一次更改，因为这可能解除某条规则。只有当区域的策略会放宽对象的控制模式时，移入才算作更改，例如把开关移入{{label:mesa.modeAutonomous}}区域。

如果区域的策略会使设为{{label:mesa.modeEnforced}}的规则不再强制执行，移入也算作更改。MESA 按对象移动之前的控制模式检查这次移动。

## MESA 无法读取策略时 {#storage}

如果已保存的策略已损坏，MESA 不会以空列表启动。它保持关闭，受保护的更改会暂停，[{{label:attention.title}}](guide:window.attention#problems)会告诉你。

Home Assistant 日志会说明该怎么做：放回日志中指明的副本，或删除它，从没有策略的状态开始。然后重新加载 Phoenix。

如果 Phoenix 无法保存策略更改，它会撤销更改并显示错误，因此已保存的规则继续生效。重命名是例外：策略仍跟随重命名后的实体，{{label:attention.title}}会一直提示你，直到保存成功。

## {{label:workspace.profileEditor}}无法设置什么 {#not-in-editor}

策略还可以包含只能通过导入的存档出现的字段：

- 声明限制，例如最高温度
- 适用更严格规则的时间窗口
- 对某些角色的隐私拒绝访问
- 实体覆盖

限制也覆盖以其他方式发送的相同请求。`homeassistant.turn_on` 算作实体自身的开启操作，设置灯光亮度的每种方式都受亮度限制约束。

`fan.turn_on`、`fan.set_percentage` 和调速步进都算作同一个风扇百分比。恒温器的 `temperature`、`target_temp_high` 和 `target_temp_low` 互相计入彼此的限制。未指定亮度就开灯时，按其默认灯光配置文件的亮度计算。没有这样的配置文件时，限制看不到灯光恢复到的亮度。

Phoenix 根据当前级别计算亮度步进或调速步进。如果无法读取该级别（例如设备不可用），该设置上的任何限制都会拒绝此步进。

限制不会延伸到效果相似的其他操作。不发送数值的命令（例如单纯的开启）会通过，除非限制规定拒绝此类命令。

时间窗口可以跟随日历。它在日历为开启状态时适用，在 Phoenix 无法判断时也适用。

在{{label:workspace.profileEditor}}中保存策略，会用表单显示的内容替换整个策略，因此会移除这些字段。

相关：[{{label:mesa.importTitle}}](guide:window.mesaProfiles#import)
