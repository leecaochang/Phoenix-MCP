---
{ "id": "topic.mesaCoverage", "title": "MESA 覆盖和保留什么", "parent": "topic.mesaRules", "order": 10, "keywords": ["MESA", "覆盖范围", "重命名", "导入"], "sectionKeywords": { "coverage": ["读取", "摄像头", "自动化", "直通模式"], "not-in-editor": ["声明限制", "时间约束", "时间窗口", "访问角色", "仅导入"], "renames": ["重命名", "实体 ID", "孤立策略", "移动", "区域"], "storage": ["损坏", "恢复", "503"] } }
---
无论来自哪个来源，MESA 都会检查设备操作和对你的设置所做的部分更改。重命名实体时，它的策略会跟随它，而策略的某些字段只能通过导入出现。

相关：[MESA 如何决定](guide:topic.mesaRules)

## MESA 覆盖什么 {#coverage}

MESA 对每个来源的处理都相同：MCP 客户端、Agent Chat、语音智能体、Assist、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}。它也适用于直通访问密钥。

它会检查：

- 设备操作，无论智能体使用哪种命令。
- 重命名、启用、停用和移除实体与设备，以及把它们移出设有策略的区域，或移入会放宽它们的区域。
- 集成和辅助元素更改、区域和楼层。
- 日历和待办事项更改，以及通知。
- Zigbee 设备更改、原始 Z-Wave 和 ISY 命令、`update.install`、ESPHome 固件安装和 ESPHome 设备操作。设备及其子设备的每个实体都必须通过检查。
- 从 Phoenix 无法确定对应设备的 ESPHome 文件进行的安装。只要已设置任何 ESPHome 设备，MESA 就会在{{label:settings.mesaModeAdvisory}}下发出警告，在{{label:settings.mesaModeEnforced}}下拒绝安装。

Phoenix 无法确定名称来自包或替换变量的文件，以及 Device Builder 未列出的新文件所属的设备。

它不会检查：

- 对自动化、脚本、蓝图、场景、仪表盘、仪表盘资源、标签、类别或能源设置的更改。
- 备份、重启、YAML 重新加载和日志级别。
- ESPHome 构建，以及向新设备开放 Zigbee 网络。

MESA 不检查状态读取，但会检查对摄像头和图像实体图片的读取。自动化和脚本在 Home Assistant 内部运行，因此它们的操作不会被再次检查。要控制智能体何时启动自动化或脚本，请为它们设置自己的策略。

## 重命名和移动 {#renames}

当你在 Home Assistant 中重命名实体时，它的策略会立即跟随。如果当时 Phoenix 没有运行，策略会在 Phoenix 下次启动或重新加载时跟随。

如果新 ID 已有策略，Phoenix 会保留两者。新 ID 采用两者中较严格的控制模式、执行方式和隐私设置，以及两者的全部限制和时间窗口。另一个策略显示为孤立策略，供你查看。智能体的重命名也一样，MESA 会先检查重命名本身。

把对象移出设有策略的区域算作一次需要 MESA 检查的更改，因为这次移动可能解除某条规则。只有当区域的策略会放宽对象的控制模式时，移入才算作更改，例如把开关移入{{label:mesa.modeAutonomous}}区域。

如果区域的策略会使设为{{label:mesa.modeEnforced}}的规则不再强制执行，移入也算作更改。MESA 按对象移动之前的控制模式检查这次移动。

## MESA 无法读取策略时 {#storage}

如果已保存的策略已损坏，MESA 不会以空列表启动。Phoenix 会拒绝 MESA 本应检查的每项更改，[{{label:attention.title}}](guide:window.attention#problems)会告诉你。

Home Assistant 日志会说明该怎么做：放回日志中指明的副本，或删除它，从没有策略的状态开始。然后重新加载 Phoenix。

如果 Phoenix 无法保存策略更改，它会撤销更改并显示错误，因此已保存的规则继续生效。重命名是例外：策略仍跟随重命名后的实体，{{label:attention.title}}会一直提示你，直到保存成功。

## {{label:workspace.profileEditor}}无法设置什么 {#not-in-editor}

策略还可以包含只能通过导入的存档出现的字段：

- 声明限制，例如最高温度
- 适用更严格规则的时间窗口
- 对某些角色的隐私拒绝访问
- 实体覆盖

限制也覆盖以其他方式发送的相同请求。`homeassistant.turn_on` 算作实体自身的开启操作，设置灯光亮度的每种方式都受亮度限制约束。

`fan.turn_on`、`fan.set_percentage` 和调速步进都算作同一个风扇百分比。恒温器 `temperature` 上的限制也覆盖 `target_temp_high` 和 `target_temp_low`，而这两者任一上的限制也覆盖 `temperature`。

未指定亮度就开灯时，按其默认灯光配置文件的亮度计算。没有这样的配置文件时，限制看不到灯光恢复到的亮度。

Phoenix 根据当前级别计算亮度步进或调速步进。如果无法读取该级别（例如设备不可用），该设置上的任何限制都会拒绝此步进。

限制不会延伸到效果相似的其他操作。不发送数值的命令（例如单纯的开启）会通过，除非限制规定拒绝此类命令。

时间窗口可以跟随日历。它在日历为开启状态时适用，如果时间窗口设置了 `negate`，则在日历为关闭状态时适用；在 Phoenix 无法读取该日历时也适用。

在{{label:workspace.profileEditor}}中保存策略，会用表单显示的内容替换整个策略，因此会移除这些字段。

相关：[{{label:mesa.importTitle}}](guide:window.mesaProfiles#import)
