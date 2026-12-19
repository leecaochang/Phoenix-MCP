---
{"id": "topic.tools", "title": "智能体能做什么", "parent": "topic.about", "order": 30, "keywords": ["工具", "工具列表", "MCP 工具", "智能体能做什么", "tools/list"], "sectionKeywords": {"rules": ["拒绝访问", "隐藏工具", "声明全部工具", "结果大小"], "reading": ["get_state", "get_history", "get_statistics", "search_statistics", "get_entity_image", "get_calendar_events", "get_todo_items", "GetLiveContext", "GetDateTime", "历史", "统计", "摄像头"], "controlling": ["HassTurnOn", "HassTurnOff", "HassLightSet", "HassFanSetSpeed", "HassClimateSetTemperature", "HassSetPosition", "HassStopMoving", "HassMediaPause", "HassMediaSearchAndPlay", "HassSetVolume", "HassVacuumStart", "HassCancelAllTimers", "HassBroadcast", "原生工具", "锁", "卷帘", "HassMediaNext", "HassMediaPrevious", "HassMediaUnpause", "HassMediaPlayerMute", "HassMediaPlayerUnmute", "HassSetVolumeRelative", "HassVacuumCleanArea", "HassVacuumReturnToBase"], "actions": ["call_service", "dry_run_service", "服务", "动作", "操作", "重新加载", "重启", "响应数据", "附件", "media-source"], "lists": ["set_todo_item", "create_calendar_event", "update_calendar_event", "delete_calendar_event", "get_calendar_write", "待办", "日历"], "waiting": ["watch_entity", "等待状态"], "testing": ["test_trigger", "test_condition", "测试自动化", "触发器", "条件"], "home-companion": ["home_request", "家庭请求"], "automations": ["list_automations", "get_automation", "create_automation", "edit_automation", "delete_automation", "list_scripts", "get_script", "create_script", "edit_script", "delete_script", "create_blueprint", "edit_blueprint", "delete_blueprint", "蓝图", "间接控制", "包", "packages"], "scenes": ["list_scenes", "get_scene", "create_scene", "edit_scene", "delete_scene"], "helpers": ["list_helpers", "create_helper", "edit_helper", "delete_helper", "get_helper_settings", "set_helper_settings", "input_boolean", "计数器", "计时器", "地点", "模板辅助元素", "定时器"], "dashboards": ["add_dashboard_card", "edit_dashboard_card", "delete_dashboard_card", "patch_dashboard", "list_dashboard_cards", "list_dashboard_resources", "set_dashboard_resource", "Lovelace", "list_dashboards", "create_dashboard", "edit_dashboard", "delete_dashboard", "get_dashboard_config", "set_dashboard_config", "卡片", "仪表盘"], "restore": ["还原", "回执", "回滚"], "guardrails": ["护栏", "规则", "rule_note", "确认", "只读", "隐藏"], "configuration": ["get_config", "get_energy_config", "get_solar_forecast", "edit_energy_config", "list_blueprints", "get_blueprint", "render_template", "get_logs", "get_log_detail", "get_logbook", "get_notifications", "list_integration_log_levels", "set_integration_log_level", "配置", "模板", "日志", "能源"], "diagnostics": ["search_entities", "get_overview", "describe_area", "describe_entity", "find_available_actions", "get_relationships", "whatif", "compare_states", "compare_entities", "recent_activity", "recognize_intent", "list_areas", "list_floors", "list_zones", "list_devices", "get_device", "list_labels", "get_automation_traces", "check_ha_config", "validate_automation_or_script", "get_system_health", "get_repairs", "get_radio_network", "get_esphome_overview", "get_phoenix_diagnostics", "搜索", "注册表", "跟踪", "诊断"], "files": ["list_files", "read_file", "get_yaml_config", "custom_templates", "secrets.yaml", "write_file", "set_yaml_config", "patch_yaml_config", "文件", "YAML", "www", "themes"], "esphome": ["set_esphome_yaml", "delete_esphome_yaml", "rename_esphome_device", "add_esphome_component", "set_esphome_automation", "delete_esphome_automation", "create_esphome_device", "restore_esphome_version", "set_esphome_secret", "get_esphome_yaml", "search_esphome_yaml", "validate_esphome_yaml", "compile_esphome_firmware", "install_esphome_firmware", "get_esphome_device_logs", "analyze_esphome_memory", "Device Builder", "list_esphome_devices", "get_esphome_board", "get_esphome_component", "get_esphome_automations", "get_esphome_history", "check_esphome_connectivity", "clean_esphome_build", "decode_esphome_backtrace", "list_esphome_jobs", "get_esphome_job", "wait_for_esphome_job", "cancel_esphome_job", "ESPHome", "固件"], "system": ["list_integrations", "set_integration", "set_integration_enabled", "reload_integration", "remove_integration", "reconfigure_integration", "remove_device", "set_entity", "delete_entity", "set_device", "set_area_or_floor", "set_label_or_category", "list_backups", "create_backup", "restart_ha", "send_notification", "Zigbee", "ZHA", "get_radio_device", "scan_radio_network", "permit_zigbee_join", "reinterview_radio_device", "rebuild_zwave_routes", "remove_zwave_failed_node", "Z-Wave", "remove_zigbee_device", "configure_zigbee_reporting", "set_zigbee_device_options", "set_zigbee_device_property", "set_zigbee_binding", "get_zigbee_groups", "create_zigbee_group", "set_zigbee_group_members", "remove_zigbee_group", "set_thread_preferred_network", "Thread", "enable_zigbee_availability", "集成", "注册表", "无线电", "备份", "重启", "通知", "fix_repair", "set_integration_subentry", "repair_statistic", "统计数据", "子条目", "修复", "Matter", "set_core_config", "时区", "家的位置", "单位制", "reinstall_integration", "重新安装", "可用性", "重命名"], "introspection": ["自己的请求", "审计条目"], "household": ["语音助手", "语音", "Assist", "AI 任务", "数据生成", "非管理员"]}}
---
智能体通过工具工作。[工具参考](guide:topic.toolReference)列出每个工具的参数和调用示例。

