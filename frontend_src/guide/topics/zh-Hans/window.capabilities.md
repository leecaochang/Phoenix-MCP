---
{ "id": "window.capabilities", "title": "{{label:accessKeys.cardCapabilities}}", "parent": "workspace.accessKeys", "order": 3, "keywords": ["工具", "权限", "审批", "拒绝访问", "允许", "确认"], "sectionKeywords": { "esphome-write": ["ESPHome", "设备文件", "重命名", "机密", "Pro"], "core-config": ["时区", "家的位置", "单位", "国家", "Pro"], "debug-read": ["调试日志", "集成日志", "Pro"], "yaml-write": ["编辑 YAML", "configuration.yaml", "Pro"], "file-write": ["写入文件", "www", "Pro"], "modes": ["审批", "队列"], "physical-control": ["锁", "警报", "卷帘", "阀门", "车库门"], "restart": ["重启"], "backup": ["快照"], "camera-read": ["图像", "快照"], "filesystem": ["www", "themes", "文件"], "lovelace-write": ["Lovelace", "仪表盘"], "statistics-write": ["统计数据", "计量表", "电表", "能源尖峰"], "dashboard-resources": ["自定义卡片", "JavaScript"], "yaml-edit": ["configuration.yaml", "重新加载"], "esphome-flash": ["固件", "OTA"], "registry-write": ["重命名实体", "实体 ID"], "radio-write": ["Zigbee", "ZHA"], "log-control": ["调试日志"] } }
---
能力决定密钥可以使用哪些工具。[{{label:accessKeys.permissionsTree}}](guide:window.permissions)决定这些工具可以作用于哪些设备和实体。

Phoenix 按风险把能力分组放在各个标签页中，从{{label:caps.tierRead}}到{{label:caps.tierIrreversible}}。

每项能力可设为{{label:caps.modeDeny}}、{{label:caps.modeAllow}}或{{label:caps.modeConfirm}}。用{{label:accessKeys.createAccessKey}}创建的密钥，每项能力都从{{label:caps.modeDeny}}开始。设置向导创建的密钥从您在向导中选择的角色开始。

## {{label:caps.modeDeny}}、{{label:caps.modeAllow}}和{{label:caps.modeConfirm}} {#modes}

- **{{label:caps.modeDeny}}**：智能体不能使用这些工具。它们不会提供给智能体，除非启用了{{label:accessKeys.announceAllLabel}}。
- **{{label:caps.modeAllow}}**：智能体可以自由使用它们。
- **{{label:caps.modeConfirm}}**：更改会在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待您的决定。使用同一能力的读取会直接运行。

{{label:caps.tierRead}}和{{label:caps.tierEveryday}}只能设为{{label:caps.modeDeny}}或{{label:caps.modeAllow}}。它们的{{label:caps.modeConfirm}}按钮为灰色。

更改会立即生效。放宽能力会让智能体继续。收紧能力会拒绝智能体已在进行的请求。您批准请求时，Phoenix 会再次检查能力。如果现在为{{label:caps.modeDeny}}，请求会失败。

有些更改即使设为{{label:caps.modeAllow}}也会等待您的审批，例如添加自定义卡片的仪表盘更改。

