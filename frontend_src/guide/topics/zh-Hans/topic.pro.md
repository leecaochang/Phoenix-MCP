---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "发行版", "Marketplace", "市场", "YAML", "文件", "升级"], "sectionKeywords": { "adds": ["写入文件", "能力", "核心配置", "健康检查修复", "徽章", "调试日志", "升级", "角色", "立即生效"], "change-editions": ["更换发行版"], "keep-settings": ["KEEP", "保留"], "switch": ["安装", "从链接添加", "GitHub 链接", "卸载", "修复项"], "back": ["降级", "Marketplace 发行版"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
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

## 更换 Phoenix 发行版 {#change-editions}

Home Assistant 不能同时安装两个发行版。您只有在删除 Phoenix MCP 集成后，才能在 Marketplace 中卸载其中一个。通常，删除集成会[移除您的访问密钥、AI 提供商账户和许多设置](guide:topic.install#removing)。

要保留它们，请在开始之前到 [{{label:workspace.safety}}](guide:window.settingsSafety#keep-settings) 中选择 **{{label:settings.keepSubmit}}**。之后您有一天时间删除集成并重新添加 Phoenix。

### {{label:settings.keepCard}}会保留什么 {#keep-settings}

- 访问密钥和 OAuth 登录，因此您的应用会保持连接。
- {{label:settings.healthLabel}}、{{label:settings.voiceCard}}、语音助手、AI 任务和决策提供商的设置。
- AI 提供商账户及其 API 密钥，除非您先关闭 **{{label:settings.keepProvidersLabel}}**。没有账户时，语音助手和 AI 任务会停止，直到您添加一个账户。

语音助手、AI 任务实体和每个密钥的传感器都会以相同的名称和实体 ID 恢复。在 Phoenix 移除期间，语音助手仍在 Home Assistant 的列表中，但不会回答。

删除集成时，Phoenix 会取消等待审批的请求，并结束健康访问。

Phoenix 保留的内容会留在 Home Assistant 的磁盘和备份中，直到您重新添加 Phoenix，其中包括明文 API 密钥。如果您在这一天结束后才重新添加 Phoenix，它会先删除保留的内容。

如果您不打算重新添加 Phoenix，请不要使用 **{{label:settings.keepSubmit}}**，因为它保留的内容会留在磁盘上。

### 从 Marketplace 发行版换到 Pro {#switch}

1. 在 Phoenix 中转到{{label:shell.tabSettings}} > {{label:workspace.safety}}，打开{{label:settings.keepCard}}，然后选择 **{{label:settings.keepSubmit}}**。输入 `KEEP` 以确认。
2. 前往 **设置** > **设备与服务**，打开 Phoenix MCP 并将其删除。如果 Home Assistant 询问是否同时卸载它，请选择 **卸载**，并跳过第 3 步。
3. 在 Marketplace 中卸载 Phoenix MCP。
4. 在 Marketplace 中打开 **从链接添加** 选项卡。在 **GitHub 链接** 字段中输入 `https://github.com/leecaochang/Phoenix-MCP-Pro`，然后选择 **添加**。
5. 如果 Home Assistant 要求您连接 GitHub，请完成连接并再次选择 **添加**。如果它要求选择 **类型**，请选择 **集成**。
6. 安装 Phoenix MCP Pro，然后重启 Home Assistant。
7. 前往 **设置** > **设备与服务**，添加 Phoenix MCP。

第 2 步中的 **卸载** 和 **保留** 针对的是 Phoenix 的程序文件，都不会改变{{label:settings.keepCard}}所保留的内容。

[{{label:settings.about}}](guide:window.settingsGeneral#about)显示正在运行的发行版。

如果您手动用 Pro 的文件覆盖 Phoenix MCP，Marketplace 仍会列出 Phoenix MCP，它的下一次更新会取代 Pro。这时 Home Assistant 会显示一个修复项。要解决这个修复项，请完成第 1 到 7 步。

### 从 Pro 换到 Marketplace 发行版 {#back}

1. 选择 **{{label:settings.keepSubmit}}** 并确认，方法与[从 Marketplace 发行版换到 Pro](guide:#switch)的第 1 步相同。
2. 转到**设置** > **设备与服务**，打开 Phoenix MCP 并将其删除。如果 Home Assistant 询问是否同时卸载它，请选择 **卸载**。
3. 在 Marketplace 中，如果 Phoenix MCP Pro 仍已安装，请将其卸载，然后安装 Phoenix MCP。
4. 重启 Home Assistant。
5. 转到**设置** > **设备与服务**，添加 Phoenix MCP。

Marketplace 发行版没有 Pro 能力，因此它的密钥无法拥有这些能力。如果以后换回 Pro，使用角色的密钥会重新获得 Pro 能力，其他密钥需要重新设置。如果用过{{label:settings.debugCaptureAllLabel}}，也要重新启用。