每个密钥上的两个设置限定智能体能做什么。[{{label:accessKeys.cardCapabilities}}](guide:window.capabilities)决定它可以做哪类事情。[{{label:accessKeys.permissionsTree}}](guide:window.permissions)决定它可以对哪些实体做。

## 能力如何生效 {#rules}

- 如果工具的能力为 {{label:caps.modeDeny}}，Phoenix 不会把它提供给智能体。Phoenix 会在运行前拒绝对它的调用。
- **{{label:accessKeys.announceAllLabel}}** 会仍然列出所有工具，用于排查问题。智能体仍然无法使用隐藏的工具。
- {{label:caps.modeConfirm}}会暂缓更改以等待您的审批。使用同一能力的读取会直接运行。
- 列出许多实体的结果会在约 64 KB 时停止。

直通模式允许大多数读取能力，而无需设置它们。每个会更改内容的能力都保留自己的设置。

相关：[拒绝访问、允许和确认](guide:window.capabilities#modes)、[直通模式会开放什么](guide:topic.passThrough)

## 读取家庭信息 {#reading}

智能体可以读取当前状态、历史、统计、日历、待办列表以及整个家庭的摘要。它们只能看到权限树允许它们读取的实体。敏感属性始终会被移除。

大多数读取不需要能力，因此由权限树单独决定智能体能读取什么。摄像头和图像实体的图像需要 {{label:caps.cap_camera_read.label}}。搜索统计需要 {{label:caps.cap_search.label}}，用搜索筛选条件为历史或统计挑选实体也需要。

- 历史和统计每页最多 1000 行。状态变化和统计以一张紧凑的表格交给智能体，使用您家的时区，时间精确到秒，统计值至少保留四位有效数字。
- 有些统计不属于任何实体，例如公用事业集成导入的用电量和费用。如果权限树允许智能体读取导入这些统计的集成，智能体就能读取它们。
- 一次日历读取最多覆盖 31 天和 500 个事件。
- 智能体可以请求每边最多 2048 像素的摄像头图像，或不指定尺寸以获得摄像头本身的尺寸。
- 图像实体的图像总是保持其本身的尺寸。Phoenix 会拒绝超过 4 MiB 的任何图像。
- 属性值摘要最多覆盖 7 天。

允许它的能力：[{{label:caps.cap_camera_read.label}}](guide:window.capabilities#camera-read)、[{{label:caps.cap_search.label}}](guide:window.capabilities#search)

本组每个工具及其参数：[工具参考](guide:topic.tools-reading)

## 控制设备 {#controlling}

智能体可以打开和关闭设备，设置灯、风扇、温控、卷帘和音量，控制媒体播放器和扫地机，并取消计时器。这些命令与语音助手使用的命令相同。每个目标都需要权限树中的{{label:perms.levelWrite}}权限。

语音助手和{{label:settings.voiceCard}}会告诉 Phoenix 是哪个设备听到了请求，例如语音卫星。外部应用也可以指明自己的设备。

如果密钥能读取该设备，而命令使用的名称由两个实体共用，命令会作用于该设备所在区域中的那个实体。Phoenix 还会把这个区域告诉智能体。

相关：[智能体端点](guide:topic.agentEndpoints#device)

锁、警报、卷帘和阀门还需要 {{label:caps.cap_physical_control.label}}。任何会作用到它们的其他动作也需要，例如集成自带的开锁动作。`zwave_js.set_value` 这类原始设备命令无论指向哪个实体都需要。

设为{{label:caps.modeConfirm}}时，包含其中一项的命令会等待您的审批。设为{{label:caps.modeDeny}}时，智能体无法控制它们。

原始 Z-Wave 或 ISY 命令作用于整个设备。智能体需要对设备能操作的一切（例如锁、灯和开关）有{{label:perms.levelWrite}}权限，护栏也会检查设备的每个实体。

启用 `broadcast` 的 Z-Wave 组播会被拒绝，因为它会到达网络中的每个设备。

通过语音助手卫星播报消息或在其上发起对话需要 {{label:caps.cap_broadcast.label}}。护栏也会检查每个命令。

允许它的能力：[{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control)、[{{label:caps.cap_broadcast.label}}](guide:window.capabilities#broadcast)

相关：[适用哪条护栏](guide:window.guardrails#which-rule)

本组每个工具及其参数：[工具参考](guide:topic.tools-controlling)

## 运行任意动作 {#actions}

智能体还可以在拥有{{label:perms.levelWrite}}权限的目标上运行 Home Assistant 动作，并先预览结果。目标必须适合该动作，因此 Phoenix 会拒绝对开关运行 `light.turn_on`。`homeassistant.turn_on`、`turn_off`、`toggle` 和 `update_entity` 适用于任何域的实体。少数动作需要更多条件：

- 重启或停止 Home Assistant 需要 {{label:caps.cap_restart.label}}，安装 ESPHome 以外的任何更新也需要它。每个更新都必须先经您批准，Phoenix 才会安装。
- 重新加载自动化、脚本、场景、辅助元素或核心配置需要 {{label:caps.cap_yaml_edit.label}}。护栏不检查这些重新加载，也不检查重启或停止 Home Assistant。
- 要获取动作返回的数据，智能体需要 {{label:caps.cap_service_response.label}}。没有它，大多数动作仍会运行，但不返回数据。Phoenix 会拒绝只返回数据的动作，例如 `weather.get_forecasts`。
- 发送消息的通知动作需要 {{label:caps.cap_notify.label}}。集成自带的、通过通知实体发送消息的动作也需要。
- 旧版通知动作只能通过 `send_notification` 运行。除手机的通知动作外，每个旧版通知动作都需要您的审批。
- 播报需要 {{label:caps.cap_broadcast.label}}：`assist_satellite.announce`、`start_conversation`、`ask_question`、`music_assistant.play_announcement`、带 `announce` 的 `media_player.play_media` 和 `tts.speak`。
- `tts.speak` 还需要对其指定的每个音箱有{{label:perms.levelWrite}}权限。
- 播报以外的播放只需要{{label:perms.levelWrite}}权限。播放[家庭网络之外的网址](guide:topic.approvalOnAllow#web-addresses)始终会等待您的审批。
- 动作数据中以 `media-source://camera/<entity_id>` 或 `media-source://image/<entity_id>` 指定的摄像头或图像，需要 {{label:caps.cap_camera_read.label}} 和对它的{{label:perms.levelRead}}权限，与任何图像读取相同。
- 保存摄像头图片或剪辑的动作（例如 `camera.snapshot` 或 `blink.save_video`）需要 {{label:caps.cap_camera_read.label}}，与任何图像读取相同。
- Phoenix 会拒绝要把文件保存到 `www` 的动作，因为任何能访问 Home Assistant 的人都能打开那里的文件。它也会拒绝要替换已有文件的动作。
- 读取文件的动作（例如 `telegram_bot.send_photo`）只能使用 Home Assistant 允许的文件夹中的文件。Phoenix 会对所有密钥拒绝 `androidtv.download`。
- 以 `media-source://` ID 指定的 Nest、UniFi Protect、Reolink、motionEye 或 Netatmo 录像，需要 {{label:caps.cap_camera_read.label}} 和对该集成每个摄像头的{{label:perms.levelRead}}权限。如果密钥无法读取其中任何一个摄像头，Phoenix 会拒绝该集成的所有录像。
- Google Photos、Immich、iCloud、Synology Photos、System Bridge、Xbox 和上传的图像需要 {{label:caps.cap_camera_read.label}}，直通模式下也是如此。此处未列出的任何媒体源（例如 Frigate 的）也需要它。只在您愿意共享所有条目时授予。
- 以下媒体源不需要额外权限：密钥自己用{{label:settings.aiTaskCard}}生成的图像、本地媒体、电台、文字转语音、Jellyfin 和 DLNA 服务器。
- 智能体通过可以浏览的播放器上的 `media_player.browse_media` 浏览媒体，例如电台。它需要对该播放器有{{label:perms.levelWrite}}权限，并需要 {{label:caps.cap_service_response.label}}。列表会略去按媒体源规则该密钥不能使用的条目。
- {{label:settings.aiTaskCard}}的附件只能是摄像头、图像实体，或同一密钥自上次重启以来用 `ai_task.generate_image` 生成的图片。
- ESPHome 设备动作需要对设备能操作的一切拥有{{label:perms.levelWrite}}权限，例如它的开关、按钮和锁。护栏必须在设备的每个实体上允许它们。
- 当目标是脚本时，`homeassistant.turn_on`、`turn_off` 和 `toggle` 不接受数据。要传递脚本的输入，智能体会使用 `script.turn_on`。
- 搜索或列出 Music Assistant 音乐库需要 {{label:caps.cap_service_response.label}}，以及某个 Music Assistant 实体（例如音箱）上的{{label:perms.levelRead}}权限。这些动作不会播放任何内容，所以护栏不检查它们。
- 护栏必须在设备的每个实体上允许 `update.install`。在 ESPHome 设备上，`update.install` 需要的是 {{label:caps.cap_esphome_flash.label}}，而不是 {{label:caps.cap_restart.label}}。
- 在脚本或自动化的输入中指定的实体需要与目标相同的访问权限，护栏也会检查它。只要密钥或护栏拒绝其中任何一个，就不会运行任何内容。
- 任何形如实体 ID 或 32 字符注册表 ID 的输入都算作指定了实体。
- Phoenix 会拒绝选择设备、区域、楼层或标签的输入。它也会拒绝 `all`，除非脚本把该输入声明为普通数据。智能体需要改为逐个指定实体。

没有唯一 ID 的实体（例如 YAML 灯或没有 `id` 的自动化）不能作为目标。Home Assistant 不为它保留注册表条目，因此 Phoenix 会对所有密钥拒绝该动作，并告诉智能体原因。

如果动作需要多个能力，则以最严格的设置为准。{{label:caps.modeDeny}}会拒绝它，{{label:caps.modeConfirm}}会让它等待您的审批。

有些动作（例如 `shell_command`、`rest_command` 或 `python_script`）未声明目标。无论智能体指定什么目标，即使是该动作所属域的实体，Phoenix 都会对每个密钥拒绝这些动作，包括直通密钥。

Phoenix 还会拒绝未指定任何目标的调用，但重启、重新加载、读取 Music Assistant 音乐库和 ESPHome 设备动作除外。

自定义动作由 Home Assistant 在其实体上运行，或其注册的架构列出 `entity_id` 时，算作已声明目标。

Phoenix 还会拒绝日历更改、`homeassistant.reload_config_entry` 和 `todo.remove_completed_items`，因为它们有自己的工具。

如果动作在 30 秒后仍在运行，Phoenix 会报告它可能未完成。即使应用断开连接或回复停止，动作也会继续运行，但有两种例外。如果 30 秒内没有开始播放任何内容，Phoenix 会取消 `media_player.play_media`。它还会取消分步调节音量时剩余的步骤。

如果 Home Assistant 表示动作失败，Phoenix 会告诉智能体在重试前先检查结果。除自动化、脚本和场景外，Phoenix 还会转告 Home Assistant 给出的失败原因。

允许它的能力：[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)、[{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit)、[{{label:caps.cap_service_response.label}}](guide:window.capabilities#service-response)、[{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)、[{{label:caps.cap_search.label}}](guide:window.capabilities#search)（用于预览）

本组每个工具及其参数：[工具参考](guide:topic.tools-actions)

## 列表和日历 {#lists}

智能体可以添加、更改和移除待办事项，也可以清除已完成的事项，这只需要列表上的{{label:perms.levelWrite}}权限。移除事项是永久性的：Phoenix 不保留副本，因此[无法还原](guide:topic.configurationHistory#not-recorded)。结果会列出移除了哪些事项。仍带有读取时留下的 `<redacted>` 标记的事项文本会被拒绝。

如果您批准通过 Phoenix 待办工具请求的移除，Phoenix 会先重新读取列表。在请求等待期间发生变化的事项会保留，结果会说明是哪些。如果原始 `todo.remove_item` 动作指定的任一事项在等待期间发生变化，该动作会被拒绝。

创建、更改或删除日历事件还需要 {{label:caps.cap_calendar_write.label}}。护栏会检查待办和日历更改。每次日历更改都会留下回执，智能体之后可以查看。

允许它的能力：[{{label:caps.cap_calendar_write.label}}](guide:window.capabilities#calendar-write)

本组每个工具及其参数：[工具参考](guide:topic.tools-lists)

## 等待变化 {#waiting}

智能体最多可以等待 30 秒，让实体发生变化或达到某个状态，以确认操作生效。等待结束时，Phoenix 会再次检查密钥是否仍然有效，以及能否读取该实体。

允许它的能力：[{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read)

本组每个工具及其参数：[工具参考](guide:topic.tools-waiting)

## 测试触发器和条件 {#testing}

保存自动化之前，智能体可以检查触发器是否会触发（最多等待 30 秒），或条件当前是否成立。测试不会保存任何内容，触发器在测试后即被移除。

触发器或条件涉及的每个实体都必须是密钥可读取的。这包括其模板中的实体、所指定设备、区域、楼层或标签下的每个实体，以及设备触发器所属设备的每个实体。没有任何内容的设备、区域、楼层或标签会像不存在一样被拒绝。

条件中的模板与 {{label:caps.cap_template_render.label}} 在同一个单独的受限进程中运行，作用于密钥可读取状态的副本。模板必须直接指定实体，例如 `states('sensor.x')`。

若要让智能体测试使用模板的触发器，请把 {{label:caps.cap_automation_write.label}} 设为 {{label:caps.modeAllow}}。测试期间 Home Assistant 会自己在每次变化时运行这些模板，不经审核。Phoenix 会先在那个单独的进程中试运行它们。如果该能力不是 {{label:caps.modeAllow}}，智能体可以改为把模板作为条件来测试。

智能体可以测试以下类型的触发器：状态、数值状态、时间、时间模式、太阳、地点、模板和设备。它也可以测试 Home Assistant 启动和关闭触发器，以及 `light.turned_on` 这样的实体触发器。Phoenix 会拒绝其他所有类型，包括事件、MQTT、Webhook 和对话触发器。

允许它的能力：[{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read)；模板触发器还需要 [{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write) 设为 {{label:caps.modeAllow}}

本组每个工具及其参数：[工具参考](guide:topic.tools-testing)

## {{label:personas.home_companion.label}} {#home-companion}

[{{label:personas.home_companion.label}}](guide:window.persona#home-companion)密钥只提供一个工具。应用发送一个普通请求，例如“关掉楼下的灯”。Phoenix 用一个 AI 模型执行，检查结果并回报。

- 它控制灯、风扇、开关、开关辅助元素、温控、卷帘、阀门、媒体播放器、扫地机、加湿器和计时器。
- 它读取二元传感器、天气、日历和太阳，以及温度、湿度、光照、功率、能源和电池传感器，但无法更改它们。
- 锁、警报和摄像头不在它的范围内。
- 每个密钥一次处理一个请求。一个请求最多用时 2 分钟，最多调用 8 次工具（查找也计算在内）。
- 直通模式和 {{label:accessKeys.announceAllLabel}} 始终禁用。

在 {{label:agentchat.title}} 中，它使用聊天的模型。其他所有场合使用{{label:settings.voiceCard}}的提供商和模型。

相关：[语音智能体](guide:topic.homeAssistantFeatures#voice-agent)

本组每个工具及其参数：[工具参考](guide:topic.tools-home-companion)

## 自动化和脚本 {#automations}

智能体可以读取、创建、编辑和删除 Home Assistant 自带编辑器管理的自动化和脚本。设为{{label:caps.modeConfirm}}时，审批会显示新配置，或编辑前后的内容。每次更改都记录在[{{label:shell.tabChanges}}](guide:topic.configurationHistory)中。

自动化以 Home Assistant 身份运行，而不是智能体，因此[{{label:accessKeys.permissionsTree}}](guide:window.permissions)不限制它所做的事。因此，能编写自动化或脚本的智能体可以间接控制设备。

智能体保存或启动它们时，[护栏](guide:window.guardrails#which-rule)会生效，但由自动化自己的触发器运行时不会。请使用{{label:caps.modeConfirm}}来逐个审核。

- Phoenix 只更改 Home Assistant 编辑器管理的自动化和脚本，在 YAML 中其他地方手工编写的会被拒绝。
- 在 [Phoenix MCP Pro](guide:topic.pro) 中，拥有{{label:caps.cap_yaml_write.label}}的密钥还可以更改 `configuration.yaml` 所包含文件中的自动化、脚本和场景。直接写在 `configuration.yaml` 中的条目需要使用 YAML 工具，包中的条目仍然只读。
- 智能体可以读取和搜索包（package）中的自动化、脚本和场景。读取时会给出它所在的包和文件，方便您在那里编辑。
- 新建的自动化或脚本不能使用包中已有的 ID。
- 列出它们需要 {{label:caps.cap_registry_read.label}}，并且只显示密钥可以读取其实体的那些。
- 蓝图需要 {{label:caps.cap_blueprint_write.label}}，以及蓝图所属类型（自动化或脚本）的能力。智能体保存蓝图时，[护栏不适用](guide:window.guardrails#which-rule)。
- 智能体检查或保存自动化或脚本时，Phoenix 会提醒它某个模板触发器或条件其实不需要模板。Phoenix 会保留模板原样。

允许它的能力：[{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write)、[{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write)、[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)

本组每个工具及其参数：[工具参考](guide:topic.tools-automations)

## 场景 {#scenes}

智能体可以读取、创建、编辑和删除 Home Assistant 场景编辑器中的场景。场景中的每个实体都需要权限树中的{{label:perms.levelWrite}}权限，即使只是读取场景。任何实体上的{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}护栏也会阻止该场景。其中某个实体上的{{label:rules.modeConfirm}}护栏不会让更改等待审批。

编辑或删除场景还遵循[场景自己的护栏](guide:window.guardrails#which-rule)。如果该护栏为{{label:rules.modeConfirm}}，更改会等待您的审批。如果为{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}，Phoenix 会拒绝更改。

场景中的组也需要{{label:perms.levelWrite}}权限。如果密钥被拒绝访问组的某个成员，或 Phoenix 无法读取成员，组就不符合要求。

创建或编辑包含锁、警报、卷帘或阀门的场景（直接包含或通过组包含）还需要 {{label:caps.cap_physical_control.label}}。设为{{label:caps.modeDeny}}时，更改会被拒绝。设为{{label:caps.modeConfirm}}时，它会等待您的审批，并把它们列为 `physical_entities`。

允许它的能力：[{{label:caps.cap_scene_write.label}}](guide:window.capabilities#scene-write)、[{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control)

本组每个工具及其参数：[工具参考](guide:topic.tools-scenes)

## 辅助元素 {#helpers}

智能体可以创建、编辑和删除辅助元素。包括开关、数字、文本、列表、日期、按钮、计数器、计时器、日程、地点、NFC 标签和人员。它们还可以管理通过集成设置的辅助元素，例如模板，并更改其设置。

智能体可以查询 Phoenix 能在您的 Home Assistant 上创建哪些辅助元素类型。该列表沿用 Home Assistant 中“创建辅助元素”对话框的列表，但不包括 Phoenix 无法设置的类型，例如 One-Time Password (OTP)。

- 护栏会检查辅助元素更改。如果该辅助元素的护栏为{{label:rules.modeConfirm}}，即使 {{label:caps.cap_helper_write.label}} 为{{label:caps.modeAllow}}，更改也需要审批。
- 要更改地点、NFC 标签或人员，密钥需要在权限树中对它以及与该人员关联的每个设备追踪器有{{label:perms.levelWrite}}权限。要创建它们，则需要对整个域有{{label:perms.levelWrite}}权限。
- 要通过集成创建辅助元素或更改其设置，密钥需要对设置中指定的每个实体有{{label:perms.levelWrite}}权限。
- 对其他类型的更改仅受能力和护栏限制。
- 删除模板辅助元素还需要 {{label:caps.cap_integration_write.label}}，以及对该辅助元素拥有的每个实体有{{label:perms.levelWrite}}权限。
- 在 YAML 中定义的辅助元素无法更改。

读取或更改通过集成设置的辅助元素的设置，需要对它拥有的每个实体有{{label:perms.levelRead}}权限。否则该辅助元素看起来就像不存在。不拥有任何实体的辅助元素也一样，除非密钥是直通密钥，并且没有任何护栏为{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}。

提到对密钥隐藏内容的设置显示为 `<redacted>`，智能体不能把它发回。凭据也这样显示。提到隐藏实体或 Phoenix 无法检查的模板正文会被整个隐藏，对直通密钥也一样。

允许它的能力：[{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write)、[{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write)

本组每个工具及其参数：[工具参考](guide:topic.tools-helpers)

## 仪表盘 {#dashboards}

智能体可以列出、创建、编辑和删除仪表盘，读取和搜索其布局，更改卡片并列出已安装的自定义卡片。所有这些都需要 {{label:caps.cap_lovelace_write.label}}，包括读取。

- 权限树和护栏不限制仪表盘更改。密钥无法读取的实体显示为 `<redacted>`，已不存在的实体也是如此。Phoenix 会拒绝仍包含此类标记的更改。
- 要修复损坏的卡片，智能体可以列出仪表盘引用但已不存在的实体。
- 无法显示的布局会被拒绝，对 YAML 模式仪表盘的更改也会被拒绝。
- 删除仪表盘前会先保存其布局，以便还原。
- 自定义卡片列表来自打开过面板的浏览器，最多每 10 分钟刷新一次。

资源，即每个仪表盘加载的 JavaScript 和 CSS，需要 {{label:caps.cap_dashboard_resources.label}}。

允许它的能力：[{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write)、[{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources)

本组每个工具及其参数：[工具参考](guide:topic.tools-dashboards)

## 还原更改 {#restore}

智能体可以撤销自己之前对模板辅助元素、蓝图、能源设置、仪表盘或仪表盘资源所做的更改。还原遵循涵盖该项目的能力的审批设置。智能体只能看到自己的记录。

允许它的能力：以下任一项：[{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write)、[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)、[{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write)、[{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write)、[{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources)

相关：[还原可以放回什么](guide:topic.configurationHistory#restore)

本组每个工具及其参数：[工具参考](guide:topic.tools-restore)

## 护栏 {#guardrails}

[护栏](guide:workspace.guardrails)适用于每个智能体，无论其密钥允许什么。`search_entities`、`describe_entity` 和 `find_available_actions` 结果中的 `rule` 字段写出实体的护栏：`confirm` 或 `read_only`。设为{{label:rules.modeAllow}}的实体没有 `rule`，被护栏隐藏的实体永远不会出现。

相关：[适用哪条护栏](guide:window.guardrails#which-rule)

## 配置、模板和日志 {#configuration}

- {{label:caps.cap_config_read.label}} 涵盖 Home Assistant 的基本设置、能源设置、太阳能预测和蓝图。
- {{label:caps.cap_energy_write.label}} 会更改能源设置的一部分。它不能为某一类型添加第二个来源，也会拒绝更改已有多个来源的类型。
- {{label:caps.cap_template_render.label}} 会在单独的受限进程中渲染模板。它作用于密钥可读取状态的副本，最长 10 秒。
- {{label:caps.cap_log_read.label}} 涵盖警告和错误、日志簿和通知。故障日志和捕获的调试记录还需要 {{label:caps.cap_diagnostics.label}}。
- {{label:caps.cap_log_control.label}} 会更改集成的日志量，例如启用调试日志。更改可以在 5 到 120 分钟后结束、持续到下次或再下一次重启，或一直保留到清除。

默认情况下，只有调高某个集成日志级别的密钥才能读取它的调试记录，而且只能读取此后写下的记录。级别调回、Home Assistant 重启或您吊销该密钥时，捕获即停止。

在 Phoenix 之外更改该集成的级别（即使改为相同级别）时，捕获也会停止。除非在 Phoenix MCP Pro 中启用了[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)，否则您自己启用的调试日志，智能体读取不到。读取这些记录还需要把 {{label:caps.cap_debug_read.label}} 设为{{label:caps.modeAllow}}。

在日志和日志簿文本中，例如触发自动化的原因，密钥无法读取的实体 ID 显示为 `<redacted-entity>`。

需要 Home Assistant 本身的模板函数，例如区域或设备查找，不会返回任何内容。

在 Home Assistant 检查新建或更改的自动化、脚本或模板辅助元素之前，Phoenix 会在单独的进程中试运行其中的模板。对智能体验证的配置也同样如此。为保护 Home Assistant，运行太久或使该进程停止的模板会被拒绝。

只有更改新增的模板才会试运行，已保存的模板不会再次试运行。如果该进程一直忙于其他请求，智能体会被要求重试，而且不会做任何更改。

允许它的能力：[{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read)、[{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write)、[{{label:caps.cap_template_render.label}}](guide:window.capabilities#template-render)、[{{label:caps.cap_log_read.label}}](guide:window.capabilities#log-read)、[{{label:caps.cap_log_control.label}}](guide:window.capabilities#log-control)

本组每个工具及其参数：[工具参考](guide:topic.tools-configuration)

## 发现和诊断 {#diagnostics}

这些工具只读取。

- {{label:caps.cap_search.label}} 会搜索和描述实体、区域及其关联，比较某实体两个时间的状态或比较两个实体，并找出可用动作。它还会在密钥可读的范围内找出指向已不存在实体的引用。
- {{label:caps.cap_registry_read.label}} 会列出区域、楼层、地点、设备、标签、自动化、脚本、场景和辅助元素。
- {{label:caps.cap_traces.label}} 会读取自动化的运行方式。用到密钥无法读取的实体的步骤（包括经由变量）不显示任何值。设置以及 webhook 启动的运行所记录的内容还需要 {{label:caps.cap_automation_write.label}} 或 {{label:caps.cap_script_write.label}}。
- {{label:caps.cap_diagnostics.label}} 会检查 Home Assistant 的配置并读取系统健康状况、修复项、已安装的应用、无线电网络和 ESPHome 概览。

只有在 {{label:caps.cap_yaml_edit.label}} 不为{{label:caps.modeDeny}}时，配置检查才会指出文件和行号。

允许它的能力：[{{label:caps.cap_search.label}}](guide:window.capabilities#search)、[{{label:caps.cap_registry_read.label}}](guide:window.capabilities#registry-read)、[{{label:caps.cap_traces.label}}](guide:window.capabilities#traces)、[{{label:caps.cap_diagnostics.label}}](guide:window.capabilities#diagnostics)

本组每个工具及其参数：[工具参考](guide:topic.tools-diagnostics)

## 文件和 YAML {#files}

{{label:caps.cap_filesystem.label}} 让智能体读取 www、themes 和 custom_templates 文件夹中的文本文件，每个最大 1 MiB。文件夹列表分页返回，默认每页 500 项，最多 1000 项。

写入文件需要 Phoenix MCP Pro。{{label:caps.cap_file_write.label}} 让智能体用 `write_file` 创建文件，或替换它已读取的文件。写入替换文件时，{{label:shell.tabChanges}}会保留旧内容，最多 100,000 字节。

Phoenix 拒绝写入看起来像密码或密钥的文本。不要在 www 中放置私密内容，因为任何能访问 Home Assistant 的人都可以打开那里的文件。

`write_file` 拒绝向 YAML 文件或 `configuration.yaml` 加载的任何其他文件添加 `!secret` 之类的标签。引用机密的主题会把它的值发送给每个登录的人。

{{label:caps.cap_yaml_edit.label}} 让智能体读取您的 YAML 文件，名称中含有 secret 的文件、esphome 文件夹和隐藏文件除外。文件名可以使用任何语言，但含有控制字符或改变文字方向的隐藏标记的文件名会被拒绝。

名称暗示机密的值以及提到机密的注释显示为 `<redacted>`。Phoenix 还会遮盖警报控制面板和门锁的密码，以及密码模式文本字段的初始值。在命令中，它会遮盖密码，例如 curl 的 `-u` 之后或 `Authorization` 标头中的密码。使用普通名称的密码可见。

权限树不适用于 YAML 文件，因此智能体能看到文件中提到的每个实体，即使是密钥无法读取的实体。

有 YAML 错误的文件不会显示，智能体只会得到需要修复的行号。

写入 YAML 配置需要 Phoenix MCP Pro、{{label:caps.cap_yaml_write.label}}和{{label:caps.cap_yaml_edit.label}}。`set_yaml_config` 替换整个文件。`patch_yaml_config` 更改一个键或列表条目，文件的其余部分（包括注释）保持原样。更改已有文件时，两者都需要读取文件时得到的 `content_hash`。{{label:shell.tabChanges}}会保留之前的版本，最多 100,000 字节。

Phoenix 拒绝更改[受保护的设置](guide:window.capabilities#yaml-write)，例如登录、包（packages）和 YAML 仪表盘。它也会拒绝仍包含被遮盖值的整文件写入，因此写入绝不会用 `<redacted>` 替换真实密码。

对自动化、脚本或场景的更改接受与自动化、脚本和场景工具相同的能力、范围和审批检查。[有些 YAML 更改](guide:topic.approvalOnAllow#yaml)始终会等待您的审批，例如新的 `shell_command` 条目或家的位置。

允许它的能力：[{{label:caps.cap_filesystem.label}}](guide:window.capabilities#filesystem)、[{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit)

本组每个工具及其参数：[工具参考](guide:topic.tools-files)

## ESPHome {#esphome}

智能体可以读取和搜索 ESPHome 设备配置。Phoenix 会遮盖密码、密钥、警报控制面板和门锁的密码、所有请求头的值、网址中的凭据，以及提到它们的注释。

使用 ESPHome Device Builder 应用时，它们还可以验证、编译、读取设备日志、分析内存并检查连接。

secrets.yaml 中 8 个或更多字符的值，无论出现在哪里，Phoenix 都会遮盖，即使在网址或注释中。较短的值只有作为密码或密钥的值时才会被遮盖。

密钥无法读取的实体 ID 显示为 `<redacted-entity>`，在文件中以及 Device Builder 的输出和日志中都是如此。任何智能体都不能读取或安装名称含 secret 的文件。

密码或密钥直接或经由其他替换变量使用的替换变量也会被遮盖，无论用在文件本身还是它包含的本地包中。如果 Phoenix 无法读取某个包（例如远程包），在它读取到的内容中没有任何地方引用的替换变量都会被遮盖。

Phoenix 根据文件名、文件声明的设备名称，以及任何 `use_address` 或静态 IP 确定文件所属的设备。仅限部分设备的密钥只能读取这些设备的文件。声明了自己的名称、没有 `use_address` 且不匹配任何设备的文件只受能力限制。

文件可以从包中获取设置，例如用 Device Builder 模板创建的文件。Phoenix 会对照 Device Builder 验证后的完整配置检查这样的文件。Phoenix 根据该配置最终的名称和地址确定设备。

如果 Phoenix 仍无法确定文件所属的设备（例如共享包或已删除的文件），密钥必须能访问每个 ESPHome 设备。

更改设备文件需要 Phoenix MCP Pro、{{label:caps.cap_esphome_write.label}}和{{label:caps.cap_esphome_yaml.label}}。这些更改通过 Device Builder 进行。`set_esphome_yaml` 替换设备文件，并放回 `get_esphome_yaml` 显示为 `<redacted>` 的值。`delete_esphome_yaml` 归档文件。要撤销归档，请在 Device Builder 中取消归档该文件。

`rename_esphome_device` 重命名设备并安装使用新名称的固件，因此它还需要{{label:caps.cap_esphome_flash.label}}，以及对设备能操作的一切有{{label:perms.levelWrite}}权限。如果新旧名称得到相同的文件名，则只会更改文件。在您从该文件安装固件之前，设备会保留旧名称。

{{label:caps.cap_esphome_write.label}} 也涵盖 Device Builder 自身编辑器能做的事。`add_esphome_component` 添加组件，`set_esphome_automation` 和 `delete_esphome_automation` 更改自动化。`restore_esphome_version` 从 Device Builder 的历史中放回较早的版本。这些工具都不会安装固件：在您安装新的构建之前，设备会继续运行当前固件。

如果更改会添加来自文件之外的代码，或添加设备在 Home Assistant 中运行的动作，该更改[始终会等待您的审批](guide:topic.approvalOnAllow#esphome)。

`create_esphome_device` 创建新的设备文件。如果已有采用的设备使用这个名称，密钥需要对该设备有{{label:perms.levelWrite}}权限。

`set_esphome_secret` 在 ESPHome 的 `secrets.yaml` 中添加一个值，或替换一个值。智能体只提供名称，值由您在批准时输入。因此即使该能力设为{{label:caps.modeAllow}}，请求也总是等待您处理。

编译、清理、内存分析和停止任务都需要设备上的{{label:perms.levelWrite}}权限。安装固件需要 {{label:caps.cap_esphome_flash.label}}、{{label:caps.cap_esphome_yaml.label}} 和对设备能操作的一切的{{label:perms.levelWrite}}权限。护栏也会检查固件安装。

允许它的能力：[{{label:caps.cap_esphome_yaml.label}}](guide:window.capabilities#esphome-yaml)、[{{label:caps.cap_esphome_flash.label}}](guide:window.capabilities#esphome-flash)

本组每个工具及其参数：[工具参考](guide:topic.tools-esphome)

## 集成、设备和系统 {#system}

- {{label:caps.cap_integration_write.label}} 会重命名集成及其子条目（例如 AI 集成的对话代理）。它还会启用和禁用集成、重新加载或移除集成，并移除设备。
- {{label:caps.cap_integration_reconfigure.label}} 会更改集成的设置并执行修复项的修复，也会添加子条目（例如 AI 集成的对话代理）并更改其设置。
- 子条目设置和修复始终等待您的审批。对话代理的设置决定它获得哪些工具。修复运行的是集成自身的代码。
- 有些修复和子条目包含由 Home Assistant 自行运行的步骤，例如迁移。Phoenix 最多等待该步骤 2 分钟。届时仍在运行的步骤会继续运行，Phoenix 会报告更改尚未完成。
- Phoenix 无法运行需要打开登录页面的步骤，请在 Home Assistant 中完成该步骤。
- 在请求进行更改之前，智能体可以打开重新配置、子条目或修复的第一个表单，无需您的审批。Phoenix 不会提交该表单。
- 在该表单中，智能体能看到字段、字段标签、列表选项的名称和按钮文字，但看不到已存储的设置。
- 如果 Home Assistant 中止了重新配置、子条目或修复，智能体会收到 Home Assistant 的消息，例如“Device is already configured”。创建辅助元素或更改其设置时也一样。
- 在 Phoenix MCP Pro 中，`set_core_config` 可以更改家的位置及其名称、时区、国家、货币、语言或单位制。它需要{{label:caps.cap_core_config.label}}，每次更改都会等待您的审批。
- {{label:workspace.review}}会向您显示旧值和新值，但此工具永远不会把已存储的位置告诉智能体。
- 在 Phoenix MCP Pro 中，`reinstall_integration` 从 Marketplace 重新下载集成已安装的版本。当集成因文件丢失或无法读取而无法启动时使用它。
- 重新安装只适用于由 Marketplace 安装的集成。它需要{{label:caps.cap_restart.label}}，并且总会等待您的审批。Home Assistant 会在下次重启时加载重新安装的文件。
- {{label:caps.cap_registry_write.label}} 会重命名实体和设备，并更改实体 ID、区域、楼层、标签、类别，以及传感器显示的单位和小数位数。`recorder.purge_entities` 也需要它，因为该动作会删除历史记录。
- {{label:caps.cap_statistics_write.label}} 会调整统计总和，去除计量表更换或重置后留下的尖峰。如果 Home Assistant 报告某项统计数据有问题，它还会删除该统计数据，或让它改用实体的新单位。
- 有了 {{label:caps.cap_registry_write.label}}，一次请求最多可隐藏、显示、启用、禁用 500 个实体，或更改其标签和类别；需要审批时只审批一次。Phoenix 逐个检查，某个实体无法更改不影响其余。
- {{label:caps.cap_radio_write.label}} 会更改 Zigbee 网络，启用 Zigbee2MQTT 的离线报告，以及更改哪个 Thread 网络是首选。对群组、绑定和设备属性的更改还需要 {{label:caps.cap_physical_control.label}}。护栏会检查对 Zigbee 设备的更改。
- 扫描 Zigbee、Matter 或 Z-Wave 网络以更新网络图，需要同时具备 {{label:caps.cap_radio_write.label}} 和 {{label:caps.cap_diagnostics.label}}。
- {{label:caps.cap_radio_write.label}} 还会重新问询 Matter 或 Z-Wave 设备，重建 Z-Wave 设备的路由，以及移除断线的 Z-Wave 设备。护栏也会检查这些更改。
- 更改无线电设备的选项、绑定或群组，重新问询或移除该设备，都需要对设备能操作的一切拥有{{label:perms.levelWrite}}权限。这包括它的配置实体，以及在 Home Assistant 中已禁用的任何实体。
- 没有实体的 Zigbee 设备遵循该设备、其主设备、其区域或其集成的护栏。除{{label:rules.modeAllow}}之外的任何护栏都会拒绝该更改，因为没有实体，更改就无法等待您的审批。
- {{label:caps.cap_backup.label}} 会创建和列出备份，但无法还原备份。
- {{label:caps.cap_restart.label}} 会重启或停止 Home Assistant，并安装 ESPHome 以外的更新。每次更新都会等待您的审批。Phoenix 会告诉智能体不要自行重试重启。
- {{label:caps.cap_notify.label}} 会发送通知，无论是通过自己的工具还是运行通知动作。

Phoenix 最多等待 45 秒让备份完成。如果耗时更长，备份会继续运行。

备份会存到 Home Assistant 备份设置中的位置，或智能体选择的其他位置，但绝不会传到 Home Assistant Cloud。

没有备份加密密钥时，备份不会加密，其中包含的 secrets.yaml 副本也不会加密。如果某个位置设置为以不加密方式存储备份，即使有密钥，备份存到那里时也不会加密。

允许它的能力：[{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write)、[{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure)、[{{label:caps.cap_registry_write.label}}](guide:window.capabilities#registry-write)、[{{label:caps.cap_statistics_write.label}}](guide:window.capabilities#statistics-write)、[{{label:caps.cap_radio_write.label}}](guide:window.capabilities#radio-write)、[{{label:caps.cap_backup.label}}](guide:window.capabilities#backup)、[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)、[{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)

本组每个工具及其参数：[工具参考](guide:topic.tools-system)

## 密钥自身的状态 {#introspection}

每个密钥都可以检查自己的审批请求，并等待其中最多 50 个，最长 30 秒。它还可以读取自己的能力摘要和审计条目。这些不需要能力。来自其他密钥的请求看起来就像不存在。

本组每个工具及其参数：[工具参考](guide:topic.tools-introspection)

## 在{{label:settings.voiceCard}}、语音助手和{{label:settings.aiTaskCard}}中 {#household}

家庭中的任何人都可以对语音助手或{{label:settings.voiceCard}}说话。对于不是 Home Assistant 管理员的人，密钥最多保留五项能力。它们是 {{label:caps.cap_search.label}}、{{label:caps.cap_registry_read.label}}、{{label:caps.cap_physical_control.label}}、{{label:caps.cap_broadcast.label}} 和 {{label:caps.cap_service_response.label}}。其余都算作{{label:caps.modeDeny}}。

审批和审计工具也会被隐藏，Home Assistant 仅限管理员的动作会被拒绝。Home Assistant 无法识别的说话者也会被同样对待。{{label:settings.aiTaskCard}}也以同样方式运行，除非 Home Assistant 指明发起任务的人是管理员。

相关：[语音智能体、数据生成或语音助手工具提供商](guide:topic.homeAssistantFeatures)、[语音助手和{{label:settings.voiceCard}}](guide:topic.permissionResolution#household)