相关：[哪些更改始终需要审批](guide:topic.approvalOnAllow)、[{{label:accessKeys.inlineWaitLabel}}](guide:window.keySettings#inline-wait)、[直通模式会开放什么](guide:topic.passThrough)

## {{label:caps.tierRead}} {#reads}

### {{label:caps.cap_config_read.label}} {#config-read}

读取 Home Assistant 的设置（例如版本和单位制），以及能源设置、太阳能预测和蓝图。读取到的设置不包含精确坐标、网址和文件路径。

智能体还可以等待实体发生变化、查看语音助手如何理解一句话，以及测试触发器或条件。这些功能只涉及密钥可以读取的实体。直通模式允许它。

{{tools:cap_config_read}}

### {{label:caps.cap_camera_read.label}} {#camera-read}

从密钥可访问的摄像头和图像实体获取静态图像，例如扫地机地图或门铃快照。没有角色允许它，直通模式也不允许。

把摄像头、图像实体或摄像头录像用作媒体源的动作也需要它，例如带图片的{{label:settings.aiTaskCard}}或{{label:settings.aiImageCard}}任务。保存摄像头图片或剪辑，或使用私人照片、文件或截图库的动作同样需要它。

{{tools:cap_camera_read}}

### {{label:caps.cap_template_render.label}} {#template-render}

渲染 Home Assistant 模板，让智能体可以计算数值，或在使用模板前先试一试。模板只能读取密钥可以读取的实体，`area_entities()` 之类的函数不返回任何内容。直通模式允许它。

{{tools:cap_template_render}}

### {{label:caps.cap_log_read.label}} {#log-read}

读取系统日志、日志簿、通知和集成日志级别。直通模式不允许它。

Phoenix 会隐藏密钥无法读取的实体 ID。消息仍可能用文字提到某个设备或实体，例如“Front Door Lock is unavailable”。

{{tools:cap_log_read}}

### {{label:caps.cap_search.label}} {#search}

在密钥可访问的范围内搜索并描述实体、区域、关系和可用动作，包括试运行。每个角色和直通模式都允许它。

{{tools:cap_search}}

### {{label:caps.cap_registry_read.label}} {#registry-read}

列出区域、楼层、地点、设备、自动化、脚本、场景、辅助元素和标签，智能体由此查到它们的名称和 ID。每个角色和直通模式都允许它。

{{tools:cap_registry_read}}

### {{label:caps.cap_traces.label}} {#traces}

读取自动化和脚本的运行跟踪，智能体要靠它查明某次运行为什么失败或没有运行。它只涵盖密钥可以读取的自动化和脚本，并隐藏密钥无法读取的任何实体的值。直通模式允许它。

{{tools:cap_traces}}

### {{label:caps.cap_diagnostics.label}} {#diagnostics}

读取系统健康状况、修复项、配置检查、无线电网络和 ESPHome 概览，并验证自动化和脚本。配合 {{label:caps.cap_log_read.label}}，它还会读取故障日志、Phoenix 自己的诊断，以及该密钥调高过日志级别的集成的调试记录。直通模式允许它。

与[日志消息](guide:#log-read)一样，修复项和故障日志也可能提到密钥无法读取的设备或实体。

{{tools:cap_diagnostics}}

### {{label:caps.cap_filesystem.label}} {#filesystem}

读取 www、themes 和 custom_templates 文件夹中的文本文件，例如自定义卡片的代码或主题。对于处理仪表盘或模板的智能体，请设为{{label:caps.modeAllow}}。读取返回的是文件原文，因此它可以写出密钥看不到的实体。直通模式不允许它。

{{tools:cap_filesystem}}

## {{label:caps.tierEveryday}} {#everyday}

### {{label:caps.cap_broadcast.label}} {#broadcast}

通过语音助手卫星播报消息、在其上发起对话，并在音箱上播放播报内容和语音文本。密钥还需要对音箱有 {{label:perms.letterGreen}}。普通播放只需要这一点。直通模式允许它。

{{tools:cap_broadcast}}

### {{label:caps.cap_service_response.label}} {#service-response}

返回动作响应的数据。没有它，Phoenix 会拒绝只返回数据的动作，例如天气预报和 Music Assistant 音乐库搜索。其他动作仍会运行，但不返回数据。直通模式允许它。

{{tools:cap_service_response}}

### {{label:caps.cap_esphome_yaml.label}} {#esphome-yaml}

读取和搜索 ESPHome 设备配置。配合 ESPHome Device Builder，它还可以验证、编译和检查设备。安装固件还需要[{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash)。直通模式不允许它。

{{tools:cap_esphome_yaml}}

## {{label:caps.tierConfigWrite}} {#config-changes}

直通模式不允许其中任何一项，因此每项都保留您设置的模式。

### {{label:caps.cap_automation_write.label}} {#automation-write}

读取、创建、编辑和删除自动化。[{{label:accessKeys.permissionsTree}}](guide:window.permissions)不限制它们，因此自动化可以作用于密钥无法访问的实体。

智能体保存或启动自动化时，[护栏](guide:window.guardrails#which-rule)仍然适用。如果自动化会作用于设为{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}的实体，Phoenix 会拒绝启动它；如果保存会添加此类实体，Phoenix 会拒绝保存。如果该实体设为{{label:rules.modeConfirm}}，启动或保存会等待您的审批。

读取返回的是自动化原文，因此它可以写出密钥看不到的实体。

即使设为{{label:caps.modeAllow}}，[有些添加也需要您的审批](guide:topic.approvalOnAllow#automations)，例如蓝图，或在主机上运行代码的调用。

{{tools:cap_automation_write}}

### {{label:caps.cap_script_write.label}} {#script-write}

读取、创建、编辑和删除脚本。与自动化一样，脚本可以作用于密钥无法访问的实体，读取返回的是脚本原文。智能体保存或启动脚本时同样适用这些护栏，而且即使设为{{label:caps.modeAllow}}，[有些添加也需要您的审批](guide:topic.approvalOnAllow#automations)。

{{tools:cap_script_write}}

### {{label:caps.cap_blueprint_write.label}} {#blueprint-write}

创建、编辑和删除蓝图。要写入蓝图，密钥还需要按蓝图类型拥有{{label:caps.cap_automation_write.label}}或{{label:caps.cap_script_write.label}}。如果该能力或{{label:caps.cap_blueprint_write.label}}为{{label:caps.modeDeny}}，Phoenix 就会拒绝写入。任一为{{label:caps.modeConfirm}}，写入就会等待您的审批。

与[{{label:caps.cap_automation_write.label}}](guide:#automation-write)一样，[有些添加](guide:topic.approvalOnAllow#automations)始终需要您的审批。智能体保存蓝图时[护栏不适用](guide:window.guardrails#which-rule)，因此蓝图可以作用于受护栏限制的实体。

Phoenix 会拒绝蓝图中除 `!input` 以外的 YAML 标签，例如 `!include` 或 `!env_var`，因为它们会读取主机上的文件和环境变量。

{{tools:cap_blueprint_write}}

### {{label:caps.cap_scene_write.label}} {#scene-write}

读取、创建、编辑和删除场景。密钥需要对场景中的每个实体有 {{label:perms.letterGreen}}。已不存在的实体不计算在内，因此编辑可以将其删除。

{{tools:cap_scene_write}}

### {{label:caps.cap_helper_write.label}} {#helper-write}

创建、编辑和删除辅助元素（例如输入类辅助元素、计时器、地点和模板辅助元素），并更改其设置。{{label:accessKeys.permissionsTree}}不限制智能体编辑或删除哪些输入类、计数器、计时器或日程辅助元素。

地点、NFC 标签和人员需要 {{label:perms.letterGreen}}，辅助元素设置中使用的每个实体也一样。删除模板辅助元素还需要{{label:caps.cap_integration_write.label}}，以及对该辅助元素拥有的每个实体有 {{label:perms.letterGreen}}。

{{tools:cap_helper_write}}

### {{label:caps.cap_calendar_write.label}} {#calendar-write}

在密钥拥有 {{label:perms.letterGreen}} 的日历上创建、更改和删除事件，前提是该日历所属的集成支持。已删除的事件无法还原。

{{tools:cap_calendar_write}}

## {{label:caps.tierSystem}} {#system}

直通模式不允许其中任何一项，因此每项都保留您设置的模式。

### {{label:caps.cap_physical_control.label}} {#physical-control}

控制锁、警报控制面板、卷帘和阀门，无论通过它们自身的动作，还是其他会作用到它们的动作。`zwave_js.set_value` 这类原始设备命令始终需要它，设备上有这些实体时，其 ESPHome 动作也需要。

您在 Home Assistant 中转换为锁、卷帘或阀门的开关也需要它。转换为灯、风扇或警报器的开关则不需要。

智能体还需要在{{label:accessKeys.permissionsTree}}中对它们有 {{label:perms.letterGreen}}。原始命令或 ESPHome 动作需要对其设备能操作的一切拥有 {{label:perms.letterGreen}}，包括按钮。更改 Zigbee 设备的属性、绑定或群组的无线电工具也需要{{label:caps.cap_physical_control.label}}。

创建或编辑包含锁、警报控制面板、卷帘或阀门的场景也需要此能力。

{{tools:cap_physical_control}}

### {{label:caps.cap_notify.label}} {#notify}

通过自己的工具、通知动作或其他通过通知实体发送消息的动作发送通知。手机以外的[旧版通知动作](guide:topic.approvalOnAllow#notify)始终需要您的审批，即使设为{{label:caps.modeAllow}}也一样。

{{tools:cap_notify}}

### {{label:caps.cap_restart.label}} {#restart}

重启或停止 Home Assistant 并安装更新，但 ESPHome 固件更新除外，它需要[{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash)。[每次更新都需要您的审批](guide:topic.approvalOnAllow#updates)，即使设为{{label:caps.modeAllow}}也一样。

有了 Pro，它还允许重新安装由 Marketplace 安装的集成。每次重新安装都需要您的审批，即使设为{{label:caps.modeAllow}}也一样。

{{tools:cap_restart}}

### {{label:caps.cap_log_control.label}} {#log-control}

更改某个集成写入日志的详细程度，对整个 Home Assistant 生效。详细日志会占用磁盘空间，还可能记录敏感数据。

更改可以持续到下次重启、在一次重启后仍然保留，或一直保留到有人清除它。持续到下次重启的更改还可以设 5 到 120 分钟的时限。时限结束时，Phoenix 会恢复为原先的级别。

此能力还需要 {{label:caps.cap_log_read.label}}。没有角色允许它。

{{tools:cap_log_control}}

### {{label:caps.cap_integration_write.label}} {#integration-write}

重命名集成及其子条目（例如 AI 智能体），并更改其选项。还会启用和禁用集成、重新加载和移除集成，并移除设备。

更改集成时，密钥需要对该集成拥有的所有内容有 {{label:perms.letterGreen}}，移除设备时则需要对该设备有 {{label:perms.letterGreen}}。{{label:shell.tabChanges}}可以还原已移除的模板辅助元素。其他移除都无法还原。

{{tools:cap_integration_write}}

### {{label:caps.cap_integration_reconfigure.label}} {#integration-reconfigure}

重新配置集成并修复其修复项。还会添加子条目（例如 AI 智能体）并更改其设置。[子条目设置和修复](guide:topic.approvalOnAllow#integrations)始终需要您的审批，即使设为{{label:caps.modeAllow}}也是如此。

{{tools:cap_integration_reconfigure}}

### {{label:caps.cap_lovelace_write.label}} {#lovelace-write}

读取和更改仪表盘。没有它，智能体也无法读取仪表盘。

卡片会以打开仪表盘的人的权限运行。因此，即使设为{{label:caps.modeAllow}}，[有些仪表盘更改也会等待您的审批](guide:topic.approvalOnAllow#dashboards)，例如添加模板或自定义卡片的更改。

Phoenix 会先测试仪表盘更改中的新模板。如果某个模板耗时过长或超出限制，或者测试本身失败，Phoenix 会拒绝该更改。

{{tools:cap_lovelace_write}}

### {{label:caps.cap_registry_write.label}} {#registry-write}

重命名和删除实体，并更改其区域、设备类别、标签和类别。它还可以编辑设备，并管理区域、楼层、标签和类别。实体的 ID 可以在其域内更改。使用 `recorder.purge_entities` 清除实体的历史记录也需要此能力。

{{tools:cap_registry_write}}

### {{label:caps.cap_radio_write.label}} {#radio-write}

管理 Zigbee、Thread、Matter 和 Z-Wave 网络及其设备。扫描网络还需要 {{label:caps.cap_diagnostics.label}}；更改 Zigbee 设备的属性、绑定或群组还需要 {{label:caps.cap_physical_control.label}}。

{{tools:cap_radio_write}}

### {{label:caps.cap_energy_write.label}} {#energy-write}

更改能源仪表盘的电网、太阳能、电池、燃气和水来源、它们的价格，以及单个设备。智能体一次更改一项，它添加的实体必须是密钥可以读取的。可在{{label:shell.tabChanges}}中还原早先的设置。

{{tools:cap_energy_write}}

### {{label:caps.cap_statistics_write.label}} {#statistics-write}

修复记录器统计数据，也就是能源仪表盘和历史图表读取的数据。计量表更换或重置后，智能体可以调整总和。当 Home Assistant 报告某项统计数据有问题时，智能体还可以删除它，或让它改用实体的新单位。

要修复实体已不存在的统计数据，智能体需要直通密钥，并且该密钥没有被限制为只能访问向语音助手公开的实体。如果有任何护栏设为{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}，Phoenix 会拒绝这项修复。

任何修复都可以在{{label:shell.tabChanges}}中还原。Phoenix 会为已删除统计数据的每小时数据保留安全副本，最多 30 天。

{{tools:cap_statistics_write}}

### {{label:caps.cap_esphome_flash.label}} {#esphome-flash}

通过 ESPHome Device Builder 在 ESPHome 设备上安装固件。它还需要 {{label:caps.cap_esphome_yaml.label}}。只有{{label:personas.esphome.label}}角色允许它，并且需要您的审批。ESPHome 设备上的 `update.install` 也需要此能力，而不是{{label:caps.cap_restart.label}}。

{{tools:cap_esphome_flash}}

### {{label:caps.cap_yaml_edit.label}} {#yaml-edit}

读取 Home Assistant 的 YAML 配置文件并运行其重新加载动作。它还会为配置检查添加文件和行号。读取返回的是文件原文（凭据已隐藏），因此它可以写出密钥看不到的实体。

{{tools:cap_yaml_edit}}

### {{label:caps.cap_file_write.label}} {{pro}} {#file-write}

在 www、themes 和 custom_templates 文件夹中创建和替换文本文件。www 中的文件无需登录即可打开，写在那里的脚本会在任何加载它的浏览器中运行。[{{label:personas.home_admin.label}}和{{label:personas.dashboard_designer.label}}](guide:window.persona#pro)将它设为{{label:caps.modeConfirm}}。

对于这些文件夹中由 `configuration.yaml` 加载的文件，除主题外，Phoenix 一律拒绝更改。要更改这类文件，智能体需要{{label:caps.cap_yaml_write.label}}。

Phoenix 也会拒绝向 YAML 文件添加 `!secret` 之类标签的写入。引用机密的主题会把它的值发送给每个登录的人。

{{tools:cap_file_write}}

### {{label:caps.cap_yaml_write.label}} {{pro}} {#yaml-write}

重写 YAML 文件，或更改其中的一个键。智能体还需要{{label:caps.cap_yaml_edit.label}}，因为它会先读取文件再更改。[{{label:personas.automation_builder.label}}、{{label:personas.power_user.label}}和{{label:personas.home_admin.label}}](guide:window.persona#pro)将它设为{{label:caps.modeConfirm}}。

Phoenix 拒绝更改以下设置：

- 登录和多重身份验证设置
- 包（packages）
- 动作可以读写的文件夹，以及媒体文件夹
- 额外的前端模块，以及前端的开发版本
- YAML 仪表盘及其资源
- `http:` 下的代理、跨域和 IP 封禁设置
- Phoenix 的检查所依赖的自定义属性，例如 `entity_id` 和 `group_entities`

Phoenix 还会拒绝它无法检查的更改，例如添加 `!env_var` 或在键上加 YAML 标签的更改。值仍然可以使用 `!secret`。

对自动化、脚本或场景的更改还需要相应的能力：{{label:caps.cap_automation_write.label}}、{{label:caps.cap_script_write.label}}或{{label:caps.cap_scene_write.label}}。意图脚本需要{{label:caps.cap_script_write.label}}，其他任何会运行动作的内容（例如模板按钮）需要{{label:caps.cap_automation_write.label}}。只要{{label:caps.cap_yaml_write.label}}或该能力为{{label:caps.modeConfirm}}，更改就会等待您的审批。

Phoenix 会进行与自动化、脚本和场景工具相同的检查。在其他任何配置中，更改指定的每个实体都必须存在，并且密钥需要对它有 {{label:perms.letterGreen}}。护栏也适用于这些实体。

即使设为{{label:caps.modeAllow}}，[有些 YAML 更改也需要您的审批](guide:topic.approvalOnAllow#yaml)，例如新增 shell 命令或更改家的位置。

有了这项能力，自动化、脚本和场景工具还可以更改 `configuration.yaml` 所包含文件中的条目。如果{{label:caps.cap_yaml_write.label}}为{{label:caps.modeConfirm}}，即使{{label:caps.cap_automation_write.label}}、{{label:caps.cap_script_write.label}}或{{label:caps.cap_scene_write.label}}为{{label:caps.modeAllow}}，每项此类更改也会等待您的审批。

包中的条目仍然只读。YAML 工具可以更改直接写在 `configuration.yaml` 中的条目，但自动化、脚本和场景工具不能。

您批准的{{label:settings.healthLabel}}修复也可以更改 `configuration.yaml` 所包含文件中的条目，以及 `configuration.yaml` 本身中 `template:` 条目的模板。

{{tools:cap_yaml_write}}

### {{label:caps.cap_esphome_write.label}} {{pro}} {#esphome-write}

通过 Device Builder 编辑、创建、还原、归档和重命名 ESPHome 设备文件，并在 ESPHome 的 `secrets.yaml` 中存储值。它还需要{{label:caps.cap_esphome_yaml.label}}，重命名设备还需要{{label:caps.cap_esphome_flash.label}}，因为它会安装固件。[{{label:personas.esphome.label}}和{{label:personas.home_admin.label}}](guide:window.persona#pro)将它设为{{label:caps.modeConfirm}}。

如果更改会让设备显示某个 Home Assistant 实体，密钥必须能读取该实体。如果设备会控制该实体，密钥需要对它有 {{label:perms.letterGreen}}，并且护栏适用。

Phoenix 会拒绝添加 `!env_var` 的更改，也会拒绝包含机密文件、隐藏文件或 ESPHome 文件夹之外文件的更改。即使设为{{label:caps.modeAllow}}，[有些更改也需要您的审批](guide:topic.approvalOnAllow#esphome)，例如添加外部组件。

无论设为哪种模式，存储机密都始终等待您的审批，因为值由您在批准时输入。智能体永远看不到它。被替换的值无法还原。

{{tools:cap_esphome_write}}

### {{label:caps.cap_core_config.label}} {{pro}} {#core-config}

更改 Home Assistant 的家的位置、时区、国家、货币、语言和单位制。每次更改都需要您的审批，因此不能设为{{label:caps.modeAllow}}。只有[{{label:personas.home_admin.label}}](guide:window.persona#pro)角色将它设为{{label:caps.modeConfirm}}。

{{label:workspace.review}}会向您显示旧值和新值。智能体永远看不到已存储的位置，但仍然可以设置新的位置。Phoenix 不保留更早的版本，因此{{label:shell.tabChanges}}无法还原更改。

拥有{{label:caps.cap_yaml_write.label}}的密钥可以在 `configuration.yaml` 的 `homeassistant:` 下更改相同的设置，还可以更改内部和外部地址。这些更改也始终需要您的审批。

{{tools:cap_core_config}}

### {{label:caps.cap_debug_read.label}} {{pro}} {#debug-read}

读取[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)在该设置启用期间收集的记录。智能体还需要{{label:caps.cap_log_read.label}}和{{label:caps.cap_diagnostics.label}}。

日志读取无法等待您的审批，因此{{label:caps.modeConfirm}}的效果与{{label:caps.modeDeny}}相同。没有任何角色允许它。

{{tools:cap_debug_read}}

## {{label:caps.tierIrreversible}} {#high-risk}

### {{label:caps.cap_backup.label}} {#backup}

列出备份并创建新备份，备份内容和加密方式沿用 Home Assistant 的备份设置。智能体无法还原备份，请在 Home Assistant 中还原。

{{tools:cap_backup}}

### {{label:caps.cap_dashboard_resources.label}} {#dashboard-resources}

添加、更改和移除仪表盘资源，即仪表盘加载的 JavaScript 和 CSS 文件，包括自定义卡片。每次更改都需要您的审批，因此没有{{label:caps.modeAllow}}选项。文件必须来自 `/local/` 或 `/hacsfiles/`，并且 Phoenix 只更改和移除它自己添加的资源。

每个打开仪表盘的浏览器都会以该用户的 Home Assistant 访问权限运行这些 JavaScript 文件。管理员的浏览器打开 Phoenix MCP 面板时也会运行其中的 JavaScript 模块，面板由此读取它们添加的自定义卡片。

{{tools:cap_dashboard_resources}}

## 无需能力的工具 {#no-capability}

[{{label:accessKeys.permissionsTree}}](guide:window.permissions)决定它们能触及哪些实体。会做出更改的工具，只有在权限树于至少一个域、设备或实体上给密钥 {{label:perms.letterGreen}} 时，Phoenix 才会提供。直通访问密钥，或启用了{{label:accessKeys.announceAllLabel}}的密钥，始终会获得这些工具。

有些调用仍需要一项能力，例如锁门需要{{label:caps.cap_physical_control.label}}。

{{tools:none}}
