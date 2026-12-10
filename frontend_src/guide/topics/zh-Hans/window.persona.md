---
{ "id": "window.persona", "title": "{{label:accessKeys.cardPersona}}", "parent": "workspace.accessKeys", "order": 2, "keywords": ["角色", "预设能力", "模板"], "sectionKeywords": { "pro": ["Pro", "升级"], "home-companion": ["家庭", "家人"], "esphome": ["固件"], "maintenance": ["备份"] } }
---
角色会一次性设定密钥的所有能力，以适应某类智能体。选择一个角色，你的选择会立即生效。如有需要，在[{{label:accessKeys.cardCapabilities}}](guide:window.capabilities)中调整单项能力。

角色决定智能体可以使用哪些工具，而不是它可以访问哪些设备。后者由[{{label:accessKeys.permissionsTree}}](guide:window.permissions)决定。唯一的例外是{{label:personas.home_companion.label}}。

大多数设备控制与角色无关。除{{label:personas.home_companion.label}}外，使用任何角色时，智能体都可以控制你在权限树中设为 {{label:perms.letterGreen}} 的内容。

锁、警报控制面板、卷帘和阀门还需要[{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control)。原始 Z-Wave 和 ISY 命令，以及对 Zigbee 群组、绑定和设备属性的更改也需要。

## {{label:personas.read_only.label}} {#read-only}

查找实体和区域，渲染模板，并读取配置、系统日志、注册表、自动化跟踪和诊断。它还会获取操作返回的数据。它不更改任何配置，但仍可控制你在权限树中设为 {{label:perms.letterGreen}} 的内容，需要{{label:caps.cap_physical_control.label}}的内容除外。

## {{label:personas.voice_assistant.label}} {#voice-assistant}

查找实体和区域，渲染模板，并读取配置和注册表。它还会获取操作返回的数据，并可以发送广播。通知以及任何需要{{label:caps.cap_physical_control.label}}的操作都要等待你审批。

## {{label:personas.dashboard_designer.label}} {#dashboard-designer}

查找实体和区域，渲染模板，读取配置、注册表以及主题和卡片文件，并管理仪表盘。对能源仪表盘和仪表盘资源的更改需要你的审批。

## {{label:personas.maintenance.label}} {#maintenance}

查找实体和区域，渲染模板，并读取配置、系统日志、注册表、自动化跟踪和诊断。它还会获取操作返回的数据并创建备份。重启、实体注册表更改、统计数据修复和无线电管理需要你的审批。

## {{label:personas.automation_builder.label}} {#automation-builder}

读取{{label:personas.read_only.label}}能读取的内容，并管理自动化、脚本、蓝图、场景、辅助元素和日历事件。它还可以发送广播，但通知、重启以及任何需要{{label:caps.cap_physical_control.label}}的操作都要等待你审批。

## {{label:personas.power_user.label}} {#power-user}

包含{{label:personas.automation_builder.label}}的所有内容。经你审批后，它还可以更改集成、仪表盘、实体注册表、能源仪表盘和仪表盘资源。重启、统计数据修复、无线电管理和备份也需要审批。

## {{label:personas.home_admin.label}} {#home-admin}

包含{{label:personas.power_user.label}}的所有内容。它还会读取主题和卡片文件、ESPHome 设备 YAML 以及你的 YAML 配置，但重新加载 YAML 配置需要你的审批。它不能查看摄像头图像、更改集成日志级别或安装 ESPHome 固件。

## {{label:personas.new_user.label}} {#new-user}

查找实体和区域，渲染模板，并读取配置和注册表。它还会获取操作返回的数据，任何需要{{label:caps.cap_physical_control.label}}的操作都要等待你审批。设置向导从这个角色开始。

## {{label:personas.esphome.label}} {#esphome}

查找实体和区域，并读取配置、系统日志、注册表、诊断和 ESPHome 设备 YAML。它还会获取操作返回的数据。安装固件需要你的审批，并且只有这个角色允许安装。

## {{label:personas.home_companion.label}} {#home-companion}

用于供家人使用的助手。智能体只获得一个工具，把请求转交给 Phoenix 调用的模型。无论权限树授予什么，该角色都只能访问家用设备。任何需要{{label:caps.cap_physical_control.label}}的操作都要等待你审批。

它可以控制灯、风扇、开关、开关辅助元素、温控、遮盖物、阀门、媒体播放器、扫地机、加湿器和计时器。

它可以读取二元传感器、天气、日历和太阳，以及温度、湿度、光照、功率、电能和电池传感器。即使设为 {{label:perms.letterGreen}}，它也不能更改这些。其他内容它都无法访问，因此权限树在那里显示{{label:perms.stateNoAccess}}。

在 {{label:agentchat.title}} 中，此角色使用那里选择的账户。在其他所有场合，它使用{{label:settings.voiceCard}}的账户和模型。它不能使用{{label:accessKeys.passThroughMode}}或{{label:accessKeys.announceAllLabel}}，因此选择它时，Phoenix 会禁用两者并告知你。如果你更改某项能力，角色仍是{{label:personas.home_companion.label}}。

## Phoenix MCP Pro 中的角色 {{pro}} {#pro}

在 [Phoenix MCP Pro](guide:topic.pro) 中，有五个角色还包含 Pro 能力。这些能力都设为{{label:caps.modeConfirm}}，因此更改会等待你的批准：

- {{label:personas.home_admin.label}}：{{label:caps.cap_yaml_write.label}}、{{label:caps.cap_file_write.label}}、{{label:caps.cap_esphome_write.label}}和{{label:caps.cap_core_config.label}}
- {{label:personas.automation_builder.label}}和{{label:personas.power_user.label}}：{{label:caps.cap_yaml_write.label}}
- {{label:personas.dashboard_designer.label}}：{{label:caps.cap_file_write.label}}
- {{label:personas.esphome.label}}：{{label:caps.cap_esphome_write.label}}

切换到 Pro 并重启 Home Assistant 后，使用这些角色之一的密钥会获得该角色的 Pro 能力。{{label:personas.custom.label}}密钥保持原有设置。

没有角色包含{{label:caps.cap_debug_read.label}}。

## {{label:personas.custom.label}} {#custom}

能力的任意组合。更改单项能力后，角色会变为{{label:personas.custom.label}}，或变为设置现在匹配的角色。

如果切换离开时角色是{{label:personas.custom.label}}，且你尚未重新加载页面，再次选择{{label:personas.custom.label}}会恢复密钥之前的自定义设置。
