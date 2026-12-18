---
{ "id": "topic.approvalOnAllow", "title": "哪些更改始终需要审批", "parent": "window.capabilities", "order": 1, "keywords": ["审批", "审核", "允许", "始终确认", "等待"], "sectionKeywords": { "automations": ["蓝图", "模板化动作", "主机", "摄像头快照", "脚本"], "dashboards": ["自定义卡片", "模板", "Lovelace", "图片", "data 链接"], "updates": ["发行说明", "更新", "安装"], "notify": ["旧版通知", "通知"], "integrations": ["子条目", "修复"], "yaml": ["shell_command", "command_line", "rest_command", "panel_custom", "家的位置", "核心设置", "Pro"], "esphome": ["external_components", "设备文件", "库", "远程包", "includes", "Pro"], "web-addresses": ["URL", "网址", "流", "play_media", "媒体 ID", "链接", "电台"] } }
---
能力设为{{label:caps.modeAllow}}时，智能体使用它的工具时不会先询问您。本页列出的更改即使设为{{label:caps.modeAllow}}，仍会在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待您的决定。

相关：[{{label:caps.modeDeny}}、{{label:caps.modeAllow}}和{{label:caps.modeConfirm}}](guide:window.capabilities#modes)、[审批如何运作](guide:topic.approvalLifecycle)

## 自动化、脚本和蓝图 {#automations}

即使设为{{label:caps.modeAllow}}，对自动化、脚本或蓝图的更改只要添加以下任一项，就需要您的审批：

- 模板化的动作名称
- 重启、停止或更新
- 更改家的位置或默认日志级别
- 在 Home Assistant 主机上保存文件的动作，例如摄像头快照、Blink 剪辑、Downloader 下载或 Telegram 下载
- 更改 Local File 摄像头所显示的文件
- shell 命令、Python 脚本、Pyscript、REST 命令或 Supervisor 动作

对自动化或脚本的更改如果添加以下任一项，也需要您的审批：

- 蓝图
- 目标为模板或 `all` 的动作
- Phoenix 读不到的步骤，例如位于被包含文件中的步骤

智能体保存蓝图时，Phoenix 不会查找这些内容，也不会应用[护栏](guide:window.guardrails#which-rule)。智能体保存由该蓝图创建的自动化或脚本时，Phoenix 两者都会执行。

相关：[{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write)、[{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write)、[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)

## 家庭网络之外的网址 {#web-addresses}

任何带有家庭网络之外网址的操作都会等待您的审批，即使设为{{label:caps.modeAllow}}或启用了直通模式也一样。无论是音箱、语音助手、集成还是浏览器获取该网址，网址中写入的任何内容都会随之送出。例如，以下操作需要审批：

- 在音箱上播放来自网站的流
- 发送带有网站链接或图片的消息或日历事件
- 要求按网址而不是按名称播放媒体

网址指向以下任一项时，就算在家中：

- 家庭网络上的 IP 地址
- 不含点的主机名，或以 `.local`、`.home.arpa` 或 `.internal` 结尾的主机名
- Home Assistant 自己的内部或外部网址

播放 Music Assistant 项目或来自媒体源（例如 Home Assistant 的 Radio Browser）的内容不需要审批，因为这些 ID 不是网址。

智能体保存的自动化、脚本、场景或蓝图如果添加了这样的网址，也同样如此。放在接受网址位置的模板（例如流的媒体 ID）也需要审批。更改前就已存在的网址不计入。审批请求会列出家庭网络之外的每个网站。

## 仪表盘 {#dashboards}

卡片会以打开仪表盘的人的权限运行。因此，即使设为{{label:caps.modeAllow}}，更改只要做了以下任一项，就会等待您的审批：

- 添加模板
- 添加或更改自定义卡片
- 添加来自其他网站的图片或链接
- 添加脚本链接或 data 链接，但只存放一张内嵌 PNG、JPEG、GIF 或 WebP 图片的卡片设置除外

如果智能体还原早先的布局并带回此类卡片，还原也会等待您的审批。把仅限管理员的仪表盘设为所有人可见也是如此。

仪表盘上已有且未更改的自定义卡片不算在内。不含以上内容的内置卡片遵循您设置的模式。

相关：[{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write)

## 更新 {#updates}

即使[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)设为{{label:caps.modeAllow}}，每次更新也都需要您的审批。

审批请求会像 Home Assistant 的安装对话框一样，显示该更新的发行说明或其链接。在 Home Assistant 2026.12 或更高版本中，它还会显示集成要求在安装前完成的步骤，例如唤醒处于休眠的电池设备。

发行链接旁会注明它打开的网站。只有普通网页地址，Phoenix 才会显示为链接。

## 旧版通知动作 {#notify}

即使[{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)设为{{label:caps.modeAllow}}，手机以外的旧版通知动作也始终需要您的审批。这类动作没有实体，可能会把消息传给某个命令或网址。

## 集成设置 {#integrations}

使用[{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure)时，子条目设置和修复始终需要您的审批，即使设为{{label:caps.modeAllow}}也一样。

## YAML 文件 {{pro}} {#yaml}

使用[{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write)时，如果更改添加了[自动化部分两个列表](guide:#automations)中的任一项或[家庭网络之外的网址](guide:#web-addresses)，就需要您的审批，即使设为{{label:caps.modeAllow}}也一样。添加或编辑以下任一项的更改也是如此：

- `shell_command`、`command_line`、`rest_command`、`python_script`、`pyscript`、`hassio` 或 `panel_custom` 条目，它们会运行代码或发送请求
- 家的名称、位置、时区、国家、货币、语言或单位，以及内部或外部地址
- 会把您的家共享给其他系统的集成，例如 `homekit`、`google_assistant`、`prometheus`、`mqtt_statestream` 或 `emulated_hue`
- 记录器的数据库地址 `db_url`
- 按域或模式选取实体的筛选器，但记录器、历史和日志簿的筛选器除外
- Phoenix 读不出其中实体的模板
- 数据库查询
- 通过 `!secret` 指定的实体

## ESPHome 设备文件 {{pro}} {#esphome}

使用[{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write)时，向设备文件添加以下任一项的更改需要您的审批，即使设为{{label:caps.modeAllow}}也一样：

- 来自该文件之外的代码，例如外部组件、远程包、库、包含的源文件或 `dashboard_import` 地址
- 构建框架的来源、版本或组件，或 PlatformIO 选项
- 用于设备网页的脚本
- 设备在 Home Assistant 中运行的动作
- Phoenix 无法从文件中确定其名称或实体的选项

在 ESPHome 的 `secrets.yaml` 中存储值也始终需要您的审批，因为值由您在批准时输入。
