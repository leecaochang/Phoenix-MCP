---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "发行版", "Marketplace", "市场", "YAML", "文件", "升级"], "sectionKeywords": { "after": ["升级", "角色", "立即生效"], "adds": ["写入文件", "能力", "核心配置", "健康检查修复", "徽章", "调试日志"], "switch": ["安装", "从链接添加", "GitHub 链接", "卸载", "修复项"], "back": ["降级", "Marketplace 发行版"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro 是 Phoenix MCP 的一个发行版，通过 GitHub 链接添加到 Marketplace 后安装。它增加了 Marketplace 发行版不允许的工具，例如写入文件以及更改 YAML 配置和 ESPHome 设备文件。访问密钥、权限、MESA 和审批在两个发行版中的工作方式相同。

## Pro 增加了什么 {#adds}

每个 Pro 工具都需要自己的能力，该能力从{{label:caps.modeDeny}}开始，除非密钥的角色包含它。直通模式从不允许 Pro 能力。

[{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write)用于自定义卡片、主题和模板等文本文件。[{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write)用于你的 YAML 配置，[{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write)用于 ESPHome 设备文件，包括重命名设备。[{{label:caps.cap_core_config.label}}](guide:window.capabilities#core-config)用于家的位置、时区和单位。

在 Pro 中，健康检查可以修复需要编辑 YAML 的发现，例如[从 Recorder 中排除写入过多的实体](guide:topic.healthChecks#database)或[移除受信任网络](guide:topic.healthSecurity#repairs)。每项修复都会等待你的批准。

Pro 还会在页面隐藏时让 [Agent Chat 的回复继续进行](guide:window.agentChat#privacy)。Pro 还可以为你允许读取日志的访问密钥[捕获每个集成的调试日志](guide:window.settingsLogs#debug-capture-all)。

指南中的 {{label:guide.proBadge}} 徽章标出只有 Pro 才有的部分。

## 切换之后 {#after}

Home Assistant 重启后，Pro 的以下部分会立即生效：

- 健康检查可以修复需要编辑 YAML 的发现，包括 `configuration.yaml` 所包含文件中的自动化、脚本和场景。
- {{label:agentchat.title}}在页面隐藏时会让回复继续进行。
- 使用[带有 Pro 能力的角色](guide:window.persona#pro)的密钥会获得这些能力，每项都设为{{label:caps.modeConfirm}}。

其他每项 Pro 能力都保持{{label:caps.modeDeny}}，直到你在[{{label:accessKeys.cardCapabilities}}](guide:window.capabilities)中更改它。

要获取每个集成的调试日志，请打开[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)，并给密钥{{label:caps.cap_debug_read.label}}。

## 切换到 Pro {#switch}

Pro 会取代 Marketplace 发行版，因此不能同时安装两者。你的访问密钥、设置和历史记录都会保留。

1. 在 Marketplace 中卸载 Phoenix MCP。不要在 **设置** > **设备与服务** 中删除集成。
2. 在 Marketplace 中打开 **从链接添加** 选项卡。在 **GitHub 链接** 字段中输入 `https://github.com/leecaochang/Phoenix-MCP-Pro`，然后选择 **添加**。如果 Home Assistant 要求选择 **类型**，请选择 **集成**。
3. 安装 Phoenix MCP Pro，然后重启 Home Assistant。

[{{label:settings.about}}](guide:window.settingsGeneral#about)显示正在运行的发行版。

如果你没有先卸载 Phoenix MCP 就安装了 Pro，Home Assistant 会显示一个修复项。Marketplace 仍会列出 Marketplace 发行版，它的下一次更新会取代 Pro。要解决这个修复项，请完成第 1 到 3 步。

## 切换回去 {#back}

在 Marketplace 中卸载 Phoenix MCP Pro，安装 Phoenix MCP，然后重启 Home Assistant。Phoenix MCP 启动时会从你的密钥中移除所有 Pro 能力。如果你再次切换到 Pro，仍在使用[带有 Pro 能力的角色](guide:window.persona#pro)的密钥会获得该角色的 Pro 能力，设为{{label:caps.modeConfirm}}。其他每项 Pro 能力都是{{label:caps.modeDeny}}。
