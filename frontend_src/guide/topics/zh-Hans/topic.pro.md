---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "发行版", "Marketplace", "市场", "YAML", "文件", "升级"], "sectionKeywords": { "adds": ["写入文件", "能力", "核心配置", "健康检查修复", "徽章", "调试日志", "升级", "角色", "立即生效"], "switch": ["安装", "从链接添加", "GitHub 链接", "卸载", "修复项"], "back": ["降级", "Marketplace 发行版"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro 是 Phoenix MCP 的一个发行版，通过 GitHub 链接添加到 Marketplace 后安装。它增加了 Marketplace 发行版没有的工具，例如写入文件以及更改 YAML 配置和 ESPHome 设备文件。访问密钥、权限、护栏和审批在两个发行版中的工作方式相同。

## Pro 增加了什么 {#adds}

每个 Pro 工具都需要一项 Pro 能力，但 `reinstall_integration` 例外，它需要[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)。直通模式从不允许 Pro 工具。使用[带有 Pro 能力的角色](guide:window.persona#pro)的密钥会获得这些能力，每项都设为{{label:caps.modeConfirm}}。其他每项 Pro 能力都保持{{label:caps.modeDeny}}，直到您在[{{label:accessKeys.cardCapabilities}}](guide:window.capabilities)中更改它。

以下每项 Pro 能力各涵盖一类更改：

- [{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write)：自定义卡片、主题和模板等文本文件
- [{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write)：您的 YAML 配置
- [{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write)：ESPHome 设备文件，包括重命名设备
- [{{label:caps.cap_core_config.label}}](guide:window.capabilities#core-config)：家的位置、时区、国家、货币、语言和单位制

在 Pro 中，健康检查可以修复需要编辑 YAML 的发现，例如[从记录器中排除写入过多的实体](guide:topic.healthChecks#database)或[移除受信任网络](guide:topic.healthSecurity#repairs)。它还可以修复 `configuration.yaml` 所包含文件中的自动化、脚本和场景。每项修复都会等待您的审批。

Pro 还会在页面隐藏时让 [{{label:agentchat.title}}](guide:topic.agentChatStorage#keep-connected) 的回复继续进行。这一点和健康检查修复无需任何设置或能力即可生效。

要获取除 Phoenix MCP 以外每个集成的调试日志，请启用[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)，并为每个读取这些日志的密钥把{{label:caps.cap_debug_read.label}}设为{{label:caps.modeAllow}}。

指南中的 {{label:guide.proBadge}} 徽章标出只有 Pro 才有的部分。

## 切换到 Pro {#switch}

Home Assistant 不能同时安装两个发行版，而且只有在您删除 Phoenix MCP 集成之后，Marketplace 才会卸载它。

删除集成会吊销您的访问密钥，并移除您的 AI 提供商账户。它还会清除{{label:settings.healthLabel}}、{{label:settings.voiceCard}}、语音助手、AI 任务和决策提供商的设置。护栏、其他设置、日志和变更历史会保留，Pro 会继续使用它们。[移除 Phoenix MCP](guide:topic.install#removing)列出了会被删除的所有内容。

1. 前往 **设置** > **设备与服务**，打开 Phoenix MCP 并将其删除。
2. 在 Marketplace 中卸载 Phoenix MCP。
3. 在 Marketplace 中打开 **从链接添加** 选项卡。在 **GitHub 链接** 字段中输入 `https://github.com/leecaochang/Phoenix-MCP-Pro`，然后选择 **添加**。
4. 如果 Home Assistant 要求您连接 GitHub，请完成连接并再次选择 **添加**。如果它要求选择 **类型**，请选择 **集成**。
5. 安装 Phoenix MCP Pro，然后重启 Home Assistant。
6. 前往 **设置** > **设备与服务**，添加 Phoenix MCP。
7. 重新添加您的 AI 提供商账户，并为每个应用创建新的访问密钥。

[{{label:settings.about}}](guide:window.settingsGeneral#about)显示正在运行的发行版。

如果您手动用 Pro 的文件覆盖 Phoenix MCP，Marketplace 仍会列出 Phoenix MCP，它的下一次更新会取代 Pro。这时 Home Assistant 会显示一个修复项。要解决这个修复项，请完成第 1 到 7 步。

## 切换回去 {#back}

删除集成，在 Marketplace 中卸载 Phoenix MCP Pro，然后安装 Phoenix MCP。接着重启 Home Assistant，添加集成，并重新设置您的账户和密钥。

Marketplace 发行版没有 Pro 能力，因此它的密钥无法拥有这些能力。
